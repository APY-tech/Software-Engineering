"""服务入口：python -m app.main，监听 0.0.0.0:8080。

环境变量：
- DATA_DIR：SQLite 数据目录，默认 /data（容器内挂载数据卷）；
- COURSE_BOOTSTRAP_TOKEN：初始化令牌，仅用于 POST /v1/bootstrap；
- HOST / PORT：监听地址与端口，默认 0.0.0.0 / 8080。
"""

from __future__ import annotations

import os
import signal
import sys

from app.server import make_server
from app.service import Service
from app.store import Store


def main() -> int:
    data_dir = os.environ.get("DATA_DIR", "/data")
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    store = Store(data_dir)
    service = Service(store, os.environ.get("COURSE_BOOTSTRAP_TOKEN"))
    server = make_server(host, port, service)

    def _stop(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    print(f"campustrade api listening on {host}:{port}, data at {store.path}",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
