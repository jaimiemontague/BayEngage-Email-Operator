"""
BayEngage Unengaged Contact Cleanup Script
==========================================
Fetches all contacts, finds any with a specific custom field value
flagging them as unengaged, and deletes them.

CONFIRMED API DETAILS (tested 2026-05-18):
  Token URL : https://auth.targetbay.com/oauth2/token
  API base  : https://api.bayengage.com/api/v2
  Auth      : OAuth2 client credentials (form-encoded POST)
  custom_fields format: flat dict  e.g. {"field_name": "value"}
  platform_customer_id: null for most contacts — script falls back to customer_id

SETUP:
  Set these Windows environment variables:
    BAYENGAGE_CLIENT_ID     -- your v2 Client ID
    BAYENGAGE_CLIENT_SECRET -- your v2 Client Secret
  (Win+R -> sysdm.cpl -> Advanced -> Environment Variables)

MODES:
  DIAGNOSTIC = True   -> print raw page-1 JSON and exit (confirm structure)
  TEST_EMAIL  = "..."  -> look up one contact by email and exit
  DRY_RUN     = True   -> full scan, print who WOULD be deleted — safe
  DRY_RUN     = False  -> LIVE: actually deletes matching contacts

Recommended first-run order:
  1. DIAGNOSTIC = True  — confirm JSON looks right
  2. DRY_RUN = True     — review who would be removed
  3. DRY_RUN = False    — go live
"""

import requests
import os
import time
import json
import sys
from datetime import datetime

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"

# The custom field your BayEngage automation sets on unengaged new leads.
# Must match EXACTLY (case-sensitive) what BayEngage stores.
TARGET_FIELD_KEY   = "unengaged"   # custom field name set by BayEngage onboarding automation
TARGET_FIELD_VALUE = "True"        # value written when contact hasn't clicked any of first 4 emails

DIAGNOSTIC = False   # True: print raw page-1 response and exit
TEST_EMAIL  = ""     # Non-empty: look up this email and exit
DRY_RUN     = False  # True: safe preview  |  False: live deletions
# NOTE: The BayEngage v2 API confirmed that segment membership does NOT appear in a
# contact's "lists" array — segments are dynamic filters only. The safety filter is
# therefore the custom field alone: only contacts with TARGET_FIELD_KEY = TARGET_FIELD_VALUE
# will ever be deleted. That field is set exclusively by the onboarding automation.

# ---------------------------------------------------------------------------
# CREDENTIALS (from Windows environment variables)
# ---------------------------------------------------------------------------

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")


def check_credentials():
    missing = [k for k, v in [("BAYENGAGE_CLIENT_ID", CLIENT_ID),
                               ("BAYENGAGE_CLIENT_SECRET", CLIENT_SECRET)] if not v]
    if missing:
        print("ERROR: Missing environment variable(s):", ", ".join(missing))
        print("  Win+R -> sysdm.cpl -> Advanced -> Environment Variables")
        raise SystemExit(1)

def check_safety_guard():
    """Confirm the custom field filter is configured before running cleanup."""
    if not TARGET_FIELD_KEY.strip() or not TARGET_FIELD_VALUE.strip():
        print("=" * 60)
        print("SAFETY GUARD: TARGET_FIELD_KEY or TARGET_FIELD_VALUE is not set.")
        print("  These must match the custom field your BayEngage automation sets")
        print("  on unengaged contacts (e.g. 'unengaged' = 'True').")
        print("=" * 60)
        raise SystemExit(1)

# ---------------------------------------------------------------------------
# AUTH
# ---------------------------------------------------------------------------

def get_access_token(scope: str) -> str:
    """Exchange client credentials for a bearer token."""
    resp = requests.post(TOKEN_URL, data={
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type":    "client_credentials",
        "scope":         scope,
    }, timeout=15)
    if resp.status_code != 200:
        print(f"AUTH FAILED [{resp.status_code}]")
        print(f"  URL:      {TOKEN_URL}")
        print(f"  Response: {resp.text[:500]}")
        raise SystemExit(1)
    return resp.json()["access_token"]

# ---------------------------------------------------------------------------
# API CALLS
# ---------------------------------------------------------------------------

def get_customers_page(token: str, page: int = 1, limit: int = 100,
                       filter_email: str = None) -> dict:
    """Fetch one page of contacts including custom fields and list memberships."""
    headers = {"Authorization": f"Bearer {token}"}
    params  = {
        "page":                  page,
        "limit":                 limit,
        "fields[custom_fields]": "*",
        "fields[lists]":         "*",
        "fields[tags]":          "*",
    }
    if filter_email:
        params["filter_by[email]"] = filter_email

    resp = requests.get(f"{BASE_URL}/customers", headers=headers,
                        params=params, timeout=30)
    if resp.status_code != 200:
        print(f"GET /customers failed [{resp.status_code}]: {resp.text[:500]}")
        raise SystemExit(1)
    return resp.json()


def delete_customer(token: str, customer: dict) -> bool:
    """
    Delete a contact. Uses platform_customer_id if available, falls back to
    customer_id (confirmed that platform_customer_id is null for most contacts).
    """
    email       = customer.get("email", "unknown")
    platform_id = customer.get("platform_customer_id")
    internal_id = customer.get("customer_id")
    delete_id   = platform_id if platform_id is not None else internal_id

    if DRY_RUN:
        print(f"  [DRY RUN] Would delete: {email}  (id={delete_id})")
        return True

    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.delete(f"{BASE_URL}/customer/{delete_id}",
                           headers=headers, timeout=15)
    if resp.status_code == 200:
        print(f"  ✓ Deleted: {email}  (id={delete_id})")
        return True
    else:
        print(f"  ✗ Failed to delete {email} (id={delete_id}): "
              f"[{resp.status_code}] {resp.text[:200]}")
        return False

# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

def contact_matches_target(customer: dict) -> bool:
    """
    Returns True if the contact has TARGET_FIELD_KEY set to TARGET_FIELD_VALUE.
    Confirmed: BayEngage segments are dynamic filters and do NOT stamp a segment
    UUID onto the contact's 'lists' array, so the custom field is the sole filter.
    Confirmed custom_fields format is a flat dict: {"field_name": "value"}.
    """
    custom_fields = customer.get("custom_fields", {})

    if isinstance(custom_fields, dict):
        val = custom_fields.get(TARGET_FIELD_KEY, "")
        return str(val).strip().lower() == TARGET_FIELD_VALUE.strip().lower()

    if isinstance(custom_fields, list):
        for field in custom_fields:
            if (field.get("name") == TARGET_FIELD_KEY and
                    str(field.get("value", "")).strip().lower()
                    == TARGET_FIELD_VALUE.strip().lower()):
                return True

    return False


def print_contact(customer: dict):
    """Pretty-print a single contact record."""
    print(f"  Name:          {customer.get('first_name', '')} {customer.get('last_name', '')}")
    print(f"  Email:         {customer.get('email', '')}")
    print(f"  Status:        {customer.get('email_status', '')}")
    print(f"  customer_id:   {customer.get('customer_id')}")
    print(f"  platform_id:   {customer.get('platform_customer_id')}")
    print(f"  Created:       {customer.get('created_at', '')}")
    print(f"  Lists (IDs):   {customer.get('lists', [])}")
    print(f"  Segments:      {customer.get('segments', '(field not returned)')}")
    print(f"  Tags:          {customer.get('tags', [])}")
    print(f"  Custom fields: {json.dumps(customer.get('custom_fields', {}), indent=4)}")
    print(f"  RAW keys:      {list(customer.keys())}")

# ---------------------------------------------------------------------------
# MODES
# ---------------------------------------------------------------------------

def run_diagnostic():
    print("=== DIAGNOSTIC MODE ===")
    print(f"  Token URL : {TOKEN_URL}")
    print(f"  API base  : {BASE_URL}\n")
    token = get_access_token("read_customers")
    data  = get_customers_page(token, page=1, limit=3)
    print(json.dumps(data, indent=2))
    print("\n=== END DIAGNOSTIC ===")


def run_test_email(email: str):
    print(f"=== TEST: Looking up {email} ===\n")
    token = get_access_token("read_customers")
    data  = get_customers_page(token, page=1, limit=5, filter_email=email)
    customers = data.get("data", {}).get("customers", [])
    if not customers:
        print(f"No contact found for: {email}")
        print(json.dumps(data, indent=2))
        return
    print(f"Found {len(customers)} contact(s):\n")
    for c in customers:
        print_contact(c)
        print()


def run_cleanup():
    print("=== BAYENGAGE UNENGAGED CONTACT CLEANUP ===")
    print(f"  Filter       : custom field '{TARGET_FIELD_KEY}' = '{TARGET_FIELD_VALUE}'")
    print(f"  Mode         : {'DRY RUN — no contacts will be deleted' if DRY_RUN else '*** LIVE — contacts WILL be permanently deleted ***'}")
    print()

    read_token  = get_access_token("read_customers")
    write_token = get_access_token("write_customer") if not DRY_RUN else None

    page           = 1
    total_checked  = 0
    total_matched  = 0
    total_deleted  = 0

    while True:
        print(f"Fetching page {page}...")
        data      = get_customers_page(read_token, page=page, limit=100)
        page_data = data.get("data", {})
        customers = page_data.get("customers", [])

        if not customers:
            print("  No contacts on this page — done.")
            break

        current_page = int(page_data.get("current_page", page))
        last_page    = int(page_data.get("last_page", page))
        total        = page_data.get("total", "?")
        print(f"  Page {current_page}/{last_page}  |  {len(customers)} contacts  |  {total} total in account")

        for customer in customers:
            total_checked += 1
            if contact_matches_target(customer):
                total_matched += 1
                token_to_use = write_token if write_token else read_token
                if delete_customer(token_to_use, customer):
                    total_deleted += 1
                time.sleep(0.2)  # rate limiting

        if current_page >= last_page:
            print("  Reached last page.")
            break

        page += 1
        time.sleep(0.5)

    print()
    print("=== CLEANUP COMPLETE ===")
    print(f"  Contacts checked : {total_checked}")
    print(f"  Matched criteria : {total_matched}")
    print(f"  {'Would delete' if DRY_RUN else 'Deleted'}        : {total_deleted}")
    if DRY_RUN:
        print("\n  This was a DRY RUN. Set DRY_RUN = False to execute live.")

# ---------------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Set up logging — mirror all output to a timestamped file in the logs/ folder
    os.makedirs("logs", exist_ok=True)
    log_filename = os.path.join("logs", datetime.now().strftime("cleanup_%Y-%m-%d_%H%M%S.txt"))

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

    log_file = open(log_filename, "w", encoding="utf-8")
    sys.stdout = Tee(sys.__stdout__, log_file)
    sys.stderr = Tee(sys.__stderr__, log_file)

    print(f"Log file: {os.path.abspath(log_filename)}")
    print(f"Started : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    try:
        check_credentials()

        if DIAGNOSTIC:
            run_diagnostic()
        elif TEST_EMAIL:
            run_test_email(TEST_EMAIL)
        else:
            check_safety_guard()   # blocks if TARGET_LIST_ID not set
            run_cleanup()
    finally:
        print(f"\nFinished: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        log_file.close()
        sys.stdout = sys.__stdout__
        sys.stderr = sys.__stderr__
        print(f"Results saved to: {os.path.abspath(log_filename)}")
