"""Pydantic models for the menu in data/menu.json."""

from pathlib import Path

from pydantic import BaseModel, model_validator

DEFAULT_MENU_PATH = Path(__file__).parents[3] / "data" / "menu.json"


class Restaurant(BaseModel):
    name: str
    tagline: str
    greeting: str
    currency: str
    tax_rate: float
    pickup_minutes: int


class ModifierOption(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    price_cents: int


class ModifierGroup(BaseModel):
    name: str
    required: bool
    min: int
    max: int
    default: str | None = None
    options: list[ModifierOption]

    def option(self, option_id: str) -> ModifierOption | None:
        return next((o for o in self.options if o.id == option_id), None)


class Size(BaseModel):
    id: str
    name: str
    price_cents: int


class Item(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    category: str
    description: str
    sizes: list[Size]
    modifier_groups: list[str] = []
    removable: list[str] = []
    allergens: list[str] = []
    available: bool = True

    def size(self, size_id: str) -> Size | None:
        return next((s for s in self.sizes if s.id == size_id), None)


class Menu(BaseModel):
    restaurant: Restaurant
    modifier_groups: dict[str, ModifierGroup]
    items: list[Item]

    @model_validator(mode="after")
    def _check_group_references(self) -> "Menu":
        for item in self.items:
            for group_id in item.modifier_groups:
                if group_id not in self.modifier_groups:
                    raise ValueError(f"{item.id}: unknown modifier group {group_id!r}")
        return self

    @classmethod
    def load(cls, path: Path = DEFAULT_MENU_PATH) -> "Menu":
        return cls.model_validate_json(path.read_text())

    def item(self, item_id: str) -> Item | None:
        return next((i for i in self.items if i.id == item_id), None)
