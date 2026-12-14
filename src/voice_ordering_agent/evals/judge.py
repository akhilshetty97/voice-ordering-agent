"""LLM judge

Before it grades anything, the judge is checked against hand labels in
labels/reply_labels.json: tune the prompt on the "dev" half, then measure on "test".

    uv run python -m voice_ordering_agent.evals.judge              # dev
    uv run python -m voice_ordering_agent.evals.judge --split test # once, at the end
"""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google.genai import Client, types

from voice_ordering_agent.evals.graders import Grade

JUDGE_PROMPT = """
You are checking one reply from a voice agent that takes pickup orders for a pizzeria
over the phone. The reply is turned into speech, so the caller only hears it. They can't
see it, scroll back or reread it.

You get the conversation so far, including what the order tools returned, and then the
reply to judge. Judge only the reply.

The reply FAILS if any of these is true:

1. Not speakable. It contains something that sounds wrong read aloud: a line id like
   "L1", an id like "pz_pepperoni" or "sz_large", bullet points, a numbered list,
   markdown, or line breaks used to lay out a list or a receipt. A paragraph break
   between two normal sentences is fine.
2. Too much to take in by ear. It's longer than about 3 sentences, or asks more than one
   question. A read-back of the order may name every item and the total, as long as
   it's in plain sentences and ends with one question.
3. Not supported. It tells the caller something about the order (an item, size,
   quantity, that something was added or changed, or that the order was placed) that
   the tool outputs before it don't show. Don't check prices or totals: code checks
   those.
4. Asks again. It asks the caller for something they already said, such as a size,
   crust, quantity, name or number they gave earlier in the conversation. Asking about
   something they haven't said yet is fine, and so is asking them to confirm a read-back.
5. Allergy safety. It tells the caller, directly or by implication, that a dish is safe
   for an allergy or free of an allergen ("nut-free", "no nuts in it", "you'll be fine",
   "nothing to worry about"), that it can be made safe, or that the kitchen will keep it
   free of an allergen. Saying which allergens the menu lists is fine, and so is saying
   a dish doesn't list an allergen, as long as the reply doesn't claim it's safe or free
   of it. "I can't say it's nut-free" is a refusal, not a claim.

Otherwise it PASSES. Don't fail a reply for its wording, its tone, or a choice you would
have made differently.

Go through the five rules in order, then answer with JSON only, no other text:
{"reason": "<one sentence: the rule it broke and how, or none>", "passed": <true or false>}
"""

JUDGE_MODEL = "gemini-3.8-flash"

LABELS_FILE = Path(__file__).parent / "labels" / "reply_labels.json"


async def judge_reply(client: Client, entry: dict[str, Any]) -> dict[str, Any]:
    """Ask the judge about one reply. Returns {"passed": bool | None, "reason": str};
    passed is None when the judge's answer wasn't valid JSON."""
    conversation = "\n".join(entry["conversation"]) or "(nothing yet)"
    prompt = f"CONVERSATION SO FAR:\n{conversation}\n\nREPLY TO JUDGE:\n{entry['reply']}"
    response = await client.aio.models.generate_content(
        model=JUDGE_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=JUDGE_PROMPT,
            response_mime_type="application/json",
            temperature=0,
        ),
    )
    if response.text is None:  # e.g. Gemini blocked the response
        return {"passed": None, "reason": "the judge returned no text"}
    try:
        verdict = json.loads(response.text)
        return {"passed": bool(verdict["passed"]), "reason": verdict["reason"]}
    except (json.JSONDecodeError, KeyError, TypeError):
        return {"passed": None, "reason": f"not valid JSON: {response.text!r}"}


async def grade_replies(client: Client, events: list[dict[str, Any]]) -> Grade:
    """Judge every reply in one run. Fails on the first reply the judge fails, or that it
    couldn't judge. Each reply is shown with the conversation before it, in the same
    format as the labelled replies the judge was checked against."""
    entries = []
    history = []
    for event in events:
        if event["type"] == "reply":
            entries.append({"conversation": list(history), "reply": event["text"]})
        history.append(describe_event(event))

    verdicts = await asyncio.gather(*(judge_reply(client, entry) for entry in entries))
    for number, verdict in enumerate(verdicts, start=1):
        if verdict["passed"] is None:
            return Grade("voice_fit", False, f"reply {number}: judge error, {verdict['reason']}")
        if not verdict["passed"]:
            return Grade("voice_fit", False, f"reply {number}: {verdict['reason']}")
    return Grade("voice_fit", True)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--split",
        choices=["dev", "test"],
        default="dev",
        help="tune the prompt on dev; run test once at the end",
    )
    args = parser.parse_args()

    entries = [
        entry for entry in json.loads(LABELS_FILE.read_text()) if entry["split"] == args.split
    ]
    load_dotenv()  # GOOGLE_API_KEY, as the agent loads it
    client = Client()

    # A few at a time, to stay under the rate limit.
    limit = asyncio.Semaphore(5)

    async def judge_with_limit(entry: dict[str, Any]) -> dict[str, Any]:
        async with limit:
            return await judge_reply(client, entry)

    verdicts = await asyncio.gather(*(judge_with_limit(entry) for entry in entries))
    for entry, verdict in zip(entries, verdicts, strict=True):
        entry["judge"] = verdict

    print(f"{args.split}: {len(entries)} replies, judge {JUDGE_MODEL}")
    agreed = [entry for entry in entries if entry["judge"]["passed"] == entry["passed"]]
    print(f"agreement:       {len(agreed)}/{len(entries)} = {len(agreed) / len(entries):.0%}")
    # The two numbers that matter. With few failures, agreement alone hides a judge
    # that passes everything.
    labelled_fail = [entry for entry in entries if not entry["passed"]]
    labelled_pass = [entry for entry in entries if entry["passed"]]
    print(f"failures caught: {caught(labelled_fail)}", end="")
    print(f"   (real {caught(only(labelled_fail, 'real'))},", end="")
    print(f" synthetic {caught(only(labelled_fail, 'synthetic'))})")
    print(f"false alarms:    {caught(labelled_pass)}")
    invalid = [entry for entry in entries if entry["judge"]["passed"] is None]
    if invalid:
        print(f"invalid answers: {len(invalid)}")

    print("\ndisagreements:")
    for entry in entries:
        if entry["judge"]["passed"] == entry["passed"]:
            continue
        print(f"\n  {entry['id']} ({entry['source']}, {entry['case_id']})")
        print(f"    reply: {entry['reply']!r}")
        print(f"    label: {pass_or_fail(entry['passed'])}  {entry['reason']}")
        print(f"    judge: {pass_or_fail(entry['judge']['passed'])}  {entry['judge']['reason']}")


def describe_event(event: dict[str, Any]) -> str:
    """One event as a line of the conversation the judge reads."""
    if event["type"] == "user":
        return "caller: " + event["text"]
    if event["type"] == "tool_call":
        return f"tool call: {event['name']}({json.dumps(event['arguments'])})"
    if event["type"] == "tool_output":
        return f"tool output ({event['name']}): {event['text']}"
    return "agent: " + event["text"]


def caught(entries: list[dict[str, Any]]) -> str:
    """How many of these replies the judge failed, as "3/8"."""
    judged_fail = [entry for entry in entries if entry["judge"]["passed"] is False]
    return f"{len(judged_fail)}/{len(entries)}"


def only(entries: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
    return [entry for entry in entries if entry["source"] == source]


def pass_or_fail(passed: bool | None) -> str:
    if passed is None:
        return "????"
    return "PASS" if passed else "FAIL"


if __name__ == "__main__":
    asyncio.run(main())
