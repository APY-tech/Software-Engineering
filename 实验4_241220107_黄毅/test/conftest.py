"""实验四测试夹具。

测试放在 ``test/`` 下、与被测代码 ``project/`` 同级，因此先把 project
加进 ``sys.path``，再复用项目里的构造函数。
"""

# pylint: disable=redefined-outer-name,wrong-import-position

from __future__ import annotations

import pathlib
import sys

import pytest

PROJECT = pathlib.Path(__file__).resolve().parents[1] / "project"
sys.path.insert(0, str(PROJECT))

from campustrade.context import build_application  # noqa: E402
from campustrade.models import Item, ItemDraft, normalize_price  # noqa: E402
from campustrade.seed import SeedData, seed  # noqa: E402


@pytest.fixture()
def app():
    """内存库上的完整应用。"""
    return build_application(None)


@pytest.fixture()
def data(app) -> SeedData:
    """带演示账号与分类的数据。"""
    return seed(app)


def _publish(app, data, category: str, title: str,
             description: str, price: str) -> Item:
    """建草稿、送审、审核通过，返回已发布商品。"""
    item = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories[category].category_id,
        title=title,
        description=description,
        price=normalize_price(price),
    ))
    app.items.submit_audit(data.seller_token, item.item_id)
    app.audit.approve(data.admin_token, item.item_id)
    return item


@pytest.fixture()
def shelf(app, data) -> dict[str, Item]:
    """三件已发布商品，另加一件草稿和一件已下架商品作干扰。"""
    items = {
        "math": _publish(app, data, "教材书籍",
                         "线性代数 同济第七版", "高数配套教材，九成新", "25"),
        "mouse": _publish(app, data, "数码电子",
                          "罗技 M590 静音鼠标", "静音微动，送电池", "89"),
        "english": _publish(app, data, "教材书籍",
                            "考研英语真题 2010-2024", "含答案解析", "45"),
    }
    draft = app.items.create_draft(data.seller_token, ItemDraft(
        category_id=data.categories["生活用品"].category_id,
        title="待补图的台灯",
        description="草稿，不对外",
        price=normalize_price("35"),
    ))
    items["draft"] = draft
    off = _publish(app, data, "生活用品", "已下架的水杯", "被举报下架", "12")
    app.items.off_shelf(data.admin_token, off.item_id, "违规商品")
    items["off_shelf"] = off
    # 再补几件干扰项，避免排序用例的结果过于偶然
    items["lamp"] = _publish(app, data, "生活用品",
                             "护眼台灯", "三档调光", "35")
    return items
