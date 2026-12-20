"""HTTP 入口：路由、Bearer 认证、JSON 解析与统一错误响应。

只使用标准库 ``http.server``，因此镜像离线构建时无需第三方依赖。
"""

from __future__ import annotations

import json
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from app import security
from app.errors import ApiError, bad_request, forbidden, unauthorized
from app.service import Service

MAX_BODY = 1 << 20
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_ACCESS_PATH_RE = re.compile(r"^/v1/accounts/([^/]+)/access$")

_NO_BODY = object()


def _no_duplicate_keys(pairs):
    """JSON 对象出现重复字段时判为非法 JSON。"""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate object key")
        obj[key] = value
    return obj


def _reject_constant(token):
    raise ValueError("non-standard constant: " + token)


class ApiHandler(BaseHTTPRequestHandler):
    """每个请求一个线程；业务状态全部在 SQLite 中。"""

    protocol_version = "HTTP/1.1"
    server_version = "CampusTradeAPI"
    sys_version = ""

    @property
    def service(self) -> Service:
        return self.server.app_service  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):  # noqa: N802 - 标准库回调名
        sys.stderr.write("[api] %s %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------------------- 方法分派
    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self):  # noqa: N802
        self._dispatch("PUT")

    def do_PATCH(self):  # noqa: N802
        self._dispatch("PATCH")

    def do_DELETE(self):  # noqa: N802
        self._dispatch("DELETE")

    def do_HEAD(self):  # noqa: N802
        self._dispatch("HEAD")

    def do_OPTIONS(self):  # noqa: N802
        self._dispatch("OPTIONS")

    def _dispatch(self, method: str) -> None:
        self.close_connection = True
        extra_headers: dict[str, str] = {}
        try:
            raw = self._read_raw_body()
            status, payload = self._route(method, raw)
        except ApiError as exc:
            status, payload = exc.status, {"code": exc.code, "message": exc.message}
            extra_headers = exc.headers
        except Exception:  # pragma: no cover - 兜底，避免线程直接断连
            traceback.print_exc()
            status, payload = 500, {"code": "INTERNAL_ERROR", "message": "服务器内部错误"}
        self._send(status, payload, extra_headers)

    # ------------------------------------------------------------- 收发辅助
    def _read_raw_body(self) -> bytes:
        length_text = self.headers.get("Content-Length")
        if length_text is None:
            if "Transfer-Encoding" in self.headers:
                raise ApiError(400, "INVALID_JSON", "不支持的传输编码")
            return b""
        try:
            length = int(length_text)
        except ValueError:
            raise ApiError(400, "INVALID_JSON", "Content-Length 无效") from None
        if length < 0:
            raise ApiError(400, "INVALID_JSON", "Content-Length 无效")
        if length > MAX_BODY:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "请求正文超过大小上限")
        return self.rfile.read(length)

    def _send(self, status: int, payload, headers: dict[str, str]) -> None:
        if status == 204:
            self.send_response(204)
            self.send_header("Content-Length", "0")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            return
        data = json.dumps(payload, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    # ------------------------------------------------------------- 解析辅助
    def _bearer(self) -> str | None:
        header = self.headers.get("Authorization")
        if not header:
            return None
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer":
            return None
        token = value.strip()
        return token or None

    def _json_body(self, raw: bytes) -> object:
        """Content-Type 检查在前，再严格解析 JSON。"""
        content_type = self.headers.get("Content-Type")
        if content_type is None:
            if raw:
                raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE",
                               "请求正文须为 UTF-8 的 application/json")
            raise ApiError(400, "INVALID_JSON", "请求正文为空")
        essence, _, params = content_type.partition(";")
        if essence.strip().lower() != "application/json":
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE",
                           "请求正文须为 UTF-8 的 application/json")
        charset = None
        for part in params.split(";"):
            key, _, value = part.partition("=")
            if key.strip().lower() == "charset":
                charset = value.strip().strip('"').lower()
        if charset is not None and charset != "utf-8":
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE",
                           "请求正文须为 UTF-8 的 application/json")
        if not raw:
            raise ApiError(400, "INVALID_JSON", "请求正文为空")
        try:
            text = raw.decode("utf-8")
            return json.loads(text, object_pairs_hook=_no_duplicate_keys,
                              parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise ApiError(400, "INVALID_JSON", "请求正文不是合法的 JSON") from None

    def _item_query(self, *, required: bool) -> str | None:
        """只接受至多一个 id 查询参数；未知或重复参数返回 422。"""
        pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True)
        for key, _ in pairs:
            if key != "id":
                raise bad_request("不支持的查询参数：" + key)
        values = [value for key, value in pairs if key == "id"]
        if len(values) > 1:
            raise bad_request("查询参数 id 重复")
        if not values:
            if required:
                raise bad_request("缺少查询参数 id")
            return None
        value = values[0]
        if not value:
            raise bad_request("查询参数 id 不能为空")
        if not _ID_RE.fullmatch(value):
            raise bad_request("查询参数 id 格式不合规")
        return value

    # ------------------------------------------------------------- 路由
    def _route(self, method: str, raw: bytes):
        url = urlsplit(self.path)
        path = url.path
        svc = self.service
        authed = None

        def require_admin():
            nonlocal authed
            authed = svc.authenticate(self._bearer())
            if authed["role"] != "admin":
                raise forbidden()
            return authed

        def require_login():
            nonlocal authed
            authed = svc.authenticate(self._bearer())
            return authed

        if path == "/v1/ready":
            if method != "GET":
                return self._method_not_allowed("GET")
            return 200, svc.ready()

        if path == "/v1/bootstrap":
            if method != "POST":
                return self._method_not_allowed("POST")
            token = self._bearer()
            if not security.bootstrap_token_matches(token or "", svc.bootstrap_token):
                raise unauthorized("初始化令牌缺失或无效")
            return 201, svc.bootstrap(token, self._json_body(raw))

        if path == "/v1/accounts":
            if method == "POST":
                return 201, svc.register(self._json_body(raw))
            if method == "GET":
                require_admin()
                return 200, svc.list_accounts()
            return self._method_not_allowed("GET, POST")

        matched = _ACCESS_PATH_RE.fullmatch(path)
        if matched is not None:
            if method != "PUT":
                return self._method_not_allowed("PUT")
            require_admin()
            return 200, svc.update_access(authed, matched.group(1),
                                          self._json_body(raw))

        if path == "/v1/auth/login":
            if method != "POST":
                return self._method_not_allowed("POST")
            return 200, svc.login(self._json_body(raw))

        if path == "/v1/auth/logout":
            if method != "POST":
                return self._method_not_allowed("POST")
            require_login()
            svc.logout(self._bearer())
            return 204, None

        if path == "/v1/me":
            if method != "GET":
                return self._method_not_allowed("GET")
            return 200, require_login()

        if path == "/v1/item":
            if method == "POST":
                require_admin()
                return 201, svc.create_item(self._json_body(raw))
            if method == "GET":
                require_login()
                item_id = self._item_query(required=False)
                if item_id is None:
                    return 200, svc.list_items()
                return 200, svc.read_item(item_id)
            if method == "PATCH":
                require_admin()
                item_id = self._item_query(required=True)
                return 200, svc.update_item(item_id, self._json_body(raw))
            if method == "DELETE":
                require_admin()
                item_id = self._item_query(required=True)
                svc.delete_item(item_id)
                return 204, None
            return self._method_not_allowed("GET, POST, PATCH, DELETE")

        return 404, {"code": "NOT_FOUND", "message": "接口不存在"}

    @staticmethod
    def _method_not_allowed(allow: str):
        raise ApiError(405, "METHOD_NOT_ALLOWED", "该路径不支持此方法",
                       {"Allow": allow})


def make_server(host: str, port: int, service: Service) -> ThreadingHTTPServer:
    """创建带业务服务的多线程 HTTP 服务器。"""
    server = ThreadingHTTPServer((host, port), ApiHandler)
    server.daemon_threads = True
    server.app_service = service  # type: ignore[attr-defined]
    return server
