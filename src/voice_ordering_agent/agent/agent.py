import asyncio
import json
import logging
from collections.abc import Coroutine
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    ErrorEvent,
    JobContext,
    RunContext,
    UserStateChangedEvent,
    cli,
    function_tool,
    get_job_context,
    llm,
    vad,
)
from livekit.agents.voice.speech_handle import SpeechHandle
from livekit.plugins import deepgram, google, silero

from voice_ordering_agent.agent.prompts import build_system_prompt
from voice_ordering_agent.core import tools
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order

load_dotenv()

LLM_MODEL = "gemini-3.5-flash-lite"
DEEPGRAM_STT_MODEL = "nova-3"
DEEPGRAM_TTSv2_MODEL = "flux-hannah-en"
CALLS_DIR = Path(__file__).parents[3] / "calls"

# PRD: after 8 s of silence prompt once; after 10 more, end the call.
SILENCE_PROMPT_SECONDS = 8.0
SILENCE_HANG_UP_SECONDS = 10.0
SILENCE_PROMPT = "Are you still there?"
SILENCE_GOODBYE = "I haven't heard anything, so I'll end the call. Please call back anytime."

# Cap call length to protect usage: warn at 4 minutes, end at 5.
CALL_WARNING_SECONDS = 240.0
CALL_LIMIT_SECONDS = 300.0
CALL_WARNING = (
    "Just so you know, we have about a minute left on this call. Let's finalize your order."
)
CALL_LIMIT_GOODBYE = (
    "We've reached the time limit for this call. Please call back if you need anything else."
)

LLM_FAILURE_GOODBYE = (
    "Sorry, I'm having trouble on my end right now. Please call back in a few minutes."
)

logger = logging.getLogger("voice_ordering_agent")


def make_llm() -> google.LLM:
    return google.LLM(model=LLM_MODEL)


def make_stt(menu: Menu) -> deepgram.STT:
    # Menu item names as keyterms help Deepgram hear words like "gnocchi" and "'nduja".
    keyterms = [item.name for item in menu.items]
    return deepgram.STT(model=DEEPGRAM_STT_MODEL, language="en", keyterm=keyterms)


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
        # A caller saying "wait" must not cut off the order number and pickup time.
        context.disallow_interruptions()
        return tools.submit_order(self.menu, self.order, customer_name, callback_number)

    @function_tool()
    async def end_call(self, context: RunContext) -> None:
        """End the call. This says the goodbye (and the order number, if submitted) for you,
        so don't say goodbye yourself. Only call this when: the customer has heard the order
        number and has nothing else; or a callback was flagged for a customer who wants a
        person; or the customer says goodbye. Never call it in the middle of an order, or in
        the same turn as submit_order.
        """
        heard = order_number_heard(context.session, self.order)
        goodbye = context.session.say(
            tools.goodbye_message(self.menu, self.order, heard), allow_interruptions=False
        )
        goodbye.add_done_callback(lambda _: hang_up(context.session, reason="end_call"))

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
    menu = Menu.load()
    order = Order()
    session = AgentSession(
        llm=make_llm(),
        tts=make_tts(),
        stt=make_stt(menu),
        vad=make_vad(),
        user_away_timeout=SILENCE_PROMPT_SECONDS,
    )

    errors: list[str] = []
    # Keep references to background tasks, or asyncio may garbage-collect them mid-run.
    background_tasks: set[asyncio.Task[None]] = set()
    call_is_ending = False

    def run_in_background(coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coroutine)
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)

    async def end_call_once(goodbye: str, reason: str) -> None:
        # Silence, an LLM failure and the time limit can each end the call.
        # Only the first one says goodbye; the others do nothing.
        nonlocal call_is_ending
        if call_is_ending:
            return
        call_is_ending = True
        await say_goodbye_and_end_call(session, goodbye, reason)

    def on_error(event: ErrorEvent) -> None:
        errors.append(f"{event.source}: {event.error}")
        if event.error.recoverable:
            return  # LiveKit retries by itself
        if not isinstance(event.source, llm.LLM):
            return  # e.g. TTS failed: we can't speak a goodbye, so let the session close
        # Keep the session open long enough to say goodbye, then end the call ourselves.
        # If the order already went in, confirm it instead of asking them to call back.
        event.error.recoverable = True
        if order.status == "submitted":
            goodbye = tools.goodbye_message(menu, order, order_number_heard(session, order))
        else:
            goodbye = LLM_FAILURE_GOODBYE
        run_in_background(end_call_once(goodbye, reason="llm_failure"))

    async def save_call() -> None:
        path = save_call_record(session.history, order, errors)
        logger.info("call record saved to %s", path)

    def on_user_state_changed(event: UserStateChangedEvent) -> None:
        # "away" fires once per silent stretch: when caller and agent have both been quiet
        # for user_away_timeout. It fires again only after the caller has spoken.
        if event.new_state == "away" and not call_is_ending:
            prompt = session.say(SILENCE_PROMPT)
            run_in_background(end_call_if_still_away(prompt))

    async def end_call_if_still_away(prompt: SpeechHandle) -> None:
        await prompt  # wait until "Are you still there?" has finished playing
        await asyncio.sleep(SILENCE_HANG_UP_SECONDS)
        if session.user_state == "away":  # the caller didn't speak during the wait
            await end_call_once(SILENCE_GOODBYE, reason="silence")

    async def enforce_call_limit() -> None:
        await asyncio.sleep(CALL_WARNING_SECONDS)
        if not call_is_ending:
            # Queued after anything the agent is saying; it is added to the history,
            # so the LLM knows time is short.
            session.say(CALL_WARNING, allow_interruptions=False)
        await asyncio.sleep(CALL_LIMIT_SECONDS - CALL_WARNING_SECONDS)
        await end_call_once(CALL_LIMIT_GOODBYE, reason="time_limit")

    session.on("error", on_error)
    session.on("user_state_changed", on_user_state_changed)
    ctx.add_shutdown_callback(save_call)
    await session.start(agent=OrderAgent(menu, order), room=ctx.room)
    run_in_background(enforce_call_limit())  # the clock starts when the call does
    session.say(
        menu.restaurant.greeting,
        allow_interruptions=False,
    )


async def say_goodbye_and_end_call(session: AgentSession, goodbye: str, reason: str) -> None:
    """End the call from code, e.g. after silence: say goodbye, then hang up.
    Gemini ends calls with the end_call tool instead, which follows the same steps."""
    await session.say(goodbye, allow_interruptions=False)  # wait until it has been heard
    hang_up(session, reason)


def order_number_heard(session: AgentSession, order: Order) -> bool:
    """Whether the agent has already said the order number. A reply the caller cut off is
    saved only up to where it stopped, so a number they didn't hear doesn't count."""
    number = tools.short_order_number(order)
    return any(
        item.type == "message" and item.role == "assistant" and number in (item.text_content or "")
        for item in session.history.items
    )


def hang_up(session: AgentSession, reason: str) -> None:
    """End the job, which deletes the room and saves the call record."""
    logger.info("ending the call: %s", reason)
    try:
        job = get_job_context()
    except RuntimeError:  # text tests run without a LiveKit job
        session.shutdown()
        return

    async def delete_room() -> None:
        await job.delete_room()  # disconnects a phone caller; skipped in console mode

    job.add_shutdown_callback(delete_room)
    job.shutdown(reason=reason)  # runs the shutdown callbacks, including save_call


def save_call_record(history: llm.ChatContext, order: Order, errors: list[str]) -> Path:
    """Write one call to calls/ as JSON: the full history, the final order and any errors.
    A failed call's history can be loaded into a test to reproduce it."""
    CALLS_DIR.mkdir(exist_ok=True)
    path = CALLS_DIR / f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{order.id[:6]}.json"
    record = {
        "order": order.model_dump(),
        "errors": errors,
        "history": history.to_dict(exclude_timestamp=False),
    }
    path.write_text(json.dumps(record, indent=2))
    return path


if __name__ == "__main__":
    cli.run_app(server)
