# Forno Lupo - A voice ordering agent

A voice agent that takes pickup orders for Forno Lupo, a made-up pizzeria. You talk to it like you'd talk to someone on the phone. It takes the order, reads it back, and sends it to the kitchen when you say yes.


https://github.com/user-attachments/assets/894b8522-fd16-40ab-b3f6-f501b41372f3



It's built with LiveKit Agents in Python, Deepgram for speech, and Gemini as the LLM.

![One spoken turn, and the order's states from draft to ready](assets/order-flow.svg)

## The LLM decides, code keeps the order

The LLM never holds the order or does math. It understands what the caller wants and calls tools. The tools check every request against the menu and keep the order in code. Each tool returns a short sentence, and that sentence is all the LLM sees of the order.

| Tool | What it does |
| --- | --- |
| `add_item`, `update_item`, `remove_item` | Change the order. Each one rejects items that aren't on the menu, sizes or toppings that item doesn't have, sold-out dishes, and quantities over 20 |
| `get_order` | Returns every line and the total with tax. With `readback=True` it marks the order as read back |
| `submit_order` | Places the order, but only if it was read back and nothing changed since |
| `get_item_details` | Description and listed allergens |
| `flag_for_staff` | A note for the kitchen: an allergy, a special request, or "call this person back" |
| `end_call` | Says goodbye and hangs up |

The read-back rule lives in code, not in the prompt. An order starts as a draft, `get_order(readback=True)` moves it to read back, and any change sends it back to draft. So the LLM can't place an order the caller hasn't heard, even if it tries.

Prices and tax come from the menu file and are computed in cents. The LLM only repeats the numbers a tool gives it.

## Making it work by voice

A text chatbot gets a whole message when you press enter. On a call, the agent has to work out when you've finished talking.

- **Turn-taking.** Silero VAD notices when the caller stops talking. LiveKit's turn detector model then reads the transcript and decides if the sentence is finished. "Can I get a large…" makes it wait. "A large pepperoni" doesn't.
- **Interruptions.** If the caller talks over the agent, it stops talking and listens. The chat history keeps only the part of the reply the caller heard, so the LLM knows what they missed. The greeting, the order confirmation and the goodbye can't be interrupted.
- **Menu words.** All 27 dish names go to Deepgram as keyterms, so "gnocchi" and "'nduja" come out spelled right.
- **Silence and time.** After 8 seconds of quiet it asks "Are you still there?", and after 10 more it hangs up. Calls are capped at 5 minutes, with a warning at 4.

## Things that broke on real calls

Most of the rules came from listening to calls, not from planning.

- **"Negative 29.98."** Order lines used to end in `- $29.98`, and the voice read the dash as a minus sign. They use a comma now.
- **Silence instead of goodbye.** Gemini sometimes sent back nothing after calling `end_call`, so the call ended on an error. The goodbye is now written by code. It includes the order number only if the caller hasn't heard it yet; the first version said it twice.
- **Placing the order and hanging up in one turn.** In one call Gemini called `submit_order` and `end_call` together, and the caller never heard the order number. That call's history is now a test that replays it against the real model.
- **A failed save.** If the order can't be saved to the database, `submit_order` tells the LLM it did not go through. The LLM then apologises and offers a callback, so it never confirms an order the kitchen won't see.
- **The LLM going down.** If Gemini keeps failing, the agent apologises and hangs up. If the order was already placed, it confirms that instead.

## Allergies

The agent only states the allergens listed in the menu, and never says a dish is safe. When a caller asks, it flags the order for the kitchen, and for a serious allergy it offers a callback from staff. `get_item_details` always adds that the kitchen handles nuts, gluten and dairy, so allergens can't be guaranteed. That warning comes from code, so it doesn't depend on the prompt.

## Measuring it

Every call is saved with its transcript, tool calls, and timing for each turn. Those records are what the evals will be built from.

From the first calls on the hosted version:

| | Target | Now |
| --- | --- | --- |
| Reply time, p50 (caller stops talking → agent starts) | under 1.0 s | 1.8 s |
| Reply time, p95 | under 1.6 s | 2.8 s |

Most of the gap comes from tool calls. A turn that calls a tool makes two trips to the LLM: one to pick the tool, and one to write the reply. Cutting that is the next piece of work, followed by an eval suite with simulated callers.

## Running it

You need [uv](https://docs.astral.sh/uv/) and API keys for Google (Gemini) and Deepgram. Put them in a `.env` file:

```sh
GOOGLE_API_KEY=...
DEEPGRAM_API_KEY=...
```

Then:

```sh
uv sync
uv run python -m voice_ordering_agent.agent.agent console   # talk to it through your mic
uv run python -m voice_ordering_agent.agent.chat             # or type to it
uv run pytest
```

The hosted version runs the agent on LiveKit Cloud, with a small web page to call it from and a kitchen screen that shows the orders.

## Next

- Reply time under 1 second
- Evals: simulated callers, an accuracy score, and a results table
- A phone number
- Comparing it with a speech-to-speech model
