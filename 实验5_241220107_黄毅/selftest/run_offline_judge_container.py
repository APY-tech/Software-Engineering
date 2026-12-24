"""对 Docker 容器运行离线评测器公开样例（P5 为删除并重建容器、复用原卷）。

用法：python selftest/run_offline_judge_container.py [评测器目录]
默认评测器目录为仓库外的 .workbuddy/lab5（解压 lab5-offline-judge.zip 得到）。
"""

from __future__ import annotations

import http.client
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
JUDGE_DIR = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (HERE.parent.parent / ".workbuddy" / "lab5").resolve()
DOCKER = os.getenv("DOCKER_BIN", "docker")
IMAGE = "campustrade-api:lab5"
NAME = "lab5-judge"
VOLUME = "lab5-judge-data"


def docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([DOCKER, *args], capture_output=True, text=True)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(port: int) -> None:
    for _ in range(120):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            conn.request("GET", "/v1/ready")
            response = conn.getresponse()
            response.read()
            conn.close()
            if response.status == 200:
                return
        except OSError:
            time.sleep(0.1)
    raise SystemExit("容器未就绪")


def start_container(port: int, token: str) -> None:
    docker("rm", "-f", NAME)
    result = docker("run", "-d", "--name", NAME, "-p", f"127.0.0.1:{port}:8080",
                    "-v", f"{VOLUME}:/data", "-e", f"COURSE_BOOTSTRAP_TOKEN={token}", IMAGE)
    if result.returncode != 0:
        raise SystemExit("容器启动失败：" + result.stderr.strip())
    wait_ready(port)


def main() -> int:
    port = free_port()
    token = secrets.token_urlsafe(32)
    docker("rm", "-f", NAME)
    docker("volume", "rm", VOLUME)
    report_html = HERE / "offline_judge_docker_report.html"
    report_json = HERE / "offline_judge_docker_report.json"
    log_path = HERE / "offline_judge_docker.txt"
    try:
        start_container(port, token)
        judge = subprocess.Popen(
            [sys.executable, "-u", "lab5.py", "--port", str(port),
             "--report", str(report_html), "--json", str(report_json)],
            cwd=str(JUDGE_DIR), env=dict(os.environ, COURSE_BOOTSTRAP_TOKEN=token),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        seen = ""
        transcript: list[str] = []
        while True:
            char = judge.stdout.read(1)
            if not char:
                break
            sys.stdout.write(char)
            sys.stdout.flush()
            transcript.append(char)
            seen += char
            if "重建完成后输入 YES" in seen and judge.poll() is None:
                # P5：删掉容器，用原数据卷、原令牌、原端口重新起一个
                start_container(port, token)
                judge.stdin.write("YES\n")
                judge.stdin.flush()
                seen = ""
        code = judge.wait(timeout=30)
        log_path.write_text("".join(transcript), encoding="utf-8")
        print(f"\n评测器退出码：{code}")
        return code
    finally:
        docker("rm", "-f", NAME)
        docker("volume", "rm", VOLUME)


if __name__ == "__main__":
    sys.exit(main())
