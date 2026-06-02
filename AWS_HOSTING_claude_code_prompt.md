# Hosting the DSP Email System Map on AWS — handoff for Claude Code

Goal: take the existing local tool (`DSP_Email_System_Map.html`) and put it online so Krista and Jaimie
can both use it from anywhere, with edits syncing within a few seconds — no more import/export.

Chosen setup (from our planning):
- **Frontend:** S3 (private) + CloudFront, default CloudFront HTTPS URL (no custom domain).
- **Backend:** one AWS Lambda (Python) via a Function URL + DynamoDB. No EC2, no API Gateway REST, no always-on infra.
- **Access:** open link, no login (passphrase scaffolded but off by default).
- **Sync:** polling every ~4s, paused when the tab is hidden (keeps us in the free tier).
- **Cost:** ~$0–a few cents/month for two users.

---

## What you (Jaimie) need to set up BEFORE running the prompt

You do **not** share any AWS keys with Cowork or paste them into the prompt. Claude Code uses the
credentials already configured on your machine.

1. **Open Claude Code in this same project folder** so it can see `DSP_Email_System_Map.html`.
2. **AWS CLI v2 installed + configured.** Run `aws configure` (or SSO) with your account and a default
   region — `us-east-1` is easiest. Verify with `aws sts get-caller-identity`.
3. **Permissions.** Those credentials must be able to create S3, CloudFront, Lambda, DynamoDB, IAM roles,
   and CloudFormation stacks. On a personal account, your admin user is fine.
4. **Node.js 18+ and AWS CDK v2:** `npm install -g aws-cdk`, then one-time `cdk bootstrap aws://<your-account-id>/us-east-1`.
5. **Python 3** (already on your machine) for the CDK app and the Lambda.

Security note on "open link": with no login, anyone who has the CloudFront URL can read/edit. The URL is
unguessable, so casual exposure is low-risk — but the prompt scaffolds a one-env-var passphrase you can
switch on anytime. Keep the URL out of public places.

---

## Paste this into Claude Code

> **Project:** Deploy the DSP Email System Map as a hosted, real-time collaborative web app on AWS.
>
> **Context:** There's an existing single-file tool at `DSP_Email_System_Map.html` in this folder — a visual
> map of Dementia Success Path's email system (onboarding tracks, weekly series, engagement rules) where users
> click email cards and fill in content. Today it persists to browser localStorage with manual export/import.
> Keep the **exact same UI** but replace localStorage with a shared cloud backend so two people can edit from
> anywhere and see each other's changes within a few seconds.
>
> **Requirements**
> - **Frontend:** reuse the existing HTML/CSS/JS for layout and styling. Only swap the persistence layer.
> - **Hosting:** S3 (private bucket) behind CloudFront for HTTPS, using the default CloudFront domain (no custom domain).
> - **Backend:** one AWS Lambda (Python) exposed via a **Lambda Function URL** with CORS enabled, backed by a
>   DynamoDB table. No EC2, no API Gateway REST, no always-on infra.
> - **Access:** open link, no login. BUT scaffold an optional shared-passphrase check in the Lambda behind an env
>   var `APP_PASSPHRASE` — if unset, allow all requests; if set, require a matching `x-app-key` header. Frontend
>   prompts for the passphrase once and keeps it in sessionStorage. Leave it disabled by default but fully wired
>   so it's enabled by setting one env var.
> - **Sync:** polling. Frontend does `GET /state` every 4 seconds, but only while the tab is visible (Page
>   Visibility API). Writes happen immediately on edit.
> - **Conflict avoidance:** store each email as its own DynamoDB item so two people editing different emails never
>   clobber each other. On a poll-refresh, update all cards EXCEPT the email currently open in the editor modal.
>
> **Data model** (DynamoDB, on-demand billing, table e.g. `dsp-email-map`)
> - PK `docId` (string, default `"default"`), SK `itemId` (string).
> - Email items: SK = `email#<id>`, attributes: `listKey`, `order` (number), `label`, `subject`, `preview`,
>   `body`, `cta`, `link`, `status`, `notes`.
> - Meta items: SK = `meta#splitNote` and SK = `meta#engNotes`, each with a `value` attribute.
> - Lane/track definitions (names, colors, descriptions — the six onboarding tracks and three weekly series) stay
>   hardcoded in the frontend as they are now. Only email content + the two notes fields are synced.
>
> **API** (single Lambda, route on method + path from the Function URL event)
> - `GET /state` → `{ emails: [...], splitNote, engNotes }`
> - `PUT /email/{id}` → upsert one email (full email object in body)
> - `DELETE /email/{id}` → delete one email
> - `PUT /meta/{key}` → set `splitNote` or `engNotes` (`{ value }`)
> - `POST /seed` → bulk-load an exported JSON document for first-time migration (idempotent overwrite)
> - All responses JSON, permissive CORS.
>
> **Migration:** keep the existing Export button. On first load, if `GET /state` returns no items, the frontend
> auto-seeds the cloud from the built-in `defaultData()` (which already encodes current statuses: Reels 13/16,
> Email 1 + each track's Email 2 done, the rest not started). Also support `POST /seed` so I can push a JSON file
> exported from the current local tool.
>
> **Infra as code:** AWS CDK v2 in **Python**, single stack provisioning the S3 bucket, CloudFront distribution
> (Origin Access Control to the private bucket), DynamoDB table, Lambda + Function URL, plus a deploy step that
> uploads the frontend to S3 and invalidates CloudFront. One `cdk deploy` stands up everything and prints the
> CloudFront URL. Inject the Lambda Function URL into the frontend at deploy time (e.g., a `/config.json` the page
> fetches on load, or templated into the HTML).
>
> **Deliverables**
> 1. `web/` — the updated frontend (persistence swapped to the API; same look and behavior).
> 2. `infra/` — the CDK Python app.
> 3. `README.md` — prerequisites (AWS CLI configured, `cdk bootstrap`), how to deploy, how to seed initial content,
>    how to turn on the optional passphrase, and where the URL is printed.
>
> **Acceptance criteria**
> - `cdk deploy` succeeds and prints a working CloudFront HTTPS URL.
> - Open the URL in two browsers: an edit in one appears in the other within ~5 seconds.
> - Add/remove email works and syncs; both notes fields sync; refresh preserves all data.
> - Editing different emails simultaneously does not overwrite each other.
> - Stays within free tier for two users (polling pauses when the tab is hidden).
>
> **Constraints:** pay-per-use only (S3, CloudFront, Lambda, DynamoDB). No EC2, RDS, NAT gateways, or other
> hourly-billed resources. Default region `us-east-1` unless I say otherwise. Don't print or commit any secrets.

---

## After it's deployed
- Export the current local tool's content (the Export button) and `POST /seed` it once so the cloud starts with your real statuses.
- If you want to lock it down later, set `APP_PASSPHRASE` on the Lambda and share the passphrase with Krista — no redeploy of the frontend needed.
