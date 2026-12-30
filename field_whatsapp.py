"""WhatsApp straight from Meta (Cloud API), without a company such as Interakt between.

Meta calls /meta on the supervisor server. Photos then follow the same path as every other WhatsApp photo
(field_interakt): linked numbers only, one record for each message, unclear ones left to Accounts.
"""
import hmac
import html
import json
import os
import re
import secrets as random
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

import field_interakt as wa
from database import DATA, audit, connect, now, require, rows, transaction

router = APIRouter()
GRAPH = "https://graph.facebook.com/" + os.getenv("FIELD_WA_VERSION", "v27.0") + "/"
FILE = DATA / "secrets" / "meta_whatsapp.json"
VERIFY_FILE = DATA / "secrets" / "meta_verify"
META_HOSTS = (".fbsbx.com", ".facebook.com", ".fbcdn.net", ".whatsapp.net", ".whatsapp.com")
TOKEN_ENDED = "Meta does not accept the access token any more. The project manager must paste a new one under Connection. Photos sent in the last 7 days will then come in."
SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_meta_user(user TEXT PRIMARY KEY, phone TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fs_meta_state(id INTEGER PRIMARY KEY CHECK(id=1), checked TEXT NOT NULL DEFAULT '', problem TEXT NOT NULL DEFAULT '');
"""


class MetaError(httpx.HTTPError):
    """Meta said no, or could not be reached. `token` is true when a new access token is needed."""
    def __init__(self, message, token=False):
        super().__init__(message)
        self.token = token


def settings():
    try:
        return json.loads(FILE.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def write(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf8")
    tmp.chmod(0o600)
    tmp.replace(path)


def verify_word(make=False):
    """The word Meta must repeat when it first checks our address."""
    if make and not VERIFY_FILE.is_file():
        write(VERIFY_FILE, "fieldledger-" + random.token_hex(8))
    return VERIFY_FILE.read_text(encoding="utf8").strip() if VERIFY_FILE.is_file() else ""


def client():
    return httpx.Client(timeout=15, trust_env=False, follow_redirects=False)


def graph(method, path, token, **more):
    try:
        with client() as c:
            answer = c.request(method, GRAPH + path, headers={"Authorization": "Bearer " + token}, **more)
        data = answer.json()
    except httpx.HTTPError:
        raise MetaError("Meta could not be reached. Check the internet connection and try again.")
    except ValueError:
        raise MetaError("Meta gave an answer that could not be read.")
    if answer.is_success and isinstance(data, dict) and "error" not in data:
        return data
    error = data.get("error") if isinstance(data, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    if answer.status_code == 401 or code == 190:
        raise MetaError("Meta did not accept the access token.", token=True)
    if answer.status_code == 403 or code in (10, 200):
        raise MetaError("The access token has no permission for this WhatsApp account.", token=True)
    raise MetaError(f"Meta answered with error {code or answer.status_code}.")


def set_problem(text):
    with transaction() as db:
        db.execute("INSERT INTO fs_meta_state(id,problem) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET problem=excluded.problem", (text,))


def save(user, p):
    """Keep the settings only after Meta itself has accepted them."""
    require(user["role"] == "Signatory", "The project manager must set this up.")
    old = settings()
    new = {k: str(p.get(k) or "").strip() or old.get(k, "") for k in ("phone_id", "account_id", "token", "secret")}
    require(re.fullmatch(r"\d{8,25}", new["phone_id"]), "Copy the Phone number ID from Meta. It is a long number, not the phone number itself.")
    require(re.fullmatch(r"\d{8,25}", new["account_id"]), "Copy the WhatsApp Business account ID from Meta. It is a long number.")
    require(re.fullmatch(r"[A-Za-z0-9_|.-]{40,1000}", new["token"]), "Copy the whole access token from Meta, without spaces.")
    require(re.fullmatch(r"[0-9a-fA-F]{32}", new["secret"]), "Copy the App secret from Meta. It has 32 letters and numbers.")
    try:
        seen = graph("GET", new["phone_id"], new["token"], params=dict(fields="display_phone_number,verified_name,status"))
        graph("POST", new["account_id"] + "/subscribed_apps", new["token"])
    except MetaError as exc:
        raise ValueError(f"Not saved. {exc}" + (" Check both IDs." if "answered" in str(exc) else ""))
    new.update(number=seen.get("display_phone_number", ""), name=seen.get("verified_name", ""), status=seen.get("status", ""),
               replies=old.get("replies", False))
    write(FILE, json.dumps(new))
    with transaction() as db:
        db.execute("INSERT INTO fs_meta_state(id) VALUES(1) ON CONFLICT(id) DO UPDATE SET problem=''")
        db.execute("UPDATE fs_interakt_job SET due=0 WHERE state='Waiting' AND via='meta'")  # Photos that waited for a good token.
        audit(db, user["id"], "Connected WhatsApp straight to Meta", "fs_link", None, new["number"])
    return dict(number=new["number"], name=new["name"], status=new["status"])


def register(user, pin):
    """A new number must be switched on for this connection once, with a 6-digit PIN the office chooses."""
    require(user["role"] == "Signatory", "The project manager must set this up.")
    pin, s = str(pin or "").strip(), settings()
    require(s, "Save the details from Meta first.")
    require(re.fullmatch(r"\d{6}", pin), "Enter a 6-digit PIN.")
    try:
        graph("POST", s["phone_id"] + "/register", s["token"], json=dict(messaging_product="whatsapp", pin=pin))
        s["status"] = graph("GET", s["phone_id"], s["token"], params=dict(fields="status")).get("status", "")
    except MetaError as exc:
        raise ValueError(f"The number was not switched on. {exc}")
    write(FILE, json.dumps(s))
    with transaction() as db:
        audit(db, user["id"], "Switched on the WhatsApp number at Meta", "fs_link", None, s.get("number", ""))
    return dict(status=s["status"])


def change(db, user, p):
    require(user["role"] == "Signatory", "The project manager must set this up.")
    s = settings()
    if p.get("stop"):
        waiting = db.execute("SELECT count(*) FROM fs_interakt_job WHERE via='meta' AND state IN ('Waiting','Reading')").fetchone()[0]
        require(not waiting, f"{waiting} photo(s) from Meta are still being read. Wait a minute, then try again.")
        FILE.unlink(missing_ok=True)
        db.execute("DELETE FROM fs_meta_state")
        audit(db, user["id"], "Disconnected WhatsApp from Meta", "fs_link", None, s.get("number", ""))
    else:
        require(s, "Save the details from Meta first.")
        s["replies"] = bool(p.get("replies"))
        write(FILE, json.dumps(s))
        audit(db, user["id"], "Turned on WhatsApp replies" if s["replies"] else "Turned off WhatsApp replies", "fs_link", None, "Meta")
    return {"ok": True}


def state(db, user):
    s, kept = settings(), next(iter(rows(db, "SELECT checked,problem FROM fs_meta_state")), {})
    out = dict(on=bool(s), problem=kept.get("problem", "") if s else "")
    if user["role"] == "Signatory":
        out.update({k: s.get(k, "") for k in ("number", "name", "status", "phone_id", "account_id")},
                   replies=bool(s.get("replies")), checked=kept.get("checked", ""), verify=verify_word(make=True))
    return out


def download(media):
    """The photo itself. Meta keeps it for 7 days and gives a fresh address each time, good for 5 minutes."""
    s = settings()
    if not s:
        raise MetaError("Meta is not connected.")
    try:
        info = graph("GET", media, s["token"], params=dict(phone_number_id=s["phone_id"]))
        url = str(info.get("url") or "")
        host = urlsplit(url).hostname or ""
        # The token goes only to Meta's own servers.
        raw = wa.fetch(url, {"Authorization": "Bearer " + s["token"]} if host.endswith(META_HOSTS) else None)
    except MetaError as exc:
        if exc.token:
            set_problem(TOKEN_ENDED)
        raise
    with connect() as db:
        had = db.execute("SELECT 1 FROM fs_meta_state WHERE problem!=''").fetchone()
    if had:
        set_problem("")
    return raw


def send_reply(to, words, message, job=0):
    s = settings()
    if not s.get("replies"):
        return ""
    who = dict(to="+" + to) if to.isdigit() else dict(recipient=to)
    try:
        answer = graph("POST", s["phone_id"] + "/messages", s["token"], json=dict(
            messaging_product="whatsapp", recipient_type="individual", **who, context=dict(message_id=message), type="text", text=dict(body=words),
            biz_opaque_callback_data=f"reply-{job}"))  # Meta repeats this when it says whether the reply was delivered.
        return "Sent" if answer.get("messages") else "Not sent"
    except MetaError:
        return "Not sent"


def person(db, phone, user):
    """The number we know this person by. WhatsApp may hide the number of someone who uses a username."""
    if phone and user:
        db.execute("INSERT INTO fs_meta_user VALUES(?,?) ON CONFLICT(user) DO UPDATE SET phone=excluded.phone", (user, phone))
        if not db.execute("SELECT 1 FROM fs_interakt_sender WHERE phone=?", (phone,)).fetchone() \
                and db.execute("SELECT 1 FROM fs_interakt_sender WHERE phone=?", (user,)).fetchone():
            db.execute("UPDATE fs_interakt_sender SET phone=? WHERE phone=?", (phone, user))
            db.execute("UPDATE fs_interakt_job SET phone=? WHERE phone=?", (phone, user))
        return phone
    row = db.execute("SELECT phone FROM fs_meta_user WHERE user=?", (user,)).fetchone()
    return phone or (row["phone"] if row else user)


def told(status):
    """Meta accepts a reply first and says later whether it reached the phone."""
    job = re.fullmatch(r"reply-(\d{1,12})", str(status.get("biz_opaque_callback_data") or ""))
    what = status.get("status")
    if not job or what not in ("delivered", "read", "failed"):
        return
    said = "Delivered"
    if what == "failed":
        error = next(iter(status.get("errors") or []), {})
        words = (error.get("error_data") or {}).get("details") or error.get("message") or error.get("title") or "No reason given."
        said = f"Not delivered: {str(words)[:300]} (Meta error {error.get('code', '')})"
    with transaction() as db:
        db.execute("UPDATE fs_interakt_job SET replied=? WHERE id=? AND via='meta'", (said, int(job[1])))


def take(value):
    for status in value.get("statuses") or []:
        try:
            told(status)
        except (AttributeError, TypeError, KeyError):
            continue
    names = {c.get(k): (c.get("profile") or {}).get("name") for c in value.get("contacts") or [] for k in ("wa_id", "user_id") if c.get(k)}
    for msg in value.get("messages") or []:
        try:
            kind, phone, user = msg.get("type"), str(msg.get("from") or ""), str(msg.get("from_user_id") or "")
            item = msg.get(kind) or {}
            media = str(item.get("id") or "") if kind in ("image", "document") else ""
            if (phone and not re.fullmatch(r"\d{8,15}", phone)) or (user and not wa.HIDDEN.fullmatch(user)) or not (phone or user) \
                    or (media and not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", media)):
                continue
            stamp = datetime.fromtimestamp(int(msg["timestamp"]), timezone.utc)
            words = item.get("caption") if media else item.get("body") if kind == "text" else ""
            event = msg["id"]
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError, OSError):
            continue  # One odd message must not hold up the others in the same delivery.
        wa.accept(lambda db: person(db, phone, user), names.get(phone) or names.get(user), event, stamp, words,
                  "meta:" + media if media else "", via="meta")


PRIVACY = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Privacy policy - {name}</title><style>body{{font:17px/1.6 system-ui,sans-serif;max-width:42rem;margin:2rem auto;padding:0 1rem;color:#1c2733}}h1{{line-height:1.25}}h2{{font-size:1.15rem;margin-top:1.8rem}}</style></head><body>
<h1>Privacy policy</h1><p>This page explains what {name} does with the expense bills and work sheets that field supervisors send to its WhatsApp number.</p>
<h2>What we receive</h2><p>The mobile number and WhatsApp name of the person who writes to our number, the time, the words sent, and photos of bills, payment QR codes, expense sheets and wage sheets.
These photos can show names, amounts and payment details.</p>
<h2>How we use it</h2><p>Only to prepare, check and pay expenses and wages, and to reply about what was sent. We do not sell it or use it for advertising.</p>
<h2>Who can see it</h2><p>Office staff who have a login to our accounts system. Messages reach us through WhatsApp, which belongs to Meta and has its own privacy policy.
The records are kept on our office computer, and photos are read on that computer.</p>
<h2>How long we keep it</h2><p>As long as it is needed for our accounts. We do not delete it automatically.</p>
<h2>See, correct or delete your information</h2><p>Write to <a href="mailto:{contact}">{contact}</a> from your own email, or ask our accounts office. Tell us the mobile number you used.
We may have to keep records that our accounts need, and we will tell you if so.</p></body></html>"""


@router.get("/privacy")
def privacy():
    """The privacy policy page Meta asks for before an app is published. Hidden until the office has set a name and an email."""
    with connect() as db:
        have = {r["key"]: html.escape(r["value"]) for r in rows(db, "SELECT key,value FROM fs_link_setting WHERE key IN ('privacy_name','privacy_contact')")}
    if len(have) < 2:
        raise HTTPException(404)
    return HTMLResponse(PRIVACY.format(name=have["privacy_name"], contact=have["privacy_contact"]))


@router.get("/meta")
def check(request: Request):
    q, word = request.query_params, verify_word()
    if not word or q.get("hub.mode") != "subscribe" or not hmac.compare_digest(word.encode(), q.get("hub.verify_token", "").encode()):
        raise HTTPException(403)
    with transaction() as db:
        db.execute("INSERT INTO fs_meta_state(id,checked) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET checked=excluded.checked", (now(),))
    return PlainTextResponse(q.get("hub.challenge", "")[:200])


@router.post("/meta")
async def incoming(request: Request):
    s = settings()
    if not s:
        raise HTTPException(503, "Meta not configured")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 3 * 1024 * 1024:
            raise HTTPException(413)
    wanted = "sha256=" + hmac.new(s["secret"].encode(), raw, "sha256").hexdigest()
    if not hmac.compare_digest(wanted.encode(), request.headers.get("X-Hub-Signature-256", "").encode()):
        raise HTTPException(403)
    try:
        ours = [c["value"] for e in json.loads(raw)["entry"] for c in e["changes"]
                if c.get("field") == "messages" and c["value"].get("metadata", {}).get("phone_number_id") == s["phone_id"]]
    except (KeyError, AttributeError, ValueError, TypeError):
        raise HTTPException(400, "Invalid Meta event")
    try:
        for value in ours:
            await run_in_threadpool(take, value)
    except sqlite3.OperationalError:
        raise HTTPException(503, "Please retry")  # Meta sends it again; a message is only ever kept once.
    return {"ok": True}
