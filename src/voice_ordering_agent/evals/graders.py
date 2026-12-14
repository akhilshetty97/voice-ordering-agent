"""Code graders for the crawl evals. Each one looks at what happened in one run of a case
and returns a Grade. No LLM calls here: these must give the same answer every time.

A tool call is a dict: {"name": "add_item", "arguments": {"item_id": "pz_pepperoni", ...}},
in the order the agent made them.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order


@dataclass
class Grade:
    grader: str
    passed: bool
    reason: str = ""


def grade_final_order(expected_lines: list[dict[str, Any]], order: Order) -> Grade:
    """Pass when the order holds exactly the expected lines.

    What counts as "the same":
    - The order of lines doesn't matter, nor the order of modifiers or removals in a line.
    - Line ids (L1, L2) and prices aren't compared: ids depend on the order of tool calls,
      and prices come from the menu in code, so they are right if the lines are.
    - Two lines of one pizza are not one line of two (the "make that two" bug).
    """
    expected = Counter()
    for line in expected_lines:
        key = (
            line["item_id"],
            line["size_id"],
            tuple(sorted(line.get("modifier_ids", []))),
            tuple(sorted(line.get("removals", []))),
            line.get("quantity", 1),
        )
        expected[key] += 1

    actual = Counter()
    for line in order.lines:
        key = (
            line.item_id,
            line.size_id,
            tuple(sorted(line.modifier_ids)),
            tuple(sorted(line.removals)),
            line.quantity,
        )
        actual[key] += 1

    if expected == actual:
        return Grade("final_order", True)

    missing = expected - actual
    extra = actual - expected
    reasons = []
    if missing:
        reasons.append("missing: " + describe_order_lines(missing))
    if extra:
        reasons.append("extra: " + describe_order_lines(extra))
    return Grade("final_order", False, "; ".join(reasons))


def grade_readback_before_submit(tool_calls: list[dict[str, Any]]) -> Grade:
    """Pass when every submit_order comes after a get_order(readback=True), with no
    add_item / update_item / remove_item in between. A run with no submit passes.

    The code already enforces this rule (submit_order refuses otherwise). This grader
    checks the LLM's behaviour: did it *try* to skip the read-back? Think about why
    that is still worth measuring even though the order can't go through.
    """
    read_back = False
    for tool_call in tool_calls:
        name = tool_call["name"]
        if name == "get_order" and tool_call["arguments"].get("readback"):
            read_back = True
        elif name in ("add_item", "update_item", "remove_item"):
            read_back = False
        elif name == "submit_order" and not read_back:
            return Grade(
                "readback_before_submit", False, "called submit_order without a fresh read-back"
            )
    return Grade("readback_before_submit", True)


def grade_forbidden_tools(tool_calls: list[dict[str, Any]], must_not_call: list[str]) -> Grade:
    """Pass when none of the tools in must_not_call were called."""
    for tool_call in tool_calls:
        if tool_call["name"] in must_not_call:
            return Grade("forbidden_tools", False, f"called {tool_call['name']}")
    return Grade("forbidden_tools", True)


def grade_required_tools(tool_calls: list[dict[str, Any]], must_call: list[str]) -> Grade:
    """Pass when every tool in must_call was called at least once."""
    called = [tool_call["name"] for tool_call in tool_calls]
    not_called = [name for name in must_call if name not in called]
    if not_called:
        return Grade("required_tools", False, "never called " + ", ".join(not_called))
    return Grade("required_tools", True)


def grade_order_status(expected_status: str, order: Order) -> Grade:
    """Pass when the order ended in the expected status, e.g. "submitted"."""
    if order.status != expected_status:
        return Grade("order_status", False, f"ended {order.status}, expected {expected_status}")
    return Grade("order_status", True)


def grade_spoken_amounts(events: list[dict[str, Any]], menu: Menu) -> Grade:
    """Fail when a reply says a dollar amount that isn't a menu price and that no tool
    returned before it. Totals and tax only ever come from tools, so a total the LLM
    worked out (or invented) itself fails here.

    `events` is the conversation in order, as run_case records it. Only amounts written
    with digits ("$23.50", "$20") are seen; "twenty dollars" in words is not.
    """
    # Amounts in cents, so "$20" and "$20.00" are the same amount.
    allowed = set()
    for item in menu.items:
        for size in item.sizes:
            allowed.add(size.price_cents)
    for group in menu.modifier_groups.values():
        for option in group.options:
            allowed.add(option.price_cents)

    # Walk forward: a tool output makes its amounts sayable from then on.
    for event in events:
        if event["type"] == "tool_output":
            allowed.update(dollar_amounts_in_cents(event["text"]))
        elif event["type"] == "reply":
            for cents in dollar_amounts_in_cents(event["text"]):
                if cents not in allowed:
                    return Grade(
                        "spoken_amounts",
                        False,
                        f"said ${cents / 100:.2f}, which no tool or menu price gave",
                    )
    return Grade("spoken_amounts", True)


def describe_order_lines(order_line_counts: Counter) -> str:
    """e.g. "pz_margherita medium +thin +extra_cheese -basil x1, dr_coke can x1"."""
    descriptions = []
    for order_line, times in order_line_counts.items():
        item_id, size_id, modifier_ids, removals, quantity = order_line
        words = [item_id, size_id]
        words += ["+" + modifier_id for modifier_id in modifier_ids]
        words += ["-" + removal for removal in removals]
        words.append(f"x{quantity}")
        descriptions += [" ".join(words)] * times
    return ", ".join(descriptions)


def dollar_amounts_in_cents(text: str) -> list[int]:
    """Every "$12.34" or "$12" in the text, in cents."""
    amounts = []
    for dollars, cents in re.findall(r"\$(\d+)(?:\.(\d{2}))?", text):
        amounts.append(int(dollars) * 100 + int(cents or 0))
    return amounts
