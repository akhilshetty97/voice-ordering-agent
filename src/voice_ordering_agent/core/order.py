"""Order state for one call.

These models only hold data. Checking a line against the menu and pricing it
is the tools' job, because that needs the Menu.
"""

from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, computed_field


class OrderLine(BaseModel):
    id: str
    item_id: str
    size_id: str
    modifier_ids: list[str] = []
    removals: list[str] = []
    quantity: int = Field(default=1, ge=1, le=20)
    notes: str = ""
    unit_price_cents: int = Field(ge=0)

    @computed_field
    @property
    def line_total_cents(self) -> int:
        return self.unit_price_cents * self.quantity


class StaffFlag(BaseModel):
    reason: Literal["allergy", "special_request", "callback"]
    note: str = Field(min_length=1)


class Order(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    status: Literal["draft", "read_back", "submitted"] = "draft"
    lines: list[OrderLine] = []
    flags: list[StaffFlag] = []
    customer_name: str | None = None
    callback_number: str | None = None
    next_line_number: int = 1  # only goes up, so a removed line's id is never reused

    @computed_field
    @property
    def total_cents(self) -> int:
        return sum(line.line_total_cents for line in self.lines)
