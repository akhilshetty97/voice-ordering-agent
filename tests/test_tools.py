import pytest

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order
from voice_ordering_agent.core.tools import (
    add_item,
    flag_for_staff,
    get_item_details,
    get_order,
    goodbye_message,
    order_summary,
    remove_item,
    sales_tax_cents,
    short_order_number,
    submit_order,
    update_item,
)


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


def test_add_item_reply_includes_line_id(menu, order):
    assert add_item(menu, order, "dr_coke", "can").endswith("as line L1.")


def test_remove_item(menu, order):
    add_item(menu, order, "dr_coke", "can")
    add_item(menu, order, "pz_pepperoni", "large")
    order.status = "read_back"
    remove_item(menu, order, "L1")
    assert [line.item_id for line in order.lines] == ["pz_pepperoni"]
    assert order.status == "draft"


def test_remove_unknown_line_leaves_order_unchanged(menu, order):
    add_item(menu, order, "dr_coke", "can")
    result = remove_item(menu, order, "L9")
    assert len(order.lines) == 1
    assert "L1" in result


def test_removed_last_line_id_is_not_reused(menu, order):
    add_item(menu, order, "dr_coke", "can")
    add_item(menu, order, "dr_coke", "can")
    remove_item(menu, order, "L2")
    add_item(menu, order, "dr_coke", "can")
    assert [line.id for line in order.lines] == ["L1", "L3"]


def test_get_order_empty(menu, order):
    assert get_order(menu, order) == "The order is empty."


def test_get_order_lists_lines_flags_and_total(menu, order):
    add_item(
        menu,
        order,
        "pz_margherita",
        "medium",
        modifier_ids=["thin"],
        removals=["basil"],
        quantity=2,
        notes="well done",
    )
    add_item(menu, order, "dr_coke", "can")
    flag_for_staff(order, "allergy", "Check the crust is nut-free")
    assert get_order(menu, order).splitlines() == [
        "L1: 2 x Margherita (medium), Thin crust, no basil, note: well done, $29.98",
        "L2: 1 x Coke (can), $2.99",
        "Flag for staff (allergy): Check the crust is nut-free",
        "Subtotal: $32.97",
        "Tax (8%): $2.64",
        "Total with tax: $35.61",
    ]


def test_tax_rounds_half_a_cent_up(menu, order):
    menu.restaurant.tax_rate = 0.1
    assert sales_tax_cents(menu, 5) == 1  # 0.5 cents
    assert sales_tax_cents(menu, 4) == 0  # 0.4 cents


def test_get_order_does_not_change_the_order(menu, order):
    add_item(menu, order, "dr_coke", "can")
    before = order.model_dump()
    get_order(menu, order)
    assert order.model_dump() == before


def test_flag_for_staff(order):
    result = flag_for_staff(order, "allergy", "Is the pesto nut-free?")
    assert order.flags[0].reason == "allergy"
    assert "kitchen ticket" in result


@pytest.mark.parametrize(("reason", "note"), [("vip", "regular"), ("allergy", "  ")])
def test_bad_flag_is_rejected(order, reason, note):
    result = flag_for_staff(order, reason, note)
    assert order.flags == []
    assert "reason" in result


def test_item_details_lists_allergens(menu):
    details = get_item_details(menu, "pz_pesto_burrata")
    assert "Pesto Burrata" in details
    assert "tree nuts" in details
    assert "can't be guaranteed" in details


def test_item_details_never_says_safe(menu):
    details = get_item_details(menu, "dr_coke").lower()  # no allergens listed
    assert "safe" not in details
    assert "free" not in details


def test_item_details_unknown_item(menu):
    assert "isn't on the menu" in get_item_details(menu, "sushi")


def test_item_details_mentions_sold_out(menu):
    assert "sold out" in get_item_details(menu, "pz_tartufo").lower()


def test_update_quantity_keeps_the_line(menu, order):
    add_item(menu, order, "pz_pepperoni", "large")
    update_item(menu, order, "L1", quantity=2)
    assert len(order.lines) == 1
    assert (order.lines[0].id, order.lines[0].quantity) == ("L1", 2)
    assert order.total_cents == 2 * 1899


def test_update_removals(menu, order):
    add_item(menu, order, "pa_penne_arrabbiata", "large")
    update_item(menu, order, "L1", removals=["chili"])
    assert order.lines[0].removals == ["chili"]


def test_update_size_keeps_modifiers_and_reprices(menu, order):
    add_item(menu, order, "pz_margherita", "medium", modifier_ids=["thin", "extra_cheese"])
    update_item(menu, order, "L1", size_id="large")
    line = order.lines[0]
    assert set(line.modifier_ids) == {"thin", "extra_cheese"}
    assert line.unit_price_cents == 1799 + 200


def test_invalid_update_leaves_line_unchanged(menu, order):
    add_item(menu, order, "pz_margherita", "medium")
    before = order.lines[0].model_dump()
    result = update_item(menu, order, "L1", size_id="xl")
    assert order.lines[0].model_dump() == before
    assert "comes in" in result


def test_update_unknown_line(menu, order):
    assert "no line" in update_item(menu, order, "L9", quantity=2)


def test_update_resets_status(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    update_item(menu, order, "L1", quantity=2)
    assert order.status == "draft"


def test_readback_marks_order(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    assert order.status == "read_back"


def test_readback_of_empty_order_does_nothing(menu, order):
    get_order(menu, order, readback=True)
    assert order.status == "draft"


def test_submit_after_readback(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    result = submit_order(menu, order, "Akhil", "(555) 010-1234")
    assert order.status == "submitted"
    assert (order.customer_name, order.callback_number) == ("Akhil", "5550101234")
    assert "20 minutes" in result
    assert "$3.23 with tax" in result  # $2.99 + 8% tax


def test_submit_without_readback_is_rejected(menu, order):
    add_item(menu, order, "dr_coke", "can")
    result = submit_order(menu, order, "Akhil", "5550101234")
    assert order.status == "draft"
    assert "read back" in result


def test_change_after_readback_requires_new_readback(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    add_item(menu, order, "dr_coke", "can")
    submit_order(menu, order, "Akhil", "5550101234")
    assert order.status == "draft"


def test_submit_empty_order_is_rejected(menu, order):
    assert "empty" in submit_order(menu, order, "Akhil", "5550101234")


@pytest.mark.parametrize(("name", "number"), [("", "5550101234"), ("Akhil", "123")])
def test_submit_needs_name_and_number(menu, order, name, number):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, name, number)
    assert order.status == "read_back"


def test_submitted_order_cannot_change(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, "Akhil", "5550101234")
    for result in [
        add_item(menu, order, "dr_coke", "can"),
        update_item(menu, order, "L1", quantity=3),
        remove_item(menu, order, "L1"),
    ]:
        assert "already been submitted" in result
    assert len(order.lines) == 1
    assert order.status == "submitted"


def test_submit_twice_is_safe(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, "Akhil", "5550101234")
    assert "already submitted" in submit_order(menu, order, "Akhil", "5550101234")


def test_goodbye_confirms_a_submitted_order(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, "Akhil", "5550101234")
    goodbye = goodbye_message(menu, order, order_number_heard=False)
    assert short_order_number(order) in goodbye
    assert "20 minutes" in goodbye


def test_goodbye_does_not_repeat_an_order_number_already_said(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, "Akhil", "5550101234")
    goodbye = goodbye_message(menu, order, order_number_heard=True)
    assert goodbye == "Thanks for calling Forno Lupo. Goodbye!"


def test_goodbye_promises_a_callback_when_one_was_flagged(menu, order):
    flag_for_staff(order, "callback", "Sam, 4155550123, wants a person")
    assert "call you back" in goodbye_message(menu, order, order_number_heard=False)


def test_goodbye_without_an_order(menu, order):
    goodbye = goodbye_message(menu, order, order_number_heard=False)
    assert goodbye == "Thanks for calling Forno Lupo. Goodbye!"


def test_order_summary_for_the_caller_page(menu, order):
    add_item(menu, order, "pz_margherita", "medium", ["thin"], ["basil"], 2, "well done")
    add_item(menu, order, "dr_coke", "can")
    flag_for_staff(order, "allergy", "asked about nuts")
    summary = order_summary(menu, order)
    assert summary["status"] == "draft"
    assert summary["order_number"] is None
    margherita, coke = summary["lines"]
    assert margherita == {
        "name": "Margherita",
        "size": 'Medium 12"',
        "quantity": 2,
        "modifiers": ["Thin crust"],
        "removals": ["basil"],
        "notes": "well done",
        "total_cents": 2998,
    }
    assert coke["size"] is None  # one size only, nothing to show
    assert summary["flags"] == [{"reason": "allergy"}]  # notes stay in the kitchen
    assert (summary["subtotal_cents"], summary["tax_cents"], summary["total_cents"]) == (
        3297,
        264,
        3561,
    )


def test_order_summary_shows_the_number_once_submitted(menu, order):
    add_item(menu, order, "dr_coke", "can")
    get_order(menu, order, readback=True)
    submit_order(menu, order, "Akhil", "5550101234")
    assert order_summary(menu, order)["order_number"] == short_order_number(order)
