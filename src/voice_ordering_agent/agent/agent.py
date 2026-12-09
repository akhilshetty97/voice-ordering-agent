from typing import Literal

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    cli,
    function_tool,
    vad,
)
from livekit.plugins import google, deepgram, silero

from voice_ordering_agent.agent.prompts import build_system_prompt
from voice_ordering_agent.core import tools
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order

load_dotenv()

LLM_MODEL = "gemini-3.5-flash-lite"
DEEPGRAM_STT_MODEL = "nova-3"
DEEPGRAM_TTSv2_MODEL = "flux-hannah-en"


def make_llm() -> google.LLM:
    return google.LLM(model=LLM_MODEL)

def make_stt() -> deepgram.STT:
    return deepgram.STT(model=DEEPGRAM_STT_MODEL,language="en")

def make_tts() -> deepgram.TTSv2:
    return deepgram.TTSv2(model=DEEPGRAM_TTSv2_MODEL)

def make_vad() -> vad.VAD:
    return silero.VAD.load()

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

    @function_tool()
    async def update_item(
        self,
        context: RunContext,
        line_id: str,
        size_id: str | None = None,
        modifier_ids: list[str] | None = None,
        removals: list[str] | None = None,
        quantity: int | None = None,
        notes: str | None = None,
    ) -> str:
        """Change a line already on the order, e.g. "make that two" or "no chili on that".
        Use this instead of add_item for changes. Leave out anything that isn't changing.

        Args:
            line_id: The id of the line to change, e.g. "L1". Call get_order if unsure.
            size_id: New size id.
            modifier_ids: The complete new list of modifier option ids, not just the change.
            removals: The complete new list of ingredients to leave off.
            quantity: New quantity, 1 to 20.
            notes: New special instructions for this line.
        """
        return tools.update_item(
            self.menu, self.order, line_id, size_id, modifier_ids, removals, quantity, notes
        )

    @function_tool()
    async def remove_item(self, context: RunContext, line_id: str) -> str:
        """Remove a line from the order. Returns a sentence to say to the customer.

        Args:
            line_id: The id of the line to remove, e.g. "L1". Call get_order if unsure.
        """
        return tools.remove_item(self.menu, self.order, line_id)

    @function_tool()
    async def get_item_details(self, context: RunContext, item_id: str) -> str:
        """Get an item's description, sizes and listed allergens. Use this for questions
        about ingredients or allergies.

        Args:
            item_id: Menu item id, exactly as listed on the menu.
        """
        return tools.get_item_details(self.menu, item_id)

    @function_tool()
    async def get_order(self, context: RunContext, readback: bool = False) -> str:
        """Get the current order: every line with its id, any staff flags, and the total.
        Use this for totals and summaries instead of working them out yourself.

        Args:
            readback: True when about to read the order to the customer before submitting.
        """
        return tools.get_order(self.menu, self.order, readback)

    @function_tool()
    async def submit_order(
        self, context: RunContext, customer_name: str, callback_number: str
    ) -> str:
        """Submit the order to the kitchen. Only call this after reading the order back with
        get_order(readback=True) and the customer clearly saying yes, with no changes since.

        Args:
            customer_name: The name for the order.
            callback_number: The customer's phone number.
        """
        return tools.submit_order(self.menu, self.order, customer_name, callback_number)

    @function_tool()
    async def flag_for_staff(
        self,
        context: RunContext,
        reason: Literal["allergy", "special_request", "callback"],
        note: str,
    ) -> str:
        """Flag the order for a staff member to check. Use for allergy questions,
        requests the menu can't handle, or a caller who wants a person.

        Args:
            reason: Why staff need to look at the order.
            note: What staff should check, e.g. "Is the pesto nut-free?".
        """
        return tools.flag_for_staff(self.order, reason, note)


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    """LiveKit calls this once per call. Everything per-call is created here."""
    session = AgentSession(llm=make_llm(), tts=make_tts(), stt=make_stt(), vad=make_vad())
    await session.start(agent=OrderAgent(Menu.load(), Order()), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
