# 模糊测试记录

工具：hypothesis 6.170.33（Python，属性测试式模糊测试）

选用原因：afl++ 需要 Linux 与编译器插桩，Atheris 依赖 libFuzzer/clang，本机为
Windows + 纯 Python 项目，两者都无法部署。hypothesis 由框架生成随机输入、
失败时自动最小化并保存复现用例，对函数入口做等价的黑盒模糊测试。

运行命令：`python -m pytest test/fuzz -q`（每项 100–300 次随机输入）

## 能产生崩溃的用例

| # | 被测函数 | 最小化输入 | 异常 | 位置 |
|---|---|---|---|---|
| 1 | `normalize_price` | `"100000000000000000000000000"` | `decimal.InvalidOperation` | `models.py:322` |
| 2 | `Store.__init__` → `load` | 文件内容 `0`（JSON 标量） | `AttributeError: 'int' object has no attribute 'get'` | `storage.py:246` |
| 3 | `Store.load` | `{"version": 999, "tables": {}}` | 版本号校验抛 `ValueError` 后文件句柄未释放（Windows 下 `unlink` 失败） | `storage.py:247` |

前两条是产品缺陷，第 3 条同时是资源泄漏缺陷（由 `test_load_releases_file_on_version_mismatch`
检出）。

## 复现方式

```python
from campustrade.models import normalize_price
normalize_price("100000000000000000000000000")     # 1：InvalidOperation

from campustrade.storage import Store
import pathlib
p = pathlib.Path("bad.json"); p.write_text("0", encoding="utf-8")
Store(p)                                            # 2：AttributeError

p.write_text('{"version": 999, "tables": {}}', encoding="utf-8")
try:
    Store(p)
except ValueError:
    pass
p.unlink()                                          # 3：PermissionError
```

## 修复后

三条用例全部通过，`run_after_fix.txt` 为修复后的运行结果（6 passed）。

## 未被模糊测试覆盖的部分

`search`、`reserve` 这类需要完整业务状态的入口，hypothesis 只做了参数级随机化
（关键词、价格、排序），没有做序列级模糊（多步操作随机组合）。这类需要状态机
驱动的模糊测试，本机没有合适工具，靠集成测试覆盖主链路。
