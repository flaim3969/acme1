# AI Usage Documentation

> Fill in the sections marked **TODO** before submitting. The assignment requires the
> complete prompt list and chat history, and that you can explain every line of this code.

## Tools and models

- Tool: Claude (Anthropic), chat interface (claude.ai) with file and shell tools
- Model: Claude Sonnet 5.5 (`claude-sonnet-5-5`)
- Configuration: default settings, no custom system prompt or custom instructions

## What the AI was used for

- Generating the first version of the project from the assignment brief: `db.py`, `models.py`,
  `schemas.py`, `auth.py`, `services.py`, `main.py`, the pytest suite, `requirements.txt` and this README.
- Reworking it to the full brief: async SQLAlchemy, public event viewing, title/date filtering,
  docstrings and comments.
- Building the local git history (branches and commits).
- Running the test suite to verify the result.

## Prompts

The prompts were the assignment brief pasted in several parts (project scenario and
technical requirements, mandatory features, then bonus features / Git / submission rules).
Claude then built the project from them.

**TODO:** paste every other prompt you sent, in order.

## Chat history

**TODO:** export the complete conversation (Settings → export data, or copy it) and add it
to this repository, e.g. `docs/ai-chat-history.md`.

## What I changed or verified myself

**TODO:** list what you reviewed, modified or tested yourself, and be ready to explain
every module in the demo video (for example: why the event row is locked during
registration, how the JWT is validated, why `expire_on_commit=False` is used).
