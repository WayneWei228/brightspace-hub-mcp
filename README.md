# brightspace-hub-cloud

Cloud Phase 1 of the [Brightspace Student Hub](https://github.com/WayneWei228/brightspace-student-hub)
multi-user service: **`hub_lib`**, a multi-tenant Python library exposing 6 tool
functions over Learn (Brightspace), Piazza, and Crowdmark. This is the layer the
Telegram bot + LLM agent (Phase 2) will call.

Design: `../docs/superpowers/specs/2026-07-03-cloud-multiuser-design.md`
Plan: `../docs/superpowers/plans/2026-07-03-hub-lib-tools.md`

## Layout

```
hub_lib/
├── errors.py     # HubError / AuthError (replaces exit-code-3 contract)
├── storage.py    # Storage duck-type; FileStorage (~/.brightspace-student-hub)
├── timeutil.py   # timezone helpers
├── learn.py      # LearnClient (enrollments, quizzes, dropbox, news)
├── piazza.py     # PiazzaClient (CSRF-Token handling, feeds, networks)
├── crowdmark.py  # CrowdmarkClient + build_grades
├── tools.py      # the 6 tools, cache-first with freshness envelopes
└── cli.py        # python3 -m hub_lib.cli <command>
```

Every tool returns `{"data", "fetched_at", "age_minutes", "from_cache"}`.
Cookies come from the storage backend (exported by the local skill's login
flow); no passwords are ever stored.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'   # or just: pip install requests pytest
.venv/bin/python -m pytest tests/  # no network needed
```

## CLI

Uses the local skill's state dir (`$BRIGHTSPACE_HUB_DIR` or
`~/.brightspace-student-hub`) by default:

```bash
python3 -m hub_lib.cli deadlines --days 7
python3 -m hub_lib.cli announcements
python3 -m hub_lib.cli grades
python3 -m hub_lib.cli piazza-unread
python3 -m hub_lib.cli summary
python3 -m hub_lib.cli refresh [all|learn|piazza|crowdmark]
python3 -m hub_lib.cli --max-age 0 deadlines   # bypass cache
```

Exit codes: `0` ok, `2` bad args, `3` auth failure (refresh cookies via the
local skill's login flow and retry).

## MCP server (let an AI call the tools)

```bash
.venv/bin/pip install mcp
claude mcp add --scope user brightspace-hub \
  --env PYTHONPATH="$(pwd)" -- \
  "$(pwd)/.venv/bin/python" -m hub_lib.mcp_server
```

`--scope user` makes the server available in every project (local scope only
covers sessions started inside this directory). `--env PYTHONPATH` is required
because on Python 3.14 pip's editable install (.pth import hook) is not
executed, so `hub_lib` is otherwise only importable from this directory.
Restart the Claude Code session after registering — running sessions do not
pick up new MCP servers.

Then in a new Claude Code session ask e.g. "这周有什么 due" and the model calls
`get_deadlines` / `get_weekly_summary` etc. Announcements are truncated to
`limit` rows and grades default to compact mode so tool results stay
LLM-sized. Auth failures return a structured `{"error": "auth", ...}` payload
telling the model the user must re-login via the local skill.
