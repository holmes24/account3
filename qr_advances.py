"""QR advance: the supervisor sends a shop's QR, calls the office, the coordinator agrees on the call, and it is paid at once.

It needs no sheet and no first, second or final check. The money is an advance: it goes to the supervisor's advance register
and is taken off the expense sheet once. From then on the QR photo cannot be matched to a bill as a company payment as well,
so the same rupees are never taken off twice.
"""
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import qr_inbox
import supervisor_expenses as se
import supervisor_settlement as ss
from database import amount, audit, clean, day, fmt, now, one, require, rows

KIND = "Advance for QR payments"
INDIA = timezone(timedelta(hours=5, minutes=30))
_ASKED = (r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d{1,2})?)", r"([\d,]+(?:\.\d{1,2})?)\s*(?:/-|rs\b|rupees?\b|₹)", r"^\s*([\d,]{1,7}(?:\.\d{1,2})?)\s*$")


def asked_in(note, suggested=""):
    """The amount the supervisor asked for: from the words sent with the photo, else the amount inside the QR."""
    for pattern in _ASKED:
        m = re.search(pattern, note or "", re.I)
        if m:
            try:
                return fmt(amount(m.group(1).replace(",", ""), positive=True))
            except ValueError:
                pass
    return suggested or ""


def sent_on(created):
    """The day in India on which the photo reached the office."""
    at = datetime.fromisoformat(created)
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(INDIA).date().isoformat()


def waiting(db, u, supervisor=0):
    """QR photos that nobody has paid yet."""
    se.reader(u)
    items = rows(db, "SELECT q.id,q.supervisor,q.ulb,q.expense_date,q.created,q.merchant,q.vpa,q.bank,q.suggested,q.note,s.name,s.code,coalesce(c.name,'') pc "
                     "FROM fs_qr_upload q JOIN fs_supervisor s ON s.id=q.supervisor LEFT JOIN fs_pc c ON c.id=s.pc "
                     "WHERE q.paid IS NULL AND q.dismissed IS NULL AND s.archived IS NULL" + (" AND q.supervisor=?" if supervisor else "")
                 + " ORDER BY q.created DESC,q.id DESC LIMIT 500", (int(supervisor),) if supervisor else ())
    for q in items:
        q["sent_on"], q["asked"] = sent_on(q["created"]), asked_in(q["note"], q["suggested"])
        same = db.execute("SELECT id,paid FROM fs_qr_upload WHERE supervisor=? AND expense_date=? AND id!=? AND paid IS NOT NULL AND dismissed IS NULL "
                          "AND (digest=(SELECT digest FROM fs_qr_upload WHERE id=?) OR (vpa!='' AND vpa=?)) LIMIT 1",
                          (q["supervisor"], q["expense_date"], q["id"], q["id"], q["vpa"])).fetchone()
        q["repeat"] = dict(id=same["id"], amount=qr_inbox.rupees(same["paid"])) if same else None
    return items


def given(db, u, start="", end=""):
    """QR advances already given, newest first."""
    se.reader(u)
    found = rows(db, "SELECT g.advance id,g.upload,g.asked,g.confirmed_with,g.reason,a.supervisor,a.date,a.amount,a.mode,a.note,a.cancelled,a.cancel_reason,"
                     "s.name,s.code,s.ulb,q.merchant,q.vpa,coalesce(p.name,'') author_name FROM fs_qr_advance g JOIN fs_advance a ON a.id=g.advance "
                     "JOIN fs_supervisor s ON s.id=a.supervisor JOIN fs_qr_upload q ON q.id=g.upload LEFT JOIN person p ON p.id=a.author "
                     "WHERE (?='' OR a.date>=?) AND (?='' OR a.date<=?) ORDER BY a.date DESC,a.id DESC LIMIT 500",
                 (start, start, end, end))
    for a in found:
        a["less"] = fmt(Decimal(a["asked"]) - Decimal(a["amount"]))
        a["left"] = "0" if a["cancelled"] else fmt(Decimal(a["amount"]) - ss._advance_used(db, a["id"]))
        a["sheets"] = rows(db, "SELECT sheet,amount FROM fs_adjust WHERE advance=? ORDER BY id", (a["id"],))
    return found


def give(db, u, p):
    """Record the payment of one QR as an advance. Nothing is transferred from here."""
    from accounts import payer
    payer(u)
    q = one(db, "SELECT q.*,s.name sup_name,s.archived FROM fs_qr_upload q JOIN fs_supervisor s ON s.id=q.supervisor WHERE q.id=?", (int(p.get("upload") or 0),))
    require(q["paid"] is None and not q["dismissed"], f"QR #{q['id']} is already paid or removed. Reload the list.")
    require(not q["archived"], "Choose an active supervisor.")
    asked, gives = qr_inbox.paise(_plain(p.get("asked") or p.get("amount"))), qr_inbox.paise(_plain(p.get("amount")))
    agreed, reason = clean(p.get("confirmed_with"), 120), clean(p.get("reason"), 300)
    require(p.get("confirmed") is True and len(agreed) >= 2, "Confirm the amount with the coordinator on the call first, and write their name.")
    require(asked == gives or len(reason) >= 3, "The amount given is different from the amount asked. Write why.")
    when = day(p.get("date") or "")
    require(when <= datetime.now(INDIA).date().isoformat(), "The payment date cannot be in the future.")
    what = clean(p.get("purpose"), 200)
    note = " · ".join(x for x in (f"QR #{q['id']}", q["merchant"] or q["vpa"], what) if x)
    made = ss.add_advance(db, u, dict(supervisor=q["supervisor"], date=when, amount=qr_inbox.rupees(gives), kind=KIND, mode=p.get("mode") or "UPI",
                                      paid_from=p.get("paid_from"), note=note))
    db.execute("INSERT INTO fs_qr_advance(advance,upload,asked,confirmed_with,reason) VALUES(?,?,?,?,?)",
               (made["id"], q["id"], qr_inbox.rupees(asked), agreed, reason if asked != gives else ""))
    db.execute("UPDATE fs_qr_upload SET paid=?,advance=?,confirmed_by=?,confirmed_at=? WHERE id=?", (gives, made["id"], u["id"], now(), q["id"]))
    audit(db, u["id"], "QR advance given", "fs_qr_upload", q["id"], f"{ss._inr(qr_inbox.rupees(gives))} to {q['sup_name']}, agreed with {agreed}"
          + (f". Asked for {ss._inr(qr_inbox.rupees(asked))}: {reason}" if asked != gives else ""))
    on = db.execute("SELECT sheet FROM fs_adjust WHERE advance=?", (made["id"],)).fetchone()
    return dict(id=made["id"], sheet=on["sheet"] if on else None, amount=qr_inbox.rupees(gives), name=q["sup_name"])


def _plain(value):
    return str(value or "").replace(",", "").replace("₹", "").strip() or "0"


def changed(db, advance, amount_):
    """The advance entry was corrected: the QR photo shows the same amount."""
    db.execute("UPDATE fs_qr_upload SET paid=? WHERE advance=?", (qr_inbox.paise(amount_), advance))


def cancelled(db, advance):
    """The advance entry was cancelled: its QR photo waits for payment again."""
    db.execute("UPDATE fs_qr_upload SET paid=NULL,advance=NULL,confirmed_by=NULL,confirmed_at=NULL WHERE advance=?", (advance,))


def build_router(user):
    from fastapi import APIRouter, Depends
    from database import connect, transaction
    r = APIRouter(prefix="/api/qr-advances")

    @r.get("")
    def get_all(start: str = "", end: str = "", u=Depends(user)):
        with connect() as db:
            return dict(waiting=waiting(db, u), given=given(db, u, start and day(start), end and day(end)))

    @r.post("")
    def post_give(p: dict, u=Depends(user)):
        with transaction() as db:
            return give(db, u, p)

    return r
