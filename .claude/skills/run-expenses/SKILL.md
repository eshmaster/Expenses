---
name: run-expenses
description: Build, run, start, test, smoke-test, screenshot and drive the Expenses app (FastAPI + React dashboard). Use when asked to run Expenses, check a change in the real app, click through its UI, take a screenshot, or call its backend code directly.
---

Expenses is a FastAPI + SQLCipher backend and a Vite/React dashboard, both in
Docker. Drive it with `.claude/skills/run-expenses/driver.mjs`, which starts an
**isolated stack with fake data** and controls it through headless Chrome.

Run everything from the repo root, in Git Bash.

**Do not drive the user's own stack** (`docker compose up`, ports 5173/8000).
It holds their real finances and Gmail token, and "Sync now" / "Parse receipts
with AI" there use their Gmail and paid OpenAI key. The driver's stack (ports
15173/18000) never reads `.env` or `./data`.

## Prerequisites

- Docker running. On Windows, if `docker info` fails, start Docker Desktop:

```bash
"/c/Program Files/Docker/Docker/Docker Desktop.exe" >/dev/null 2>&1 &
timeout 170 bash -c 'until docker info >/dev/null 2>&1; do sleep 2; done'
```

- Node 22+ (built-in `WebSocket`) and Chrome or Edge. No npm install needed.
  Set `CHROME=/path/to/browser` if it isn't found. Only verified on Windows 11.

## Run (agent path)

```bash
node .claude/skills/run-expenses/driver.mjs up      # build, start, seed (~25s once base images are cached)
node .claude/skills/run-expenses/driver.mjs smoke   # reseed, then a full UI flow (~15s)
```

`smoke` renders every card, adds a transaction, corrects its category, checks
the correction is learned, deletes a row, checks the API and both exports, and
fails on any browser error. It is the only automated test: the repo has no
test suite.

For your own flow, pipe commands to `run`:

```bash
node .claude/skills/run-expenses/driver.mjs run <<'EOS'
nav
click + Set budget
select css=form select => Travel
fill css=input[placeholder="Monthly limit (MYR)"] => 400
click Save
wait / 400.00
ss budget
errors
EOS
```

Screenshots are full-page PNGs in `<os tmpdir>/expenses-drive/` (override with
`SHOTS`); the path is printed. **Open them.** A failed command exits 1 and saves
`failure.png`.

| command | what it does |
|---|---|
| `nav [path]` | load the page, wait for the dashboard |
| `wait T` / `gone T` | wait up to 15s for T to appear / disappear |
| `click T` | real mouse click |
| `fill T => value` | replace an input's text |
| `select T => Option label` | choose a `<select>` option |
| `expect JS` | wait until a JS expression is truthy |
| `ss [name]` | screenshot; fails if a chart is blank |
| `text [T]` / `eval JS` | print text / a JS result |
| `errors` | fail on console errors, exceptions or HTTP 4xx/5xx |

T is visible text (case-sensitive, as rendered) or `css=<selector>`.

Source is bind-mounted, so edits hot-reload; rerun `up` only after changing
`requirements.txt`, `package.json` or the lockfile. `seed` resets the data.

```bash
node .claude/skills/run-expenses/driver.mjs logs
node .claude/skills/run-expenses/driver.mjs down    # also deletes the throwaway DB
```

## Direct invocation

Most parser/service changes don't need the UI. `py` runs stdin inside the drive
backend (the host has no backend dependencies):

```bash
node .claude/skills/run-expenses/driver.mjs py <<'EOS'
from app.services.parsing.bank_rules import parse_transaction_email
print(parse_transaction_email("no-reply@grab.com", "E-Receipt",
      "Subtotal RM18.00 Fee RM1.00 Total RM19.00 on 21/06/2026"))
EOS
```

Type-check the frontend:

```bash
docker exec expenses-drive-frontend-1 npx tsc --noEmit
```

## Not covered

Gmail sync and the LLM parser need the user's credentials, so the drive stack
shows "Connect Gmail". Test their logic through `py` instead.

## Gotchas

- **`py_compile` passing means little here.** A Pydantic annotation error once
  compiled fine and stopped the server from starting. Use `up` or `smoke`.
- **Schema changes need `app/migrations.py`.** `create_all` never alters
  existing tables and the drive DB is always new, so `smoke` can pass while the
  user's existing database breaks.
- **UPPERCASE labels**: KPI titles are uppercased by CSS, and `wait` matches
  rendered text (`SPENT THIS MONTH`, not `Spent this month`).
- **`frontend/Dockerfile` ignores the lockfile**, and its `npm install` once took
  7 minutes. `compose.yml` here uses `npm ci` instead.
- **Seeding makes one real FX lookup** (USD date rate, frankfurter.app). Offline,
  the dashboard says that charge couldn't be converted; nothing else changes.

## Troubleshooting

- **`failed to connect to the docker API ... dockerDesktopLinuxEngine`**: Docker
  Desktop isn't running; see Prerequisites.
- **`timed out ... stack healthy`**: usually a backend import error. Run `logs`.
