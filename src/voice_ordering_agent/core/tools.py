"""Order tools the LLM calls. Each one checks its input against the menu before
changing the order, and returns a sentence the agent can say."""

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order, OrderLine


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
    modifier_ids = modifier_ids or []
    removals = removals or []

    # Every check returns early, so a bad request never changes the order.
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
            options = ", ".join(o.name for o in group.options)
            return f"Please choose a {group.name.lower()} for the {item.name}: {options}."
        if len(picked) > group.max:
            return f"The {item.name} can have at most {group.max} {group.name.lower()} choice(s)."

    modifier_price = sum(options[m].price_cents for m in chosen)

    order.lines.append(
        OrderLine(
            id=_next_line_id(order),
            item_id=item.id,
            size_id=size.id,
            modifier_ids=chosen,
            removals=removals,
            quantity=quantity,
            notes=notes,
            unit_price_cents=size.price_cents + modifier_price,
        )
    )
    order.status = "draft"
    return f"Added {quantity} x {item.name} ({size.id})."


def _next_line_id(order: Order) -> str:
    """L1, L2, ... One more than the highest id used, so a removed line's id is never reused."""
    highest = max((int(line.id.removeprefix("L")) for line in order.lines), default=0)
    return f"L{highest + 1}"
