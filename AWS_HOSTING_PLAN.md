# AWS Hosting Plan — DSP Email System Map

**Goal:** Take the existing local single-file tool (`DSP_Email_System_Map.html`) and put it
online so Krista and Jaimie can both edit it from anywhere, seeing each other's changes within
a few seconds — replacing the current localStorage + manual export/import.

**Author/owner:** Jaimie (junior dev, AWS account owner) · **Source prompt:** `AWS_HOSTING_claude_code_prompt.md`
**Created:** 2026-05-29 · **Status:** ✅ DEPLOYED & API-verified (13/13 smoke tests). Awaiting your §6 browser tests.

### 🌐 Live URLs (deployed 2026-05-29)
- **App (open this):** https://<distribution-id>.cloudfront.net  *(actual URL kept private — see `infra/cdk-outputs.json` locally)*
- **API:** https://<function-url-id>.lambda-url.us-east-1.on.aws/  *(actual URL kept private)*
- **DynamoDB table:** `dsp-email-map` · **Stack:** `DspEmailMapStack` (us-east-1)
- **Automated API smoke test:** 13/13 passing (GET/PUT email/PUT meta/DELETE/POST seed + flatten mapping).

> This document is the single source of truth for the build. Each phase has a **Definition of
> Done (DoD)** you can check off, and **Phase 6** is a plain-English test checklist anyone can run
> in a browser to confirm it actually works. Nothing is "done" until its DoD boxes are all ticked.

---

## 1. Architecture at a glance

```
   Browser (Krista / Jaimie)
        │   HTTPS
        ▼
   CloudFront  ──(Origin Access Control)──►  S3 bucket (PRIVATE)   ← the web app (HTML/CSS/JS + config.json)
        │
        │  the page's JavaScript calls the API directly (cross-origin, CORS):
        ▼
   Lambda Function URL  ───►  Lambda (Python)  ───►  DynamoDB table  (dsp-email-map)
        (HTTPS, CORS)            routing + logic        on-demand billing
```

- **No always-on infrastructure.** S3, CloudFront, Lambda, DynamoDB are all pay-per-use. No EC2,
  RDS, NAT gateway, or API Gateway. Expected cost for two users: **~$0–a few cents/month**.
- **Region:** `us-east-1`. **Account:** `<AWS_ACCOUNT_ID>`.
- **Sync model:** the page polls `GET /state` every ~4s, **only while the browser tab is visible**
  (Page Visibility API) to stay in the free tier. Writes happen immediately on edit.
- **Access:** open link, no login. An optional shared passphrase is fully wired but **off by default**.

---

## 2. Environment & access setup (Phase 0)

This is the *only* part that needs your hands. Everything below it is code I write and deploy.

### Current state (auto-detected 2026-05-29)
| Item | Status |
|---|---|
| AWS CLI v2 (2.28.13) | ✅ installed |
| Node.js v22.14.0 / npm 10.9.2 | ✅ installed |
| Python 3.13.2 | ✅ installed |
| AWS CDK v2 (2.1125.0) | ✅ installed |
| AWS credentials (`jcmo`, acct `<AWS_ACCOUNT_ID>`, `us-east-1`) | ✅ working |
| `jcmo` IAM permissions | ⚠️ **insufficient** — only STS + S3-list allowed; DynamoDB/Lambda/CloudFront/CloudFormation/IAM all denied |
| CDK bootstrap of the account | ⏳ pending (blocked until permissions granted) |

### Phase 0 — Definition of Done
- [x] `AdministratorAccess` policy attached to IAM user `jcmo` (done by Jaimie in the AWS Console).
- [x] Verification passes: `aws cloudformation list-stacks`, `aws dynamodb list-tables`,
      `aws lambda list-functions`, and `aws iam list-roles` all succeed (no AccessDenied). ✅ 2026-05-29
- [x] `cdk bootstrap aws://<AWS_ACCOUNT_ID>/us-east-1` completes successfully (creates the `CDKToolkit` stack). ✅ 2026-05-29

### How Jaimie tests Phase 0
1. After attaching the policy, tell Claude "done." Claude re-runs the permission probe — every row
   should read **ALLOWED**.
2. Claude runs `cdk bootstrap`; it should end with `✅ Environment ... bootstrapped`.

> **No new secrets or env vars are required.** AWS permissions attach to the *user*, so the existing
> keys gain the new powers automatically. The only optional env var in this whole project is
> `APP_PASSPHRASE` on the Lambda (Phase 7), and it is left unset by default.

---

## 3. Data model

### 3a. How the existing tool stores data (today)
One nested JSON tree in localStorage under `STORAGE_KEY`. Shape (from `defaultData()`):
```
{
  version: 1,
  splitNote: "",            // free-text note
  engNotes:  "",            // free-text note
  onboarding: {
    preSplit: [ email ],                                  // "Email 1 — Welcome"
    tracks:   [ { id, name, desc, color, emails:[email] } ]  // 6 onboarding tracks
  },
  weekly: {
    reels:      { name, desc, color, emails:[email] },    // 16 reels
    connection: { name, desc, color, emails:[email] },    // 6
    win:        { name, desc, color, emails:[email] }     // 6
  }
}
```
Each **email** = `{ id, label, subject, preview, body, cta, link, status, notes }`.

### 3b. How the cloud stores it (DynamoDB `dsp-email-map`, on-demand)
We **flatten** the tree into one item per email so two people editing different emails never
clobber each other. Lane/track *definitions* (names, colors, descriptions) are **NOT** stored —
they stay hardcoded in the frontend. Only email *content* + the two notes sync.

- **PK** `docId` (string, default `"default"`)
- **SK** `itemId` (string)
- **Email item:** `SK = email#<id>`; attributes: `listKey`, `order` (number), `label`, `subject`,
  `preview`, `body`, `cta`, `link`, `status`, `notes`.
  - `listKey` is the lane the email lives in: `pre`, `track:<trackId>`, `reels`, `connection`, `win`
    (these match the frontend's existing `getList(key)` keys).
  - `order` is its position within that lane (0-based).
- **Meta items:** `SK = meta#splitNote` and `SK = meta#engNotes`, each with a `value` attribute.

### 3c. The flatten / rebuild mapping (the tricky bit — call out in code review)
- **On save (browser → cloud):** when an email changes, `PUT /email/{id}` with its full object +
  its current `listKey` and `order`. Notes → `PUT /meta/{key}`.
- **On load (cloud → browser):** `GET /state` returns the flat list. The frontend keeps the
  hardcoded lane skeleton from `defaultData()` (names/colors/desc + which lanes exist) and slots the
  synced email content into each lane by `listKey`, sorted by `order`. This rebuilds the exact tree
  the existing render code already expects, so the UI is unchanged.

---

## 4. API contract (single Lambda via Function URL)

Routing is by HTTP method + path parsed from the Function URL event. All responses JSON, permissive CORS
(must allow the CloudFront origin and the `x-app-key` header).

| Method & path | Purpose | Request body | Response |
|---|---|---|---|
| `GET /state` | read everything | — | `{ emails:[...], splitNote, engNotes }` |
| `PUT /email/{id}` | upsert one email | full email object incl. `listKey`,`order` | `{ ok:true }` |
| `DELETE /email/{id}` | delete one email | — | `{ ok:true }` |
| `PUT /meta/{key}` | set `splitNote` or `engNotes` | `{ value }` | `{ ok:true }` |
| `POST /seed` | bulk overwrite for migration (idempotent) | exported map JSON | `{ ok:true, count }` |

**Passphrase gate (scaffolded, off by default):** if Lambda env var `APP_PASSPHRASE` is **unset**,
allow all requests. If **set**, require request header `x-app-key` to match, else `401`. The frontend
prompts for the passphrase once and stores it in `sessionStorage`, sending it as `x-app-key`.

---

## 5. Implementation phases

### Phase 1 — Project scaffolding
- `web/` — copy of the current HTML, to become the deployed frontend.
- `infra/` — CDK v2 **Python** app (single stack), `requirements.txt`, `cdk.json`, virtualenv.
- **DoD:** `cdk synth` runs without error and prints a CloudFormation template (no deploy yet).

### Phase 2 — Backend (DynamoDB + Lambda)
- DynamoDB table `dsp-email-map` (PK `docId`, SK `itemId`, on-demand/PAY_PER_REQUEST).
- Lambda (Python 3.x) with Function URL + CORS; implements all 5 routes from §4 + the passphrase scaffold.
- **DoD:** `cdk deploy` creates the table + Lambda; calling the Function URL `GET /state` returns valid
  JSON; `PUT/DELETE/PUT meta/POST seed` each work when tested with `curl`/PowerShell `Invoke-RestMethod`.

### Phase 3 — Frontend (swap persistence)
- Keep the **exact same UI/CSS/render code**. Replace only the persistence layer:
  - `load()` → `GET /state`, rebuild the tree (§3c).
  - `save()`/`debouncedSave()` for an email → `PUT /email/{id}`; for notes → `PUT /meta/{key}`.
  - Add email → `PUT`; remove email → `DELETE`.
  - **Polling:** `GET /state` every 4s, paused when `document.hidden` (Page Visibility API).
  - **Conflict avoidance:** on a poll refresh, update all cards **except** the email currently open
    in the editor modal (don't overwrite what someone is typing).
  - Fetch the Lambda Function URL from `/config.json` (written by CDK at deploy time) on page load.
  - Keep the existing Export button; wire Import to also be able to `POST /seed`.
- **DoD:** with the backend deployed, the page loads from the cloud, edits persist across refresh,
  and the "✓ saved" indicator still fires.

### Phase 4 — Hosting (S3 + CloudFront)
- Private S3 bucket (no public access). CloudFront distribution with **Origin Access Control (OAC)**
  to the bucket; default CloudFront domain (no custom domain); HTTPS; default root object `index.html`.
- Deploy step uploads `web/` + a generated `config.json` (containing the Function URL) to S3 and
  invalidates the CloudFront cache.
- **DoD:** one `cdk deploy` stands up everything and **prints the CloudFront HTTPS URL** as a stack output;
  opening that URL loads the app over HTTPS.

### Phase 5 — Migration / seeding
- **Auto-seed:** on first load, if `GET /state` returns no items, the frontend seeds the cloud from the
  built-in `defaultData()` (which already encodes current statuses: Reels 13/16 done, Email 1 + each
  track's Email 2 done, the rest not started).
- **Manual seed:** `POST /seed` accepts a JSON document exported from the current local tool, so Jaimie
  can push real content once. Idempotent (overwrites).
- **DoD:** a fresh table auto-populates with the default structure; a `POST /seed` of an exported file
  replaces it with the real content and the UI reflects it after refresh.

### Phase 6 — Verification (see §6 checklist)

### Phase 7 — Optional hardening (do later if desired)
- Set `APP_PASSPHRASE` on the Lambda (one env-var change, no frontend redeploy) and share the passphrase
  with Krista. **DoD:** without the passphrase the app prompts and is blocked (401); with it, full access.

### Deliverables (from the prompt)
- [x] `web/` — updated frontend (persistence swapped to the API; same look & behavior). ✅
- [x] `infra/` — the CDK Python app (`app.py`, `dsp_email_map/`, `lambda/handler.py`, `cdk.json`, `requirements.txt`). ✅
- [x] `README.md` — prerequisites, how to deploy, how to seed, how to turn on the passphrase, where the URL prints. ✅

---

## 6. ✅ Acceptance test checklist (what YOU run to confirm it's done)

Do these in a browser once Claude says deployment is complete. Each maps to a prompt acceptance criterion.

1. **It's live.** Open the CloudFront URL Claude printed. The map loads over **https://** and looks
   identical to the old local tool. *(Pass = page renders with all lanes/cards.)*
2. **Real-time sync.** Open the **same URL in two different browsers** (or one normal + one Incognito
   window). In window A, open an email card and change its **Subject**; close the editor. Within
   **~5 seconds**, window B shows the new subject **without you refreshing**. *(Pass = it appears on its own.)*
3. **Add / remove syncs.** In window A, **add** an email to a lane → it appears in window B within ~5s.
   **Delete** it in A → it disappears in B. *(Pass = both reflect.)*
4. **Both notes fields sync.** Type into the **split note** and the **engagement notes** in window A →
   both show up in window B within ~5s.
5. **Refresh preserves data.** Make several edits, then **hard-refresh** (Ctrl+F5) both windows.
   All your edits are still there. *(Pass = nothing lost.)*
6. **No clobbering while editing.** In window A, **open an email and start typing in the body — leave the
   editor open.** In window B, edit a **different** email. Wait ~6s. Window A's open editor is **NOT**
   overwritten and keeps your in-progress text; B's change still syncs to A's background cards.
   *(Pass = your open editor is untouched.)*
7. **Migration.** (a) Confirm a brand-new deploy shows the default statuses (Reels #1–13 = done, Reel
   #14–16 = todo; Email 1 + each track's Email 2 = done). (b) Export from your *old* local tool, have
   Claude `POST /seed` that file, refresh — the cloud now shows your real content.
8. **Free-tier / polling pause.** Open the URL, then switch to another browser tab for a minute. In the
   browser **DevTools → Network** tab, confirm `GET /state` requests **stop** while the tab is hidden and
   **resume** when you return. *(Pass = no polling while hidden.)*
9. **(Optional) Passphrase.** After Claude sets `APP_PASSPHRASE`, open the URL in a fresh session →
   you're prompted for the passphrase; a wrong one is rejected; the right one grants access for the session.

**The build is DONE when checks 1–8 all pass.** (9 is optional/later.)

---

## 7. Cost & safety notes
- **Free-tier posture:** DynamoDB on-demand + Lambda + CloudFront + S3 for two users with visibility-paused
  4s polling should sit at ~$0–cents/month. No hourly-billed resources are created.
- **Teardown:** everything is one CDK stack — `cdk destroy` removes it all cleanly (DynamoDB removal policy
  to be confirmed: keep data on destroy vs. delete; default plan = **retain** the table to avoid data loss).
- **Secrets:** no secrets are printed or committed. `APP_PASSPHRASE`, if used, lives only as a Lambda env var.
- **"Open link" risk:** with no login, anyone with the unguessable CloudFront URL can read/edit. Keep the URL
  private; flip on the passphrase (Phase 7) anytime to lock it down.

---

## 8. Open decisions / things to confirm with Jaimie
1. **DynamoDB removal policy:** retain table on `cdk destroy` (safer, default) or delete it? → *assume retain.*
2. **Stack/resource names:** default `DspEmailMapStack`, table `dsp-email-map`. OK?
3. **No custom domain** (use the default `*.cloudfront.net` URL) — confirmed by prompt.
4. **Passphrase stays OFF** for initial launch — confirmed by prompt.

---

## 9. Sequence summary (what happens next)
1. **You:** attach `AdministratorAccess` to `jcmo` (§2 walkthrough) → say "done."
2. **Claude:** verify permissions + run `cdk bootstrap`. *(Finishes Phase 0.)*
3. **Claude:** build Phases 1→5 (scaffold, backend, frontend, hosting, migration), deploying as it goes.
4. **Claude:** run an automated smoke test of the API, then hand you the CloudFront URL.
5. **You:** run the §6 checklist in two browsers to confirm. Tick the boxes.
6. **(Optional, later):** turn on the passphrase (Phase 7).
