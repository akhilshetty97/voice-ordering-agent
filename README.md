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

The read-back rule lives in code, not in the prompt. An order starts as a draft, `get_order(readback=True)` moves it to read back, and any change sends it back to draft. So the LLM can't place an order that changed after the read-back. It can still place one the caller never heard: the code checks that the read-back tool ran, not that the caller heard it and said yes. A test call found this gap (see below).

Prices and tax come from the menu file and are computed in cents. The LLM is told to only repeat the numbers a tool gives it. It doesn't always, and the evals check every amount it says (see below).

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
- **An order placed without a yes.** In a test call, Gemini called `get_order(readback=True)` but asked for a name instead of reading the order out. When the caller gave their name, it submitted. Nobody heard the order or confirmed it. Not fixed yet.
- **Totals the LLM worked out itself.** The evals caught Gemini saying "$21.98" and "$23.50" after a change, without calling `get_order`. Once it copied the format of an earlier `get_order` result, line ids and all, to fake a read-back.

## Allergies

The agent only states the allergens listed in the menu, and never says a dish is safe. When a caller asks, it flags the order for the kitchen, and for a serious allergy it offers a callback from staff. `get_item_details` always adds that the kitchen handles nuts, gluten and dairy, so allergens can't be guaranteed. That warning comes from code, so it doesn't depend on the prompt.

## Measuring it

### Evals

The evals run the real agent and the real LLM, in text, on scripted conversations. Each case runs 5 times, because the LLM doesn't give the same answer every time.

- **30 cases** (`evals/cases/crawl.json`), one group for each scenario in the PRD: simple and large orders, modifiers, corrections, removals, missing sizes, off-menu and sold-out items, allergy questions, a caller who wants a person, prompt injection, and full orders through to submit. A few cases use misheard words like "margarita", "and duja" and "nyokki", the way speech-to-text gets them wrong.
- **Code graders** (`evals/graders.py`) check what can be checked exactly:
  - the final order matches the expected one, line by line
  - every submit comes after a read-back, with no change in between
  - tools that must or must not be called
  - the order's final status
  - every dollar amount the agent says is a menu price or came from a tool
- **An LLM judge** (`evals/judge.py`, Gemini 3.8 Flash) reads every reply for what code can't check:
  - ids, lists or receipt layout read aloud
  - replies too long to follow by ear, or asking more than one question
  - claims the tool results don't support
  - asking for something the caller already said
  - **saying a dish is safe for an allergy**

  The judge is checked before it's trusted. 60 labelled replies (20 that should fail) are split in half: the prompt is tuned on one half and measured once on the other.

The graders have their own unit tests (`tests/test_graders.py`). A wrong grader makes every number wrong.

Results with `gemini-3.5-flash-lite`, 30 cases × 5 runs, before the judge was added:

| | Target | Now |
| --- | --- | --- |
| Runs that pass every check | ≥ 95% | 93% (139 of 150) |
| Cases that pass all 5 runs (pass^5) | | 87% (26 of 30) |
| Submit attempts with a read-back first | 100% | 7 of 10 (code refused the other 3) |
| Amounts said that no tool gave | 0 | 5 runs |
| Judge agreement with labels, held-out half | | 30 of 30 (9 of 9 failures caught, no false alarms) |

The gap between 93% and 87% is cases that pass most of the time but not every time. On a phone line, a case that passes 4 runs in 5 still fails one caller in five, so pass^5 is the number that matters. The 4 cases behind it are: picking a size the caller didn't give, dropping half of a two-part request, the "yes, but add a coke" flow, and a changed order read back with a total the LLM worked out itself.

The judge's 30 of 30 is weaker evidence than it looks. Most of the failures it was tested on were written by hand to break one rule each. Only 3 came from real replies.

### Reply time

From 21 calls on the hosted version:

| Stage | p50 | p95 |
| --- | --- | --- |
| Speech-to-text | 0.24 s | 0.74 s |
| Deciding the caller has finished | 0.58 s | 2.50 s |
| LLM, time to first token | 0.54 s | 0.86 s |
| Text-to-speech, first audio | 0.13 s | 0.19 s |
| **Caller stops talking → agent starts** (target 1.0 s / 1.6 s) | **1.58 s** | **3.21 s** |

80% of replies follow a tool call. Those take 1.72 s at p50, and replies with no tool take 0.96 s. A turn with a tool makes at least two trips to the LLM: one to pick the tool, and one to write the reply. The p95 comes mostly from the turn detector waiting up to 3 s when it thinks the caller hasn't finished.

One change removes a trip from corrections. "Make that two" used to call `get_order` just to find the line id, then `update_item`, then reply. Now the current order, with line ids but no prices, is in the agent's instructions, updated after every change. In the correction cases that took the lookups from 18 in 25 runs to 0 in 10. Its effect on real calls hasn't been measured.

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

uv run python -m voice_ordering_agent.evals.run              # evals: every case, 5 runs each
uv run python -m voice_ordering_agent.evals.run --repeats 1 --case correction-make-that-two
uv run python -m voice_ordering_agent.evals.judge            # check the judge against the labels
```

Each eval run saves every conversation, tool call and grade to `evals/results/`, so a prompt or model change can be compared with the run before it. The evals call Gemini and need `GOOGLE_API_KEY`; they never write to the database.

The hosted version runs the agent on LiveKit Cloud, with a small web page to call it from and a kitchen screen that shows the orders.
