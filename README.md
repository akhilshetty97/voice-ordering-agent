# Voice Ordering Agent

A voice agent that takes phone and browser orders for **Forno Lupo**, a fictional wood-fired pizzeria. Confirmed orders go to a live kitchen screen, and a published eval suite measures accuracy and latency.

Status: M0 (scaffolding) complete. See the milestones doc for the build plan.

## Layout

| Path | What's there |
| --- | --- |
| `data/menu.json` | The menu: items, sizes, modifier groups, aliases, allergens |
| `src/voice_ordering_agent/core/` | Menu, order state and tools. No LiveKit or LLM imports |
| `src/voice_ordering_agent/agent/` | LiveKit Agents adapter (M4) |
| `src/voice_ordering_agent/evals/` | Eval cases, graders and reports (M2, M6) |
| `backend/` | Token and orders Lambdas with DynamoDB (M3) |
| `web/` | Caller page and kitchen screen (M3, M4) |
| `tests/` | pytest suite |

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.13.

```sh
uv sync                  # install dependencies
uv run pytest            # run tests
uv run ruff check .      # lint
uv run ruff format .     # format
```

CI runs lint, format check and tests on every push.
