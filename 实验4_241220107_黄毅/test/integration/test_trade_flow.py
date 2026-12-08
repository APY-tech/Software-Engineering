"""集成测试：把认证、商品、审核、交易、举报、统计、日志、仓储串起来跑。

每个用例从已登录的令牌开始，只在链路末端断言，检查模块之间的契约与状态
流转，不重复单元测试的细节。
"""

# pylint: disable=missing-function-docstring

from __future__ import annotations

import pathlib

import pytest

from campustrade.context import build_application
from campustrade.errors import ValidationError
from campustrade.models import ItemDraft, ItemFilter, ItemStatus
from campustrade.models import ReservationStatus, normalize_price
from campustrade.seed import seed as seed_app
from campustrade.state import ReportState


def test_trade_chain_across_six_services(app, data):
    """发布→审核→查询→预约→确认→完成→统计→日志，共 6 个服务。"""
    item = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories["数码电子"].category_id,
        title="集成测试用键盘",
        description="机械键盘，青轴",
        price=normalize_price("199"),
    ))
    assert item.status is ItemStatus.DRAFT

    app.items.submit_audit(data.seller_token, item.item_id)
    pending = [row.item_id for row in app.audit.pending(data.admin_token)]
    assert item.item_id in pending
    app.audit.approve(data.admin_token, item.item_id)

    hits = app.items.search(ItemFilter(keyword="键盘"))
    assert [row.item_id for row in hits] == [item.item_id]

    reservation = app.trade.reserve(data.buyer_token, item.item_id, "it-001")
    assert reservation.status is ReservationStatus.EFFECTIVE
    app.trade.confirm(data.seller_token, item.item_id)
    app.trade.finish(data.buyer_token, item.item_id)
    shown = app.items.get_item(item.item_id, data.seller_token)
    assert shown.status is ItemStatus.FINISHED

    summary = app.stats.seller_summary(data.seller_token)
    assert summary["item_finished"] >= 1
    assert summary["trade_amount"] >= normalize_price("199")

    admin = app.auth.authenticate(data.admin_token)
    logs = app.journal.query(admin, action_type="FINISH_TRADE")
    assert any(row.target_id == item.item_id for row in logs)
    inbox = app.journal.inbox(app.auth.authenticate(data.seller_token))
    assert any("交易已完成" in row.content for row in inbox)


def test_moderation_chain_takes_item_offline(app, data):
    """举报→管理员处置→商品从公开查询消失。"""
    item = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories["生活用品"].category_id,
        title="疑似假冒充电器",
        description="无品牌标识",
        price=normalize_price("15"),
    ))
    app.items.submit_audit(data.seller_token, item.item_id)
    app.audit.approve(data.admin_token, item.item_id)

    report = app.moderation.submit_report(
        data.other_token, item.item_id, "假货", "与描述不符")
    app.moderation.handle(data.admin_token, report.report_id, "OFF_SHELF")

    stored = app.store.reports.require(report.report_id)
    assert stored.state is ReportState.OFF_SHELF
    assert app.items.search(ItemFilter(keyword="充电器")) == []


def test_data_survives_restart(tmp_path: pathlib.Path):
    """仓储：写入文件后重新装配应用，数据仍在。"""
    db = tmp_path / "it.json"
    first = build_application(db)
    seed_app(first)
    counts = first.store.counts()
    assert counts["items"] >= 0 and counts["users"] > 0

    second = build_application(db)
    assert second.store.counts()["users"] == counts["users"]


def test_new_seller_summary_without_trade(app):
    """新卖家没有任何已完成交易时的统计（边界）。"""
    app.auth.register("241220199", "Campus#2026")
    token = app.auth.login("241220199", "Campus#2026")
    summary = app.stats.seller_summary(token)
    assert summary["item_finished"] == 0
    assert summary["trade_amount"] == 0


@pytest.mark.parametrize("wrong_action", ["", "UNKNOWN", "approve "])
def test_moderation_rejects_bad_action(app, data, wrong_action):
    """异常路径：处置动作只接受约定的取值。"""
    item = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories["生活用品"].category_id,
        title="待举报商品",
        description="用于异常路径测试",
        price=normalize_price("10"),
    ))
    app.items.submit_audit(data.seller_token, item.item_id)
    app.audit.approve(data.admin_token, item.item_id)
    report = app.moderation.submit_report(
        data.other_token, item.item_id, "其他", "测试")
    with pytest.raises(ValidationError):
        app.moderation.handle(data.admin_token, report.report_id, wrong_action)
