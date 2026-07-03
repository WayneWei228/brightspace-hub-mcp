# brightspace-hub-mcp

**Ask your AI assistant "what's due this week?" and get a real answer from
Learn.** An MCP server for University of Waterloo students (works with any D2L
Brightspace school) that gives Claude Code, Claude Desktop, Codex, or any MCP
client six fast, structured tools over your own course data:

| Tool | What it answers |
|------|-----------------|
| `get_deadlines` | Learn quizzes/assignments due in the next N days, plus recent Piazza posts mentioning deadlines |
| `get_announcements` | Latest course announcements across all your courses |
| `get_grades` | Crowdmark scores, status, and instructor feedback |
| `get_piazza_unread` | Unread post counts per Piazza course |
| `get_weekly_summary` | One digest: this week's deadlines + pending Crowdmark + unread instructor answers |
| `refresh_now` | Force a live re-fetch when you need up-to-the-minute data |

Everything runs **locally on your machine**: your cookies never leave your
computer, no passwords are ever stored, and results are cached (~60 min) so
answers come back in under a second.

## Prerequisites

1. **Python 3.10+**
2. **Session cookies** in `~/.brightspace-student-hub/` — produced by the
   companion login skill
   [brightspace-student-hub](https://github.com/WayneWei228/brightspace-student-hub),
   which walks you through a one-time Chrome setup and exports cookies for
   Learn (and optionally Crowdmark + Piazza). Install it first and complete a
   login; this MCP server is the fast read layer on top of those cookies.

## Install

```bash
git clone https://github.com/WayneWei228/brightspace-hub-mcp.git
cd brightspace-hub-mcp
python3 -m venv .venv
.venv/bin/pip install .
```

## Register the MCP server

**Claude Code:**

```bash
claude mcp add --scope user brightspace-hub -- \
  "$(pwd)/.venv/bin/brightspace-hub-mcp"
```

Then start a **new** session (running sessions don't pick up new MCP servers)
and ask things like:

- "What's due this week?"
- "Any new announcements in ECE 380?"
- "How did I do on my last Crowdmark assignment?"

**Codex** — add to `~/.codex/config.toml`:

```toml
[mcp_servers.brightspace-hub]
command = "/absolute/path/to/brightspace-hub-mcp/.venv/bin/brightspace-hub-mcp"
```

**Claude Desktop** — add the same command under `mcpServers` in
`claude_desktop_config.json`.

## Configuration

Read from `~/.brightspace-student-hub/config.json` (created by the companion
skill; override the directory with `BRIGHTSPACE_HUB_DIR`):

```json
{
  "base_url": "https://learn.uwaterloo.ca",
  "timezone": "America/Toronto",
  "term_filter": "Spring 2026",
  "integrations": { "crowdmark": true, "piazza": true }
}
```

Any Brightspace institution works — set `base_url` to your school's Learn URL.
`term_filter` keeps old courses out of results. Disabled integrations are
skipped gracefully, never fatal.

## When cookies expire

Tools return a structured payload instead of failing:

```json
{"error": "auth", "service": "learn", "hint": "... re-login and re-export cookies."}
```

Your AI assistant will tell you which service needs a fresh login; redo the
login flow in the companion skill and ask again.

## CLI (no AI needed)

```bash
.venv/bin/python -m hub_lib.cli deadlines --days 7
.venv/bin/python -m hub_lib.cli summary
.venv/bin/python -m hub_lib.cli refresh          # force live re-fetch of everything
```

Exit codes: `0` ok, `2` bad arguments, `3` auth failure.

## Telegram bot (personal)

Message your own data from your phone, anywhere. One-time setup:

```bash
.venv/bin/pip install '.[bot]'
```

1. Create a bot with [@BotFather](https://t.me/BotFather) → copy the token.
2. Pick an LLM provider (auto-detected):
   - **AWS Bedrock**: export `AWS_BEARER_TOKEN_BEDROCK=<your Bedrock API key>`
     (default model `global.anthropic.claude-sonnet-4-6`, region `us-east-1` —
     override with `"aws_region"` / `"model"` in the config below), or
   - **Anthropic API**: put an API key (console.anthropic.com) in
     `"anthropic_api_key"` or set `ANTHROPIC_API_KEY`
     (default model `claude-haiku-4-5`).
3. Write `~/.brightspace-student-hub/bot_config.json`:

```json
{
  "telegram_token": "123456:ABC...",
  "allowed_telegram_ids": []
}
```

4. Run `python3 -m hub_bot.telegram_bot`, send `/start` to your bot — it replies
   with your Telegram ID. Add it to `allowed_telegram_ids` and restart.

Then ask in natural language ("这周有什么 due", "how did I do on my last
assignment") — a tool-use loop answers from your cached data. Set `"provider"`
to `"bedrock"` or `"anthropic"` to pin instead of auto-detecting. `/deadlines
[days]` and `/summary` are zero-LLM fast paths. `daily_message_quota` (default
200) caps spend. Test without Telegram: `python3 -m hub_bot.chat "这周有什么 due"`.

To make it reachable 24/7, run it on any always-on machine (VPS, Raspberry
Pi) — long polling needs no public IP or domain.

## Development

```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest tests/    # 49 tests, fully offline
```

Note for Python 3.14: pip's editable install hook may not load from other
directories — if you register the MCP server against an editable install, add
`--env PYTHONPATH=/path/to/brightspace-hub-mcp` to the registration. A regular
`pip install .` needs no workaround.

## Library layout

```
hub_lib/
├── storage.py    # storage interface; FileStorage over ~/.brightspace-student-hub
├── learn.py      # Brightspace REST client (enrollments, quizzes, dropbox, news)
├── piazza.py     # Piazza RPC client (CSRF-Token handling)
├── crowdmark.py  # Crowdmark client + grade builder
├── tools.py      # the 6 tools — cache-first, freshness envelopes, typed AuthError
├── mcp_server.py # MCP layer (LLM-sized outputs: truncation + compact modes)
└── cli.py        # python -m hub_lib.cli
```

## License

MIT
