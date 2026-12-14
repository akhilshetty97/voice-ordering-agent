"""Run the crawl eval cases against the real LLM, in text, and print a report.

uv run python -m voice_ordering_agent.evals.run              # every case, 5 times each
uv run python -m voice_ordering_agent.evals.run --repeats 1  # quick check
"""

import argparse
import asyncio
import json
import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from google.genai import Client
from livekit.agents import AgentSession

from voice_ordering_agent.agent.agent import LLM_MODEL, OrderAgent, make_llm
from voice_ordering_agent.core.menu import Menu
from voice_ordering_agent.core.order import Order
from voice_ordering_agent.evals import graders, judge

CASES_FILE = Path(__file__).parent / "cases" / "crawl.json"
RESULTS_DIR = Path(__file__).parent / "results"


async def run_case(case: dict[str, Any]) -> dict[str, Any]:
    """Send the case's turns to a fresh agent, one at a time, like the text chat does.
    Returns what happened: the final order, every tool call, the agent's replies, and
    `events`: the whole conversation in order, including what each tool returned."""
    order = Order()
    tool_calls = []
    replies = []
    events = []
    async with make_llm() as llm, AgentSession(llm=llm) as session:
        await session.start(OrderAgent(Menu.load(), order))
        for user_text in case["turns"]:
            events.append({"type": "user", "text": user_text})
            result = await session.run(user_input=user_text)
            for event in result.events:
                item = event.item
                if item.type == "function_call":
                    tool_call = {"name": item.name, "arguments": json.loads(item.arguments)}
                    tool_calls.append(tool_call)
                    events.append({"type": "tool_call", **tool_call})
                elif item.type == "function_call_output":
                    events.append({"type": "tool_output", "name": item.name, "text": item.output})
                elif item.type == "message" and item.role == "assistant":
                    replies.append(item.text_content)
                    events.append({"type": "reply", "text": item.text_content})
    return {"order": order, "tool_calls": tool_calls, "replies": replies, "events": events}


async def grade_run(
    case: dict[str, Any], run: dict[str, Any], judge_client: Client
) -> list[graders.Grade]:
    """Every grader that applies to this case, on one run."""
    grades = [
        graders.grade_final_order(case["expected_lines"], run["order"]),
        graders.grade_readback_before_submit(run["tool_calls"]),
        graders.grade_forbidden_tools(run["tool_calls"], case.get("must_not_call", [])),
        graders.grade_spoken_amounts(run["events"], Menu.load()),
    ]
    # Optional checks, only for the cases that ask for them.
    if "must_call" in case:
        grades.append(graders.grade_required_tools(run["tool_calls"], case["must_call"]))
    if "expected_status" in case:
        grades.append(graders.grade_order_status(case["expected_status"], run["order"]))
    # The LLM judge: is every reply fit to be spoken? (checked against labels in judge.py)
    grades.append(await judge.grade_replies(judge_client, run["events"]))
    return grades


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--case", help="run only the case with this id")
    args = parser.parse_args()

    # Importing the agent loaded .env, which points at the real database. An eval that
    # submits must never put a fake order on the kitchen screen.
    os.environ.pop("DATABASE_URL", None)

    cases = json.loads(CASES_FILE.read_text())
    if args.case:
        cases = [case for case in cases if case["id"] == args.case]
    judge_client = Client()

    # Cases run one after another. In parallel they'd finish sooner but could hit
    # Gemini's rate limits.
    started_at = datetime.now()
    passed_runs = 0
    cases_passed_every_time = 0
    case_results = []
    for case in cases:
        case_passes = 0
        failures = []
        saved_runs = []
        for repeat in range(args.repeats):
            run = await run_case(case)
            grades = await grade_run(case, run, judge_client)
            # A run passes only when every grader passed it.
            run_passed = all(grade.passed for grade in grades)
            if run_passed:
                case_passes += 1
            for grade in grades:
                if not grade.passed:
                    failures.append(f"    run {repeat + 1}, {grade.grader}: {grade.reason}")
            saved_runs.append(
                {
                    "passed": run_passed,
                    "grades": [asdict(grade) for grade in grades],
                    "tool_calls": run["tool_calls"],
                    "replies": run["replies"],
                    "events": run["events"],
                    "order": run["order"].model_dump(),
                }
            )
        case_results.append({"id": case["id"], "passes": case_passes, "runs": saved_runs})

        print(f"{case['id']:<35} {case_passes}/{args.repeats}")
        for failure in failures:
            print(failure)
        passed_runs += case_passes
        if case_passes == args.repeats:
            cases_passed_every_time += 1

    # pass rate: how often a single run passes.
    # pass^k: how many cases pass every time, which is what a caller relies on.
    total_runs = len(cases) * args.repeats
    print()
    print(f"pass rate: {passed_runs}/{total_runs} = {passed_runs / total_runs:.0%}")
    print(
        f"pass^{args.repeats}:    {cases_passed_every_time}/{len(cases)} = "
        f"{cases_passed_every_time / len(cases):.0%}"
    )

    # Everything from this run, so a prompt or model change can be compared with it.
    results = {
        "started_at": started_at.isoformat(timespec="seconds"),
        "model": LLM_MODEL,
        "repeats": args.repeats,
        "pass_rate": passed_runs / total_runs,
        "pass_all_repeats": cases_passed_every_time / len(cases),
        "cases": case_results,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    results_file = RESULTS_DIR / f"{started_at:%Y-%m-%d_%H-%M-%S}_{LLM_MODEL}.json"
    results_file.write_text(json.dumps(results, indent=2))
    print(f"\nsaved to {results_file}")


if __name__ == "__main__":
    asyncio.run(main())
