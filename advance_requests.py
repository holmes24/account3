"""Asking for an advance: the money is given only after it is checked, verified and approved.

    Asked for -> First check (Accounts) -> Second check (Verifier) -> Signatory approval -> Accounts pays

Accounts asks for a supervisor, or the supervisor's own coordinator does. The checks, remarks, waiting time and
notices are the same ones wage and expense sheets use (review_flow). Paying it writes the advance into the
supervisor's advance register (supervisor_settlement), where it is taken off a sheet or returned as before.
"""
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


def migrate(db):
    db.executescript(SCHEMA)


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
    a["history"] = rows(db, "SELECT x.time,x.event,x.detail,coalesce(p.name,'') name FROM audit x LEFT JOIN person p ON p.id=x.actor "
                            "WHERE x.entity=? AND x.entity_id=? ORDER BY x.id DESC", (ENTITY, a["id"]))
    return a


def listing(db, u, everything=False):
    from database import FINANCE
    import review_flow as rf
    require(u["role"] in FINANCE or u["role"] in ("PCS", "Auditor"), "Sign in to see advance requests.")
    out = []
    for a in rows(db, SQL + ("" if everything else " WHERE a.status IN ('Submitted','Approved')") + " ORDER BY a.id DESC LIMIT 500"):
        if u["role"] == "PCS" and a["pc_person"] != u["id"]:
            continue
        a["stage"] = rf.current_stage(db, ENTITY, a["id"])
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


def ask(db, u, p):
    sid = int(p.get("supervisor") or 0)
    s = next((x for x in supervisors(db, u) if x["id"] == sid), None)
    require(s, "Choose the field supervisor from the list.")
    kind = clean(p.get("kind"), 30) or "Advance"
    require(kind in KINDS, "Choose an advance for expenses or an advance for QR payments.")
    n, needed, purpose = _money(p.get("amount")), day(p.get("needed_on") or ""), clean(p.get("purpose"), 500)
    require(len(purpose) >= 3, "Write what the advance is for (for example: travel and hotel, Panvel, 1 to 7 January).")
    same = db.execute("SELECT 1 FROM fs_advance_ask WHERE supervisor=? AND amount=? AND needed_on=? AND status IN ('Submitted','Approved')", (sid, fmt(n), needed)).fetchone()
    require(not same, f"The same advance for {s['name']} is already waiting.")
    aid = insert(db, "fs_advance_ask", supervisor=sid, kind=kind, asked=fmt(n), amount=fmt(n), needed_on=needed, purpose=purpose,
                 author=u["id"], created=now(), modified=now())
    audit(db, u["id"], "Asked for an advance", ENTITY, aid, f"{s['code']} {s['name']} · {_rupees(n)}: {purpose}")
    return dict(id=aid)


def act(db, u, aid, p):
    """change (amount, while it is checked), approve, reject, pay."""
    from accounts import finance, payer, sign
    import review_flow as rf
    a = get(db, aid)
    what, note = clean(p.get("action"), 20), clean(p.get("note"), 500)
    require(int(p.get("version") or 0) == a["version"], "This request changed since you opened it. Reload and try again.")
    if what == "change":
        finance(u)
        stage = rf.current_stage(db, ENTITY, a["id"])
        require(stage in rf.CHECKS, "The amount can change only during the first or second check.")
        rf.may_check(db, u, ENTITY, a["id"], stage)
        n = _money(p.get("amount"))
        require(fmt(n) != a["amount"], "The amount is the same.")
        require(len(note) >= 3, "Write why the amount changes.")
        _write(db, u, a, "Changed the advance amount", f"{_rupees(a['amount'])} to {_rupees(n)}: {note}", amount=fmt(n))
    elif what == "approve":
        sign(u)
        rf.require_stage(db, ENTITY, a["id"], rf.SIGN)
        _write(db, u, a, "Approved the advance", _rupees(a["amount"]) + (f": {note}" if note else ""),
               status="Approved", approved_by=u["id"], approved_at=now(), approve_note=note)
    elif what == "reject":
        finance(u)
        require(a["status"] in ("Submitted", "Approved"), "This request is already closed.")
        require(a["status"] == "Submitted" or u["role"] == "Signatory", "Only a Signatory can cancel an approved advance.")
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
        require(ref or mode == "Cash", f"Enter the {sp.REF_LABEL[mode]} of this payment.")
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


def build_router(user):
    from fastapi import APIRouter, Depends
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
