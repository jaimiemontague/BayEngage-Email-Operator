"""
BayEngage List & Segment ID Finder
====================================
Calls GET /lists-segments/all to enumerate every list and segment
in your BayEngage account, printing each one with its list_uuid
and title.

The list_uuid is what you paste into TARGET_LIST_ID in bayengage_cleanup.py.

Scope required: read_list_segment  (already in your granted scope)
"""

import requests
import os
import json

TOKEN_URL = "https://auth.targetbay.com/oauth2/token"
BASE_URL  = "https://api.bayengage.com/api/v2"

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")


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


def get_all_segments(token: str) -> list:
    headers = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{BASE_URL}/lists-segments/all",
                     headers=headers, timeout=30)
    if r.status_code != 200:
        print(f"GET /lists-segments/all failed [{r.status_code}]: {r.text[:500]}")
        # Try printing raw so we can debug
        print("\nRaw response:")
        print(r.text[:2000])
        raise SystemExit(1)
    data = r.json()
    # Try common response shapes
    if isinstance(data, list):
        return data
    if "data" in data:
        inner = data["data"]
        if isinstance(inner, list):
            return inner
        if "lists_segments" in inner:
            return inner["lists_segments"]
        if "lists" in inner:
            return inner["lists"]
    # Fallback — dump the whole response so we can inspect
    print("\n⚠ Unexpected response shape. Full JSON:")
    print(json.dumps(data, indent=2)[:3000])
    raise SystemExit(1)


# ── Main ──────────────────────────────────────────────────────────

sep("=")
print("BayEngage List & Segment Finder")
sep("=")

if not CLIENT_ID or not CLIENT_SECRET:
    print("ERROR: BAYENGAGE_CLIENT_ID or BAYENGAGE_CLIENT_SECRET not set.")
    print("  Win+R -> sysdm.cpl -> Advanced -> Environment Variables")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

token = get_token("read_list_segment")
print("✓ Authenticated\n")

segments = get_all_segments(token)
print(f"Found {len(segments)} list(s)/segment(s):\n")
sep()

for item in segments:
    uuid  = item.get("list_uuid") or item.get("uuid") or item.get("id") or "?"
    title = item.get("title") or item.get("name") or "(no title)"
    lid   = item.get("list_id") or item.get("id") or "?"
    kind  = item.get("type") or item.get("list_type") or ""
    print(f"  Title    : {title}")
    print(f"  UUID     : {uuid}   ← paste this into TARGET_LIST_ID")
    print(f"  list_id  : {lid}")
    if kind:
        print(f"  Type     : {kind}")
    sep()

print()
print("Copy the UUID next to your unengaged segment into bayengage_cleanup.py:")
print('  TARGET_LIST_ID = "<uuid here>"')
print()
input("Press Enter to close...")
