import json

import pytest
from pydantic import ValidationError

from voice_ordering_agent.core.menu import DEFAULT_MENU_PATH, Menu


def test_real_menu_loads():
    menu = Menu.load()
    assert menu.restaurant.name == "Forno Lupo"
    assert len(menu.items) >= 25


def test_lookups():
    menu = Menu.load()
    marg = menu.item("pz_margherita")
    assert marg.size("large").price_cents == 1799
    assert menu.modifier_groups["pizza_crust"].option("thin") is not None
    assert menu.item("sushi") is None


def test_unavailable_item_is_kept():
    assert Menu.load().item("pz_tartufo").available is False


def test_unknown_modifier_group_is_rejected():
    raw = json.loads(DEFAULT_MENU_PATH.read_text())
    raw["items"][0]["modifier_groups"].append("nope")
    with pytest.raises(ValidationError, match="unknown modifier group"):
        Menu.model_validate(raw)
