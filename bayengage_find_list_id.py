"""
BayEngage List ID Finder
=========================
Pulls two contacts and compares their list memberships to identify
which hash ID belongs to the unengaged segment.
"""

import requests
import os
import json

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"

EMAIL_IN_SEGMENT     = "Testcontact1@gmail.com"      # on unengaged segment + Jaimie and Krista
EMAIL_NOT_IN_SEGMENT = "jaimiec.montague@gmail.com"  # on Jaimie and Krista only

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")

def get_token():
    r = requests.post(TOKEN_URL, data={
        "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
        "grant_type": "client_credentials", "scope": "read_customers",
    }, timeout=15)
    r.raise_for_status()
    return r.json()["access_token"]

def lookup(token, email):
    r = requests.get(f"{BASE_URL}/customers", headers={"Authorization": f"Bearer {token}"},
        params={"filter_by[email]": email, "fields[lists]": "*"}, timeout=15)
    r.raise_for_status()
    customers = r.json().get("data", {}).get("customers", [])
    return customers[0] if customers else None

def sep(): print("-" * 55)

sep()
print("BayEngage List ID Finder")
sep()

token = get_token()
print("✓ Authenticated\n")

c1 = lookup(token, EMAIL_IN_SEGMENT)
c2 = lookup(token, EMAIL_NOT_IN_SEGMENT)

if not c1:
    print(f"✗ Contact not found: {EMAIL_IN_SEGMENT}")
    input("\nPress Enter to exit..."); raise SystemExit(1)
if not c2:
    print(f"✗ Contact not found: {EMAIL_NOT_IN_SEGMENT}")
    input("\nPress Enter to exit..."); raise SystemExit(1)

lists1 = set(c1.get("lists", []))
lists2 = set(c2.get("lists", []))

print(f"Contact 1 ({EMAIL_IN_SEGMENT})")
print(f"  Lists: {sorted(lists1)}\n")

print(f"Contact 2 ({EMAIL_NOT_IN_SEGMENT})")
print(f"  Lists: {sorted(lists2)}\n")

sep()
shared   = lists1 & lists2
only_in1 = lists1 - lists2
only_in2 = lists2 - lists1

print(f"Shared lists (both contacts):         {sorted(shared)}")
print(f"Only in Contact 1 (unengaged segment): {sorted(only_in1)}")
print(f"Only in Contact 2:                    {sorted(only_in2)}")
sep()

if len(only_in1) == 1:
    segment_id = list(only_in1)[0]
    print(f"\n✓ UNENGAGED SEGMENT ID: {segment_id}")
    print(f"\n  Copy this into bayengage_cleanup.py:")
    print(f'  TARGET_LIST_ID = "{segment_id}"')
elif len(only_in1) == 0:
    print("\n⚠ No unique list found — both contacts are on identical lists.")
    print("  Make sure Testcontact1 was added to the unengaged segment in BayEngage.")
else:
    print(f"\n⚠ Multiple unique list IDs found for Contact 1: {sorted(only_in1)}")
    print("  One of these is the unengaged segment. Check BayEngage to confirm which.")

input("\nPress Enter to close...")
