"""Asking for an advance on the office's Bank Advance Request Form: the money is given only after it is checked, verified and approved.

    Asked for -> First check (junior accounts) -> Second check (accountant) -> project manager approves -> paid

All of it is meant to finish on the date of the form. Accounts fills the form for a supervisor (from the photo they sent),
or the supervisor's own coordinator does. An advance for one QR needs none of this: see qr_advances. The checks, remarks, waiting time and
notices are the same ones wage and expense sheets use (review_flow). Paying it writes the advance into the
supervisor's advance register (supervisor_settlement), where it is taken off a sheet or returned as before.
"""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from database import amount, audit, clean, day, fmt, insert, now, one, require, rows

ENTITY = "fs_advance_ask"
SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_advance_ask(id INTEGER PRIMARY KEY, supervisor INTEGER NOT NULL REFERENCES fs_supervisor,
  kind TEXT NOT NULL DEFAULT 'Advance', asked TEXT NOT NULL, amount TEXT NOT NULL, needed_on TEXT NOT NULL, purpose TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Submitted', status_note TEXT NOT NULL DEFAULT '', author INTEGER REFERENCES person, created TEXT NOT NULL,
  modified TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, approved_by INTEGER REFERENCES person, approved_at TEXT,
  approve_note TEXT NOT NULL DEFAULT '', advance INTEGER REFERENCES fs_advance);
CREATE INDEX IF NOT EXISTS ix_fs_advance_ask ON fs_advance_ask(status);
"""
KINDS = ["Advance", "Advance for QR payments"]
ROWS = 10  # the paper form has five


def migrate(db):
    db.executescript(SCHEMA)
    have = {r["name"] for r in db.execute("PRAGMA table_info(fs_advance_ask)")}
    # The rest of the paper form: where the work is, its dates, the numbered rows, and the photo of the signed form.
    for name in ("location", "period_from", "period_to", "items", "form_name", "form_digest", "form_turn"):
        if name not in have:
            db.execute(f"ALTER TABLE fs_advance_ask ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")


def _today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()


def _late(a):
    """Days since the date of the form while the money is still not given. The office finishes a form on its own date."""
    if a["status"] not in ("Submitted", "Approved"):
        return 0
    return max(0, (datetime.fromisoformat(_today()) - datetime.fromisoformat(a["needed_on"])).days)


def previous(db, supervisor, but=0):
    """The box at the top right of the form, filled from the books: the last advance, its dates, and the expenses sent for it."""
    import supervisor_expenses as se
    last = db.execute("SELECT v.id,v.date,v.amount,a.period_from,a.period_to FROM fs_advance v LEFT JOIN fs_advance_ask a ON a.advance=v.id "
                      "WHERE v.supervisor=? AND v.cancelled IS NULL AND v.id!=? ORDER BY v.date DESC,v.id DESC LIMIT 1", (supervisor, but or 0)).fetchone()
    if not last:
        return None
    out = dict(amount=last["amount"], date=last["date"], period_from=last["period_from"] or "", period_to=last["period_to"] or "", sent_on="", sent_amount="")
    sheet = db.execute("SELECT id,created,received_at FROM fs_expense_sheet WHERE supervisor=? AND coalesce(status,'Draft')!='Rejected' AND period_end>=? "
                       "ORDER BY period_end DESC,id DESC LIMIT 1", (supervisor, last["date"])).fetchone()
    if sheet:
        out.update(sent_on=(sheet["received_at"] or sheet["created"])[:10], sent_amount=se._totals(se._lines(db, sheet["id"]))[1])
    return out


SQL = ("SELECT a.*,s.name,s.code,s.ulb,c.person pc_person,coalesce(c.name,'') pc_name,coalesce(w.name,'') author_name,"
       "coalesce(g.name,'') approved_name,v.date paid_on,v.mode paid_mode,v.reference paid_ref,coalesce(y.name,'') paid_name "
       "FROM fs_advance_ask a JOIN fs_supervisor s ON s.id=a.supervisor LEFT JOIN fs_pc c ON c.id=s.pc "
       "LEFT JOIN person w ON w.id=a.author LEFT JOIN person g ON g.id=a.approved_by LEFT JOIN fs_advance v ON v.id=a.advance LEFT JOIN person y ON y.id=v.author")


def get(db, aid):
    return one(db, SQL + " WHERE a.id=?", (int(aid),))


def facts(db, aid):
    """The same plain facts review_flow keeps for a wage or an expense sheet."""
    a = get(db, aid)
    return dict(entity=ENTITY, id=a["id"], kind="Advance", status=a["status"], in_review=a["status"] == "Submitted",
                title=f"Advance · {a['name']}", who=a["name"], ulb=a["ulb"] or "", period_from=a["needed_on"], period_to=a["needed_on"],
                amount=a["amount"], coordinator=a["pc_person"], coordinator_name=a["pc_name"], coordinator_done=False,
                received_at="", created=a["created"], submitted_at=a["created"], approved_at=a["approved_at"],
                paid_on=a["paid_on"], payments=1 if a["advance"] else 0, version=a["version"])


def _see(u, a):
    from database import FINANCE
    require(u["role"] in FINANCE | {"Auditor"} or (u["role"] == "PCS" and a["pc_person"] == u["id"]),
            "This advance belongs to another coordinator's team.")


def _still_owed(db, supervisor):
    import supervisor_settlement as ss
    return ss.advances(db, dict(role="Accounts"), supervisor, open_only=True)


def detail(db, u, aid):
    from decimal import Decimal
    a = get(db, aid)
    _see(u, a)
    owed = [x for x in _still_owed(db, a["supervisor"]) if x["id"] != a["advance"]]  # not the advance this request became
    a["still_owed"] = fmt(sum((Decimal(x["outstanding"]) for x in owed), Decimal(0)))
    a["owed"] = [dict(date=x["date"], amount=x["amount"], outstanding=x["outstanding"], overdue=x["overdue"]) for x in owed]
    a["rows"] = json.loads(a["items"] or "[]")
    a["previous"], a["late"] = previous(db, a["supervisor"], a["advance"]), _late(a)
    a["bank"] = _account(db, a) if u["role"] in ("Accounts", "Verifier") and a["status"] in ("Approved", "Paid") else None
    a["history"] = rows(db, "SELECT x.time,x.event,x.detail,coalesce(p.name,'') name FROM audit x LEFT JOIN person p ON p.id=x.actor "
                            "WHERE x.entity=? AND x.entity_id=? ORDER BY x.id DESC", (ENTITY, a["id"]))
    return a


def _account(db, a):
    """The bank account on the supervisor's latest sheet, for the person who makes the transfer."""
    import bank_details
    return bank_details.usual_for_supervisor(db, dict(supervisor=a["supervisor"], id=0, name=a["name"]))


def listing(db, u, everything=False):
    from database import FINANCE
    import review_flow as rf
    require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in to see advance requests.")
    out = []
    for a in rows(db, SQL + ("" if everything else " WHERE a.status IN ('Submitted','Approved') OR (a.status='Paid' AND a.needed_on>=?)") + " ORDER BY a.id DESC LIMIT 500",
                  () if everything else (_today(),)):
        if u["role"] == "PCS" and a["pc_person"] != u["id"]:
            continue
        a["stage"], a["late"] = rf.current_stage(db, ENTITY, a["id"]), _late(a)
        a.pop("items")
        out.append(a)
    return out


def supervisors(db, u):
    """Who an advance can be asked for: everyone for Accounts, their own team for a coordinator."""
    from database import FINANCE
    require(u["role"] in FINANCE or u["role"] == "PCS", "An Accounts or coordinator login is needed to ask for an advance.")
    found = rows(db, "SELECT s.id,s.code,s.name,s.ulb,c.person FROM fs_supervisor s LEFT JOIN fs_pc c ON c.id=s.pc ORDER BY s.name COLLATE NOCASE")
    return [dict(id=s["id"], code=s["code"], name=s["name"], ulb=s["ulb"] or "") for s in found if u["role"] != "PCS" or s["person"] == u["id"]]


def _money(value):
    return amount(str(value or "").replace(",", "").replace("₹", "").strip() or "0", positive=True)


def _rupees(value):
    import supervisor_settlement as ss
    return ss._inr(value)


def _write(db, u, a, event, detail_, **fields):
    db.execute("UPDATE fs_advance_ask SET " + "".join(k + "=?," for k in fields) + "modified=?,version=version+1 WHERE id=?",
               (*fields.values(), now(), a["id"]))
    audit(db, u["id"], event, ENTITY, a["id"], detail_)


def _form(p):
    """The numbered rows of the form and its total. A row may be only words: on paper one amount often covers several rows."""
    out, total = [], Decimal(0)
    given = p.get("items") or []
    require(isinstance(given, list) and len(given) <= ROWS, f"The form has up to {ROWS} rows.")
    for i, r in enumerate(given, 1):
        require(isinstance(r, dict), "Check the rows of the form.")
        row = dict(item=clean(r.get("item"), 120), purpose=clean(r.get("purpose"), 300), quantity=clean(r.get("quantity"), 40), value="")
        raw = str(r.get("value") or "").replace(",", "").replace("₹", "").strip()
        if raw:
            require(row["item"] or row["purpose"], f"Row {i}: write what the amount is for.")
            value = _money(raw)
            total, row["value"] = total + value, fmt(value)
        if any(row.values()):
            out.append(row)
    require(total > 0, "Write the approximate value of at least one row.")
    return out, total


def received(db, u, supervisor=0):
    """Photos sent by supervisors that Accounts has not dealt with. The ones that read as an advance form come first."""
    from database import FINANCE
    import supervisor_bills as sb
    require(u["role"] in FINANCE, "An accounts or project manager login is required.")
    found = rows(db, "SELECT b.id,b.supervisor,b.name file_name,b.uploaded_at,b.text,s.name,s.ulb FROM fs_bill b JOIN fs_supervisor s ON s.id=b.supervisor "
                     "WHERE b.status='To check'" + (" AND b.supervisor=?" if supervisor else "") + " ORDER BY b.id DESC LIMIT 300", (int(supervisor),) if supervisor else ())
    import advance_reader
    towns = [r[0] for r in db.execute("SELECT DISTINCT ulb FROM fs_supervisor WHERE coalesce(ulb,'')!=''")]
    for b in found:
        text = b.pop("text")
        b["form"], b["read"] = sb.advance_form(text), advance_reader.from_text(text)
        if b["read"]:
            b["read"]["location"] = advance_reader.near_place(b["read"].pop("place"), towns)
    return sorted((b for b in found if b["form"] or supervisor), key=lambda b: not b["form"])


def add_photo(db, u, aid, name, raw):
    """Keep the photo of the signed form with the request."""
    from pathlib import Path
    import field_links as fl
    import supervisor_bills as sb
    a = get(db, aid)
    _see(u, a)
    require(a["status"] == "Submitted", "The photo can be added only while the request is being checked.")
    require(Path(name or "").suffix.lower() in sb.IMAGES, "Upload a photo (JPG, PNG, WEBP) or a PDF of the form.")
    require(0 < len(raw) <= sb.MAX_BYTES, "The photo must be under 15 MB.")
    name, data = fl.photo(name, raw)
    db.execute("UPDATE fs_advance_ask SET form_name=?,form_digest=?,form_turn='',modified=? WHERE id=?", (name, fl._store(data), now(), a["id"]))
    audit(db, u["id"], "Added the photo of the form", ENTITY, a["id"], name)
    return dict(id=a["id"])


def sent_file(db, u, bill):
    """(file, name, how far to turn it) of a photo a supervisor sent, for filling the form beside it."""
    from database import DATA, FINANCE
    import advance_reader
    require(u["role"] in FINANCE, "An accounts or project manager login is required.")
    b = one(db, "SELECT name,digest,text FROM fs_bill WHERE id=?", (bill,))
    return DATA / "files" / b["digest"], b["name"], (advance_reader.from_text(b["text"]) or {}).get("turn", 0)


def photo_file(db, u, aid):
    from database import DATA
    a = get(db, aid)
    _see(u, a)
    require(a["form_digest"], "No photo of the form is kept with this request.")
    return DATA / "files" / a["form_digest"], a["form_name"]


def ask(db, u, p):
    sid = int(p.get("supervisor") or 0)
    s = next((x for x in supervisors(db, u) if x["id"] == sid), None)
    require(s, "Choose the field supervisor from the list.")
    kind = clean(p.get("kind"), 30) or "Advance"
    require(kind in KINDS, "Choose an advance for expenses or an advance for QR payments.")
    more = {}
    if p.get("items") is not None:
        lines, n = _form(p)
        start, end = day(p.get("period_from") or ""), day(p.get("period_to") or "")
        require(start <= end, "The period must end on or after its first day.")
        more = dict(items=json.dumps(lines, ensure_ascii=False), location=clean(p.get("location"), 200) or s["ulb"], period_from=start, period_to=end)
        purpose = clean("; ".join(": ".join(x for x in (r["item"], r["purpose"]) if x) for r in lines), 500)
    else:
        n, purpose = _money(p.get("amount")), clean(p.get("purpose"), 500)
    needed = day(p.get("needed_on") or "")
    require(len(purpose) >= 3, "Write what the advance is for (for example: travel and hotel, Panvel, 1 to 7 January).")
    same = db.execute("SELECT 1 FROM fs_advance_ask WHERE supervisor=? AND amount=? AND needed_on=? AND status IN ('Submitted','Approved')", (sid, fmt(n), needed)).fetchone()
    require(not same, f"The same advance for {s['name']} is already waiting.")
    aid = insert(db, "fs_advance_ask", supervisor=sid, kind=kind, asked=fmt(n), amount=fmt(n), needed_on=needed, purpose=purpose,
                 author=u["id"], created=now(), modified=now(), **more)
    if p.get("photo"):
        _take_photo(db, u, aid, sid, int(p["photo"]))
    audit(db, u["id"], "Asked for an advance", ENTITY, aid, f"{s['code']} {s['name']} · {_rupees(n)}: {purpose}")
    return dict(id=aid)


def _take_photo(db, u, aid, supervisor, bill):
    """The form came as a photo on WhatsApp or the supervisor's link: keep it here, and take it off the bills still to check."""
    import supervisor_bills as sb
    b = one(db, "SELECT * FROM fs_bill WHERE id=?", (bill,))
    require(b["supervisor"] == supervisor, "This photo came from another supervisor.")
    sb.skip(db, u, bill, dict(note=f"Advance request form, request #{aid}"))
    import advance_reader
    turn = (advance_reader.from_text(b["text"]) or {}).get("turn") or ""
    db.execute("UPDATE fs_advance_ask SET form_name=?,form_digest=?,form_turn=? WHERE id=?", (b["name"], b["digest"], str(turn), aid))


def act(db, u, aid, p):
    """change (amount, while it is checked), approve, reject, pay."""
    from accounts import finance, payer, sign
    import review_flow as rf
    from access import only
    a = get(db, aid)
    what, note = clean(p.get("action"), 20), clean(p.get("note"), 500)
    only(u, what, {"approve", "reject"})
    require(int(p.get("version") or 0) == a["version"], "This request changed since you opened it. Reload and try again.")
    if what == "change":
        finance(u)
        stage = rf.current_stage(db, ENTITY, a["id"])
        require(stage in rf.CHECKS, "The amount can change only during the first or second check.")
        rf.may_correct(db, u, ENTITY, a["id"], stage)
        n = _money(p.get("amount"))
        require(fmt(n) != a["amount"], "The amount is the same.")
        require(len(note) >= 3, "Write why the amount changes.")
        _write(db, u, a, "Changed the advance amount", f"{_rupees(a['amount'])} to {_rupees(n)}: {note}", amount=fmt(n))
    elif what == "approve":
        sign(u)
        rf.require_stage(db, ENTITY, a["id"], rf.SIGN)
        gives = _money(p.get("amount")) if p.get("amount") else _money(a["amount"])
        require(gives <= _money(a["amount"]), f"The checks passed {_rupees(a['amount'])}. Approve that amount or less.")
        less = fmt(gives) != a["amount"]
        require(not less or len(note) >= 3, "Write why less is given.")
        _write(db, u, a, "Approved the advance", (f"{_rupees(a['amount'])} to {_rupees(gives)}" if less else _rupees(gives)) + (f": {note}" if note else ""),
               amount=fmt(gives), status="Approved", approved_by=u["id"], approved_at=now(), approve_note=note)
    elif what == "reject":
        finance(u)
        require(a["status"] in ("Submitted", "Approved"), "This request is already closed.")
        require(a["status"] == "Submitted" or u["role"] == "Signatory", "Only the project manager can cancel an approved advance.")
        require(len(note) >= 3, "Write the reason. It is kept with the request.")
        rf.void(db, ENTITY, a["id"], "Rejected: " + note)
        _write(db, u, a, "Rejected the advance", note, status="Rejected", status_note=note)
    elif what == "pay":
        payer(u)
        require(a["status"] == "Approved", "This advance is not approved for payment." if a["status"] != "Paid" else "This advance is already paid.")
        import supervisor_payments as sp
        import supervisor_settlement as ss
        when, mode = sp._paid_on(p.get("date")), sp.pay_mode(p.get("mode"))
        ref = sp.reference(mode, p.get("reference"))
        if ref:
            import weekly_fooding
            owner = weekly_fooding.reference_owner(db, ref) or next((r[0] for r in db.execute(
                "SELECT s.name FROM fs_advance v JOIN fs_supervisor s ON s.id=v.supervisor WHERE upper(v.reference)=? AND v.cancelled IS NULL LIMIT 1", (ref.upper(),))), "")
            require(not owner, f"This {sp.REF_LABEL[mode]} is already recorded for {owner}. Check the reference.")
        made = ss.add_advance(db, u, dict(supervisor=a["supervisor"], date=when, amount=a["amount"], kind=a["kind"], mode=mode,
                                          paid_from=p.get("paid_from"), reference=ref, note=a["purpose"]))
        _write(db, u, a, "Paid the advance", f"{_rupees(a['amount'])} by {mode}" + (f", {ref}" if ref else ""), status="Paid", advance=made["id"])
    else:
        raise ValueError("Unknown action.")
    return dict(id=a["id"])


def form_html(db, u, aid):
    """The same form the office prints, filled in."""
    from html import escape
    a = detail(db, u, aid)
    e = lambda v: escape(str(v if v is not None else ""))
    d = lambda v: f"{v[8:10]}/{v[5:7]}/{v[:4]}" if v else ""
    money = lambda v: _rupees(v)[1:] if v else ""
    last = a["previous"] or dict(amount="", date="", period_from="", period_to="", sent_on="", sent_amount="")
    lines = a["rows"] or [dict(item="", purpose=a["purpose"], quantity="", value=a["asked"])]
    lines = lines + [dict(item="", purpose="", quantity="", value="")] * (5 - len(lines))
    body = "".join(f"<tr><td class=c>{i}</td><td>{e(r['item'])}</td><td>{e(r['purpose'])}</td><td class=c>{e(r['quantity'])}</td><td class=n>{money(r['value'])}</td></tr>"
                   for i, r in enumerate(lines, 1))
    import review_flow as rf
    by = ", ".join(dict.fromkeys(s["person_name"] for s in rf.steps(db, ENTITY, a["id"]) if s["person_name"]))
    approved = a["status"] in ("Approved", "Paid")
    less = f"<p>Asked for Rs. {money(a['asked'])}. Approved Rs. {money(a['amount'])}.{' ' + e(a['approve_note']) if a['approve_note'] else ''}</p>" if approved and a["asked"] != a["amount"] else ""
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>Bank advance request form, {e(a['name'])}</title><style>
body{{font:13px/1.4 "Segoe UI",Arial,sans-serif;margin:24px;color:#111}} .form{{border:2px solid #111;max-width:900px;margin:auto}} h1{{font-size:15px;text-align:center;margin:0;padding:5px;border-bottom:1.5px solid #111}}
.top{{display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:12px}} .top table{{width:100%;border-collapse:collapse}} .facts td{{padding:4px 2px;vertical-align:top}} .facts td:first-child{{width:125px;font-weight:600}}
.last td{{border:1px solid #111;padding:6px}} .last td:nth-child(odd){{font-weight:600}} .box{{border:1.5px solid #111;padding:4px 10px;display:inline-block;min-width:110px;font-weight:700}}
.rows{{width:100%;border-collapse:collapse}} .rows th,.rows td{{border:1px solid #111;padding:6px;text-align:left}} .rows th:first-child,.rows td:first-child{{border-left:0}} .rows th:last-child,.rows td:last-child{{border-right:0}}
.rows td{{height:20px}} .rows .c{{text-align:center}} .rows .n{{text-align:right}} .note{{padding:8px 12px}} .note p{{margin:2px 0}} .sign{{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;padding:34px 12px 12px;text-align:center;font-weight:600}}
.sign span{{display:block;font-weight:400;min-height:20px}} .bar{{max-width:900px;margin:0 auto 10px}} .bar button{{font:inherit;padding:8px 14px}} @media print{{.bar{{display:none}}body{{margin:0}}}}
</style></head><body><div class=bar><button onclick="window.print()">Print</button></div><div class=form><h1>BANK ADVANCE REQUEST FORM</h1><div class=top>
<table class=facts><tr><td>Date of Advance</td><td>{d(a['needed_on'])}</td></tr><tr><td>Name &amp; Dept.</td><td>{e(a['name'])} ({e(a['code'])})</td></tr><tr><td>For Location</td><td>{e(a['location'] or a['ulb'])}</td></tr>
<tr><td>Approved Advance</td><td><span class=box>Rs. {money(a['amount']) if approved else ''}</span></td></tr><tr><td>For the Period</td><td>{d(a['period_from'])}{' to ' if a['period_from'] else ''}{d(a['period_to'])}</td></tr></table>
<table class=last><tr><td>Last Advance Received</td><td>Rs. {money(last['amount'])}</td><td>Date</td><td>{d(last['date'])}</td></tr><tr><td>Date From</td><td>{d(last['period_from'])}</td><td>To</td><td>{d(last['period_to'])}</td></tr>
<tr><td>Exp. Submitted Date</td><td>{d(last['sent_on'])}</td><td>Exp. Amt.</td><td>{money(last['sent_amount'])}</td></tr></table></div>
<table class=rows><thead><tr><th>Sr. No.</th><th>Item(s) to be purchased / For Other Services</th><th>Particulars/Purpose</th><th>Required Quantity</th><th>Approx. Value</th></tr></thead><tbody>{body}
<tr><td></td><td></td><td class=n>Total (Approx.) Rs.</td><td></td><td class=n><b>{money(a['asked'])}</b></td></tr></tbody></table>
<div class=note>{less}<p>Note: This is a Bank payment advance voucher.</p><p>Please submit your Expenses within 7 Days otherwise it will be deducted from your salary.</p></div>
<div class=sign><div><span></span>Bank Payment Receiver</div><div><span>{e(by)}</span>Checked By</div><div><span>{e(a['approved_name']) if approved else ''}</span>Approved By</div></div></div></body></html>"""


def build_router(user):
    from fastapi import APIRouter, Depends, File, UploadFile
    from fastapi.responses import FileResponse, HTMLResponse, Response
    from database import connect, transaction
    r = APIRouter(prefix="/api/advance-requests")

    @r.get("")
    def get_list(all: str = "", u=Depends(user)):
        with connect() as db:
            return dict(items=listing(db, u, all == "1"))

    @r.get("/supervisors")
    def get_supervisors(u=Depends(user)):
        with connect() as db:
            return dict(items=supervisors(db, u), kinds=KINDS)

    @r.get("/previous")
    def get_previous(supervisor: int, u=Depends(user)):
        with connect() as db:
            require(any(s["id"] == supervisor for s in supervisors(db, u)), "Choose the field supervisor from the list.")
            return dict(previous=previous(db, supervisor))

    @r.get("/received")
    def get_received(supervisor: int = 0, u=Depends(user)):
        with connect() as db:
            return dict(items=received(db, u, supervisor))

    def _shown(path, name, turn):
        import advance_reader
        return Response(advance_reader.picture(path.read_bytes(), "." + name.rsplit(".", 1)[-1].lower(), int(turn or 0)), media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})

    @r.get("/received/{bill}/picture")
    def get_sent_picture(bill: int, u=Depends(user)):
        with connect() as db:
            found = sent_file(db, u, bill)
        return _shown(*found)

    @r.get("/{aid}/picture")
    def get_picture(aid: int, u=Depends(user)):
        with connect() as db:
            path, name = photo_file(db, u, aid)
            turn = get(db, aid)["form_turn"]
        return _shown(path, name, turn)

    @r.get("/{aid}/form")
    def get_form(aid: int, u=Depends(user)):
        with connect() as db:
            return HTMLResponse(form_html(db, u, aid), headers={"Cache-Control": "private, no-store"})

    @r.get("/{aid}/photo")
    def get_photo(aid: int, u=Depends(user)):
        with connect() as db:
            path, name = photo_file(db, u, aid)
        return FileResponse(path, filename=name, content_disposition_type="inline")

    @r.post("/{aid}/photo")
    async def post_photo(aid: int, file: UploadFile = File(...), u=Depends(user)):
        raw = await file.read(15 * 1024 * 1024 + 1)
        with transaction() as db:
            return add_photo(db, u, aid, file.filename or "form.jpg", raw)

    @r.get("/{aid}")
    def get_one(aid: int, u=Depends(user)):
        with connect() as db:
            return detail(db, u, aid)

    @r.post("")
    def post_ask(p: dict, u=Depends(user)):
        with transaction() as db:
            return ask(db, u, p)

    @r.post("/{aid}/action")
    def post_action(aid: int, p: dict, u=Depends(user)):
        with transaction() as db:
            return act(db, u, aid, p)

    return r
