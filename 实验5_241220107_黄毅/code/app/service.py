"""应用服务：账号与业务记录的业务规则，HTTP 与 CLI 两个入口共用。"""

from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timezone

from app import security
from app.errors import ApiError, bad_request, forbidden, not_found, unauthorized
from app.store import Store

PROJECT = "market"
CONTRACT = "common-v1"
DEFAULT_ROLE = "buyer"
ADMIN_ROLE = "admin"
SUPPORTED_ROLES = ("admin", "buyer", "seller")
ADMIN_DISPLAY_NAME = "课程业务管理员"
VALUE_MIN = 0
VALUE_MAX = 1_000_000

_USERNAME_RE = re.compile(r"[a-z][a-z0-9_.-]{2,31}")
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_ACCOUNT_SEQ_RE = re.compile(r"u([1-9][0-9]*)")
_ITEM_SEQ_RE = re.compile(r"i([1-9][0-9]*)")


def _now() -> str:
    """UTC 时间戳，ISO 8601 到秒。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _has_surrogate(text: str) -> bool:
    return any("\ud800" <= ch <= "\udfff" for ch in text)


def _object(body: object, required: set[str],
            optional: set[str] = frozenset()) -> dict:
    """正文须为 JSON 对象，缺字段或携带未声明字段都返回 422。"""
    if not isinstance(body, dict):
        raise bad_request("请求正文须为 JSON 对象")
    unknown = set(body) - required - optional
    if unknown:
        raise bad_request("包含未声明的字段：" + "、".join(sorted(unknown)))
    missing = required - set(body)
    if missing:
        raise bad_request("缺少必填字段：" + "、".join(sorted(missing)))
    return body


def _username(value: object) -> str:
    if not isinstance(value, str) or not _USERNAME_RE.fullmatch(value):
        raise bad_request("用户名须为 3 到 32 个字符，以小写字母开头，"
                          "其余可用小写字母、数字、下划线、点和连字符")
    return value


def _password(value: object) -> str:
    if (not isinstance(value, str) or not 8 <= len(value) <= 128
            or _has_surrogate(value)):
        raise bad_request("密码须为 8 到 128 个 Unicode 字符")
    return value


def _display_name(value: object) -> str:
    if (not isinstance(value, str) or not 1 <= len(value) <= 80
            or _has_surrogate(value) or not value.strip(" ")
            or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)):
        raise bad_request("显示名须为 1 到 80 个字符，至少含一个非空格字符，"
                          "且不含控制字符")
    return value


def _item_value(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise bad_request("value 须为 0 到 1000000 的整数金额（分）")
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise bad_request("value 须为 0 到 1000000 的整数金额（分）")
        value = int(value)
    if not VALUE_MIN <= value <= VALUE_MAX:
        raise bad_request("value 须为 0 到 1000000 的整数金额（分）")
    return value


def _public_account(row: sqlite3.Row) -> dict:
    """账号对外只暴露五个公开字段。"""
    return {
        "id": f"u{row['seq']}",
        "username": row["username"],
        "displayName": row["display_name"],
        "role": row["role"],
        "status": row["status"],
    }


def _item_id(row: sqlite3.Row | int) -> str:
    seq = row if isinstance(row, int) else row["seq"]
    return f"i{seq}"


def _public_item(row: sqlite3.Row) -> dict:
    return {"id": _item_id(row), "value": int(row["value"])}


class Service:
    """把业务规则从 HTTP 细节中独立出来，便于 CLI 复用与单测。"""

    def __init__(self, store: Store, bootstrap_token: str | None) -> None:
        self.store = store
        self.bootstrap_token = bootstrap_token or ""

    # ------------------------------------------------------------------ 就绪
    def ready(self) -> dict:
        """就绪状态；存储不可用时由接口层转成 503。"""
        return {
            "ready": True,
            "contract": CONTRACT,
            "project": PROJECT,
            "initialized": self.store.is_initialized(),
        }

    # ------------------------------------------------------------------ 初始化
    def bootstrap(self, presented_token: str | None, body: object) -> dict:
        """创建唯一的初始业务管理员。"""
        if not security.bootstrap_token_matches(presented_token or "",
                                                 self.bootstrap_token):
            raise unauthorized("初始化令牌缺失或无效")
        payload = _object(body, {"username", "password"})
        username = _username(payload["username"])
        password = _password(payload["password"])
        password_hash = security.hash_password(password)
        with self.store.write() as conn:
            if self._initialized(conn):
                raise ApiError(409, "ALREADY_INITIALIZED", "服务已完成初始化")
            cur = conn.execute(
                "INSERT INTO accounts (username, display_name, role, status,"
                " password_hash, is_initial, created_at)"
                " VALUES (?, ?, ?, 'active', ?, 1, ?)",
                (username, ADMIN_DISPLAY_NAME, ADMIN_ROLE, password_hash, _now()))
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('initialized', 'true')"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value")
            row = conn.execute("SELECT * FROM accounts WHERE seq = ?",
                               (cur.lastrowid,)).fetchone()
        return _public_account(row)

    @staticmethod
    def _initialized(conn: sqlite3.Connection) -> bool:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'initialized'").fetchone()
        if row is not None and row["value"] == "true":
            return True
        return conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] > 0

    # ------------------------------------------------------------------ 账号
    def register(self, body: object) -> dict:
        """注册普通账号，角色固定为本题默认角色。"""
        payload = _object(body, {"username", "password"}, {"displayName"})
        username = _username(payload["username"])
        password = _password(payload["password"])
        display_name = (_display_name(payload["displayName"])
                        if "displayName" in payload else username)
        password_hash = security.hash_password(password)
        with self.store.write() as conn:
            if not self._initialized(conn):
                raise ApiError(409, "NOT_INITIALIZED", "服务尚未初始化")
            taken = conn.execute("SELECT 1 FROM accounts WHERE username = ?",
                                 (username,)).fetchone()
            if taken is not None:
                raise ApiError(409, "USERNAME_TAKEN", "用户名已被注册")
            cur = conn.execute(
                "INSERT INTO accounts (username, display_name, role, status,"
                " password_hash, is_initial, created_at)"
                " VALUES (?, ?, ?, 'active', ?, 0, ?)",
                (username, display_name, DEFAULT_ROLE, password_hash, _now()))
            row = conn.execute("SELECT * FROM accounts WHERE seq = ?",
                               (cur.lastrowid,)).fetchone()
        return _public_account(row)

    def login(self, body: object) -> dict:
        """校验凭据并签发独立令牌。"""
        payload = _object(body, {"username", "password"})
        username = _username(payload["username"])
        password = _password(payload["password"])
        with self.store.write() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE username = ?",
                               (username,)).fetchone()
            if row is None or row["status"] != "active" \
                    or not security.verify_password(password,
                                                    row["password_hash"]):
                raise ApiError(401, "INVALID_CREDENTIALS", "用户名、密码错误或账号已停用",
                               {"WWW-Authenticate": 'CourseLogin realm="common-v1"'})
            token = security.new_token()
            conn.execute(
                "INSERT INTO tokens (token_hash, account_seq, created_at)"
                " VALUES (?, ?, ?)",
                (security.token_digest(token), row["seq"], _now()))
            account = _public_account(row)
        return {"accessToken": token, "tokenType": "Bearer", "user": account}

    def authenticate(self, token: str | None) -> dict:
        """把 Bearer 令牌解析为当前账号；无效、已撤销或已停用都返回 401。"""
        if not token:
            raise unauthorized()
        with self.store.read() as conn:
            row = conn.execute(
                "SELECT a.* FROM tokens t JOIN accounts a ON a.seq = t.account_seq"
                " WHERE t.token_hash = ?",
                (security.token_digest(token),)).fetchone()
            if row is None or row["status"] != "active":
                raise unauthorized()
            return _public_account(row)

    def logout(self, token: str | None) -> None:
        """撤销当前令牌，其他会话不受影响。"""
        with self.store.write() as conn:
            conn.execute("DELETE FROM tokens WHERE token_hash = ?",
                         (security.token_digest(token or ""),))

    def list_accounts(self) -> dict:
        """列出全部账号（含停用），按 ID 的 ASCII 升序。"""
        with self.store.read() as conn:
            rows = conn.execute("SELECT * FROM accounts").fetchall()
        items = sorted((_public_account(row) for row in rows),
                       key=lambda item: item["id"])
        return {"items": items}

    def update_access(self, actor: dict, account_id: str, body: object) -> dict:
        """业务管理员调整某账号的角色与启停状态。"""
        if not _ID_RE.fullmatch(account_id):
            raise bad_request("accountId 格式不合规")
        payload = _object(body, {"role", "status"})
        role = payload["role"]
        status = payload["status"]
        if not isinstance(role, str) or role not in SUPPORTED_ROLES:
            raise bad_request("role 须为当前项目支持的角色：admin、buyer、seller")
        if not isinstance(status, str) or status not in ("active", "disabled"):
            raise bad_request("status 须为 active 或 disabled")
        matched = _ACCOUNT_SEQ_RE.fullmatch(account_id)
        if not matched or int(matched[1]) > 2**63 - 1:
            raise not_found("目标账号不存在")
        target_seq = int(matched[1])
        with self.store.write() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE seq = ?",
                               (target_seq,)).fetchone()
            if row is None:
                raise not_found("目标账号不存在")
            if row["seq"] == int(actor["id"][1:]) or row["is_initial"]:
                raise forbidden("不允许修改本人或初始业务管理员的账号")
            changed = (row["role"] != role) or (row["status"] != status)
            if changed:
                conn.execute(
                    "UPDATE accounts SET role = ?, status = ? WHERE seq = ?",
                    (role, status, row["seq"]))
                # 角色或状态实际变化的提交内撤销该账号全部令牌
                conn.execute("DELETE FROM tokens WHERE account_seq = ?",
                             (row["seq"],))
            row = conn.execute("SELECT * FROM accounts WHERE seq = ?",
                               (row["seq"],)).fetchone()
        return _public_account(row)

    # ------------------------------------------------------------------ 业务记录
    def create_item(self, body: object) -> dict:
        """新增一条业务记录，只要求 value。"""
        payload = _object(body, {"value"})
        value = _item_value(payload["value"])
        now = _now()
        with self.store.write() as conn:
            cur = conn.execute(
                "INSERT INTO items (value, created_at, updated_at)"
                " VALUES (?, ?, ?)", (value, now, now))
            item_id = _item_id(cur.lastrowid)
        return {"id": item_id}

    def _lookup_item(self, conn: sqlite3.Connection,
                     item_id: str) -> sqlite3.Row | None:
        matched = _ITEM_SEQ_RE.fullmatch(item_id)
        if matched is None or int(matched[1]) > 2**63 - 1:
            return None
        return conn.execute("SELECT * FROM items WHERE seq = ?",
                            (int(matched.group(1)),)).fetchone()

    def read_item(self, item_id: str) -> dict:
        """按 ID 查询一条记录。"""
        with self.store.read() as conn:
            row = self._lookup_item(conn, item_id)
        if row is None:
            raise ApiError(404, "NOT_FOUND", "业务记录不存在")
        return _public_item(row)

    def list_items(self) -> dict:
        """列出全部未删除记录。"""
        with self.store.read() as conn:
            rows = conn.execute("SELECT * FROM items ORDER BY seq").fetchall()
        return {"items": [_public_item(row) for row in rows]}

    def update_item(self, item_id: str, body: object) -> dict:
        """修改指定记录的金额，保留 ID。"""
        payload = _object(body, {"value"})
        value = _item_value(payload["value"])
        with self.store.write() as conn:
            row = self._lookup_item(conn, item_id)
            if row is None:
                raise ApiError(404, "NOT_FOUND", "业务记录不存在")
            conn.execute("UPDATE items SET value = ?, updated_at = ? WHERE seq = ?",
                         (value, _now(), row["seq"]))
        return {"id": item_id, "value": value}

    def delete_item(self, item_id: str) -> None:
        """删除指定记录；再次操作返回 404。"""
        with self.store.write() as conn:
            row = self._lookup_item(conn, item_id)
            if row is None:
                raise ApiError(404, "NOT_FOUND", "业务记录不存在")
            conn.execute("DELETE FROM items WHERE seq = ?", (row["seq"],))
