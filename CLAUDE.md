# Build Spec — Expenses

**App name: Expenses** — a Gmail-connected personal finance tracker. Use "Expenses" as the project
name throughout (page title, app header, repo name, Docker service names, etc.).

> Build in the phases listed at the bottom — do **not** build everything in one shot. Confirm each
> phase works before moving on.

---

## 1. What we're building
A **single-user, self-hosted** web app that helps me track and plan my personal spending. It connects
to my Gmail (read-only), automatically reads card-payment receipts and bank transaction alerts,
extracts **merchant + amount + date + currency**, categorizes each transaction, and shows me
dashboards, budgets, and spending anomalies.

This is a personal tool **and** a security-portfolio project, so security and privacy engineering are
first-class requirements, not afterthoughts. When there is a tension between "quick" and "secure,"
choose secure and leave a code comment explaining why.

**Not in scope:** multi-user accounts, public deployment, payment processing, or anything that moves
money. This app only *reads and analyzes* — it never initiates transactions.

---

## 2. Hard constraints (do not violate)
1. **No hardcoded secrets, ever.** All keys, OAuth client secrets, and tokens come from a `.env` file.
   `.env.example` (placeholders) and a real `.gitignore` exclude `.env`, the database file, and token
   caches **from the very first commit**.
2. **Gmail scope is read-only.** Use `https://www.googleapis.com/auth/gmail.readonly` and nothing
   broader. Never request send/modify/delete scopes.
3. **PII redaction before any LLM call.** Redact/mask card digits, addresses, phone numbers, full
   names *before* sending anything to a third-party LLM API.
4. **Encryption at rest.** The local database is encrypted (SQLCipher). OAuth tokens are encrypted
   too. The encryption key comes from `.env`, never committed.
5. **Don't store raw email bodies long-term.** Parse, extract the structured fields, then discard the
   raw body. Keep only what the app needs to display and reconcile transactions.
6. **Ask before adding any new external dependency or service** beyond the locked stack.

---

## 3. Tech stack (locked)
| Layer        | Choice                                              |
|--------------|-----------------------------------------------------|
| Frontend     | React + Vite + Tailwind CSS                         |
| Charts       | bklit UI (shadcn-based chart components)            |
| Backend      | Python + FastAPI                                    |
| Database     | SQLite with **SQLCipher** (encrypted)               |
| ORM          | SQLAlchemy                                          |
| Auth (Gmail) | Google OAuth 2.0, `gmail.readonly` scope            |
| LLM parsing  | Anthropic or OpenAI API (configurable via `.env`)   |
| Packaging    | Docker + docker-compose                             |
| Font         | Inter                                               |

Keep dependencies minimal. Prefer the standard, well-documented option over the clever one.

---

## 4. Design direction — light "fintech" look
Reference: **Wise** (clean, light, friendly, dashboard-oriented). Optionally lean toward **Coinbase**
blue for a more institutional feel.
- Light theme. White / very-light-grey canvas; content on clean white cards.
- Soft shadows, rounded corners (~12–16px). Generous whitespace.
- One accent color (Wise-style green *or* fintech blue) for primary actions and positive/incoming amounts.
- Red / green only for money direction (outgoing vs incoming), used sparingly.
- **Inter** font. **Tabular (monospaced) figures** for all amounts so columns align.
- Theme bklit charts to match: accent + soft neutrals on light background. No default saturated palette.

If a `DESIGN.md` (Wise tokens) is placed in the repo, follow it for exact colors, spacing, typography.

---

## 5. Core architecture
```
React (Vite) ──HTTP──> FastAPI ──> SQLAlchemy ──> SQLite/SQLCipher (encrypted)
                          │
                          ├── Google OAuth (gmail.readonly)
                          ├── Gmail fetch  ──> Parser (rules first, LLM fallback)
                          │                       └── PII redaction before LLM
                          └── Anomaly / categorization engine
```
- Backend exposes a clean REST API; FastAPI docs (`/docs`) left enabled for local use.
- Frontend is a dashboard SPA. No SSR.
- Everything runs locally via `docker-compose up`. Document setup in `README.md`.

---

## 6. The hard part — email ingestion & parsing
**Two email types:**
1. **Bank / card transaction alerts** (Maybank, CIMB, Touch 'n Go, etc.) — consistently formatted, most
   reliable source of amount + merchant + date + last-4. Parse with **rule/template-based extraction**.
2. **Merchant receipts & order confirmations** (Shopee, Grab, Lazada, restaurants) — inconsistent.
   Parse with an **LLM fallback** that returns strict JSON.

**Hybrid flow:** match known bank-alert template? yes → rule parse (high confidence); no → redact PII →
LLM extract (confidence from model).

**Required behaviors:** PII redaction before LLM (log *that* it happened, not values); confidence
scoring + review queue for low-confidence; duplicate detection/reconciliation (bank alert + receipt for
one purchase → merge on amount + date window + merchant); merchant normalization (`GRAB* 1234`,
`Grab Malaysia` → `Grab`); idempotent ingestion (track processed Gmail message IDs).

LLM returns strict JSON only; parse defensively, never `eval`, validate shape before inserting.

---

## 7. Features
**Must-have (first):** Gmail connect (OAuth) + manual "sync now"; transaction list (merchant, amount,
date, category, source, confidence); auto-categorization that **learns from corrections**; manual entry;
dashboard (month total, by category, top merchants, MoM trend); review queue.

**High-value (after):** anomaly detection (amount much larger than usual, brand-new merchant, duplicate
charge, unexpected foreign currency) surfaced prominently; budgets per category with warnings; recurring/
subscription detection; multi-currency (MYR base, store original + converted).

**Nice-to-have:** spending forecast; natural-language query over my data; CSV/PDF export.

---

## 8. Security spine (the portfolio differentiator)
`.env` + `.gitignore` + `.env.example` from commit one; SQLCipher whole-DB encryption; encrypt OAuth
tokens; audit log (timestamp, action, what was touched); minimal OAuth scope (read-only, with a code
comment on why); gitleaks + pip-audit/Dependabot in GitHub Actions CI; input validation on every
endpoint; never trust parsed LLM output without schema validation; `/data/delete` wipe flow. STRIDE
threat-model doc last.

---

## 9. How the agent works
Work in phases; stop and let me verify after each. Explain real trade-offs + recommendation before
coding, then proceed unless I object. Small logical commits. Keep `README.md` current. For Google OAuth
console steps I must do by hand, tell me exactly what to click. Flag anything that could leak a secret
or PII immediately.

---

## 10. Build phases
1. **Scaffold + security baseline.** Repo, `.gitignore`, `.env.example`, FastAPI hello-world, React+Vite
   shell, docker-compose, encrypted SQLite connection working.
2. **Gmail OAuth + fetch.** Read-only OAuth; fetch recent emails; store processed message IDs. No parsing.
3. **Rule-based parser** for bank/card alerts → transactions. Idempotent ingestion.
4. **Transaction UI + dashboard** (bklit charts, light fintech theme). Manual entry. Categorization with
   learning-from-corrections.
5. **LLM fallback parser** with PII redaction, confidence scoring, duplicate reconciliation, review queue.
6. **Anomaly detection** + budgets + recurring-subscription detection.
7. **Security hardening:** audit log, gitleaks + pip-audit CI, data-delete flow. Polish.

---

## Project notes (decisions made during the build)
- **Run target: Docker Desktop** (chosen 2026-06-20). All services run in containers; SQLCipher lives in
  the Linux backend container where it's reliable. Backend Python pinned to 3.12 in the image.
- **Charts: Recharts** ("bklit" isn't an installable package). Red is for problems only (over budget,
  errors); ordinary spending is plain ink.
- **Parsing:** one template per known sender in `parsing/bank_rules.py`; marketing, statements and
  wallet top-ups are ignored; unknown formats go to the LLM. Bump `PARSER_VERSION` when results change
  so the next sync repairs older transactions (hand edits are kept).
- **Gmail's Promotions tab is not read** (chosen 2026-12-22): it held no payments and a third of the mail.
- **What counts as spending** is defined once, in `services/ledger.py`.
- Run and test it with the `run-expenses` skill. Never drive the real stack: it holds real data.
