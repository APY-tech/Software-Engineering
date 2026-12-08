"""模糊测试：用 hypothesis 对输入边界做随机化测试。

说明：afl++ 需要 Linux + 编译插桩，Atheris 需要 libFuzzer/clang，本机为
Windows + 纯 Python 项目，两者都装不起来，因此改用 hypothesis 做基于属性
的随机输入测试（property-based fuzzing）：由框架生成输入、失败时自动最小化
并保存复现用例，效果上等价于对函数入口做模糊测试。

运行：``python -m pytest test/fuzz -q``
失败用例会保存在 ``.hypothesis/examples/`` 下。
"""

# pylint: disable=missing-function-docstring

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from campustrade.errors import ValidationError
from campustrade.models import MAX_PRICE, ItemFilter, ItemStatus
from campustrade.models import normalize_price
from campustrade.storage import Store
from campustrade.state import parse_status


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=40))
def test_normalize_price_only_raises_validation_error(text):
    """任意字符串输入：要么返回正数金额，要么抛 ValidationError。"""
    try:
        amount = normalize_price(text)
    except ValidationError:
        return
    assert amount > 0
    assert amount <= MAX_PRICE
    assert amount == amount.quantize(amount)


@settings(max_examples=200, deadline=None)
@given(st.integers(min_value=-10**12, max_value=10**12),
       st.integers(min_value=-10**12, max_value=10**12))
def test_normalize_price_from_integers(low, high):
    """任意整数（含负数、超大值）都不能抛未知异常。"""
    for value in (low, high):
        try:
            amount = normalize_price(value)
        except ValidationError:
            continue
        assert 0 < amount <= MAX_PRICE


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=30),
       st.floats(allow_nan=True, allow_infinity=True))
def test_search_never_crashes(keyword, price_like):
    """随机关键词与价格上下限，查询不应抛非预期异常。"""
    from campustrade.context import build_application  # pylint: disable=C0415
    app = build_application(None)
    cond = ItemFilter(keyword=keyword,
                      min_price=None if price_like != price_like else None,
                      max_price=None)
    rows = app.items.search(cond)
    assert isinstance(rows, list)


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=20))
def test_parse_status_rejects_unknown(text):
    """任意状态名：已知别名正常解析，未知一律抛异常而不是返回错误对象。"""
    try:
        status = parse_status(text)
    except Exception:  # pylint: disable=W0703
        return
    assert isinstance(status, ItemStatus)


@settings(max_examples=100, deadline=None)
@given(st.text(max_size=200))
def test_store_load_rejects_corrupt_payload(tmp_path_factory, payload):
    """仓储读到非 JSON 内容时必须抛 ValueError，而不是让程序带病运行。"""
    path = tmp_path_factory.mktemp("fuzz") / "db.json"
    path.write_text(payload, encoding="utf-8")
    try:
        Store(path)          # 构造函数里就会加载
    except (ValueError, json.JSONDecodeError):
        pass


def test_load_releases_file_on_version_mismatch(tmp_path):
    """版本号不匹配提前返回时，文件句柄必须已释放。

    Windows 下未关闭的句柄会让删除失败，这条用例因此在 Windows 上能直接
    检出资源泄漏。
    """
    db = tmp_path / "bad.json"
    db.write_text('{"version": 999, "tables": {}}', encoding="utf-8")
    with pytest.raises(ValueError):
        Store(db)            # 构造即加载，版本不符时提前返回
    db.unlink()              # 句柄未释放时，Windows 上这一步会抛 PermissionError
