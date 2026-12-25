"""实验五契约自检：启动真实服务，逐条核对错误码、顺序与边界。

用法：python selftest/check_contract.py
        python selftest/check_contract.py --port 18080 --token <令牌>   # 检查已运行的服务
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "code"
TOKEN = secrets.token_urlsafe(32)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Api:
    def __init__(self, port: int):
        self.port = port

    def call(self, method: str, path: str, *, token: str | None = None,
             body: object = None, raw: bytes | None = None,
             headers: dict[str, str] | None = None):
        fields = {"Accept-Encoding": "identity", "Connection": "close"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            fields["Content-Type"] = "application/json"
        elif raw is not None:
            data = raw
        if token:
            fields["Authorization"] = "Bearer " + token
        fields.update(headers or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, data, fields)
            response = conn.getresponse()
            payload = response.read()
            parsed = None
            if payload:
                parsed = json.loads(payload)
            return response.status, dict((k.lower(), v) for k, v in response.getheaders()), parsed, payload
        finally:
            conn.close()


failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print("PASS", name)
    else:
        print("FAIL", name, detail)
        failures.append(name)


def main() -> int:
    parser = argparse.ArgumentParser(description="实验五契约自检")
    parser.add_argument("--port", type=int, help="已运行服务的端口（例如容器映射端口）")
    parser.add_argument("--token", default=TOKEN, help="该服务启动时的 COURSE_BOOTSTRAP_TOKEN")
    args = parser.parse_args()
    proc = None
    if args.port:
        port = args.port
        bootstrap_token = args.token
    else:
        port = free_port()
        bootstrap_token = TOKEN
        data_dir = tempfile.mkdtemp(prefix="lab5-contract-")
        env = os.environ.copy()
        env.update(PORT=str(port), HOST="127.0.0.1", DATA_DIR=data_dir,
                   COURSE_BOOTSTRAP_TOKEN=bootstrap_token)
        proc = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=str(ROOT),
                                env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
    api = Api(port)
    try:
        for _ in range(80):
            try:
                status, _, data, _ = api.call("GET", "/v1/ready")
                if status == 200:
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise SystemExit("服务未就绪")
        check("ready 空库字段", data == {"ready": True, "contract": "common-v1",
                                        "project": "market", "initialized": False}, str(data))

        # ---------------- bootstrap 的错误与顺序
        s, h, d, _ = api.call("POST", "/v1/bootstrap", body={"username": "course_admin", "password": "Secret#2026"})
        check("bootstrap 无令牌 401", s == 401 and h.get("www-authenticate") == "Bearer" and d["code"] == "UNAUTHENTICATED", f"{s} {h} {d}")
        s, h, _, _ = api.call("POST", "/v1/bootstrap", token="x" * 43, body={"username": "course_admin", "password": "Secret#2026"})
        check("bootstrap 错令牌 401", s == 401 and h.get("www-authenticate") == "Bearer")
        s, _, _, _ = api.call("POST", "/v1/bootstrap", token=bootstrap_token, raw=b"{bad", headers={"Content-Type": "application/json"})
        check("bootstrap 坏 JSON 400", s == 400)
        s, _, _, _ = api.call("POST", "/v1/bootstrap", token=bootstrap_token, raw=b'{"username":"course_admin","password":"Secret#2026"}', headers={"Content-Type": "text/plain"})
        check("bootstrap 错媒体类型 415", s == 415)
        s, _, d, _ = api.call("POST", "/v1/bootstrap", token=bootstrap_token, body={"username": "course_admin", "password": "Secret#2026", "extra": 1})
        check("bootstrap 未知字段 422", s == 422 and d["code"] == "INVALID_REQUEST")
        s, _, _, _ = api.call("POST", "/v1/bootstrap", token=bootstrap_token, body={"username": "course_admin", "password": "Secret#2026"})
        check("bootstrap 成功 201", s == 201)
        s, _, d, _ = api.call("POST", "/v1/bootstrap", token=bootstrap_token, body={"username": "course_admin", "password": "Secret#2026"})
        check("bootstrap 重复 409", s == 409 and d["code"] == "ALREADY_INITIALIZED")
        s, h, _, _ = api.call("POST", "/v1/bootstrap", token="bad" * 14, body={"username": "course_admin", "password": "Secret#2026"})
        check("已初始化但错令牌仍 401", s == 401 and h.get("www-authenticate") == "Bearer")
        s, _, d, _ = api.call("GET", "/v1/ready")
        check("初始化后 ready true", d["initialized"] is True)

        # ---------------- 登录
        s, h, d, _ = api.call("POST", "/v1/auth/login", body={"username": "course_admin", "password": "WrongPass#2026"})
        check("错密 401 带挑战", s == 401 and h.get("www-authenticate", "").strip() and d["code"] == "INVALID_CREDENTIALS", f"{s} {h}")
        s, h, d, _ = api.call("POST", "/v1/auth/login", body={"username": "no_such_user", "password": "Secret#2026"})
        check("未知用户 401", s == 401 and d["code"] == "INVALID_CREDENTIALS")
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "course_admin", "password": "short"})
        check("登录字段不合规 422", s == 422)
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "course_admin", "password": "Secret#2026"})
        check("管理员登录 200", s == 200 and set(d) == {"accessToken", "tokenType", "user"} and d["user"]["displayName"] == "课程业务管理员" and d["user"]["role"] == "admin" and d["user"]["status"] == "active", str(d))
        admin_token, admin = d["accessToken"], d["user"]
        s, _, d2, _ = api.call("POST", "/v1/auth/login", body={"username": "course_admin", "password": "Secret#2026"})
        check("登录令牌独立", d2["accessToken"] != admin_token)

        # ---------------- 注册
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "BuyerPass#2026", "role": "admin"})
        check("注册自带 role 422", s == 422 and d["code"] == "INVALID_REQUEST")
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "Buyer_01", "password": "BuyerPass#2026"})
        check("用户名大写 422", s == 422)
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "1234567"})
        check("密码 7 位 422", s == 422)
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "BuyerPass#2026", "displayName": "   "})
        check("显示名全空格 422", s == 422)
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        check("注册 201 且默认 buyer", s == 201 and d["role"] == "buyer" and d["displayName"] == "buyer_01" and d["status"] == "active", str(d))
        buyer_id = d["id"]
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        check("重复注册 409 USERNAME_TAKEN", s == 409 and d["code"] == "USERNAME_TAKEN", str(d))
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        buyer_token = d["accessToken"]

        # ---------------- 认证与权限顺序
        s, h, d, _ = api.call("GET", "/v1/me")
        check("无令牌 401 Bearer", s == 401 and h.get("www-authenticate") == "Bearer" and d["code"] == "UNAUTHENTICATED")
        s, h, d, _ = api.call("GET", "/v1/me", token="not-a-real-token-1234567890")
        check("无效令牌 401", s == 401 and h.get("www-authenticate") == "Bearer")
        s, h, d, _ = api.call("GET", "/v1/accounts", token=buyer_token)
        check("普通账号读账号列表 403", s == 403 and d["code"] == "FORBIDDEN")
        s, _, d, _ = api.call("GET", "/v1/accounts", token=admin_token)
        check("管理员读账号列表 200 且有序", s == 200 and [x["id"] for x in d["items"]] == sorted(x["id"] for x in d["items"]) and len(d["items"]) == 2, str(d))
        s, h, d, _ = api.call("POST", "/v1/auth/logout", token=buyer_token)
        check("登出 204 空正文", s == 204 and h.get("content-length") == "0" and "transfer-encoding" not in h)
        s, _, d, _ = api.call("GET", "/v1/me", token=buyer_token)
        check("登出后令牌 401", s == 401)
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        buyer_token = d["accessToken"]

        # ---------------- 权限更新
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=buyer_token, body={"role": "admin", "status": "active"})
        check("非管理员改权限 403", s == 403)
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{admin['id']}/access", token=admin_token, body={"role": "admin", "status": "active"})
        check("修改初始管理员 403", s == 403)
        s, _, d, _ = api.call("PUT", "/v1/accounts/u999/access", token=admin_token, body={"role": "admin", "status": "active"})
        check("目标不存在 404", s == 404 and d["code"] == "NOT_FOUND")
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "boss", "status": "active"})
        check("不支持的 role 422", s == 422)
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "admin"})
        check("缺 status 422", s == 422)
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "admin", "status": "active"})
        check("授权 admin 成功 200", s == 200 and d["role"] == "admin", str(d))
        s, _, d, _ = api.call("GET", "/v1/accounts", token=buyer_token)
        check("角色变更后旧令牌失效", s == 401, f"{s} {d}")
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        buyer_admin_token = d["accessToken"]
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "admin", "status": "active"})
        check("相同值不变更令牌", s == 200 and api.call("GET", "/v1/me", token=buyer_admin_token)[0] == 200)
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "admin", "status": "disabled"})
        check("停用 200", s == 200 and d["status"] == "disabled")
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        check("停用账号登录 401", s == 401 and d["code"] == "INVALID_CREDENTIALS")
        s, _, d, _ = api.call("POST", "/v1/accounts", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        check("停用账号仍占用用户名", s == 409 and d["code"] == "USERNAME_TAKEN")

        # 重新启用该账号并降回 buyer，作为普通用户测试业务记录权限
        s, _, d, _ = api.call("PUT", f"/v1/accounts/{buyer_id}/access", token=admin_token, body={"role": "buyer", "status": "active"})
        s, _, d, _ = api.call("POST", "/v1/auth/login", body={"username": "buyer_01", "password": "BuyerPass#2026"})
        buyer_token = d["accessToken"]
        buyer_admin_token = buyer_token

        # ---------------- 业务记录
        s, _, d, _ = api.call("POST", "/v1/item", body={"value": 990})
        check("未登录新增 401", s == 401)
        s, _, d, _ = api.call("POST", "/v1/item", token=buyer_token, body={"value": 990})
        check("非管理员新增 403", s == 403)
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={})
        check("缺 value 422", s == 422 and d["code"] == "INVALID_REQUEST")
        for bad in (9.9, "990", True, None, 1000001, -1, [990]):
            s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": bad})
            check(f"非法 value {bad!r} 422", s == 422 and d["code"] == "INVALID_REQUEST")
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": 0})
        check("value=0 允许 201", s == 201)
        zero_id = d["id"]
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": 990})
        first = d["id"]
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": 990.0})
        second = d["id"]
        check("相同金额独立 ID", s == 201 and first != second and first != zero_id)
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": 350, "name": "x"})
        check("item 未知字段 422", s == 422)
        s, _, d, _ = api.call("GET", f"/v1/item?id={first}", token=buyer_token)
        check("查询详情 200", s == 200 and d == {"id": first, "value": 990}, str(d))
        s, _, d, _ = api.call("GET", "/v1/item", token=buyer_token)
        check("列表含三条", s == 200 and len(d["items"]) == 3, str(d))
        s, _, d, _ = api.call("GET", "/v1/item?id=", token=admin_token)
        check("空 id 422", s == 422)
        s, _, d, _ = api.call("GET", "/v1/item?id=a&id=b", token=admin_token)
        check("重复 id 422", s == 422)
        s, _, d, _ = api.call("GET", f"/v1/item?id={first}&x=1", token=admin_token)
        check("未知查询参数 422", s == 422)
        s, _, d, _ = api.call("GET", "/v1/item?id=bad%20id", token=admin_token)
        check("id 格式不合规 422", s == 422)
        s, _, d, _ = api.call("GET", "/v1/item?id=i999", token=admin_token)
        check("不存在记录 404", s == 404 and d["code"] == "NOT_FOUND")
        s, _, d, _ = api.call("PATCH", f"/v1/item?id={first}", token=buyer_token, body={"value": 1200})
        check("非管理员修改 403", s == 403)
        s, _, d, _ = api.call("PATCH", f"/v1/item?id={first}", token=admin_token, body={"value": 1200})
        check("修改 200", s == 200 and d == {"id": first, "value": 1200}, str(d))
        s, _, d, _ = api.call("PATCH", f"/v1/item?id={first}", token=admin_token, body={"value": 1200, "x": 1})
        check("修改未知字段 422", s == 422)
        s, _, d, _ = api.call("DELETE", "/v1/item?id=i999", token=admin_token)
        check("删除不存在 404", s == 404)
        s, _, d, _ = api.call("DELETE", f"/v1/item?id={second}", token=admin_token)
        check("删除 204", s == 204)
        s, _, d, _ = api.call("GET", f"/v1/item?id={second}", token=admin_token)
        check("删除后详情 404", s == 404)
        s, _, d, _ = api.call("DELETE", f"/v1/item?id={second}", token=admin_token)
        check("再次删除 404", s == 404)
        s, _, d, _ = api.call("POST", "/v1/item", token=admin_token, body={"value": 350})
        check("删除后 ID 不复用", s == 201 and d["id"] not in (first, second, zero_id), str(d))

        # ---------------- 并发注册与重复字段
        results: list[int] = []
        lock = threading.Lock()

        def worker():
            status, _, _, _ = api.call("POST", "/v1/accounts", body={"username": "race_user", "password": "RacePass#2026"})
            with lock:
                results.append(status)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        check("并发注册恰好一个 201", sorted(results) == [201, 409], str(results))
        s, _, _, _ = api.call("POST", "/v1/accounts", raw=b'{"username":"dup_01","username":"dup_02","password":"DupPass#2026"}', headers={"Content-Type": "application/json"})
        check("重复字段 400", s == 400)

        for uid in ("absent-user", "u" + "9" * 63):
            s, _, d, _ = api.call("PUT", f"/v1/accounts/{uid}/access", token=admin_token,
                                  body={"role": "buyer", "status": "active"})
            check("合法但不存在的账号 " + uid, s == 404)
        s, _, d, _ = api.call("GET", "/v1/item?id=i" + "9" * 63, token=admin_token)
        check("64 字符商品 ID", s == 404)
        print()
        print("失败项：", failures if failures else "无")
        return 1 if failures else 0
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
