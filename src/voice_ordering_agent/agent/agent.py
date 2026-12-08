from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    cli,
    function_tool,
)
from livekit.plugins import google

from voice_ordering_agent.agent.prompts import build_system_prompt
from voice_ordering_agent.core import tools
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order

load_dotenv()

MODEL = "gemini-3.5-flash-lite"


def make_llm() -> google.LLM:
    return google.LLM(model=MODEL)


class OrderAgent(Agent):
    def __init__(self, menu: Menu, order: Order) -> None:
        super().__init__(instructions=build_system_prompt(menu))
        self.menu = menu
        self.order = order

    @function_tool()
    async def add_item(
        self,
        context: RunContext,
        item_id: str,
        size_id: str,
        modifier_ids: list[str] | None = None,
        removals: list[str] | None = None,
        quantity: int = 1,
        notes: str = "",
    ) -> str:
        """Add an item to the order. Returns a sentence to say to the customer.

        Args:
            item_id: Menu item id, exactly as listed on the menu.
            size_id: One of the item's size ids.
            modifier_ids: Modifier option ids from the item's groups. Leave out for defaults.
            removals: Ingredients to leave off, from the item's removable list.
            quantity: How many, 1 to 20.
            notes: Special instructions for this line.
        """
        return tools.add_item(
            self.menu, self.order, item_id, size_id, modifier_ids, removals, quantity, notes
        )


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    """LiveKit calls this once per call. Everything per-call is created here."""
    session = AgentSession(llm=make_llm())
    await session.start(agent=OrderAgent(Menu.load(), Order()), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
