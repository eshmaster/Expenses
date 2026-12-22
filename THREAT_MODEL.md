# Threat Model — Expenses (STRIDE)

A one-page STRIDE threat model for **Expenses**, a single-user, self-hosted,
Gmail-connected expense tracker. Scope: the local Docker deployment (FastAPI
backend, React frontend, SQLCipher database) on the user's own machine. The app
only **reads and analyzes** email — it never sends mail or moves money.

## Assets
- Gmail OAuth tokens (read-only scope) — encrypted at rest.
- Parsed financial transactions (merchant, amount, date, card last-4).
- The SQLCipher database file and its encryption key.
- LLM provider API key.

## Trust boundaries
- Browser ↔ FastAPI (localhost HTTP).
- FastAPI ↔ Google Gmail API (HTTPS, OAuth).
- FastAPI ↔ LLM provider (HTTPS) — **PII redacted before crossing this boundary**.
- Application ↔ SQLCipher database file on disk.

---

## STRIDE analysis

### S — Spoofing
- **Risk:** A process impersonates the user to the Gmail API, or a malicious site calls the local API.
- **Mitigations:** OAuth 2.0 with PKCE; CSRF `state` validated on the callback; tokens encrypted at rest (Fernet) so a stolen DB row isn't directly usable; CORS restricted to the known frontend origin.
- **Residual:** Single-user app has no end-user authentication on the local API. Acceptable for localhost-only; **do not expose the API to the network** without adding auth.

### T — Tampering
- **Risk:** Modifying the DB, transactions, or parsed LLM output.
- **Mitigations:** Whole-database SQLCipher encryption (tamper-evident without the key); all writes validated by Pydantic schemas; **LLM output is validated against a strict schema and never `eval`'d**; SQLAlchemy parameterized queries (no string-built SQL except the controlled `PRAGMA key`).
- **Residual:** Anyone with the host filesystem + `.env` key can alter data. Host security is assumed.

### R — Repudiation
- **Risk:** No record of who did what to financial data.
- **Mitigations:** Append-only **audit log** (`audit_log`) records every mutating API action and data export (timestamp, method, path, status) — without storing sensitive values. The `/data/delete` wipe is itself audited.
- **Residual:** Single user, so attribution is implicit; reads are not logged (by design, to avoid polling noise).

### I — Information disclosure
- **Risk:** Leaking card numbers, names, addresses, tokens, or raw email to logs or the LLM.
- **Mitigations:** **PII redaction before any LLM call** (card/phone/email/ID/address/name/link masked, in the subject as well as the body; only counts logged, never values); **raw email bodies are never stored** — parsed at fetch time and discarded; OAuth tokens and the whole DB encrypted at rest; secrets only in `.env` (git-ignored from commit one); read-only Gmail scope limits blast radius; gitleaks CI guards against committed secrets.
- **Residual:** Names and free-text addresses are best-effort (regex can't catch all; `USER_FULL_NAME` makes the owner's name reliable); the LLM provider still receives redacted-but-real merchant/amount/date.

### D — Denial of service
- **Risk:** Exhausting the LLM quota or hanging on a large backlog.
- **Mitigations:** LLM runs are **batched** (cap per request) and **abort early** on repeated failures; rule parser handles the common case locally with no external calls; ingestion is idempotent and paginated/time-bounded.
- **Residual:** A very large mailbox still costs API calls; mitigated by the time-bounded query and per-run cap.

### E — Elevation of privilege
- **Risk:** The app gains broader Gmail access than intended, or a dependency RCE.
- **Mitigations:** **Minimal OAuth scope** — `gmail.readonly` only, with a code comment explaining why; the app cannot send/modify/delete mail by design; **pip-audit + npm audit** in CI flag vulnerable dependencies; containers run the app, not as a privileged host process.
- **Residual:** Supply-chain risk in dependencies (reduced, not eliminated, by audit CI).

---

## Key design decisions that reduce risk
1. Read-only Gmail scope — the app can never alter the mailbox.
2. SQLCipher whole-DB encryption + Fernet-encrypted tokens (defense in depth).
3. PII redaction is a hard gate before the third-party LLM boundary.
4. Raw email bodies are never persisted.
5. Secrets live only in `.env`; `.gitignore` + gitleaks prevent leakage.
6. `/data/delete` gives the user a clean, audited way to erase everything.

## Out of scope
Multi-user auth, public/internet deployment, and network exposure of the API.
Hardening for those would require per-user authentication, TLS, rate limiting,
and secrets management beyond a local `.env`.
