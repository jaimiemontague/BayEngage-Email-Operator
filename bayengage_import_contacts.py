"""
BayEngage Contact Importer
===========================
Reads a CSV of contacts and creates/updates each one in BayEngage,
adding them to the specified list.

CSV format expected:
  first_name, email, dementia_caregiving_for, dementia_stage

CONFIGURATION:
  Set TARGET_LIST_ID to the list UUID you want contacts added to.
  Set CSV_PATH to the full path of your CSV file.
  Set DRY_RUN = True to preview without making any changes.

CREDENTIALS (Windows environment variables):
  BAYENGAGE_CLIENT_ID
  BAYENGAGE_CLIENT_SECRET
"""

import requests
import os
import csv
import sys
import json
import time
import uuid
from datetime import datetime

# ---------------------------------------------------------------------------
# CONFIGURATION — edit these
# ---------------------------------------------------------------------------

CSV_PATH       = r"C:\Users\Jaimie Montague\OneDrive\DCME\AI and Automation\DSP BayEngage Dev Ops\BayEngage Email Operator\Test leads.csv"
TARGET_LIST_ID = "1865baa7793d"   # List UUID to add all contacts to
DRY_RUN        = False             # True = preview only, False = live

# ---------------------------------------------------------------------------
# API SETTINGS
# ---------------------------------------------------------------------------

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")

# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

def sep(char="-", width=65):
    print(char * width)

def get_token(scope: str) -> str:
    r = requests.post(TOKEN_URL, data={
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type":    "client_credentials",
        "scope":         scope,
    }, timeout=15)
    if r.status_code != 200:
        print(f"AUTH FAILED [{r.status_code}]: {r.text[:400]}")
        raise SystemExit(1)
    return r.json()["access_token"]

def create_contact(token: str, row: dict) -> tuple:
    """
    POST /customer to create or update a contact.
    Returns (success: bool, response_text: str)
    """
    payload = {
        "platform_customer_id": str(uuid.uuid5(uuid.NAMESPACE_URL, row["email"].strip().lower())),  # deterministic — same email always gives same ID
        "source":               "api",
        "email":                row["email"].strip(),
        "first_name":           row["first_name"].strip(),
        "email_subscription":   "active",
        "list_id":              TARGET_LIST_ID,
        "custom_fields": [
            {"dementia_caregiving_for": row.get("dementia_caregiving_for", "").strip()},
            {"dementia_stage":          row.get("dementia_stage", "").strip()},
        ],
    }

    if DRY_RUN:
        print(f"  [DRY RUN] Would create: {payload['email']}")
        print(f"            Name         : {payload['first_name']}")
        print(f"            List ID      : {payload['list_id']}")
        print(f"            Custom fields: {json.dumps(payload['custom_fields'])}")
        return True, "dry run"

    headers = {"Authorization": f"Bearer {token}"}
    r = requests.post(f"{BASE_URL}/customer", json=payload,
                      headers=headers, timeout=15)
    success = r.status_code in (200, 201)
    return success, r.text

# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main():
    sep("=")
    print("BayEngage Contact Importer")
    sep("=")
    print(f"  CSV         : {CSV_PATH}")
    print(f"  List ID     : {TARGET_LIST_ID}")
    print(f"  Mode        : {'DRY RUN — no contacts will be created' if DRY_RUN else '*** LIVE — contacts WILL be created/updated ***'}")
    print()

    # Check credentials
    if not CLIENT_ID or not CLIENT_SECRET:
        print("ERROR: BAYENGAGE_CLIENT_ID or BAYENGAGE_CLIENT_SECRET not set.")
        print("  Win+R -> sysdm.cpl -> Advanced -> Environment Variables")
        input("\nPress Enter to exit...")
        raise SystemExit(1)

    # Check CSV exists
    if not os.path.exists(CSV_PATH):
        print(f"ERROR: CSV not found: {CSV_PATH}")
        input("\nPress Enter to exit...")
        raise SystemExit(1)

    # Read CSV
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        contacts = [row for row in reader]

    print(f"  Contacts in CSV : {len(contacts)}")
    sep()

    if not contacts:
        print("No contacts found in CSV. Exiting.")
        input("\nPress Enter to exit...")
        raise SystemExit(0)

    # Authenticate
    token = get_token("write_customer") if not DRY_RUN else get_token("read_customers")
    print(f"✓ Authenticated\n")

    # Import each contact
    success_count = 0
    fail_count    = 0
    failures      = []

    for i, row in enumerate(contacts, 1):
        email = row.get("email", "").strip()
        if not email:
            print(f"  Row {i}: Skipping — no email address.")
            continue

        print(f"  [{i}/{len(contacts)}] {email} ...", end=" ")
        ok, resp_text = create_contact(token, row)

        if ok:
            success_count += 1
            if not DRY_RUN:
                print("✓")
        else:
            fail_count += 1
            failures.append((email, resp_text))
            print(f"✗  [{resp_text[:120]}]")

        if not DRY_RUN:
            time.sleep(0.3)  # gentle rate limiting

    # Summary
    print()
    sep("=")
    print("IMPORT COMPLETE")
    sep("=")
    print(f"  {'Would create' if DRY_RUN else 'Created/updated'} : {success_count}")
    print(f"  Failed                       : {fail_count}")

    if failures:
        print("\nFailed contacts:")
        for email, reason in failures:
            print(f"  {email}: {reason[:200]}")

    if DRY_RUN:
        print("\n  This was a DRY RUN. Set DRY_RUN = False to go live.")

    print()

if __name__ == "__main__":
    # Mirror output to a timestamped log file
    os.makedirs("logs", exist_ok=True)
    log_filename = os.path.join("logs", datetime.now().strftime("import_%Y-%m-%d_%H%M%S.txt"))

    class Tee:
        def __init__(self, *streams):
            self.streams = streams
        def write(self, data):
            for s in self.streams:
                s.write(data)
                s.flush()
        def flush(self):
            for s in self.streams:
                s.flush()

    log_file   = open(log_filename, "w", encoding="utf-8")
    sys.stdout = Tee(sys.__stdout__, log_file)
    sys.stderr = Tee(sys.__stderr__, log_file)

    print(f"Log file : {os.path.abspath(log_filename)}")
    print(f"Started  : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    try:
        main()
    finally:
        print(f"Finished : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        log_file.close()
        sys.stdout = sys.__stdout__
        sys.stderr = sys.__stderr__
        input("\nPress Enter to close...")
