"""
DSP Email System Map — single Lambda backing the hosted app.

Exposed via a Lambda Function URL (payload format 2.0). Routes on method + path:

    GET    /state            -> { emails:[...], splitNote, engNotes }
    PUT    /email/{id}        -> upsert one email (full email object in body)
    DELETE /email/{id}        -> delete one email
    PUT    /meta/{key}        -> set splitNote or engNotes ({ value })
    POST   /seed              -> bulk overwrite from an exported (nested) map JSON

Data lives in one DynamoDB table (PK docId, SK itemId):
    email items: SK = "email#<id>"   attrs: listKey, order(N), label, subject,
                                            preview, body, cta, link, status, notes, id
    meta items:  SK = "meta#splitNote" / "meta#engNotes"  attr: value

Optional auth: if env var APP_PASSPHRASE is set, every request must send a matching
`x-app-key` header, else 401. If unset, all requests are allowed (default).

CORS is configured on the Function URL itself (see the CDK stack), so the service adds
CORS headers to every response — we do not set them here.
"""

import base64
import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

TABLE_NAME = os.environ["TABLE_NAME"]
DOC_ID = os.environ.get("DOC_ID", "default")
PASSPHRASE = os.environ.get("APP_PASSPHRASE")  # None/"" => open access

_table = boto3.resource("dynamodb").Table(TABLE_NAME)

EMAIL_FIELDS = ("label", "subject", "preview", "body", "cta", "link", "status", "notes", "scheduledDate")
META_KEYS = ("splitNote", "engNotes")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def _json_default(o):
    if isinstance(o, Decimal):
        return int(o) if o % 1 == 0 else float(o)
    raise TypeError(f"not serializable: {type(o)}")


def _parse_body(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def _authorized(event):
    if not PASSPHRASE:
        return True
    headers = event.get("headers") or {}
    # Function URL lowercases header names.
    return headers.get("x-app-key") == PASSPHRASE


def _all_items():
    items, kwargs = [], {"KeyConditionExpression": Key("docId").eq(DOC_ID)}
    while True:
        resp = _table.query(**kwargs)
        items.extend(resp.get("Items", []))
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            return items
        kwargs["ExclusiveStartKey"] = lek


# --------------------------------------------------------------------------- #
# route handlers
# --------------------------------------------------------------------------- #
def get_state():
    emails, split_note, eng_notes = [], "", ""
    for it in _all_items():
        sk = it.get("itemId", "")
        if sk.startswith("email#"):
            emails.append(
                {
                    "id": it.get("id") or sk[len("email#"):],
                    "listKey": it.get("listKey", ""),
                    "order": int(it["order"]) if "order" in it else 0,
                    "label": it.get("label", ""),
                    "subject": it.get("subject", ""),
                    "preview": it.get("preview", ""),
                    "body": it.get("body", ""),
                    "cta": it.get("cta", ""),
                    "link": it.get("link", ""),
                    "status": it.get("status", "todo"),
                    "notes": it.get("notes", ""),
                    "scheduledDate": it.get("scheduledDate", ""),
                }
            )
        elif sk == "meta#splitNote":
            split_note = it.get("value", "")
        elif sk == "meta#engNotes":
            eng_notes = it.get("value", "")
    emails.sort(key=lambda e: e["order"])
    return _resp(200, {"emails": emails, "splitNote": split_note, "engNotes": eng_notes})


def put_email(email_id, body):
    item = {
        "docId": DOC_ID,
        "itemId": f"email#{email_id}",
        "id": email_id,
        "listKey": body.get("listKey", ""),
        "order": int(body.get("order", 0)),
    }
    for f in EMAIL_FIELDS:
        item[f] = body.get(f, "") or ""
    _table.put_item(Item=item)
    return _resp(200, {"ok": True})


def delete_email(email_id):
    _table.delete_item(Key={"docId": DOC_ID, "itemId": f"email#{email_id}"})
    return _resp(200, {"ok": True})


def put_meta(key, body):
    if key not in META_KEYS:
        return _resp(400, {"error": f"unknown meta key '{key}'"})
    _table.put_item(
        Item={"docId": DOC_ID, "itemId": f"meta#{key}", "value": body.get("value", "") or ""}
    )
    return _resp(200, {"ok": True})


def seed(doc):
    """Idempotent overwrite from a nested exported map document."""
    # 1) wipe everything for this doc
    existing = _all_items()
    with _table.batch_writer() as bw:
        for it in existing:
            bw.delete_item(Key={"docId": DOC_ID, "itemId": it["itemId"]})

    # 2) flatten the nested tree into per-email items
    flat = []  # (listKey, order, email)
    onboarding = doc.get("onboarding", {}) or {}
    for i, e in enumerate(onboarding.get("preSplit", []) or []):
        flat.append(("pre", i, e))
    for t in onboarding.get("tracks", []) or []:
        lk = "track:" + str(t.get("id", ""))
        for i, e in enumerate(t.get("emails", []) or []):
            flat.append((lk, i, e))
    weekly = doc.get("weekly", {}) or {}
    for key in ("reels", "connection", "win"):
        lane = weekly.get(key, {}) or {}
        for i, e in enumerate(lane.get("emails", []) or []):
            flat.append((key, i, e))

    # 3) write emails + meta
    with _table.batch_writer() as bw:
        for listKey, order, e in flat:
            eid = str(e.get("id") or f"{listKey}-{order}")
            item = {
                "docId": DOC_ID,
                "itemId": f"email#{eid}",
                "id": eid,
                "listKey": listKey,
                "order": order,
            }
            for f in EMAIL_FIELDS:
                item[f] = e.get(f, "") or ""
            bw.put_item(Item=item)
        for key in META_KEYS:
            bw.put_item(
                Item={"docId": DOC_ID, "itemId": f"meta#{key}", "value": doc.get(key, "") or ""}
            )

    return _resp(200, {"ok": True, "count": len(flat)})


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def handler(event, context):
    if not _authorized(event):
        return _resp(401, {"error": "unauthorized"})

    method = (event.get("requestContext", {}).get("http", {}).get("method") or "GET").upper()
    path = event.get("rawPath", "/") or "/"
    seg = [s for s in path.split("/") if s]

    try:
        if method == "GET" and seg == ["state"]:
            return get_state()
        if method == "PUT" and len(seg) == 2 and seg[0] == "email":
            return put_email(seg[1], _parse_body(event))
        if method == "DELETE" and len(seg) == 2 and seg[0] == "email":
            return delete_email(seg[1])
        if method == "PUT" and len(seg) == 2 and seg[0] == "meta":
            return put_meta(seg[1], _parse_body(event))
        if method == "POST" and seg == ["seed"]:
            return seed(_parse_body(event))
        return _resp(404, {"error": f"no route for {method} /{'/'.join(seg)}"})
    except json.JSONDecodeError:
        return _resp(400, {"error": "invalid JSON body"})
    except Exception as exc:  # noqa: BLE001 — surface a clean error to the client
        print(f"ERROR handling {method} {path}: {exc!r}")
        return _resp(500, {"error": "internal error"})
