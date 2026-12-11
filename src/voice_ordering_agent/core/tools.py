"""Order tools the LLM calls. Each one checks its input against the menu before
changing the order, and returns a sentence the agent can say."""

from decimal import ROUND_HALF_UP, Decimal

from pydantic import ValidationError

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order, OrderLine, StaffFlag


def add_item(
    menu: Menu,
    order: Order,
    item_id: str,
    size_id: str,
    modifier_ids: list[str] | None = None,
    removals: list[str] | None = None,
    quantity: int = 1,
    notes: str = "",
) -> str:
    """Add a line to the order. Returns a sentence the agent can say."""
    error = check_order_editable(order)
    if error:
        return error
    line_id = f"L{order.next_line_number}"
    line = build_order_line(
        menu, line_id, item_id, size_id, modifier_ids or [], removals or [], quantity, notes
    )
    if isinstance(line, str):
        return line  # a check failed; the order is unchanged

    order.next_line_number += 1  # only goes up, so a removed line's id is never reused
    order.lines.append(line)
    order.status = "draft"
    return f"Added {describe_order_line(menu, line)} as line {line.id}."


def update_item(
    menu: Menu,
    order: Order,
    line_id: str,
    size_id: str | None = None,
    modifier_ids: list[str] | None = None,
    removals: list[str] | None = None,
    quantity: int | None = None,
    notes: str | None = None,
) -> str:
    """Change a line on the order. Anything not passed stays as it was. Lists are replaced
    whole, so modifier_ids and removals must be the complete new lists."""
    error = check_order_editable(order)
    if error:
        return error
    old = find_order_line(order, line_id)
    if old is None:
        return order_line_not_found(order, line_id)

    line = build_order_line(
        menu,
        old.id,
        old.item_id,
        size_id if size_id is not None else old.size_id,
        modifier_ids if modifier_ids is not None else old.modifier_ids,
        removals if removals is not None else old.removals,
        quantity if quantity is not None else old.quantity,
        notes if notes is not None else old.notes,
    )
    if isinstance(line, str):
        return line  # a check failed; the old line is unchanged

    order.lines[order.lines.index(old)] = line
    order.status = "draft"
    return f"Updated line {line.id}: {describe_order_line(menu, line)}."


def remove_item(menu: Menu, order: Order, line_id: str) -> str:
    """Remove a line from the order. Returns a sentence the agent can say."""
    error = check_order_editable(order)
    if error:
        return error
    line = find_order_line(order, line_id)
    if line is None:
        return order_line_not_found(order, line_id)

    order.lines.remove(line)
    order.status = "draft"  # the order changed, so it must be read back again
    return f"Removed {describe_order_line(menu, line)}."


def get_order(menu: Menu, order: Order, readback: bool = False) -> str:
    """The current order as text: every line with its id, then flags, subtotal, tax and total.

    With readback=True the order is marked as read back, which submit_order requires.
    Any later change marks it as draft again."""
    if not order.lines:
        return "The order is empty."

    option_names = {
        option.id: option.name
        for group in menu.modifier_groups.values()
        for option in group.options
    }
    rows = []
    for line in order.lines:
        item = menu.item(line.item_id)
        name = item.name if item else line.item_id
        details = [option_names.get(m, m) for m in line.modifier_ids]
        details += [f"no {r}" for r in line.removals]
        if line.notes:
            details.append(f"note: {line.notes}")
        extra = f", {', '.join(details)}" if details else ""
        rows.append(
            f"{line.id}: {line.quantity} x {name} ({line.size_id}){extra}"
            f", {format_money(line.line_total_cents)}"
        )
    for flag in order.flags:
        rows.append(f"Flag for staff ({flag.reason}): {flag.note}")
    tax_cents = sales_tax_cents(menu, order.total_cents)
    tax_percent = f"{menu.restaurant.tax_rate * 100:g}%"
    rows.append(f"Subtotal: {format_money(order.total_cents)}")
    rows.append(f"Tax ({tax_percent}): {format_money(tax_cents)}")
    rows.append(f"Total with tax: {format_money(order.total_cents + tax_cents)}")
    if readback and order.status == "draft":
        order.status = "read_back"
        rows.append("Read every line and the total to the customer and ask them to confirm.")
    return "\n".join(rows)


def submit_order(menu: Menu, order: Order, customer_name: str, callback_number: str) -> str:
    """Submit the order. Only works after a read-back with no changes since."""
    if order.status == "submitted":
        return f"This order was already submitted as order {short_order_number(order)}."
    if not order.lines:
        return "The order is empty, so there's nothing to submit."
    if order.status != "read_back":
        return (
            "The order hasn't been read back since it last changed. Call "
            "get_order(readback=True), read it to the customer, and get a clear yes first."
        )
    name = customer_name.strip()
    if not name:
        return "I need a name for the order."
    digits = "".join(c for c in callback_number if c.isdigit())
    if not 7 <= len(digits) <= 15:
        return "I need a callback phone number, with 7 to 15 digits."

    order.customer_name = name
    order.callback_number = digits
    order.status = "submitted"
    total_cents = order.total_cents + sales_tax_cents(menu, order.total_cents)
    return (
        f"Order {short_order_number(order)} is submitted for {name}. "
        f"The total is {format_money(total_cents)} with tax. "
        f"It will be ready for pickup in {menu.restaurant.pickup_minutes} minutes."
    )


def flag_for_staff(order: Order, reason: str, note: str) -> str:
    """Flag the order for a staff member, e.g. an allergy question. Returns a sentence."""
    try:
        flag = StaffFlag.model_validate({"reason": reason, "note": note.strip()})
    except ValidationError:
        return (
            "A flag needs a reason (allergy, special_request or callback) "
            "and a note saying what staff should check."
        )
    order.flags.append(flag)
    return f"Flagged for staff ({flag.reason}). It will show on the kitchen ticket."


def get_item_details(menu: Menu, item_id: str) -> str:
    """Describe one menu item, including its listed allergens. Changes nothing."""
    item = menu.item(item_id)
    if item is None:
        return f"Sorry, {item_id!r} isn't on the menu."

    sizes = ", ".join(f"{s.id} {format_money(s.price_cents)}" for s in item.sizes)
    # An empty list means none are listed, not that the dish is safe.
    allergens = ", ".join(a.replace("_", " ") for a in item.allergens) or "none listed"
    rows = [f"{item.name}: {item.description}", f"Sizes: {sizes}"]
    if not item.available:
        rows.append("Sold out today.")
    rows.append(f"Listed allergens: {allergens}")
    rows.append("The kitchen handles nuts, gluten and dairy, so allergens can't be guaranteed.")
    return "\n".join(rows)


# Helpers used by the tools above. The agent only exposes the tools, not these.


def build_order_line(
    menu: Menu,
    line_id: str,
    item_id: str,
    size_id: str,
    modifier_ids: list[str],
    removals: list[str],
    quantity: int,
    notes: str,
) -> OrderLine | str:
    """Check a line against the menu and price it. Returns the line, or a sentence saying
    what's wrong. Never touches the order, so add_item and update_item share the same rules."""
    item = menu.item(item_id)
    if item is None:
        return f"Sorry, {item_id!r} isn't on the menu."
    if not item.available:
        return f"Sorry, the {item.name} isn't available today."

    size = item.size(size_id)
    if size is None:
        sizes = ", ".join(s.id for s in item.sizes)
        return f"The {item.name} comes in: {sizes}."

    if not 1 <= quantity <= 20:
        return "You can order between 1 and 20 of an item."

    for removal in removals:
        if removal not in item.removable:
            return f"We can't leave the {removal} off the {item.name}."

    # Which of this item's groups each option belongs to.
    groups = {group_id: menu.modifier_groups[group_id] for group_id in item.modifier_groups}
    group_of = {option.id: group_id for group_id, g in groups.items() for option in g.options}
    options = {option.id: option for g in groups.values() for option in g.options}

    for modifier_id in modifier_ids:
        if modifier_id not in group_of:
            return f"{modifier_id!r} isn't an option on the {item.name}."

    chosen = list(modifier_ids)
    for group_id, group in groups.items():
        picked = [m for m in chosen if group_of[m] == group_id]
        if not picked and group.default:
            chosen.append(group.default)
            picked = [group.default]
        if len(picked) < group.min:
            names = ", ".join(o.name for o in group.options)
            return f"Please choose a {group.name.lower()} for the {item.name}: {names}."
        if len(picked) > group.max:
            return f"The {item.name} can have at most {group.max} {group.name.lower()} choice(s)."

    return OrderLine(
        id=line_id,
        item_id=item.id,
        size_id=size.id,
        modifier_ids=chosen,
        removals=list(removals),
        quantity=quantity,
        notes=notes,
        unit_price_cents=size.price_cents + sum(options[m].price_cents for m in chosen),
    )


def find_order_line(order: Order, line_id: str) -> OrderLine | None:
    return next((line for line in order.lines if line.id == line_id), None)


def order_line_not_found(order: Order, line_id: str) -> str:
    current = ", ".join(line.id for line in order.lines) or "none"
    return f"There's no line {line_id!r} on the order. Current lines: {current}."


def check_order_editable(order: Order) -> str | None:
    if order.status == "submitted":
        return "This order has already been submitted and can't be changed."
    return None


def describe_order_line(menu: Menu, line: OrderLine) -> str:
    item = menu.item(line.item_id)
    name = item.name if item else line.item_id
    return f"{line.quantity} x {name} ({line.size_id})"


def order_summary(menu: Menu, order: Order) -> dict:
    """The order as the caller page shows it: names instead of ids, prices worked out.
    No line ids, matching the rule that the agent never says them."""
    lines = []
    for line in order.lines:
        item = menu.item(line.item_id)
        size = item.size(line.size_id) if item else None
        modifiers = []
        for group_id in item.modifier_groups if item else []:
            group = menu.modifier_groups[group_id]
            modifiers += [o.name for o in group.options if o.id in line.modifier_ids]
        lines.append(
            {
                "name": item.name if item else line.item_id,
                "size": size.name if item and size and len(item.sizes) > 1 else None,
                "quantity": line.quantity,
                "modifiers": modifiers,
                "removals": line.removals,
                "notes": line.notes,
                "total_cents": line.line_total_cents,
            }
        )
    tax_cents = sales_tax_cents(menu, order.total_cents)
    return {
        "status": order.status,
        "order_number": short_order_number(order) if order.status == "submitted" else None,
        "lines": lines,
        "flags": [{"reason": flag.reason} for flag in order.flags],
        "subtotal_cents": order.total_cents,
        "tax_cents": tax_cents,
        "total_cents": order.total_cents + tax_cents,
    }


def goodbye_message(menu: Menu, order: Order, order_number_heard: bool) -> str:
    """The last thing the caller hears. Built from the order, not by the LLM, so it can't
    come out empty, and a submitted order is always confirmed once.

    order_number_heard: the agent already said the order number, so don't repeat it.
    """
    thanks = f"Thanks for calling {menu.restaurant.name}. Goodbye!"
    if order.status == "submitted" and not order_number_heard:
        return (
            f"Your order number is {short_order_number(order)}, and it will be ready for "
            f"pickup in {menu.restaurant.pickup_minutes} minutes. {thanks}"
        )
    if any(flag.reason == "callback" for flag in order.flags):
        return f"A staff member will call you back soon. {thanks}"
    return thanks


def short_order_number(order: Order) -> str:
    """A short code that's easy to say on the phone."""
    return order.id[:6].upper()


def sales_tax_cents(menu: Menu, subtotal_cents: int) -> int:
    """Sales tax on a subtotal, rounded to the nearest cent (half a cent rounds up).
    Decimal avoids float errors like 0.1 * 5 = 0.5000000000000001."""
    tax = Decimal(subtotal_cents) * Decimal(str(menu.restaurant.tax_rate))
    return int(tax.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def format_money(cents: int) -> str:
    return f"${cents / 100:.2f}"
