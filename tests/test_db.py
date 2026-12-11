"""Saving orders and call records, without a real database: the row builders, and what
the agent says when saving fails."""

import uuid

import pytest

from voice_ordering_agent import db
from voice_ordering_agent.agent.agent import ORDER_NOT_SAVED, end_reason, submit_and_save
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order
from voice_ordering_agent.core.tools import add_item, get_order


@pytest.fixture
def menu():
    return Menu.load()


@pytest.fixture
def read_back_order(menu):
    order = Order()
    add_item(menu, order, "pz_margherita", "medium", removals=["basil"], notes="well done")
    get_order(menu, order, readback=True)
    return order


def test_order_lines_keep_the_item_name_and_price(menu, read_back_order):
    [row] = db.order_line_rows(menu, read_back_order)
    assert row[0] == uuid.UUID(read_back_order.id)
    assert row[1:5] == ("L1", "pz_margherita", "Margherita", "medium")
    assert row[6:] == (["basil"], 1, "well done", 1499)


def test_percentiles():
    assert db.nearest_rank_percentile([], 0.5) is None
    assert db.nearest_rank_percentile([3.0, 1.0, 2.0], 0.5) == 2.0
    assert db.nearest_rank_percentile([float(n) for n in range(1, 21)], 0.95) == 19.0


def test_e2e_latencies_come_from_agent_replies_only():
    report = {
        "chat_history": {
            "items": [
                {"type": "message", "role": "user", "metrics": {"e2e_latency": 9.0}},
                {"type": "message", "role": "assistant", "metrics": {"e2e_latency": 0.8}},
                {"type": "message", "role": "assistant", "metrics": {}},  # e.g. the greeting
                {"type": "function_call"},
            ]
        }
    }
    assert db.e2e_latencies(report) == [0.8]


def test_end_reason_prefers_our_own_reason():
    assert end_reason("silence", {"close_reason": "JOB_SHUTDOWN"}) == "silence"
    assert end_reason("", {"close_reason": "PARTICIPANT_DISCONNECTED"}) == (
        "participant_disconnected"
    )


@pytest.mark.asyncio
async def test_submit_without_a_database_still_works(menu, read_back_order):
    result = await submit_and_save(menu, read_back_order, "Akhil", "5550101234")
    assert read_back_order.status == "submitted"
    assert "is submitted" in result


@pytest.mark.asyncio
async def test_submitted_order_is_saved_once(menu, read_back_order, monkeypatch):
    saved = []

    async def fake_save_order(menu, order):
        saved.append(order.id)

    monkeypatch.setenv("DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(db, "save_order", fake_save_order)
    await submit_and_save(menu, read_back_order, "Akhil", "5550101234")
    await submit_and_save(menu, read_back_order, "Akhil", "5550101234")  # "already submitted"
    assert saved == [read_back_order.id]


@pytest.mark.asyncio
async def test_order_is_not_confirmed_when_saving_fails(menu, read_back_order, monkeypatch):
    async def failing_save_order(menu, order):
        raise OSError("database unreachable")

    monkeypatch.setenv("DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(db, "save_order", failing_save_order)
    result = await submit_and_save(menu, read_back_order, "Akhil", "5550101234")
    assert result == ORDER_NOT_SAVED
    assert read_back_order.status == "read_back"  # can be submitted again
