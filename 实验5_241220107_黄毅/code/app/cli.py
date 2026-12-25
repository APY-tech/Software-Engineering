"""本地命令行入口：与 HTTP 入口调用同一个 Service。

用法示例：
    python -m app.cli ready
    python -m app.cli bootstrap admin <password>
    python -m app.cli register buyer_01 <password> 测试买家
    python -m app.cli item-add 990
"""

from __future__ import annotations

import json
import os
import sys

from app.errors import ApiError
from app.service import Service
from app.store import Store


def _service() -> Service:
    data_dir = os.environ.get("DATA_DIR", os.path.join(os.getcwd(), "data"))
    return Service(Store(data_dir), os.environ.get("COURSE_BOOTSTRAP_TOKEN"))


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    command, args = argv[1], argv[2:]
    service = _service()
    try:
        if command == "ready":
            result = service.ready()
        elif command == "bootstrap":
            result = service.bootstrap(os.environ.get("COURSE_BOOTSTRAP_TOKEN"),
                                       {"username": args[0], "password": args[1]})
        elif command == "register":
            body = {"username": args[0], "password": args[1]}
            if len(args) > 2:
                body["displayName"] = args[2]
            result = service.register(body)
        elif command == "login":
            result = service.login({"username": args[0], "password": args[1]})
        elif command == "item-add":
            actor = service.authenticate(os.environ.get("ACCESS_TOKEN"))
            if actor["role"] != "admin":
                raise ApiError(403, "FORBIDDEN", "仅管理员可新增商品")
            result = service.create_item({"value": int(args[0])})
        elif command == "item-list":
            service.authenticate(os.environ.get("ACCESS_TOKEN"))
            result = service.list_items()
        else:
            print("未知命令：" + command)
            return 2
    except (IndexError, ValueError):
        print("请检查参数数量和金额格式")
        return 2
    except ApiError as exc:
        print(json.dumps({"code": exc.code, "message": exc.message},
                         ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
