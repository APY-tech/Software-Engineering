"""生成接口自测的三张终端风格截图（真实请求、遮蔽凭据）。

用法：python selftest/make_screenshots.py
输出：selftest/shots/*.png 与对应的 .html 转录稿
"""

from __future__ import annotations

import html
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
SHOTS = HERE / "shots"

ADMIN_USER = "course_admin"
ADMIN_PASSWORD = "Secret#2026"
BUYER_USER = "trial_buyer"
BUYER_PASSWORD = "Buyer#2026pass"


def free_port(preferred: int = 8080) -> int:
    for candidate in (preferred, 0):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
                return sock.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("no free port")


class Session:
    """封装真实的 curl 调用与转录文本。"""

    def __init__(self, port: int, bootstrap_token: str):
        self.base = f"http://127.0.0.1:{port}"
        self.bootstrap_token = bootstrap_token
        self.lines: list[tuple[str, str]] = []
        self.step_no = 0

    # ------------------------------------------------------------ 转录工具
    def _add(self, kind: str, text: str) -> None:
        for line in text.splitlines() or [""]:
            self.lines.append((kind, line))

    def note(self, text: str) -> None:
        self._add("annot", text)

    def section(self, text: str) -> None:
        self._add("section", text)

    def begin(self) -> None:
        self.step_no = 0

    # ------------------------------------------------------------ 发请求
    def call(self, method: str, path: str, *, token: str | None = None,
             body: dict | None = None, display_token: str = "$TOKEN",
             display_body: str | None = None, expect: str = "",
             check=None) -> tuple[int, dict, dict | None]:
        self.step_no += 1
        parts = ["curl", "-sS", "-i"]
        if method != "GET":
            parts += ["-X", method]
        if token:
            parts += ["-H", f"Authorization: Bearer {token}"]
        if body is not None:
            parts += ["-H", "Content-Type: application/json",
                      "--data-binary", json.dumps(body, ensure_ascii=False)]
        url = self.base + path
        parts.append(url)
        shown = ["curl", "-sS", "-i"]
        if method != "GET":
            shown += ["-X", method]
        if token:
            shown += ["-H", f'"Authorization: Bearer {display_token}"']
        if body is not None:
            shown += ["-H", '"Content-Type: application/json"',
                      "-d", "'" + (display_body or json.dumps(body, ensure_ascii=False)) + "'"]
        shown.append(url)
        # Windows 上按参数列表调用，避免 shell 引号差异
        proc = subprocess.run(["curl.exe" if os.name == "nt" else "curl", *parts[1:]] if False else parts,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        raw = proc.stdout.replace("\r\n", "\n")
        head, _, rest = raw.partition("\n\n")
        header_lines = head.splitlines()
        status_line = header_lines[0] if header_lines else "（无响应）"
        code = int(status_line.split()[1]) if len(status_line.split()) >= 2 and status_line.split()[1].isdigit() else 0
        headers = {}
        for line in header_lines[1:]:
            if ":" in line:
                key, _, value = line.partition(":")
                headers[key.strip().lower()] = value.strip()
        body_text = rest.strip()
        parsed = None
        if body_text:
            try:
                parsed = json.loads(body_text)
            except ValueError:
                parsed = None

        masked_body = body_text
        if isinstance(parsed, dict) and isinstance(parsed.get("accessToken"), str):
            masked_body = masked_body.replace(parsed["accessToken"], "<令牌已遮蔽>")
        for secret in (self.bootstrap_token, getattr(self, "admin_token", None),
                       getattr(self, "buyer_token", None)):
            if secret and len(secret) >= 8:
                masked_body = masked_body.replace(secret, "<令牌已遮蔽>")
        header_display = [status_line]
        for key in ("Content-Type", "Content-Length", "WWW-Authenticate"):
            for raw_key, value in headers.items():
                if raw_key.lower() == key.lower():
                    header_display.append(f"{key}: {value}")
                    break

        self._add("annot", f"── 步骤 {self.step_no}  预期：{expect}")
        self._add("cmd", "$ " + " ".join(shown))
        self._add("status", header_display[0])
        for line in header_display[1:]:
            self._add("header", line)
        if masked_body:
            for line in masked_body.splitlines():
                self._add("body", line)
        else:
            self._add("body", "（响应体为空）")
        if check is not None:
            ok = check(code, parsed, headers)
            self._add("result", "# 实测：" + self._summary(code, parsed) +
                      ("  → 与预期一致" if ok else "  → 与预期不符"))
        return code, headers, parsed

    @staticmethod
    def _summary(code: int, parsed) -> str:
        if parsed is None:
            return f"HTTP {code}，空正文"
        if isinstance(parsed, dict):
            if "code" in parsed:
                return f"HTTP {code}，错误码 {parsed['code']}"
            if "ready" in parsed:
                return f"HTTP {code}，initialized={str(parsed['initialized']).lower()}"
            if "accessToken" in parsed:
                return f"HTTP {code}，accessToken=<已遮蔽>，user.role={parsed['user']['role']}"
            if "items" in parsed:
                return f"HTTP {code}，items={len(parsed['items'])} 条"
            if "role" in parsed and "displayName" in parsed:
                return f"HTTP {code}，role={parsed['role']}，status={parsed['status']}"
            if "id" in parsed and "value" in parsed:
                return f"HTTP {code}，id={parsed['id']}，value={parsed['value']}"
            if "id" in parsed:
                return f"HTTP {code}，id={parsed['id']}"
        return f"HTTP {code}"

    # ------------------------------------------------------------ 渲染
    def render(self, title: str, out_png: Path, out_html: Path) -> None:
        css_kind = {
            "annot": "#7d8590",
            "cmd": "#7ee787",
            "status": "#79c0ff",
            "header": "#8b949e",
            "body": "#e6edf3",
            "result": "#f2cc60",
            "section": "#ffa657",
        }
        rows = []
        for kind, line in self.lines:
            color = css_kind.get(kind, "#e6edf3")
            weight = "font-weight:600;" if kind in ("section", "cmd") else ""
            rows.append(f'<div class="line" style="color:{color};{weight}">{html.escape(line) or "&nbsp;"}</div>')
        page = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
  html,body{{margin:0;padding:0;background:#0d1117;}}
  .win{{width:1180px;box-sizing:border-box;padding:0 0 16px;background:#0d1117;color:#e6edf3;
       font-family:Consolas,"Microsoft YaHei",SimSun,monospace;}}
  .bar{{height:38px;background:#161b22;border-bottom:1px solid #30363d;display:flex;align-items:center;
       padding:0 14px;color:#8b949e;font-size:13px;}}
  .dot{{width:11px;height:11px;border-radius:50%;display:inline-block;margin-right:7px;}}
  .title{{margin-left:12px;color:#c9d1d9;}}
  .term{{padding:14px 16px 4px;font-size:13.5px;line-height:1.55;white-space:pre-wrap;word-break:break-all;}}
  .line{{min-height:20px;}}
</style></head><body><div class="win">
  <div class="bar"><span class="dot" style="background:#ff5f56"></span>
  <span class="dot" style="background:#ffbd2e"></span>
  <span class="dot" style="background:#27c93f"></span>
  <span class="title">{html.escape(title)}</span></div>
  <div class="term">{''.join(rows)}</div>
</div></body></html>"""
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(page, encoding="utf-8")
        screenshot(out_html, out_png)


def screenshot(html_path: Path, out_png: Path) -> None:
    import tempfile
    from PIL import Image
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="shot-"))
    shot = tmp / "shot.png"
    profile = tmp / "profile"
    subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                    "--hide-scrollbars", "--force-device-scale-factor=1.5",
                    f"--user-data-dir={profile}", "--window-size=1180,2400",
                    f"--screenshot={shot}", html_path.as_uri()],
                   capture_output=True, timeout=90, check=False)
    image = Image.open(shot).convert("RGB")
    # 裁掉底部空白（背景 #0d1117）
    width, height = image.size
    background = (13, 17, 23)
    bottom = height - 1
    while bottom > 0:
        row = [image.getpixel((x, bottom)) for x in range(0, width, 40)]
        if any(pixel != background for pixel in row):
            break
        bottom -= 1
    bottom = min(height, bottom + 22)
    image.crop((0, 0, width, bottom)).save(out_png, optimize=True)


def start_server(port: int, data_dir: str, token: str) -> subprocess.Popen:
    env = dict(os.environ, PORT=str(port), HOST="127.0.0.1", DATA_DIR=data_dir,
               COURSE_BOOTSTRAP_TOKEN=token)
    proc = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=str(CODE),
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            conn.request("GET", "/v1/ready")
            response = conn.getresponse()
            response.read()
            conn.close()
            if response.status == 200:
                return proc
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("服务未就绪")


def main() -> int:
    port = free_port()
    token = secrets.token_urlsafe(32)
    data_dir = tempfile.mkdtemp(prefix="lab5-shots-")
    server = start_server(port, data_dir, token)
    try:
        SHOTS.mkdir(parents=True, exist_ok=True)

        # ---------------- 场景一：空库初始化与登录
        s1 = Session(port, token)
        s1.section("场景一  空库初始化与登录")
        s1.call("GET", "/v1/ready", expect="200，initialized=false",
                check=lambda c, p, h: c == 200 and p["initialized"] is False)
        code, _, boot = s1.call(
            "POST", "/v1/bootstrap", token=token, display_token="$COURSE_BOOTSTRAP_TOKEN",
            body={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
            display_body='{"username":"course_admin","password":"***"}',
            expect="201，displayName=课程业务管理员，role=admin，status=active",
            check=lambda c, p, h: c == 201 and p["displayName"] == "课程业务管理员"
            and p["role"] == "admin" and p["status"] == "active")
        s1.call("GET", "/v1/ready", expect="200，initialized=true",
                check=lambda c, p, h: c == 200 and p["initialized"] is True)
        code, _, login = s1.call(
            "POST", "/v1/auth/login",
            body={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
            display_body='{"username":"course_admin","password":"***"}',
            expect="200，返回 accessToken、tokenType=Bearer 与 user",
            check=lambda c, p, h: c == 200 and p.get("tokenType") == "Bearer"
            and p["user"]["role"] == "admin")
        s1.admin_token = login["accessToken"]
        code, _, me = s1.call(
            "GET", "/v1/me", token=s1.admin_token, display_token="$ADMIN_TOKEN",
            expect="200，当前账号与创建、登录的 user 逐字段一致",
            check=lambda c, p, h: c == 200 and p == boot)
        same = boot == login["user"] == me
        s1.note(f"# 核对：初始化返回、登录 user、/v1/me 三个账号对象的五个字段一致 → {'是' if same else '否'}")
        s1.render("场景一：空库初始化与登录", SHOTS / "01_init_login.png",
                  SHOTS / "01_init_login.html")

        # ---------------- 场景二：普通账号与权限
        s2 = Session(port, token)
        s2.section("场景二  普通账号与权限")
        code, _, buyer = s2.call(
            "POST", "/v1/accounts",
            body={"username": BUYER_USER, "password": BUYER_PASSWORD,
                  "displayName": "测试买家"},
            display_body='{"username":"trial_buyer","password":"***","displayName":"测试买家"}',
            expect="201，默认角色 buyer，状态 active",
            check=lambda c, p, h: c == 201 and p["role"] == "buyer" and p["status"] == "active")
        s2.call("POST", "/v1/accounts",
                body={"username": BUYER_USER, "password": BUYER_PASSWORD},
                display_body='{"username":"trial_buyer","password":"***"}',
                expect="409 USERNAME_TAKEN",
                check=lambda c, p, h: c == 409 and p["code"] == "USERNAME_TAKEN")
        code, _, buyer_login = s2.call(
            "POST", "/v1/auth/login",
            body={"username": BUYER_USER, "password": BUYER_PASSWORD},
            display_body='{"username":"trial_buyer","password":"***"}',
            expect="200，普通账号登录成功",
            check=lambda c, p, h: c == 200 and p["user"]["role"] == "buyer")
        s2.buyer_token = buyer_login["accessToken"]
        code, _, admin_login = s2.call(
            "POST", "/v1/auth/login",
            body={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
            display_body='{"username":"course_admin","password":"***"}',
            expect="200，管理员登录（用于下一步对照）",
            check=lambda c, p, h: c == 200)
        s2.admin_token = admin_login["accessToken"]
        s2.call("GET", "/v1/accounts", token=s2.buyer_token, display_token="$BUYER_TOKEN",
                expect="403 FORBIDDEN（普通账号无权读取账号列表）",
                check=lambda c, p, h: c == 403 and p["code"] == "FORBIDDEN")
        s2.call("GET", "/v1/accounts", token=s2.admin_token, display_token="$ADMIN_TOKEN",
                expect="200，管理员可读，items 含两个账号",
                check=lambda c, p, h: c == 200 and len(p["items"]) == 2)
        s2.render("场景二：普通账号与权限", SHOTS / "02_buyer_permission.png",
                  SHOTS / "02_buyer_permission.html")

        # ---------------- 场景三：业务记录与权限
        s3 = Session(port, token)
        s3.buyer_token = s2.buyer_token
        s3.admin_token = s2.admin_token
        s3.section("场景三  业务记录与权限")
        code, _, created = s3.call(
            "POST", "/v1/item", token=s3.admin_token, display_token="$ADMIN_TOKEN",
            body={"value": 990},
            expect='201，返回 {"id": ...}',
            check=lambda c, p, h: c == 201 and "id" in p)
        item_id = created["id"]
        s3.call("PATCH", f"/v1/item?id={item_id}", token=s3.buyer_token,
                display_token="$BUYER_TOKEN", body={"value": 1200},
                expect="403 FORBIDDEN（普通用户修改被拒）",
                check=lambda c, p, h: c == 403 and p["code"] == "FORBIDDEN")
        s3.call("GET", f"/v1/item?id={item_id}", token=s3.buyer_token,
                display_token="$BUYER_TOKEN",
                expect="200，value 仍为 990（普通用户可查询）",
                check=lambda c, p, h: c == 200 and p["value"] == 990)
        s3.call("PATCH", f"/v1/item?id={item_id}", token=s3.admin_token,
                display_token="$ADMIN_TOKEN", body={"value": 1200},
                expect="200，管理员修改成功，value=1200",
                check=lambda c, p, h: c == 200 and p["value"] == 1200 and p["id"] == item_id)
        s3.call("DELETE", f"/v1/item?id={item_id}", token=s3.admin_token,
                display_token="$ADMIN_TOKEN",
                expect="204，空正文（管理员删除成功）",
                check=lambda c, p, h: c == 204 and p is None)
        s3.call("GET", f"/v1/item?id={item_id}", token=s3.admin_token,
                display_token="$ADMIN_TOKEN",
                expect="404 NOT_FOUND（删除后再查）",
                check=lambda c, p, h: c == 404 and p["code"] == "NOT_FOUND")
        s3.call("GET", "/v1/item", token=s3.admin_token, display_token="$ADMIN_TOKEN",
                expect='200，{"items":[]}',
                check=lambda c, p, h: c == 200 and p["items"] == [])
        s3.render("场景三：业务记录与权限", SHOTS / "03_item_permission.png",
                  SHOTS / "03_item_permission.html")
        print("已生成截图：", sorted(p.name for p in SHOTS.glob("*.png")))
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
