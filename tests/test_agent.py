"""Agent tests against the real LLM. Skipped when no Gemini key is set (e.g. in CI)."""

import os

import pytest
from livekit.agents import AgentSession

from voice_ordering_agent.agent.agent import OrderAgent, make_llm
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order

pytestmark = pytest.mark.skipif(not os.getenv("GOOGLE_API_KEY"), reason="needs GOOGLE_API_KEY")


@pytest.mark.asyncio
async def test_pepperoni_and_coke():
    order = Order()
    async with make_llm() as llm, AgentSession(llm=llm) as session:
        await session.start(OrderAgent(Menu.load(), order))
        result = await session.run(user_input="A large pepperoni and a coke please")

        result.expect.next_event().is_function_call(name="add_item")
        result.expect.next_event().is_function_call_output()

    assert sorted(line.item_id for line in order.lines) == ["dr_coke", "pz_pepperoni"]
