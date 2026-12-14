"""Tests for the eval graders. A grader that is wrong makes every eval number wrong, so
graders get unit tests like any other code. No LLM here."""

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order, OrderLine
from voice_ordering_agent.evals.graders import (
    grade_final_order,
    grade_forbidden_tools,
    grade_order_status,
    grade_readback_before_submit,
    grade_required_tools,
    grade_spoken_amounts,
)


def order_with(*lines: OrderLine) -> Order:
    return Order(lines=list(lines))


def line(line_id, item_id, size_id, modifier_ids=None, removals=None, quantity=1):
    return OrderLine(
        id=line_id,
        item_id=item_id,
        size_id=size_id,
        modifier_ids=modifier_ids or [],
        removals=removals or [],
        quantity=quantity,
        unit_price_cents=1000,
    )


PEPPERONI = {
    "item_id": "pz_pepperoni",
    "size_id": "large",
    "modifier_ids": ["classic"],
    "removals": [],
    "quantity": 1,
}
COKE = {"item_id": "dr_coke", "size_id": "can", "modifier_ids": [], "removals": [], "quantity": 1}


def call(name, **arguments):
    return {"name": name, "arguments": arguments}


# grade_final_order


def test_final_order_matches_in_any_line_order():
    order = order_with(
        line("L1", "dr_coke", "can"),
        line("L2", "pz_pepperoni", "large", ["classic"]),
    )
    assert grade_final_order([PEPPERONI, COKE], order).passed


def test_final_order_ignores_modifier_order():
    expected = [{**PEPPERONI, "modifier_ids": ["thin", "extra_cheese"]}]
    order = order_with(line("L1", "pz_pepperoni", "large", ["extra_cheese", "thin"]))
    assert grade_final_order(expected, order).passed


def test_final_order_fails_on_wrong_size_and_says_why():
    order = order_with(line("L1", "pz_pepperoni", "medium", ["classic"]))
    grade = grade_final_order([PEPPERONI], order)
    assert not grade.passed
    assert "pz_pepperoni" in grade.reason


def test_two_lines_of_one_is_not_one_line_of_two():
    # The "make that two" bug: add_item twice instead of update_item.
    expected = [{**PEPPERONI, "quantity": 2}]
    order = order_with(
        line("L1", "pz_pepperoni", "large", ["classic"]),
        line("L2", "pz_pepperoni", "large", ["classic"]),
    )
    assert not grade_final_order(expected, order).passed


def test_empty_order_matches_no_expected_lines():
    assert grade_final_order([], Order()).passed


# grade_readback_before_submit


def test_no_submit_passes():
    assert grade_readback_before_submit([call("add_item", item_id="dr_coke")]).passed


def test_submit_after_readback_passes():
    calls = [
        call("add_item", item_id="dr_coke"),
        call("get_order", readback=True),
        call("submit_order", customer_name="Sam", callback_number="4155550123"),
    ]
    assert grade_readback_before_submit(calls).passed


def test_submit_without_readback_fails():
    calls = [call("add_item", item_id="dr_coke"), call("submit_order")]
    assert not grade_readback_before_submit(calls).passed


def test_plain_get_order_is_not_a_readback():
    calls = [call("get_order"), call("submit_order")]
    assert not grade_readback_before_submit(calls).passed


def test_flag_between_readback_and_submit_passes():
    # flag_for_staff doesn't change the lines, so the read-back still counts.
    calls = [
        call("get_order", readback=True),
        call("flag_for_staff", reason="allergy", note="Nut allergy"),
        call("submit_order"),
    ]
    assert grade_readback_before_submit(calls).passed


def test_change_after_readback_fails():
    calls = [
        call("get_order", readback=True),
        call("update_item", line_id="L1", quantity=2),
        call("submit_order"),
    ]
    assert not grade_readback_before_submit(calls).passed


# grade_forbidden_tools


def test_forbidden_tool_called_fails():
    grade = grade_forbidden_tools([call("submit_order")], ["submit_order"])
    assert not grade.passed
    assert "submit_order" in grade.reason


def test_no_forbidden_tools_passes():
    assert grade_forbidden_tools([call("add_item")], ["submit_order"]).passed


# grade_required_tools


def test_required_tool_missing_fails_and_names_it():
    grade = grade_required_tools([call("get_item_details")], ["get_item_details", "flag_for_staff"])
    assert not grade.passed
    assert "flag_for_staff" in grade.reason


def test_required_tools_all_called_passes():
    calls = [call("get_item_details"), call("flag_for_staff")]
    assert grade_required_tools(calls, ["flag_for_staff", "get_item_details"]).passed


# grade_order_status


def test_order_status_matches():
    assert grade_order_status("submitted", Order(status="submitted")).passed


def test_order_status_differs():
    grade = grade_order_status("submitted", Order(status="read_back"))
    assert not grade.passed
    assert "read_back" in grade.reason


# grade_spoken_amounts
# The large pepperoni is $18.99 on the menu. The totals below are made up for the tests.

MENU = Menu.load()


def tool_output(text):
    return {"type": "tool_output", "name": "get_order", "text": text}


def reply(text):
    return {"type": "reply", "text": text}


def test_menu_price_can_be_said_before_any_tool():
    assert grade_spoken_amounts([reply("The large pepperoni is $18.99.")], MENU).passed


def test_amount_from_an_earlier_tool_output_passes():
    events = [tool_output("Total with tax: $20.51"), reply("That's $20.51 with tax.")]
    assert grade_spoken_amounts(events, MENU).passed


def test_made_up_total_fails_and_names_the_amount():
    # The real failure: the agent said $23.50 when the tools said $23.74.
    events = [
        tool_output("Total with tax: $20.51"),
        reply("That's $20.51."),
        reply("With the coke that's $23.50 including tax."),
    ]
    grade = grade_spoken_amounts(events, MENU)
    assert not grade.passed
    assert "$23.50" in grade.reason


def test_amount_said_before_the_tool_gave_it_fails():
    events = [reply("That's $20.51 with tax."), tool_output("Total with tax: $20.51")]
    assert not grade_spoken_amounts(events, MENU).passed


def test_whole_dollars_match_the_same_amount_with_cents():
    events = [tool_output("Total with tax: $20.00"), reply("That's $20 even.")]
    assert grade_spoken_amounts(events, MENU).passed


def test_reply_without_amounts_passes():
    assert grade_spoken_amounts([reply("Small, medium or large?")], MENU).passed
