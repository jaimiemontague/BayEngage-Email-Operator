# DSP Email System Map — hosted, real-time collaborative app

The visual map of Dementia Success Path's email system (`DSP_Email_System_Map.html`), put online
so Krista and Jaimie can both edit it from anywhere and see each other's changes within a few
seconds. Same UI as the original local tool — the only change is that content now lives in a shared
cloud backend instead of each person's browser.

```
Browser ──HTTPS──► CloudFront ──(OAC)──► S3 (private)        the web app
   │
   └── page JS ──► Lambda Function URL ──► Lambda (Python) ──► DynamoDB    the API + shared data
```

- **Frontend:** `web/index.html` (the original UI; persistence swapped to the API).
- **Backend:** one Python Lambda (`infra/lambda/handler.py`) behind a Lambda Function URL + a
  DynamoDB table (`dsp-email-map`).
- **Infra:** AWS CDK v2 (Python) in `infra/` — one `cdk deploy` builds everything.
- **Cost:** pay-per-use only (S3, CloudFront, Lambda, DynamoDB). ~$0–a few cents/month for two users.

---

## Prerequisites (one-time)

1. **AWS CLI v2** installed and configured (`aws configure`), with a default region of `us-east-1`.
   Verify: `aws sts get-caller-identity` returns your account.
2. The credentials must have permission to create S3, CloudFront, Lambda, DynamoDB, IAM roles, and
   CloudFormation stacks (a personal account's admin user / `AdministratorAccess` is fine).
3. **Node.js 18+** and **AWS CDK v2**: `npm install -g aws-cdk`.
4. **Python 3** (3.11+).
5. **One-time CDK bootstrap** of the account/region (already done for this account):
   ```powershell
   cdk bootstrap aws://<your-account-id>/us-east-1
   ```

---

## Deploy

From the `infra/` folder (PowerShell on Windows):

```powershell
cd infra
python -m venv .venv
.\.venv\Scripts\Activate.ps1            # if blocked: see "Activation note" below
pip install -r requirements.txt
cdk deploy --require-approval never
```

> **Activation note (Windows):** if `Activate.ps1` is blocked by execution policy, you don't need to
> activate at all — just prepend the venv to PATH for the session:
> `$env:Path = "$PWD\.venv\Scripts;$env:Path"` and then run `pip` / `cdk` normally.

When it finishes, CDK prints three **Outputs**:

```
DspEmailMapStack.AppUrl   = https://xxxxxxxxxxxxx.cloudfront.net      <-- open this in your browser
DspEmailMapStack.ApiUrl   = https://xxxxxxxxxx.lambda-url.us-east-1.on.aws/
DspEmailMapStack.TableName = dsp-email-map
```

**Open `AppUrl` in your browser** — that's the live app. (The outputs are also written to
`infra/cdk-outputs.json`.) The frontend learns the API address from a `config.json` that CDK
generates and uploads at deploy time, so there's nothing to hardcode.

Re-running `cdk deploy` after changing `web/` or the Lambda re-uploads the site and invalidates the
CloudFront cache automatically.

---

## Seeding the initial content

- **Automatic:** the very first time the app loads against an empty table, it seeds the cloud from
  the built-in default structure (the six onboarding tracks, three weekly series, and the current
  done/not-started statuses). You don't have to do anything.
- **From your existing local tool:** open the old `DSP_Email_System_Map.html`, click **Export
  content** to download a JSON file, then push it once with `POST /seed` (replace `<ApiUrl>` and the
  filename):
  ```powershell
  $api = "<ApiUrl>"      # the ApiUrl output, ending in a slash
  Invoke-RestMethod -Method Post -Uri ($api + "seed") -ContentType "application/json" `
    -Infile "C:\path\to\DSP-email-content-YYYY-MM-DD.json"
  ```
  This overwrites the cloud content (idempotent). Refresh the app to see it. You can also use the
  app's own **Import** button, which now seeds the shared cloud instead of just your browser.

---

## Turning on the optional passphrase (lock it down later)

By default the app is open: anyone with the (unguessable) CloudFront URL can read/edit. To require a
shared passphrase — **no frontend redeploy needed**:

1. Set the `APP_PASSPHRASE` environment variable on the Lambda. Easiest via the AWS Console
   (Lambda → the `...ApiFn...` function → Configuration → Environment variables → add
   `APP_PASSPHRASE = your-passphrase`), or via CLI:
   ```powershell
   $fn = (aws lambda list-functions --query "Functions[?contains(FunctionName,'ApiFn')].FunctionName" --output text)
   aws lambda update-function-configuration --function-name $fn `
     --environment "Variables={TABLE_NAME=dsp-email-map,DOC_ID=default,APP_PASSPHRASE=your-passphrase}"
   ```
   (Include the existing `TABLE_NAME` and `DOC_ID` vars in the same call — `update-function-configuration`
   replaces the whole environment block.)
2. Share the passphrase with Krista. The app will prompt for it once per browser session and remember
   it in `sessionStorage`. To go back to open access, remove the `APP_PASSPHRASE` variable.

---

## API reference (Lambda Function URL)

| Method & path        | Purpose                                              |
|----------------------|------------------------------------------------------|
| `GET /state`         | `{ emails:[...], splitNote, engNotes }`              |
| `PUT /email/{id}`    | upsert one email (full email object incl. `listKey`,`order`) |
| `DELETE /email/{id}` | delete one email                                     |
| `PUT /meta/{key}`    | set `splitNote` or `engNotes` (`{ value }`)          |
| `POST /seed`         | bulk overwrite from an exported (nested) map JSON    |

Data model (DynamoDB `dsp-email-map`, on-demand): PK `docId` (default `"default"`), SK `itemId`.
Email items use `SK = email#<id>`; meta items use `SK = meta#splitNote` / `meta#engNotes`.

---

## Tear-down

```powershell
cd infra
cdk destroy
```

This removes the Lambda, Function URL, S3 bucket, and CloudFront distribution. **The DynamoDB table
is retained on purpose** (so content can't be lost by accident) — delete it manually in the DynamoDB
console if you really want it gone.
