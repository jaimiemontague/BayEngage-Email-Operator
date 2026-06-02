"""
BayEngage API Connection Test
==============================
Run this to verify:
  1. Your environment variables are set correctly
  2. The base URL and authentication work
  3. The "Just Jaimie" contact can be fetched

This is a read-only test — it will NOT modify or delete anything.
"""

import requests
import os
import json

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"
TEST_EMAIL = "kristamesenbrink@dementiasuccesspath.com"

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")

def separator():
    print("-" * 60)

# ── Step 1: Check env vars ─────────────────────────────────────
separator()
print("STEP 1: Checking environment variables")
separator()
print(f"  BAYENGAGE_CLIENT_ID     : {'✓ SET' if CLIENT_ID else '✗ NOT SET'}")
print(f"  BAYENGAGE_CLIENT_SECRET : {'✓ SET' if CLIENT_SECRET else '✗ NOT SET'}")

if not CLIENT_ID or not CLIENT_SECRET:
    print()
    print("ERROR: One or both credentials are missing.")
    print("  Go to: Win+R -> sysdm.cpl -> Advanced -> Environment Variables")
    print("  Add: BAYENGAGE_CLIENT_ID and BAYENGAGE_CLIENT_SECRET")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

# ── Step 2: Authenticate ───────────────────────────────────────
separator()
print(f"STEP 2: Authenticating against {TOKEN_URL}")
separator()

try:
    resp = requests.post(TOKEN_URL, data={
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type":    "client_credentials",
        "scope":         "read_customers",
    }, timeout=15)
    print(f"  HTTP Status: {resp.status_code}")
    if resp.status_code == 200:
        token_data = resp.json()
        token = token_data.get("access_token", "")
        print(f"  ✓ Access token received (expires in {token_data.get('expires_in')}s)")
        print(f"  Scope granted: {token_data.get('scope')}")
    else:
        print(f"  ✗ Auth failed. Response body:")
        print(f"    {resp.text[:500]}")
        print()
        print("  Things to check:")
        print("  - Are BAYENGAGE_CLIENT_ID and BAYENGAGE_CLIENT_SECRET correct?")
        print("  - Is 'read_customers' in your allowed scopes in BayEngage settings?")
        input("\nPress Enter to exit...")
        raise SystemExit(1)
except requests.exceptions.ConnectionError as e:
    print(f"  ✗ CONNECTION ERROR — could not reach {TOKEN_URL}")
    print(f"    {e}")
    print()
    print("  The base URL may be wrong. Try checking BayEngage settings for the API endpoint.")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

# ── Step 3: Diagnostic — raw page 1 response ──────────────────
separator()
print("STEP 3: Raw page 1 response (limit=3) — checking JSON structure")
separator()

headers = {"Authorization": f"Bearer {token}"}
resp = requests.get(f"{BASE_URL}/customers", headers=headers, params={
    "page": 1, "limit": 3,
    "fields[custom_fields]": "*",
    "fields[lists]": "*",
}, timeout=15)
print(f"  HTTP Status: {resp.status_code}")
if resp.status_code == 200:
    raw = resp.json()
    print(json.dumps(raw, indent=2))
else:
    print(f"  ✗ Failed: {resp.text[:500]}")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

# ── Step 4: Look up Jaimie specifically ───────────────────────
separator()
print(f"STEP 4: Looking up test contact: {TEST_EMAIL}")
separator()

resp = requests.get(f"{BASE_URL}/customers", headers=headers, params={
    "filter_by[email]": TEST_EMAIL,
    "fields[custom_fields]": "*",
    "fields[lists]":         "*",
    "fields[tags]":          "*",
}, timeout=15)
print(f"  HTTP Status: {resp.status_code}")
if resp.status_code == 200:
    data = resp.json()
    customers = data.get("data", {}).get("customers", [])
    if customers:
        print(f"  ✓ Found {len(customers)} contact(s):\n")
        for c in customers:
            print(f"    Name:             {c.get('first_name', '')} {c.get('last_name', '')}")
            print(f"    Email:            {c.get('email', '')}")
            print(f"    Email status:     {c.get('email_status', '')}")
            print(f"    customer_id:      {c.get('customer_id')}")
            print(f"    platform_cust_id: {c.get('platform_customer_id')}")
            print(f"    Created:          {c.get('created_at', '')}")
            print(f"    Lists:            {json.dumps(c.get('lists', []), indent=6)}")
            print(f"    Tags:             {json.dumps(c.get('tags', []), indent=6)}")
            print(f"    Custom fields:    {json.dumps(c.get('custom_fields', []), indent=6)}")
    else:
        print(f"  No contact found for {TEST_EMAIL}")
        print("  Full response:")
        print(json.dumps(data, indent=2))
else:
    print(f"  ✗ Failed: {resp.text[:500]}")

separator()
print("TEST COMPLETE")
separator()
input("\nPress Enter to close this window...")
