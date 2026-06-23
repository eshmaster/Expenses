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

> Build status: **Phases 1–7 complete.** Gmail OAuth + fetch, rule-based + LLM-fallback parsing
> (PII-redacted), dashboard/charts, learn-from-corrections categorization, anomaly detection, budgets,
> recurring-subscription detection, audit log, `/data/delete`, and CI. See `CLAUDE.md` for the full
> spec/phase plan and `THREAT_MODEL.md` for the STRIDE analysis.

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

# TOKEN_ENCRYPTION_KEY — Fernet key, used to encrypt OAuth tokens (Phase 2+)
docker run --rm python:3.12-slim sh -c "pip install -q cryptography && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
```
> ⚠️ If you lose `DB_ENCRYPTION_KEY`, the database **cannot be decrypted** — there is no recovery.
> Google OAuth and LLM keys are not needed until Phase 2 / Phase 5; placeholders are fine for now.

### 2. Run
```bash
docker compose up --build
```
- Frontend: <http://localhost:5173>
- API root: <http://localhost:8000>
- API docs (Swagger): <http://localhost:8000/docs>
- Health JSON: <http://localhost:8000/api/health>

### 3. Verify Phase 1
The frontend "System status" card should show **API: ok**, **Database: connected**, and
**Encryption at rest: SQLCipher 4.x**. Equivalently, `GET /api/health` returns:
```json
{
  "status": "ok",
  "app": "Expenses",
  "database": { "ok": true, "encrypted": true, "cipher_version": "4.x.x ..." }
}
```
If `encrypted` is `false` or the cipher version is empty, the DB is **not** actually encrypted — stop
and check `DB_ENCRYPTION_KEY`.

---

## Security notes (see `CLAUDE.md §2, §8` and `THREAT_MODEL.md`)
- Secrets live only in `.env` (gitignored). `.env.example` holds placeholders.
- The **whole database** is encrypted with SQLCipher; the app refuses to start with an empty key
  rather than silently creating an unencrypted DB (see `backend/app/db.py`).
- Gmail scope is **read-only** (`gmail.readonly`) and OAuth tokens are Fernet-encrypted at rest.
- **PII is redacted before any LLM call** (`backend/app/services/parsing/redact.py`); raw email bodies
  are never stored — parsed at fetch time and discarded.
- **Audit log** of every mutating action (`GET /api/audit`); **`POST /api/data/delete`** wipes all
  data (send `{"confirm":"DELETE"}`) — both surfaced in the UI's Security panel.
- CI (`.github/workflows/ci.yml`) runs **gitleaks** (secret scan), **pip-audit**, and **npm audit**.
- The encrypted DB file lives in `./data/` (gitignored).

---

## Project layout
```
Expenses/
├── CLAUDE.md            # full build spec + phase plan (read each session)
├── docker-compose.yml
├── .env.example         # copy to .env and fill in
├── backend/             # FastAPI + SQLAlchemy + SQLCipher
│   └── app/
│       ├── main.py      # app entrypoint, startup encryption check
│       ├── config.py    # env-driven settings (no hardcoded secrets)
│       ├── db.py        # SQLCipher engine + PRAGMA key + verify_encryption()
│       └── api/health.py
└── frontend/            # React + Vite + Tailwind (light fintech theme)
    └── src/App.tsx      # System-status card (hits /api/health)
```
