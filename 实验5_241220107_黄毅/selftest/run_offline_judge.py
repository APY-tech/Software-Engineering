"""驱动离线评测器跑完公开样例（含 P5 同卷重建）。

用法：python selftest/run_offline_judge.py [评测器目录]
默认评测器目录为仓库外的 .workbuddy/lab5（解压 lab5-offline-judge.zip 得到）。
"""

from __future__ import annotations

import http.client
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
JUDGE_DIR = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (HERE.parent.parent / ".workbuddy" / "lab5").resolve()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_server(port: int, data_dir: str, token: str,
                 env: dict[str, str]) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=str(CODE),
                            env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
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
    raise SystemExit("服务未就绪")


def main() -> int:
    port = free_port()
    data_dir = tempfile.mkdtemp(prefix="lab5-judge-")
    token = secrets.token_urlsafe(32)
    env = dict(os.environ, PORT=str(port), HOST="127.0.0.1",
               DATA_DIR=data_dir, COURSE_BOOTSTRAP_TOKEN=token)
    server = start_server(port, data_dir, token, env)
    report_html = HERE / "offline_judge_report.html"
    report_json = HERE / "offline_judge_report.json"
    judge = subprocess.Popen(
        [sys.executable, "-u", "lab5.py", "--port", str(port),
         "--report", str(report_html), "--json", str(report_json)],
        cwd=str(JUDGE_DIR), env=dict(os.environ, COURSE_BOOTSTRAP_TOKEN=token),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, bufsize=1)
    seen = ""
    try:
        while True:
            char = judge.stdout.read(1)
            if not char:
                break
            sys.stdout.write(char)
            sys.stdout.flush()
            seen += char
            if "重建完成后输入 YES" in seen and judge.poll() is None:
                server.terminate()
                server.wait(timeout=5)
                server = start_server(port, data_dir, token, env)
                judge.stdin.write("YES\n")
                judge.stdin.flush()
                seen = ""
        code = judge.wait(timeout=30)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
    print(f"\n评测器退出码：{code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
