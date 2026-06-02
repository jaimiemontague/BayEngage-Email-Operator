"""
BayEngage Base URL Probe (v2)
==============================
Tests candidate base URLs with BOTH form-encoded AND JSON body formats,
since the BayEngage help article shows JSON format for the auth call.
Run this once — share the output with Claude to update the main scripts.
"""

import requests
import os

CLIENT_ID     = os.environ.get("BAYENGAGE_CLIENT_ID")
CLIENT_SECRET = os.environ.get("BAYENGAGE_CLIENT_SECRET")

# Candidates in order of likelihood
CANDIDATES = [
    "https://app.bayengage.com",
    "https://app.bayengage.com/api",
    "https://app.bayengage.com/api/v2",
    "https://api.bayengage.com",
    "https://api.bayengage.com/v2",
    "https://api.targetbay.com",
    "https://api.targetbay.com/v2",
    "https://app.targetbay.com",
    "https://app.targetbay.com/api/v2",
]

FORM_PAYLOAD = {
    "client_id":     None,   # filled in below
    "client_secret": None,
    "grant_type":    "client_credentials",
    "scope":         "read_customers",
}

JSON_PAYLOAD = {
    "client_id":     None,
    "client_secret": None,
    "grant_type":    "client_credentials",
    "scope":         "read_customers",
}

print("=" * 65)
print("BayEngage Base URL Probe  (tries form-encoded AND JSON)")
print("=" * 65)
print()

if not CLIENT_ID or not CLIENT_SECRET:
    print("ERROR: BAYENGAGE_CLIENT_ID or BAYENGAGE_CLIENT_SECRET not set.")
    input("Press Enter to exit...")
    raise SystemExit(1)

print(f"CLIENT_ID     : {CLIENT_ID[:6]}... (set)")
print(f"CLIENT_SECRET : {CLIENT_SECRET[:4]}... (set)")
print()

def is_success(status, text):
    """Returns True if the response looks like the right endpoint."""
    if status == 200:
        return True
    if status in (400, 401, 422):
        low = text.lower()
        # OAuth errors like "invalid_client" mean the URL is right, creds may be wrong
        if any(k in low for k in ["invalid", "error", "unauthorized", "grant", "scope"]):
            return True
    return False

winner = None
winner_format = None

for base in CANDIDATES:
    url = f"{base}/oauth2/token"
    print(f"Trying: {url}")

    # --- Form-encoded (standard OAuth2) ---
    try:
        payload = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                   "grant_type": "client_credentials", "scope": "read_customers"}
        r = requests.post(url, data=payload, timeout=8)
        print(f"  form-encoded → {r.status_code}  {r.text[:120]}")
        if is_success(r.status_code, r.text):
            winner = base
            winner_format = "form-encoded"
            if r.status_code == 200:
                print(f"  ✓ TOKEN: {r.json().get('access_token','')[:30]}...")
            break
    except requests.exceptions.ConnectionError:
        print(f"  form-encoded → connection error")
    except requests.exceptions.Timeout:
        print(f"  form-encoded → timed out")

    if winner:
        break

    # --- JSON body (as shown in BayEngage help article) ---
    try:
        payload = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                   "grant_type": "client_credentials", "scope": "read_customers"}
        r = requests.post(url, json=payload, timeout=8)
        print(f"  json body    → {r.status_code}  {r.text[:120]}")
        if is_success(r.status_code, r.text):
            winner = base
            winner_format = "json"
            if r.status_code == 200:
                print(f"  ✓ TOKEN: {r.json().get('access_token','')[:30]}...")
            break
    except requests.exceptions.ConnectionError:
        print(f"  json body    → connection error")
    except requests.exceptions.Timeout:
        print(f"  json body    → timed out")

    print()

print()
print("=" * 65)
if winner:
    print(f"RESULT:")
    print(f"  Base URL : {winner}")
    print(f"  Format   : {winner_format}")
    print()
    print("Share this output with Claude to update the scripts.")
else:
    print("RESULT: None of the candidates worked.")
    print("Please share the FULL output above with Claude.")
print("=" * 65)

input("\nPress Enter to close...")
