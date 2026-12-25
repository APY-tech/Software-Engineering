"""单元测试：公开查询子功能（ItemService.search / _match / _sort）。

覆盖目标：按需求 REQ-005 的筛选与排序维度逐条设用例，并覆盖参数校验的
异常分支。用例名即说明，不再单独写 docstring。
"""

# pylint: disable=missing-function-docstring

from __future__ import annotations

from decimal import Decimal

import pytest

from campustrade.errors import ValidationError
from campustrade.models import ItemDraft, ItemFilter, ItemStatus
from campustrade.models import normalize_price


def ids(rows):
    return [item.item_id for item in rows]


# ---------------------------------------------------------------- 可见性

def test_empty_filter_returns_all_published(app, shelf):
    # 同时发布时按商品编号倒序，避免依赖系统时钟精度。
    for item in shelf.values():
        if item.status is ItemStatus.PUBLISHED:
            item.published_at = shelf["math"].published_at
    rows = app.items.search(ItemFilter())
    assert len(rows) == 4
    assert ids(rows) == sorted(ids(rows), reverse=True)


def test_draft_excluded_from_public_search(app, shelf):
    rows = app.items.search(ItemFilter())
    assert shelf["draft"].item_id not in ids(rows)


def test_off_shelf_item_excluded(app, shelf):
    rows = app.items.search(ItemFilter())
    assert shelf["off_shelf"].item_id not in ids(rows)


def test_status_published_keeps_result(app, shelf):
    rows = app.items.search(ItemFilter(status=ItemStatus.PUBLISHED))
    assert len(rows) == 4


def test_status_other_state_returns_empty(app, shelf):
    rows = app.items.search(ItemFilter(status=ItemStatus.OFF_SHELF))
    assert rows == []


# ---------------------------------------------------------------- 关键词

def test_keyword_matches_title(app, shelf):
    rows = app.items.search(ItemFilter(keyword="线性代数"))
    assert ids(rows) == [shelf["math"].item_id]


def test_keyword_matches_description(app, shelf):
    rows = app.items.search(ItemFilter(keyword="静音微动"))
    assert ids(rows) == [shelf["mouse"].item_id]


def test_keyword_is_case_insensitive(app, data, shelf):
    item = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories["数码电子"].category_id,
        title="USB Hub 扩展坞",
        description="Type-C 接口",
        price=normalize_price("59"),
    ))
    app.items.submit_audit(data.seller_token, item.item_id)
    app.audit.approve(data.admin_token, item.item_id)
    assert ids(app.items.search(ItemFilter(keyword="usb"))) == [item.item_id]
    assert ids(app.items.search(ItemFilter(keyword="Usb"))) == [item.item_id]


def test_keyword_is_stripped(app, shelf):
    rows = app.items.search(ItemFilter(keyword="  护眼  "))
    assert ids(rows) == [shelf["lamp"].item_id]


def test_keyword_no_hit_returns_empty(app, shelf):
    assert app.items.search(ItemFilter(keyword="不存在的东西")) == []


def test_empty_keyword_ignores_filter(app, shelf):
    assert len(app.items.search(ItemFilter(keyword="   "))) == 4


# ---------------------------------------------------------------- 分类与价格

def test_category_filter(app, shelf):
    rows = app.items.search(ItemFilter(
        category_id=shelf["math"].category_id))
    assert set(ids(rows)) == {shelf["math"].item_id,
                              shelf["english"].item_id}


def test_category_not_exist_returns_empty(app, shelf):
    assert app.items.search(ItemFilter(category_id=9999)) == []


def test_min_price_filter(app, shelf):
    rows = app.items.search(ItemFilter(min_price=normalize_price("45")))
    assert set(ids(rows)) == {shelf["mouse"].item_id,
                              shelf["english"].item_id}


def test_max_price_filter(app, shelf):
    rows = app.items.search(ItemFilter(max_price=normalize_price("35")))
    assert set(ids(rows)) == {shelf["lamp"].item_id,
                              shelf["math"].item_id}


def test_price_range_combined(app, shelf):
    rows = app.items.search(ItemFilter(
        min_price=Decimal("30.00"), max_price=Decimal("50.00")))
    assert set(ids(rows)) == {shelf["english"].item_id,
                              shelf["lamp"].item_id}


def test_price_range_reversed_raises(app):
    with pytest.raises(ValidationError):
        app.items.search(ItemFilter(
            min_price=Decimal("50.00"), max_price=Decimal("10.00")))


def test_price_boundary_inclusive(app, shelf):
    rows = app.items.search(ItemFilter(
        min_price=Decimal("35.00"), max_price=Decimal("35.00")))
    assert ids(rows) == [shelf["lamp"].item_id]


# ---------------------------------------------------------------- 排序

def test_invalid_sort_raises(app):
    with pytest.raises(ValidationError):
        app.items.search(ItemFilter(), sort="cheapest")


def test_sort_price_asc(app, shelf):
    rows = app.items.search(ItemFilter(), sort="price_asc")
    prices = [item.price for item in rows]
    assert prices == sorted(prices)


def test_sort_price_desc(app, shelf):
    rows = app.items.search(ItemFilter(), sort="price_desc")
    prices = [item.price for item in rows]
    assert prices == sorted(prices, reverse=True)


def test_sort_newest_default(app, shelf):
    rows = app.items.search(ItemFilter())
    published = [item.published_at for item in rows]
    assert published == sorted(published, reverse=True)
