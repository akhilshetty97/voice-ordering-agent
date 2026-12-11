"""Saving orders and call records to Postgres (Neon), using the tables in db/migrations.

Without DATABASE_URL (e.g. in tests) nothing is saved here; callers decide what to do.
"""

import json
import math
import os
import uuid
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order
from voice_ordering_agent.core.tools import sales_tax_cents, short_order_number


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


async def connect() -> psycopg.AsyncConnection:
    # prepare_threshold=None: Neon's pooled endpoint doesn't support prepared statements.
    # Callers check database_url() first, so DATABASE_URL is set here.
    return await psycopg.AsyncConnection.connect(
        os.environ["DATABASE_URL"], prepare_threshold=None, connect_timeout=5
    )


async def wake_database() -> None:
    """Neon sleeps when idle and takes a moment to wake. Called when a call starts, so
    the order is saved quickly when the caller is waiting for their order number."""
    async with await connect() as conn:
        await conn.execute("select 1")


def order_line_rows(menu: Menu, order: Order) -> list[tuple[Any, ...]]:
    """One row per line for order_lines, with the item's name at the time of the order."""
    rows = []
    for line in order.lines:
        item = menu.item(line.item_id)
        item_name = item.name if item else line.item_id
        rows.append(
            (
                uuid.UUID(order.id),
                line.id,
                line.item_id,
                item_name,
                line.size_id,
                line.modifier_ids,
                line.removals,
                line.quantity,
                line.notes,
                line.unit_price_cents,
            )
        )
    return rows


async def save_order(menu: Menu, order: Order) -> None:
    """Insert a submitted order and its lines, together or not at all."""
    subtotal_cents = order.total_cents
    tax_cents = sales_tax_cents(menu, subtotal_cents)
    async with await connect() as conn, conn.transaction():
        await conn.execute(
            """
            insert into orders (id, short_number, customer_name, callback_number,
                                subtotal_cents, tax_cents, total_cents, flags, ready_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, now() + make_interval(mins => %s))
            """,
            (
                uuid.UUID(order.id),
                short_order_number(order),
                order.customer_name,
                order.callback_number,
                subtotal_cents,
                tax_cents,
                subtotal_cents + tax_cents,
                Jsonb([flag.model_dump() for flag in order.flags]),
                menu.restaurant.pickup_minutes,
            ),
        )
        async with conn.cursor() as cursor:
            await cursor.executemany(
                """
                insert into order_lines (order_id, line_id, item_id, item_name, size_id,
                                         modifier_ids, removals, quantity, notes,
                                         unit_price_cents)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                order_line_rows(menu, order),
            )


def nearest_rank_percentile(values: list[float], fraction: float) -> float | None:
    """The value below which `fraction` of the values fall (e.g. 0.95 for p95)."""
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def e2e_latencies(report: dict[str, Any]) -> list[float]:
    """Seconds from the caller finishing speaking to the agent starting, one per reply."""
    latencies = []
    for item in report.get("chat_history", {}).get("items", []):
        if item.get("type") == "message" and item.get("role") == "assistant":
            latency = item.get("metrics", {}).get("e2e_latency")
            if latency is not None:
                latencies.append(latency)
    return latencies


def json_dumps(value: Any) -> str:
    # The report holds a few values JSON can't encode directly (e.g. enums).
    return json.dumps(value, default=str)


async def save_call_record(
    report: dict[str, Any],
    order: Order,
    *,
    environment: str,
    agent_version: str | None,
    end_reason: str,
    errors: list[str],
    models: dict[str, str],
) -> None:
    """Insert one call: columns for filtering in evals, plus the whole session report."""
    latencies = e2e_latencies(report)
    submitted_order_id = uuid.UUID(order.id) if order.status == "submitted" else None
    ended_at = report["timestamp"]
    started_at = ended_at - (report.get("duration_ms") or 0) / 1000
    async with await connect() as conn:
        await conn.execute(
            """
            insert into call_records (
                session_id, job_id, order_id, environment, agent_version, sdk_version,
                started_at, ended_at, end_reason, close_reason, order_status,
                llm_model, stt_model, tts_model, user_turns,
                e2e_latency_p50, e2e_latency_p95, usage, errors, report)
            values (%s, %s, %s, %s, %s, %s, to_timestamp(%s), to_timestamp(%s), %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                report["room_id"],
                report["job_id"],
                submitted_order_id,
                environment,
                agent_version,
                report["sdk_version"],
                started_at,
                ended_at,
                end_reason,
                report.get("close_reason"),
                order.status,
                models["llm"],
                models["stt"],
                models["tts"],
                report["user_turns"],
                nearest_rank_percentile(latencies, 0.5),
                nearest_rank_percentile(latencies, 0.95),
                Jsonb(report.get("usage"), dumps=json_dumps),
                Jsonb(errors),
                Jsonb(report, dumps=json_dumps),
            ),
        )
