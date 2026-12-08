import pytest
from pydantic import ValidationError

from voice_ordering_agent.core.order import Order, OrderLine, StaffFlag


def line(line_id: str = "L1", price: int = 1499, qty: int = 1) -> OrderLine:
    return OrderLine(
        id=line_id, item_id="pz_margherita", size_id="medium", unit_price_cents=price, quantity=qty
    )


def test_new_order_defaults():
    order = Order()
    assert order.status == "draft"
    assert order.lines == []
    assert order.total_cents == 0
    assert Order().id != order.id


def test_totals():
    order = Order(lines=[line("L1", 1699, 2), line("L2", 299, 1)])
    assert order.lines[0].line_total_cents == 3398
    assert order.total_cents == 3697


def test_totals_follow_edits():
    order = Order(lines=[line(price=1000)])
    order.lines[0].quantity = 3
    assert order.total_cents == 3000


@pytest.mark.parametrize("qty", [0, 21])
def test_quantity_bounds(qty):
    with pytest.raises(ValidationError):
        line(qty=qty)


def test_flag_needs_a_note():
    with pytest.raises(ValidationError):
        StaffFlag(reason="allergy", note="")


def test_snapshot_includes_totals():
    snapshot = Order(lines=[line(price=1000)]).model_dump()
    assert snapshot["total_cents"] == 1000
    assert snapshot["lines"][0]["line_total_cents"] == 1000
