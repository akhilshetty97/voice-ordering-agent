"""Text chat with the agent in the terminal. No audio, no LiveKit room."""

import asyncio

from livekit.agents import AgentSession

from voice_ordering_agent.agent.agent import OrderAgent, make_llm
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order


async def main() -> None:
    order = Order()
    async with make_llm() as llm, AgentSession(llm=llm) as session:
        await session.start(OrderAgent(Menu.load(), order))
        while True:
            message = input("\nYou: ").strip()
            if message in {"quit", "exit"}:
                break
            result = await session.run(user_input=message)
            for event in result.events:
                item = event.item
                if item.type == "function_call":
                    print(f"  [tool] {item.name}({item.arguments})")
                elif item.type == "function_call_output":
                    print(f"  [result] {item.output}")
                elif item.type == "message":
                    print(f"Agent: {item.text_content}")
            lines = [(line.id, line.item_id, line.quantity) for line in order.lines]
            print(f"  [order] {lines}  total={order.total_cents}")


if __name__ == "__main__":
    asyncio.run(main())
