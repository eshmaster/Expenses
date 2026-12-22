# Expenses

[![CI](https://github.com/eshmaster/Expenses/actions/workflows/ci.yml/badge.svg)](https://github.com/eshmaster/Expenses/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Stack](https://img.shields.io/badge/stack-FastAPI%20%C2%B7%20React%20%C2%B7%20SQLCipher-16a34a)

A **single-user, self-hosted** web app that connects to your Gmail (read-only), reads card-payment
receipts and bank transaction alerts, extracts merchant + amount + date + currency, categorizes each
transaction, and shows dashboards, budgets, and spending anomalies.

This is also a **security-portfolio project**: encryption at rest, PII redaction before any LLM call,
read-only OAuth scope, and an audit log are first-class features. The app only *reads and analyzes* —
it never moves money.

**Views:** Overview (month total, trend, categories, things worth a look), Transactions, Review,
Plan (budgets and subscriptions), Settings (Gmail, exports, activity log, delete everything).
See `CLAUDE.md` for the spec and `THREAT_MODEL.md` for the STRIDE analysis.

---

## Stack
React + Vite + Tailwind · FastAPI · SQLite + **SQLCipher** (encrypted at rest) · SQLAlchemy ·
Google OAuth (`gmail.readonly`) · Anthropic/OpenAI for LLM parsing · Docker + docker-compose · Inter.

---

## Prerequisites
- **Docker Desktop** (the supported run target). Install from
  <https://www.docker.com/products/docker-desktop/>, then launch it once and wait for the whale icon to
  say "Docker Desktop is running." Verify in a terminal:
  ```bash
  docker --version
  docker compose version
  ```

You do **not** need Python or Node installed locally — everything runs in containers.

---

## Setup

### 1. Create your `.env`
Copy the example and fill in real values. **Never commit `.env`.**
```bash
cp .env.example .env
```

Generate the two encryption secrets (run these once and paste the output into `.env`):
```bash
# DB_ENCRYPTION_KEY — encrypts the whole SQLCipher database at rest
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(48))"

# TOKEN_ENCRYPTION_KEY — Fernet key, used to encrypt OAuth tokens 
docker run --rm python:3.12-slim sh -c "pip install -q cryptography && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
```
> ⚠️ If you lose `DB_ENCRYPTION_KEY`, the database **cannot be decrypted** — there is no recovery.
> Google OAuth and LLM keys are not needed to start the app; placeholders are fine for now.

### 2. Run
```bash
docker compose up --build
```
- Frontend: <http://localhost:5173>
- API root: <http://localhost:8000>
- API docs (Swagger): <http://localhost:8000/docs>
- Health JSON: <http://localhost:8000/api/health>

### 3. Check the database is encrypted
`GET /api/health` should return `"encrypted": true` and a `cipher_version`. If not, stop and check
`DB_ENCRYPTION_KEY`.

### 4. Connect Gmail
Open **Settings**, connect Gmail, pick how far back to read and sync. While the Google OAuth app is in
"Testing", Google ends the sign-in after 7 days and you have to reconnect.

---

## How emails become transactions
1. Known senders (Grab, Google Play, BCA, Maybank, Steam, Stripe, 2C2P...) have a template in
   `parsing/bank_rules.py`. It runs locally. Gmail's Promotions tab is skipped; other marketing, failed payments and wallet statements are ignored.
2. Anything unrecognised can go to an LLM, with personal details removed first. Its amount must appear in the email.
3. A bank alert and the shop's receipt for the same purchase are linked and counted once.
4. Uncertain results wait in **Review**. Category corrections are remembered per merchant.

## Tests
```bash
docker compose exec backend python -m unittest discover -s tests -t .
```
`.claude/skills/run-expenses/` starts a separate copy with fake data and clicks through the whole UI.

---

## Security notes (see `CLAUDE.md §2, §8` and `THREAT_MODEL.md`)
- Secrets live only in `.env` (gitignored). `.env.example` holds placeholders.
- The **whole database** is encrypted with SQLCipher; the app refuses to start with an empty key
  rather than silently creating an unencrypted DB (see `backend/app/db.py`).
- Gmail scope is **read-only** (`gmail.readonly`) and OAuth tokens are Fernet-encrypted at rest.
- **PII is redacted before any LLM call** (`backend/app/services/parsing/redact.py`): names, addresses,
  card and phone numbers, email addresses and links, in the subject as well as the body. Set
  `USER_FULL_NAME` in `.env` so your name is always caught. Raw email bodies are never stored — parsed at fetch time and discarded.
- **Audit log** of every mutating action (`GET /api/audit`); **`POST /api/data/delete`** wipes all
  data (send `{"confirm":"DELETE"}`) — both surfaced in the UI's Settings view.
- CI (`.github/workflows/ci.yml`) runs the tests, **gitleaks** (secret scan), **pip-audit** and **npm audit**.
- The encrypted DB file lives in `./data/` (gitignored).

---

## Project layout
```
Expenses/
├── CLAUDE.md            # full build spec + phase plan (read each session)
├── docker-compose.yml
├── .env.example         # copy to .env and fill in
├── backend/
│   ├── app/
│   │   ├── api/                # REST endpoints
│   │   ├── services/           # sync, dashboard, budgets, anomalies, FX
│   │   │   ├── ledger.py       # the one definition of what counts as spending
│   │   │   └── parsing/        # templates, money, merchant names, PII redaction
│   │   ├── db.py               # SQLCipher engine; refuses to start without a key
│   │   └── migrations.py
│   └── tests/
└── frontend/src/               # App.tsx + one component per view
```
