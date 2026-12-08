import pytest

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order
from voice_ordering_agent.core.tools import add_item


@pytest.fixture
def menu():
    return Menu.load()


@pytest.fixture
def order():
    return Order()


def test_adds_a_simple_line(menu, order):
    add_item(menu, order, "pz_pepperoni", "large")
    line = order.lines[0]
    assert (line.item_id, line.size_id, line.quantity) == ("pz_pepperoni", "large", 1)
    assert line.unit_price_cents == 1899


def test_default_crust_is_filled_in(menu, order):
    add_item(menu, order, "pz_margherita", "medium")
    assert order.lines[0].modifier_ids == ["classic"]


def test_modifiers_and_removals(menu, order):
    add_item(
        menu,
        order,
        "pz_margherita",
        "medium",
        modifier_ids=["thin", "extra_cheese"],
        removals=["basil"],
    )
    line = order.lines[0]
    assert set(line.modifier_ids) == {"thin", "extra_cheese"}
    assert line.removals == ["basil"]
    assert line.unit_price_cents == 1499 + 200


def test_quantity_multiplies_total(menu, order):
    add_item(menu, order, "dr_coke", "can", quantity=3)
    assert order.total_cents == 897


def test_line_ids_stay_unique_after_removal(menu, order):
    add_item(menu, order, "dr_coke", "can")
    add_item(menu, order, "dr_coke", "can")
    order.lines.pop(0)  # stands in for remove_item until that exists
    add_item(menu, order, "dr_coke", "can")
    ids = [line.id for line in order.lines]
    assert len(ids) == len(set(ids))


def test_adding_resets_status_to_draft(menu, order):
    order.status = "read_back"
    add_item(menu, order, "dr_coke", "can")
    assert order.status == "draft"


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(item_id="sushi", size_id="large"),
        dict(item_id="pz_tartufo", size_id="large"),
        dict(item_id="pz_margherita", size_id="xl"),
        dict(item_id="pz_margherita", size_id="large", quantity=0),
        dict(item_id="pz_margherita", size_id="large", quantity=21),
        dict(item_id="pz_margherita", size_id="large", modifier_ids=["add_chicken"]),
        dict(item_id="pz_margherita", size_id="large", modifier_ids=["thin", "classic"]),
        dict(item_id="pz_pepperoni", size_id="large", removals=["pepperoni"]),
    ],
    ids=[
        "not-on-menu",
        "unavailable",
        "bad-size",
        "qty-0",
        "qty-21",
        "wrong-group",
        "two-crusts",
        "not-removable",
    ],
)
def test_invalid_requests_leave_order_unchanged(menu, order, kwargs):
    result = add_item(menu, order, **kwargs)
    assert order.lines == []
    assert isinstance(result, str) and result
