# CLAUDE.md — BayEngage Email Operator

Project context for agents working in this folder.

## What this is
Email/SMS marketing **operations** for **Dementia Success Path** on **BayEngage** (by TargetBay).
Work here = contact import/cleanup, lists/segments, subscription-status fixes, and onboarding
automation maintenance — driven by small Python scripts against the BayEngage v2 REST API.

- **User:** Krista (`kristamesenbrink@dementiasuccesspath.com`) — runs the scripts on Windows, checks results in the BayEngage UI.
- **Stack:** Windows 10, Python 3.13 + `requests`. No git repo. No build/test suite.
- **Secrets:** `BAYENGAGE_CLIENT_ID` / `BAYENGAGE_CLIENT_SECRET` are Windows env vars. Never hard-code or print them.

## 👉 Read this first
**[`BAYENGAGE_API_GUIDE.md`](./BAYENGAGE_API_GUIDE.md)** is the detailed API quick-start & reference
(auth, scopes, endpoints, data model, recipes, and hard-won gotchas). Read it before writing any
API code. The three things that will trip you up fastest:

1. **Auth scope must be requested explicitly**, and the names are irregular — `write_customer`
   (singular), `read_customers` (plural), `read_list_segment` (no `s`). An omitted scope yields a
   token that can access **nothing**.
2. **`platform_customer_id` is the upsert/delete key, NOT `customer_id`** — and it's **`null`** for
   every UI/CSV/Facebook-imported contact.
3. **Null-`platform_customer_id` contacts cannot be updated or deleted via the API** (tested
   2026-05-28). Use the BayEngage UI or TargetBay support for those. The API is for reading, and
   for creating brand-new contacts (with a `uuid5(NAMESPACE_URL, email)` platform id).

## Working conventions
- Default any destructive/bulk script to a **`DRY_RUN = True`** preview first; confirm before going live.
- Mirror output to a timestamped file in `logs/` (see the `Tee` pattern in existing scripts).
- `time.sleep(0.3–0.5)` between write calls; read CSVs with `encoding="utf-8-sig"`.
- Prefer Python (the project's stack) over PowerShell.
- Clean up any test/junk contacts you create — they consume the subscriber quota.

## Scripts
See the inventory table in `BAYENGAGE_API_GUIDE.md` §10. Start with `bayengage_test.py` to confirm
creds/scopes before anything else.
