# BayEngage API — Quick-Start & Reference Guide

> **Audience:** Future agents (and humans) working in this folder.
> **Purpose:** Everything you need to talk to the BayEngage (TargetBay) v2 API without
> rediscovering it the hard way. Read the **Hard-won gotchas** section before you write
> any code — it will save you an hour.
>
> Official docs (JS-rendered Redoc, hard to read raw): https://developer.targetbay.com/bayengage/v2/
> Last verified against the live API: **2026-05-28**.

---

## Table of contents
1. [What this account is](#1-what-this-account-is)
2. [Credentials](#2-credentials)
3. [Authentication (read this carefully — scopes are weird)](#3-authentication)
4. [Base URL & response envelope](#4-base-url--response-envelope)
5. [The contact data model](#5-the-contact-data-model)
6. [Endpoint reference](#6-endpoint-reference)
7. [How-to recipes](#7-how-to-recipes)
8. [Hard-won gotchas (MUST READ)](#8-hard-won-gotchas-must-read)
9. [The `platform_customer_id` problem in depth](#9-the-platform_customer_id-problem-in-depth)
10. [Existing scripts in this folder](#10-existing-scripts-in-this-folder)
11. [60-second quick start (copy/paste)](#11-60-second-quick-start)

---

## 1. What this account is

- **Org:** Dementia Success Path. **Primary user:** Krista (`kristamesenbrink@dementiasuccesspath.com`).
- BayEngage is the email/SMS marketing platform (by TargetBay). Tenant `platform` is `shopify`.
- Work in this folder is **email operations**: importing/cleaning contacts, lists/segments,
  subscription-status fixes, onboarding automation cleanup.
- Environment: **Windows 10**, Python **3.13** with `requests` installed. Scripts are run by
  double-clicking / `python script.py` (they end with `input("Press Enter...")` so the window
  stays open).

---

## 2. Credentials

Stored as **Windows environment variables** (never hard-code them):

| Variable | What it is |
|---|---|
| `BAYENGAGE_CLIENT_ID` | v2 OAuth2 Client ID |
| `BAYENGAGE_CLIENT_SECRET` | v2 OAuth2 Client Secret |

Read them with `os.environ.get("BAYENGAGE_CLIENT_ID")` etc.

**Where they come from (if they ever need regenerating):**
BayEngage → **App → Custom Integration → Settings** → ensure **version = 2.0** → generate
**Client ID** and **Client Secret**. The set of *scopes* the client is allowed to request is
also configured here (see next section).

---

## 3. Authentication

OAuth2 **client-credentials** flow. One token call, then a bearer token on every request.

- **Token URL:** `https://auth.targetbay.com/oauth2/token` *(note: `auth.targetbay.com`, NOT `api.bayengage.com`)*
- **Method:** `POST`, body **form-encoded** (`application/x-www-form-urlencoded`). JSON body also works, but form-encoded is what all our scripts use and what's proven.
- **Body fields:** `client_id`, `client_secret`, `grant_type=client_credentials`, `scope=<scope>`
- **Response:** `{ "access_token": "...", "expires_in": 3599, "scope": "<granted>", "token_type": "bearer" }`
- Token lasts ~**1 hour**. Send it as header `Authorization: Bearer <access_token>`.

### ⚠️ The scope trap (this is the #1 thing that wastes time)

1. **You MUST request a scope explicitly.** If you omit `scope`, you still get a valid-looking
   token — but its granted `scope` is **empty string**, i.e. it can access **nothing**. Every
   API call then returns `403 "Scope <x> was not granted"`.
2. **Scope names are inconsistent** — there is no clean rule. Some are plural, some singular:

   | Action | Correct scope | Verified |
   |---|---|---|
   | Write/update/create/delete contacts | `write_customer` | ✅ tested 2026-05-28 |
   | Read/list contacts | `read_customers` *(plural!)* | ✅ tested 2026-05-28 |
   | Read lists & segments | `read_list_segment` *(singular, no `s`)* | used by existing scripts |
   | Campaigns (from docs sample) | `read_campaign`, `write_campaign` | likely (per docs) |

   **Rejected scope names** (the client is *not allowed* to request these — they 400 with
   `invalid_scope`): `read_customer` (singular), `read`, `customer`, `*`, `read_contact`, `read_list`.

3. You can request **multiple scopes** space-separated, e.g. `scope="read_customers write_customer"`.

### Scope-discovery snippet (when you hit a scope you don't know)
```python
import requests, os
TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
base = {"client_id": os.environ["BAYENGAGE_CLIENT_ID"],
        "client_secret": os.environ["BAYENGAGE_CLIENT_SECRET"],
        "grant_type": "client_credentials"}
for s in ["write_customer", "read_customers", "read_list_segment", "write_list_segment",
          "read_campaign", "write_campaign", "read_product", "write_product"]:
    r = requests.post(TOKEN_URL, data={**base, "scope": s}, timeout=15)
    granted = r.json().get("scope") if r.ok else r.text[:120]
    print(f"{'OK ' if r.ok else 'ERR'} {s:20} -> {granted}")
```

### Canonical token helper
```python
def get_token(scope: str) -> str:
    r = requests.post("https://auth.targetbay.com/oauth2/token", data={
        "client_id":     os.environ["BAYENGAGE_CLIENT_ID"],
        "client_secret": os.environ["BAYENGAGE_CLIENT_SECRET"],
        "grant_type":    "client_credentials",
        "scope":         scope,
    }, timeout=15)
    r.raise_for_status()
    return r.json()["access_token"]
```

---

## 4. Base URL & response envelope

- **API base:** `https://api.bayengage.com/api/v2`
- Most successful responses look like:
  ```json
  { "success": true, "locale": "en", "message": "OK", "data": { ... } }
  ```
- **Error shapes vary** — handle all three:
  - Scope/permission (403): `{ "error": { "code": 403, "status": "Forbidden", "reason": "Scope write_customer was not granted", "message": "..." } }`
  - Business/validation (422 or 200-with-success-false): `{ "success": false, "data": { "message": "email already exists with a different platform_customer_id" } }`
  - Field validation: `{ "success": false, "data": { "message": { "platform_customer_id": ["The platform_customer_id is required"] } } }`
  - Batch validation: `{ "success": false, "message": "Validation errors", "data": { "subscribers.0.platform_customer_id": ["..."] } }`
- **Writes appear to be asynchronous.** `POST /customer` returns `{"data":{"message":"success"}}`
  and `POST /customer/batch` returns `{"data":{"message":"accepted"}}`. The change may take a
  moment to be visible via `GET`. Don't assume instant read-after-write.

---

## 5. The contact data model

A contact ("customer") has two IDs — **this distinction is critical**:

| Field | Meaning | Notes |
|---|---|---|
| `customer_id` | BayEngage's internal numeric ID | Always present. **Read-only.** Cannot be used as a write/delete key (see gotchas). |
| `platform_customer_id` | The e-commerce/platform ID (Shopify, etc.) | **Often `null`** for contacts created by UI/CSV/Facebook import. This is the **upsert/delete key** for the API. |

> **Creating a contact? Supply only `platform_customer_id`.** `customer_id` is auto-assigned by
> BayEngage (server-side, read-only) — you never send it and you can't set it; it's not even a
> field in the `POST /customer` body. Best practice: make `platform_customer_id` a deterministic
> `uuid.uuid5(uuid.NAMESPACE_URL, email.lower())` so the same email always maps to the same id and
> future API updates match (avoiding the null-platform trap in §9).

Other useful fields returned by `GET /customers`:
- `email`, `first_name`, `last_name`, `phone`
- `email_status` — `"active"` (subscribed) or `"unsub"` (unsubscribed). ⚠️ Sometimes returned as a
  plain string, sometimes as `{"item":"unsub"}` depending on the query variant. Handle both:
  `s = c["email_status"]; s = s.get("item") if isinstance(s, dict) else s`
- `phone_status` — `"unsub"`, `"unverified"`, etc.
- `lists` — array of **list UUIDs** the contact statically belongs to. ⚠️ **Segments are dynamic
  filters and do NOT appear here** — only static lists do.
- `tags` — array of strings.
- `custom_fields` — **shape differs by direction** (see gotchas):
  - In **GET responses**: a flat dict `{"field_name": "value", ...}`
  - In **POST requests**: an array of single-key objects `[{"field_name":"value"}, ...]`
- `created_at`, `updated_at`, `address[]`.

### Subscription field naming (request vs response)
- In a **POST** body the field is **`email_subscription`** (e.g. `"active"`).
- In a **GET** response the same concept reads back as **`email_status`** (`"active"`/`"unsub"`).

---

## 6. Endpoint reference

All paths are relative to `https://api.bayengage.com/api/v2` unless noted.

### Contacts
| Method | Path | Purpose | Scope |
|---|---|---|---|
| `POST` | `/customer` | Create **or update** one contact (upsert by `platform_customer_id`) | `write_customer` |
| `POST` | `/customer/batch` | Create/update many: body `{"subscribers":[ ... ]}` | `write_customer` |
| `GET` | `/customers` | List/search contacts (paginated) | `read_customers` |
| `DELETE` | `/customer/{platform_customer_id}` | Delete a contact (matches on platform id only — see gotchas) | `write_customer` |

### Lists & Segments
| Method | Path | Purpose | Scope |
|---|---|---|---|
| `GET` | `/lists-segments/all` | Enumerate every list & segment (`list_uuid`, `title`) | `read_list_segment` |
| `GET` | `/lists` (a.k.a. "Get All Lists & Segments") | List lists/segments | `read_list_segment` |
| `POST` | `/lists` | Create a list | `write_list_segment` (assumed) |

### Other resources (exist in the spec; not exercised here)
Tenant (`GET /tenant`, `GET /tenant/customer/tags`), Templates (`/templates/email`,
`/templates/sms`, `/template/email`, `/templates/test-email`), Category (`/categories`,
`/category`), Product, Order (`/orders`), Review, Cart, Checkout,
Campaign Management (create/update/send/schedule/pause/clone email & SMS — note: campaigns
DO support `PUT` for updates, unlike contacts), Campaign/Automation Performance, Activity
(`POST /activity`).

### `GET /customers` query parameters
- `page` (int), `limit` (int — page size; default ~10)
- `filter_by[email]=<email>` — **canonical way to look up one contact**; returns `data.customers` (array)
- `fields[custom_fields]=*`, `fields[lists]=*`, `fields[tags]=*`, `fields[address]=*` — expand these sub-objects
- Pagination metadata in response `data`: `current_page`, `last_page`, `per_page`, `total`
- (A `?email=<email>` variant also works but returns `data.customer` *singular* — prefer `filter_by[email]` for consistency with existing scripts.)

---

## 7. How-to recipes

### Look up one contact by email
```python
def lookup(token, email):
    r = requests.get("https://api.bayengage.com/api/v2/customers",
        headers={"Authorization": f"Bearer {token}"},
        params={"filter_by[email]": email,
                "fields[lists]": "*", "fields[custom_fields]": "*", "fields[tags]": "*"},
        timeout=20)
    r.raise_for_status()
    cs = r.json().get("data", {}).get("customers", [])
    return cs[0] if cs else None
```

### Page through ALL contacts
```python
def iter_all_contacts(token, limit=100):
    page = 1
    while True:
        r = requests.get("https://api.bayengage.com/api/v2/customers",
            headers={"Authorization": f"Bearer {token}"},
            params={"page": page, "limit": limit,
                    "fields[custom_fields]": "*", "fields[lists]": "*"}, timeout=30)
        r.raise_for_status()
        d = r.json().get("data", {})
        cs = d.get("customers", [])
        if not cs:
            break
        yield from cs
        if int(d.get("current_page", page)) >= int(d.get("last_page", page)):
            break
        page += 1
        time.sleep(0.3)   # be polite
```

### Create or update a contact (the upsert)
```python
import uuid
def upsert_contact(token, email, first_name, custom=None, list_id=None, subscribe=True):
    payload = {
        # Deterministic platform id: SAME email always -> SAME id, so future updates match.
        "platform_customer_id": str(uuid.uuid5(uuid.NAMESPACE_URL, email.strip().lower())),
        "source": "api",
        "email": email.strip(),
        "first_name": first_name,
        "email_subscription": "active" if subscribe else "unsub",
        # custom_fields in REQUESTS = array of single-key objects:
        "custom_fields": [{k: v} for k, v in (custom or {}).items()],
    }
    if list_id:
        payload["list_id"] = list_id          # single list UUID string
    r = requests.post("https://api.bayengage.com/api/v2/customer", json=payload,
                      headers={"Authorization": f"Bearer {token}"}, timeout=20)
    return r.status_code, r.text
```
> ⚠️ This **only works to create NEW contacts, or to update contacts that already have THIS
> exact `platform_customer_id`**. It will **NOT** fix a pre-existing contact whose stored
> `platform_customer_id` is `null`. See section 9.

### Delete a contact
```python
# Works ONLY if the contact has a real (non-null) platform_customer_id.
requests.delete(f"https://api.bayengage.com/api/v2/customer/{platform_customer_id}",
                headers={"Authorization": f"Bearer {token}"}, timeout=15)
```

### Find a list/segment UUID
`GET /lists-segments/all` (scope `read_list_segment`) returns items with `list_uuid` + `title`.
Or diff two known contacts' `lists` arrays to identify which UUID is a given segment
(see `bayengage_find_list_id.py`).

---

## 8. Hard-won gotchas (MUST READ)

1. **Scopes must be explicitly requested, and the names are irregular.** See §3. Empty scope = a
   token that can do nothing. `read_customers` is plural; `write_customer` is singular;
   `read_list_segment` has no `s`.

2. **`platform_customer_id` is REQUIRED on every `POST /customer`** — you cannot omit it, send
   empty string, or send JSON `null` (all → `"platform_customer_id is required"`).

3. **The upsert matches on `platform_customer_id`, not email.** If you send a `platform_customer_id`
   and *no contact has that id* but the **email already exists**, you get
   `422 "email already exists with a different platform_customer_id"`. (This is the wall you hit
   when trying to "adopt" UI/FB-imported contacts — see §9.)

4. **`customer_id` is NOT a valid write/delete key.** `DELETE /customer/{customer_id}` →
   `400 "Customer not found"`. Delete matches `platform_customer_id` only. (An older script,
   `bayengage_cleanup.py`, claims it "falls back to `customer_id`" — that fallback was never
   actually exercised on a null-platform contact and **does not work**. Don't trust it.)

5. **`custom_fields` shape flips between request and response.**
   Request = `[{"k":"v"}, ...]` (array of single-key objects). Response = `{"k":"v", ...}` (flat dict).

6. **`email_status` is sometimes a string, sometimes `{"item": "..."}`.** Normalize before comparing.

7. **Segments don't show in a contact's `lists` array** — only static lists. Segment membership is a
   dynamic filter, not stamped on the contact.

8. **Writes are async.** Read-after-write may lag a moment.

9. **Creating contacts consumes the subscriber quota.** `GET /tenant` exposes `subscribers_limit`
   and `active_subscribers_count`. Don't bulk-create test junk; clean up after yourself.

10. **(Windows/PowerShell, not BayEngage, but bit us once):** `$pid` is a read-only automatic
    variable (the process ID). Never use `$pid` as your own variable name in PowerShell — it
    silently won't assign. Prefer Python for this project anyway.

---

## 9. The `platform_customer_id` problem in depth

This is the single most important operational fact about this account.

**Contacts imported via the BayEngage UI, a CSV upload, or the Facebook lead-form integration are
stored with `platform_customer_id = null`.** (Only contacts created via the API — with a
`platform_customer_id` you supply — or synced from the e-commerce platform have a real one.)

For a **null-platform contact**, the v2 API can do **neither** of the things you'd want:

| You try… | Result |
|---|---|
| Update it (`POST /customer` with any `platform_customer_id`) | `422 email already exists with a different platform_customer_id` (your value ≠ the stored `null`) |
| Update it with `null`/empty/omitted id | `"platform_customer_id is required"` |
| Delete it (`DELETE /customer/{customer_id}`) | `400 Customer not found` (delete only matches the null platform id) |
| Delete it then recreate | Can't delete it in the first place → dead end |

➡️ **Conclusion (tested exhaustively 2026-05-28): you cannot change the subscription status of a
null-platform contact through the API.** Not by update, not by delete-and-recreate.

**What DOES work for these contacts:**
- The **BayEngage UI** — flip subscription status manually (one-by-one, or a bulk action if the UI
  offers one). *(As of 2026-05-28 Krista is doing this manually for the Facebook leads.)*
- **TargetBay support** — can re-subscribe server-side or populate `platform_customer_id` in bulk.

**What the API IS good for:**
- Creating brand-**new** contacts as `active` with a deterministic `platform_customer_id`
  (`uuid.uuid5(NAMESPACE_URL, email)`). These are then fully API-manageable forever after
  (updatable & deletable), because the id is stable and non-null.
- Reading/searching/paginating contacts, lists, segments, campaigns, etc.

**Rule of thumb:** *If a contact already exists with a null `platform_customer_id`, the API can
read it but cannot write or delete it. Use the UI/support.* Future net-new contacts should always
be created via the API with a uuid5 platform id so they never fall into this trap.

---

## 10. Existing scripts in this folder

| File | What it does | Notes |
|---|---|---|
| `bayengage_test.py` | Connection/auth smoke test + look up one contact | Read-only. Good first run to confirm creds/scopes. |
| `bayengage_import_contacts.py` | Bulk **create** contacts from a CSV, set `active`, add to a list, set custom fields | Uses the uuid5 platform-id convention. `DRY_RUN` flag. Works for NEW contacts only (see §9). |
| `bayengage_cleanup.py` | Scan all contacts, delete those flagged by a custom field (e.g. `unengaged=True`) | ⚠️ Its `customer_id` delete-fallback does NOT work for null-platform contacts (gotcha #4). `DRY_RUN`/`DIAGNOSTIC`/`TEST_EMAIL` modes. |
| `bayengage_find_list_id.py` | Identify a segment/list UUID by diffing two contacts' `lists` | Read-only. |
| `bayengage_list_segments.py` | Enumerate all lists/segments via `/lists-segments/all` | Read-only, scope `read_list_segment`. |
| `bayengage_find_url.py` | One-off base-URL discovery probe | Historical; base URL is now known (`api.bayengage.com/api/v2`). |
| `ReImport-BayEngageContacts.ps1` | PowerShell re-subscribe attempt | Superseded — blocked by the null-platform limitation (§9). Kept for reference. |

**Conventions these scripts share (follow them in new scripts):**
- Credentials from env vars; `get_token(scope)` helper; form-encoded auth.
- A `DRY_RUN` flag that previews without writing — default it to safe.
- `Tee` class mirroring stdout to a timestamped file in `logs/`.
- `time.sleep(0.3–0.5)` between write calls (gentle rate-limiting).
- `input("Press Enter to close...")` at the end so the console window stays open on Windows.
- CSV read with `encoding="utf-8-sig"` (handles the BOM in exported CSVs).

---

## 11. 60-second quick start

```python
import os, requests

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"

# 1. Get a token — REMEMBER to request a scope, or it grants nothing.
tok = requests.post(TOKEN_URL, data={
    "client_id":     os.environ["BAYENGAGE_CLIENT_ID"],
    "client_secret": os.environ["BAYENGAGE_CLIENT_SECRET"],
    "grant_type":    "client_credentials",
    "scope":         "read_customers write_customer",
}, timeout=15).json()["access_token"]

H = {"Authorization": f"Bearer {tok}"}

# 2. Look up a contact.
r = requests.get(f"{BASE_URL}/customers", headers=H,
    params={"filter_by[email]": "someone@example.com",
            "fields[custom_fields]": "*", "fields[lists]": "*"}, timeout=20)
cust = (r.json().get("data", {}).get("customers") or [None])[0]
print(cust)   # -> dict with customer_id, platform_customer_id, email_status, lists, custom_fields ...

# 3. Before trying to UPDATE an existing contact, check platform_customer_id:
#    if it's None, the API can't write to it — use the UI (see §9).
```

---

*Maintained for the Dementia Success Path BayEngage email-ops project. If you discover a new API
behavior, update this file and the matching memory entry in
`~/.claude/projects/.../memory/`.*
