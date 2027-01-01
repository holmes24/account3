"""The final approver's own screens: sheets waiting for the final approval, and sheets already approved.

Read only, and only what a decision needs: who, where, which dates, what was claimed, what was taken off and what is to be
paid. No bill photo, QR photo, bank account or payment detail leaves this file. Deciding uses the same actions as before.
"""
import json
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends

import review_flow as rf
from accounts import sign
from database import connect, day, fmt, one, require, rows
from weekly_fooding import inr

KINDS = ["Expenses", "Wages", "Fooding", "Advances"]
OTHERS = "Others"
PAGE = 50
WAGE_WAITS, WAGE_DONE = ("Submitted", "Coordinator confirmed"), "Approved"


def _d(v):
    return Decimal(str(v or 0))


def shown(db, entity, eid):
    """True when this sheet waits for the final approval, or is approved."""
    try:
        info = rf.sheet(db, entity, eid)
    except ValueError:
        return False
    return info["status"] in ("Approved", "Paid") or rf.current_stage(db, entity, eid, info) == rf.SIGN


OTHER = {"claim": ("claim", "stage", ("Verified",), ("Approved", "Paid")),
         "plates": ("backdated_plates", "status", ("Waiting for approval",), ("Approved", "Paid")),
         "roster": ("fooding_roster", "status", ("Coordinator confirmed",), ("Approved",)),
         "book": ("wage_approval_sheet", "status", ("Submitted",), ("Approved",)),
         "limit": ("policy", "status", ("Pending confirmation",), ("Confirmed",))}


def other_shown(db, kind, n):
    table, field, waits, done = OTHER[kind]
    r = db.execute(f"SELECT {field} FROM {table} WHERE id=?", (n,)).fetchone()
    return bool(r) and r[0] in waits + done


def _other_row(db, kind, r):
    base = dict(key=f"{kind}-{r['id']}", ref=f"{kind}/{r['id']}", kind=OTHERS, period_from="", period_to="", ulb="", less="0", version=r.get("version"), place=r.get("ulb") or "", coordinator="", people=[])
    if kind in ("claim", "roster") and r["pcs"]:
        base["coordinator"] = (db.execute("SELECT name FROM person WHERE id=?", (r["pcs"],)).fetchone() or [""])[0]
    if kind == "claim":
        from accounts import balances
        b = balances(db, r["id"])
        who = one(db, "SELECT name FROM person WHERE id=?", (r["person"],))["name"]
        return dict(base, who=who, about=f"{r['kind']} request: {r['title']}", ulb=r["ulb"], period_from=r["start"], period_to=r["end"],
                    claimed=b["gross"], less=fmt(_d(b["gross"]) - _d(b["approved_net"])), amount=b["approved_net"], since=r["created"],
                    paid_state="Paid" if r["stage"] == "Paid" else "Not paid yet")
    if kind == "plates":
        return dict(base, who=r["worker"], about="Back-dated plates", ulb=r["ulb"], period_from=r["work_from"], period_to=r["work_to"],
                    claimed=r["amount"], amount=r["amount"], since=r["created"], paid_state="Paid" if r["status"] == "Paid" else "Not paid yet")
    if kind == "roster":
        who = one(db, "SELECT name FROM person WHERE id=?", (r["person"],))["name"]
        return dict(base, who=who, about="Fooding for one week", ulb=r["ulb"], period_from=r["week_start"], period_to=r["week_end"],
                    claimed=r["gross"], less=fmt(_d(r["gross"]) - _d(r["payable"])), amount=r["payable"], since=r["created"], paid_state="Not paid yet")
    if kind == "book":
        total = fmt(sum((_d(x["amount"]) for x in _book_items(r)), Decimal(0)))
        return dict(base, who=r["ulb"], about=f"Wage comparison, {r['period']}", claimed=total, amount=total, since=r["created"], paid_state="")
    return dict(base, who=r["label"], about="New expense limit", period_from=r["effective_from"] or "", claimed="", amount="", since=r["created"], paid_state="")


def _book_items(r):
    """The workers on a saved wage comparison: accepted plates and wages."""
    out = []
    for i, x in enumerate(json.loads(r["payload"]).get("comparisons", [])):
        f = x.get("field") or {}
        names = [p.get("name", "") if isinstance(p, dict) else str(p) for p in f.get("payees") or []] or [str(f.get("identity") or "")]
        out.append(dict(id=i, date="", description=", ".join(n for n in names if n) or f"Row {i + 1}", note=f"{x['approved_total']} plates accepted", amount=x["calculated_amount"]))
    return out


def _decided(db, kind, r):
    """When it was approved and by whom."""
    who, at = {"plates": ("decided_by", "decided_at"), "book": ("reviewer", "reviewed"), "limit": ("confirmed_by", "confirmed")}.get(kind, ("", ""))
    if who:
        return dict(approved_at=r[at] or "", by=(db.execute("SELECT name FROM person WHERE id=?", (r[who],)).fetchone() or [""])[0])
    a = db.execute("SELECT a.time,coalesce(p.name,'') FROM audit a LEFT JOIN person p ON p.id=a.actor WHERE a.entity=? AND a.entity_id=? "
                   "AND a.event IN ('Approve','Approve weekly fooding roster') ORDER BY a.id DESC LIMIT 1", ("claim" if kind == "claim" else "fooding_roster", r["id"])).fetchone()
    return dict(approved_at=a[0], by=a[1]) if a else dict(approved_at="", by="")


def _others(db, waiting):
    out = []
    for kind, (table, field, waits, done) in OTHER.items():
        states = waits if waiting else done
        if not waiting and kind == "limit":
            continue  # approved limits are on the settings page
        for r in rows(db, f"SELECT * FROM {table} WHERE {field} IN ({','.join('?' * len(states))}) ORDER BY id DESC", states):
            out.append(dict(_other_row(db, kind, r), **({} if waiting else _decided(db, kind, r))))
    return out


def _checked_by(db, entity, eid):
    return [dict(stage=s["stage"], by=s["person_name"], at=s["at"], on_behalf=s["on_behalf"] or "", note=s["note"] or "") for s in rf.steps(db, entity, eid)]


def _asked(db, entity, eid):
    """What became of a question the approver, or anyone, asked on this sheet."""
    r = db.execute("SELECT kind,text,status,reply FROM review_remark WHERE entity=? AND entity_id=? AND status NOT IN "
                   + rf.NOT_OPEN + " ORDER BY status='Answered' DESC,id DESC LIMIT 1", (entity, eid)).fetchone()
    return dict(r) if r else None


def _expense_figures(db, sid):
    """The money on one expense sheet, worked out fresh, as the approval itself does."""
    import supervisor_expenses as se
    import supervisor_settlement as ss
    lines = se._lines(db, sid)
    s = dict(one(db, "SELECT * FROM fs_expense_sheet WHERE id=?", (sid,)), lines=lines)
    _, s["total"] = se._totals(lines)
    c = se.checks(db, dict(supervisor=s["supervisor"], lines=lines), {})
    return dict(ss.figures(db, s, c, light=True), over_limit=c["over_limit"])


def _waiting_sheets(db):
    out = []
    for entity, eid in rf._review_sheets(db):
        info = rf.sheet(db, entity, eid)
        if rf.current_stage(db, entity, eid, info) != rf.SIGN:
            continue
        done = _checked_by(db, entity, eid)
        since = max([x["at"] for x in done] or [info["submitted_at"]])
        claimed, less, amount = info["amount"], "0", info["amount"]
        if entity == rf.EXPENSE:
            f = _expense_figures(db, eid)
            claimed, amount = f["claimed"], f["payable"]
            less = fmt(_d(f["claimed"]) - _d(f["net"]))
        if entity == rf.WAGE:
            held = sum((_d(r[0]) for r in db.execute("SELECT y.amount FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE l.comparison=? "
                                                     "AND coalesce(y.hold_note,'')!=''", (eid,))), Decimal(0))
            less, amount = fmt(held), fmt(_d(amount) - held)
        kind = {"Advance": "Advances"}.get(info["kind"], info["kind"])
        out.append(dict(key=f"{kind}-{eid}", ref=f"{kind.lower()}/{eid}", kind=kind, who=info["who"], about=info["title"].split(" · ")[0] if entity == rf.WAGE else "",
                        ulb=info["ulb"] if entity != rf.WAGE else "", place=info["ulb"], coordinator=info["coordinator_name"], people=[], period_from=info["period_from"], period_to=info["period_to"], claimed=claimed, less=less,
                        amount=amount, version=info["version"], checked=done, asked=_asked(db, entity, eid), **rf._late(db, info, rf.SIGN, since)))
    return out


def _weeks(db, waiting, ulb="", coordinator=""):
    """One row for each week. With a ULB or coordinator, only their people are counted."""
    import weekly_fooding as wf
    states = ("Coordinator approved",) if waiting else ("Approved for payment", "Paid")
    out = {}
    for x in rows(db, wf.ITEM_SQL + (" WHERE i.stage='Sent'" if waiting else " WHERE i.stage='Approved'") + " ORDER BY i.week_start"):
        st = wf.status(x)
        if st not in states or ulb and x["ulb"] != ulb or coordinator and x["pcs_name"] != coordinator:
            continue
        w = out.setdefault(x["week_start"], dict(key="Fooding-" + x["week_start"], ref="fooding/" + x["week_start"], kind="Fooding", who="", n=0, about="", ulb="",
                                                 period_from=x["week_start"], period_to=x["week_end"], claimed=Decimal(0), amount=Decimal(0), paid=Decimal(0),
                                                 since="", approved_at="", by=x["approved_name"], version=None, asked=None, find="", places=set(), people=set()))
        w["n"] += 1
        w["find"] += f" {x['name']}"
        w["places"].add(x["ulb"] or "")
        w["people"].add(x["pcs_name"] or "")
        w["claimed"] += _d(x["gross"])
        w["amount"] += _d(x["paid_amount"] if st == "Paid" else x["payable"])
        w["paid"] += _d(x["paid_amount"]) if st == "Paid" else 0
        w["since"] = max(w["since"], x["decided_at"] or "")
        w["approved_at"] = max(w["approved_at"], x["approved_at"] or "")
    for w in out.values():
        w["who"] = f"{w['n']} {'person' if w['n'] == 1 else 'people'}"
        w["places"], w["people"] = sorted(w["places"] - {""}), sorted(w["people"] - {""})
        w["place"], w["coordinator"] = ", ".join(w["places"]), ", ".join(w["people"])
        w["less"] = fmt(w["claimed"] - w["amount"])
        w.update(claimed=fmt(w["claimed"]), amount=fmt(w["amount"]), paid_state=_paid_state(w["paid"], w["amount"]), paid=fmt(w["paid"]))
    return list(out.values())


def _paid_state(paid, amount):
    return "Nothing to pay" if amount <= 0 else "Paid" if paid >= amount else "Part paid" if paid > 0 else "Not paid yet"


def waiting(db):
    out = _waiting_sheets(db) + _weeks(db, True) + _others(db, True)
    return sorted(out, key=lambda x: (x["since"] or "", x["key"]))


def approved(db):
    """Every approved sheet as a light row, newest approval first."""
    out = []
    paid = {r[0]: _d(r[1]) for r in _sums(db, "SELECT sheet,amount FROM fs_payment WHERE reversed IS NULL")}
    for s in rows(db, "SELECT e.id,e.name,e.ulb,e.period_start,e.period_end,e.approved_amount,e.approved_at,coalesce(p.name,'') by_name,coalesce(c.name,e.pc_name,'') pcs FROM fs_expense_sheet e "
                      "JOIN fs_supervisor s ON s.id=e.supervisor LEFT JOIN fs_pc c ON c.id=s.pc "
                      "LEFT JOIN person p ON p.id=e.approved_by WHERE e.status='Approved'"):
        out.append(_done("Expenses", s["id"], s["name"], "", s["ulb"], s["period_start"], s["period_end"], s["approved_amount"], paid.get(s["id"], Decimal(0)), s))
    paid = {r[0]: _d(r[1]) for r in _sums(db, "SELECT comparison,amount FROM wage_payment WHERE reversed IS NULL")}
    held = {r[0]: _d(r[1]) for r in _sums(db, "SELECT l.comparison,y.amount FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE coalesce(y.hold_note,'')!=''")}
    for w in rows(db, "SELECT w.id,w.ulb,w.wage_type,w.period_from,w.period_to,w.total,w.approved approved_at,coalesce(p.name,'') by_name,coalesce(c.name,w.pc_name,'') pcs FROM wage_comparison w "
                      "LEFT JOIN person c ON c.id=w.pcs "
                      "LEFT JOIN person p ON p.id=w.approved_by WHERE w.status='Approved'"):
        out.append(dict(_done("Wages", w["id"], w["ulb"], w["wage_type"], "", w["period_from"], w["period_to"], fmt(_d(w["total"]) - held.get(w["id"], Decimal(0))), paid.get(w["id"], Decimal(0)), w),
                        claimed=w["total"]))
    for a in rows(db, "SELECT a.id,s.name,s.ulb,a.needed_on,a.amount,a.status,a.approved_at,coalesce(p.name,'') by_name,coalesce(c.name,'') pcs FROM fs_advance_ask a "
                      "JOIN fs_supervisor s ON s.id=a.supervisor LEFT JOIN fs_pc c ON c.id=s.pc LEFT JOIN person p ON p.id=a.approved_by WHERE a.status IN ('Approved','Paid')"):
        out.append(_done("Advances", a["id"], a["name"], "", a["ulb"], a["needed_on"], a["needed_on"], a["amount"], _d(a["amount"]) if a["status"] == "Paid" else Decimal(0), a))
    out += _weeks(db, False)
    out += _others(db, False)
    return sorted(out, key=lambda x: (x["approved_at"] or "", x["key"]), reverse=True)


def _sums(db, sql):
    out = {}
    for sheet, value in db.execute(sql):
        out[sheet] = out.get(sheet, Decimal(0)) + _d(value)
    return out.items()


def _done(kind, eid, who, about, ulb, start, end, amount, paid, r):
    return dict(key=f"{kind}-{eid}", ref=f"{kind.lower()}/{eid}", kind=kind, who=who, about=about, ulb=ulb or "", place=ulb or (who if kind == "Wages" else ""), coordinator=r["pcs"], people=[], period_from=start, period_to=end,
                id=eid, amount=amount or "0", paid=fmt(paid), paid_state=_paid_state(paid, _d(amount)), approved_at=r["approved_at"], by=r["by_name"])


def _claimed(db, found):
    """What was asked for on approved expense sheets, read only for the rows that are shown."""
    ids = [x["id"] for x in found if x["kind"] == "Expenses" and x["state"] != "To approve"]
    sums = {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for sheet, amounts in db.execute(f"SELECT sheet,amounts FROM fs_expense_line WHERE sheet IN ({','.join('?' * len(part))})", part):
            sums[sheet] = sums.get(sheet, Decimal(0)) + sum((_d(v) for v in json.loads(amounts).values()), Decimal(0))
    for x in found:
        if x["kind"] == "Expenses" and x["state"] != "To approve":
            x["claimed"] = fmt(sums.get(x["id"], Decimal(0)))
        elif x.get("claimed") is None:
            x["claimed"] = x["amount"]
        if x["claimed"] != "" and x["amount"] != "":
            x["less"] = fmt(max(_d(x["claimed"]) - _d(x["amount"]), Decimal(0)))
    return found


STATES = {"To approve": ("To approve",), "Approved": ("Not paid yet", "Part paid", "Paid", "Nothing to pay", "Approved"),
          "Not paid yet": ("Not paid yet", "Part paid"), "Paid": ("Paid",)}


def find(db, view="waiting", kind="", search="", state="", ulb="", coordinator="", start="", end="", sort="", desc=False, wait=None):
    """Every sheet that matches the filters, and what the filters can be set to."""
    wait = waiting(db) if wait is None else wait
    found = [dict(x, state="To approve") for x in wait] if view != "approved" else []
    if view != "waiting":
        found += [dict(x, state=x.get("paid_state") or "Approved") for x in approved(db)]
    kinds = KINDS + ([OTHERS] if any(x["kind"] == OTHERS for x in found) else [])
    if kind:
        found = [x for x in found if x["kind"] == kind]
    places = lambda x: x.get("places") or [x["place"]]
    people = lambda x: x["people"] or [x["coordinator"]]
    options = dict(kinds=kinds, ulbs=sorted({p for x in found for p in places(x) if p} | ({ulb} - {""}), key=str.casefold),
                   coordinators=sorted({p for x in found for p in people(x) if p} | ({coordinator} - {""}), key=str.casefold))
    start, end = day(start) if start else "", day(end) if end else ""
    require(not start or not end or start <= end, "The first date is after the last date.")
    if (ulb or coordinator) and any(x["kind"] == "Fooding" for x in found):
        part = {(w["key"], waits): w for waits in (True, False) for w in _weeks(db, waits, ulb, coordinator)}
        found = [dict(part[k], state=x["state"] if k[1] else part[k]["paid_state"]) if x["kind"] == "Fooding" else x
                 for x in found for k in [(x["key"], x["state"] == "To approve")] if x["kind"] != "Fooding" or k in part]
    if state:
        require(state in STATES, "Choose a status from the list.")
        found = [x for x in found if x["state"] in STATES[state]]
    if ulb:
        found = [x for x in found if ulb in places(x)]
    if coordinator:
        found = [x for x in found if coordinator in people(x)]
    if start:
        found = [x for x in found if _dated(x)[1] >= start]
    if end:
        found = [x for x in found if _dated(x)[0] <= end]
    for word in search.casefold().split():
        found = [x for x in found if word in " ".join((x["who"], x["place"], x["about"], x["coordinator"], x.get("find", ""))).casefold()]
    if sort:
        require(sort in SORTS, "This column cannot be sorted.")
        if sort in ("claimed", "less"):
            _claimed(db, found)
        found.sort(key=(lambda x: _d(x.get(sort)) if x.get(sort) not in (None, "") else Decimal(-1)) if sort in ("claimed", "less", "amount") else lambda x: str(x.get(sort) or "").casefold(), reverse=desc)
    return found, options


SORTS = ("who", "place", "coordinator", "period_from", "claimed", "less", "amount", "since", "state")


def _dated(x):
    """First and last date of a sheet. One without a period counts on the day it was approved or sent."""
    if x["period_from"] or x["period_to"]:
        return x["period_from"] or x["period_to"], x["period_to"] or x["period_from"]
    return (str(rf.local_day(x.get("approved_at") or x.get("since")) or ""),) * 2


def lists(db, view="waiting", kind="", page=0, **filters):
    wait = waiting(db)
    tiles = [dict(kind=k, count=sum(1 for x in wait if x["kind"] == k), amount=fmt(sum((_d(x["amount"]) for x in wait if x["kind"] == k), Decimal(0))))
             for k in KINDS + ([OTHERS] if any(x["kind"] == OTHERS for x in wait) else [])]
    found, options = find(db, view, kind, wait=wait, **filters)
    paid = fmt(sum((_d(x["paid"]) if "paid" in x else _d(x["amount"]) if x["state"] == "Paid" else Decimal(0) for x in found if x["state"] != "To approve"), Decimal(0)))
    page = min(max(int(page), 0), max(0, (len(found) - 1) // PAGE))
    add = lambda states: fmt(sum((_d(x["amount"]) for x in found if x["state"] in states), Decimal(0)))
    items = [{k: v for k, v in x.items() if k not in ("places", "people", "find")} for x in _claimed(db, found[page * PAGE:page * PAGE + PAGE])]
    return dict(tiles=tiles, waiting=len(wait), waiting_amount=fmt(sum((_d(x["amount"]) for x in wait), Decimal(0))), **options, count=len(found),
                to_approve=add(("To approve",)), approved=add(STATES["Approved"]), paid=paid, page=page, pages=max(1, -(-len(found) // PAGE)), items=items)


def list_file(db, view="waiting", kind="", **filters):
    import approver_files as af
    found, _ = find(db, view, kind, **filters)
    said = [("Kind", kind), ("Status", filters.get("state") or {"waiting": "To approve", "approved": "Approved"}.get(view, "")), ("ULB", filters.get("ulb")),
            ("Coordinator", filters.get("coordinator")), ("From", af.ddmm(filters.get("start"))), ("To", af.ddmm(filters.get("end"))), ("Search", filters.get("search"))]
    return af.list_book(_claimed(db, found), [x for x in said if x[1]])


# ---------------------------------------------------------------- one sheet

def _bill(line):
    d = line.get("details") or {}
    if (d.get("bill_faulty") or {}).get("reason"):
        return "Faulty"
    if d.get("bill_pending"):
        return "To come"
    return "Yes" if line.get("bills") or d.get("bill_received") or d.get("bill_photos") else "No"


def _notes(results):
    """What the final approver should know about one line. Reminders for the person typing the bill in are left out."""
    out = []
    for r in results:
        if _d(r.get("over")) > 0:
            out.append(f"{inr(r['over'])} above the limit for {r['category'].lower()}")
        out += [i for i in r.get("issues") or [] if r["rule"] in ("Shared trip check", "Large amount") or "also claimed" in i or i.startswith("Supervisor wrote")]
    return list(dict.fromkeys(out))


def _expense(db, eid):
    import supervisor_expenses as se
    s = se.detail(db, {"id": 0, "role": "Signatory", "name": ""}, eid)
    f, checks, items = s["settlement"], s["checks"], []
    for x in s["lines"]:
        d = x.get("details") or {}
        cuts = {k: v for k, v in (d.get("cuts") or {}).items() if _d(v)}
        company = se.company_paid(x["payment_mode"])
        items.append(dict(id=x["id"], date=x["date"], description=x["description"], heads=x["amounts"], amount=x["total"],
                          company=x["total"] if company else fmt(sum((_d(v) for v in (d.get("category_qr") or {}).values()), Decimal(0))),
                          cut=fmt(sum((_d(v) for v in cuts.values()), Decimal(0))), reason=d.get("cut_reason") or "",
                          remark=d.get("narration") or x["note"] or "", faulty=(d.get("bill_faulty") or {}).get("reason", ""),
                          paid_by=se.payment_summary(x), note=x["note"] or "", cuts=cuts, bill=_bill(x), bill_note=d.get("bill_note") or "", checks=[] if company else _notes(checks["lines"].get(x["id"], []))))
    sums = [("Claimed", f["claimed"], ""), ("Cut by the checkers", f["deductions"], "-"), ("Advance taken off", f["advance"], "-"),
            ("Already paid by the company", f["company_qr"], "-"), ("Old balance taken off", f["old_balance"], "-"),
            ("Held amount released", f["release"], "+"), ("Held back", fmt(_d(f["hold"]) + _d(f["faulty_hold"])), "-")]
    if _d(f["round_off"]):
        sums.append(("Rounded", fmt(abs(_d(f["round_off"]))), "-" if _d(f["round_off"]) < 0 else "+"))
    last = f.get("last_paid")
    facts = [["Supervisor", f"{s['name']} ({s['supervisor_code']})"], ["Contact", s["phone"]], ["ULB", s["ulb"]], ["Coordinator", s["pc_name"]],
             ["Submitted on", se._ddmm(s["submitted_on"])], ["Received in office", se._received(s)],
             ["Last paid expense", f"{se._ddmm(last['date'])}, {inr(last['amount'])}" if last else "Not known"]]
    heads = [c for c in s["categories"] if _d(s["category_totals"][c])]
    return dict(columns="expenses", grid=dict(facts=[x for x in facts if x[1]], heads=heads, totals=s["category_totals"], total=s["total"]), items=items, sums=_sums_shown(sums), amount=s["approved_amount"] if s["status"] == "Approved" else f["payable"],
                owes=f["excess"], note=s.get("final_remark") or s.get("note") or "",
                holds=[dict(id=j["id"], amount=j["amount"], note=j["note"], by=j["author_name"]) for j in f["adjustments"] if j["kind"] == "hold"],
                cannot=(f"{len(f['faulty_lines'])} bill{'s are' if len(f['faulty_lines']) > 1 else ' is'} marked faulty. Send the sheet back so the checkers can settle "
                        f"{'them' if len(f['faulty_lines']) > 1 else 'it'} first.") if f["faulty_lines"] else "")


def _sums_shown(sums):
    return [dict(label=label, amount=value, sign=mark) for i, (label, value, mark) in enumerate(sums) if i == 0 or _d(value)]


def _wage(db, eid):
    import wage_comparisons as wc
    c = wc.get(db, {"id": 0, "role": "Signatory"}, eid)
    items, lines, held = [], [], Decimal(0)
    paid = {r[0] for r in db.execute("SELECT payee FROM wage_payment WHERE comparison=? AND reversed IS NULL", (eid,))}
    for line in c["lines"]:
        names = {"h": "houses", "s": "streets", "l": "liquid", "d": "dump yards", "m": "master plates"}
        differ = [f"{names[k].capitalize()}: supervisor {line['field_' + k]}, Accounts {line['acct_' + k]}, used {line['accepted_' + k]}" for k in line["mismatch"]]
        lines.append(dict({k: line[k] for k in line if k.startswith(("field_", "acct_", "accepted_")) and k[-2:] in ("_h", "_s", "_l", "_d", "_m")},
                          id=line["id"], label=line["label"], basis=line["basis"], days=line["days"], plates=line["accepted_total"], team_rate=line["team_rate"],
                          rates=sorted({y["rate"] for y in line["payees"]}), wage=line["proposed"], remark=line["remarks"], differ=line["mismatch"], payees=[y["id"] for y in line["payees"]]))
        for y in line["payees"]:
            held += _d(y["amount"]) if y["hold_note"] else 0
            items.append(dict(id=y["id"], team=line["label"], name=y["name"], rate=y["rate"], amount=y["amount"], held=y["hold_note"], paid=y["id"] in paid,
                              work=(f"{line['accepted_total']} plates" if line["basis"] == "Per plate" else
                                    f"{y['units']} days" if line["basis"] in ("Per day", "Per FE unit") else "Fixed"),
                              checks=differ, remark=line["remarks"]))
    facts = [["ULB", c["ulb"]], ["Kind", c["wage_type"]], ["Coordinator", c["pcs_name"] or c.get("pc_name") or ""], ["Counts from", c["accounts_source"]],
             ["Plates", str(c["unique_plates"] or "")], ["Workers", str(c["workers"] or "")]]
    return dict(columns="wages", grid=dict(facts=[x for x in facts if x[1]], lines=lines, plates=c["unique_plates"], total=c["total"]), items=items, amount=fmt(_d(c["total"]) - held), owes="0", holds=[], cannot="", note=c["note"],
                sums=_sums_shown([("Total wages", c["total"], ""), ("Held back from the payment", fmt(held), "-")]))


def _advance(db, eid):
    import advance_requests as ar
    a = ar.detail(db, {"id": 0, "role": "Signatory"}, eid)
    last = a["previous"]
    return dict(columns="advances", form=dict(rows=a["rows"], total=a["asked"], previous=last, location=a["location"], period_from=a["period_from"], period_to=a["period_to"], late=a["late"]) if a["rows"] else None, amount=a["amount"], owes="0", holds=[], cannot="", note="",
                items=[dict(id=i, date=x["date"], amount=x["amount"], left=x["outstanding"], overdue=x["overdue"]) for i, x in enumerate(a["owed"])],
                sums=_sums_shown([("Asked for", a["asked"], ""), ("Less after checking", fmt(max(Decimal(0), _d(a["asked"]) - _d(a["amount"]))), "-")]),
                facts=[["Date of advance", a["needed_on"]], ["Location", a["location"]], ["Work from", a["period_from"]], ["Work to", a["period_to"]], *([] if a["rows"] else [["For", a["purpose"]]]),
                       ["Kind", "For daily QR payments" if a["kind"] != "Advance" else "For expenses"], ["Entered by", a["author_name"]]],
                still_owed=a["still_owed"])


def _sheet(db, u, entity, kind, eid):
    require(shown(db, entity, eid), "This sheet is not waiting for your approval, and is not approved.")
    info = rf.sheet(db, entity, eid)
    d = {rf.EXPENSE: _expense, rf.WAGE: _wage, rf.ADVANCE: _advance}[entity](db, eid)
    waits, amount = info["in_review"], _d(d["amount"])
    money = {rf.EXPENSE: "SELECT amount FROM fs_payment WHERE sheet=? AND reversed IS NULL", rf.WAGE: "SELECT amount FROM wage_payment WHERE comparison=? AND reversed IS NULL"}.get(entity)
    paid = sum((_d(r[0]) for r in db.execute(money, (eid,))), Decimal(0)) if money else amount if info["status"] == "Paid" else Decimal(0)
    return dict(d, kind=kind, entity=entity, id=eid, version=info["version"], who=info["who"], about=info["title"].split(" · ")[0] if entity == rf.WAGE else "",
                ulb=info["ulb"], period_from=info["period_from"], period_to=info["period_to"], coordinator=info["coordinator_name"], waiting=waits,
                checked=_checked_by(db, entity, eid), approved_at=info["approved_at"], paid_on=info["paid_on"], paid_state="" if waits else _paid_state(paid, amount))


def _days(x):
    """7 days, or each meal's own days when they differ."""
    from weekly_fooding import MEALS
    eats = {m: x[m + "_days"] for m in MEALS if _d(x[m])}
    if len(set(eats.values())) <= 1:
        n = next(iter(eats.values()), 0)
        return f"{n} day{'' if n == 1 else 's'}"
    return ", ".join(f"{m} {n}" for m, n in eats.items()).capitalize()


def _fooding(db, start):
    import weekly_fooding as wf
    start = wf.monday(start)[0]
    items = []
    for x in rows(db, wf.ITEM_SQL + " WHERE i.week_start=? AND i.stage!='Draft' ORDER BY s.name COLLATE NOCASE", (start,)):
        st = wf.status(x)
        if st not in ("Coordinator approved", "Approved for payment", "Paid"):
            continue
        items.append(dict(id=x["id"], version=x["version"], name=x["name"], ulb=x["ulb"] or "", coordinator=x["pcs_name"], leave_cut=x["leave_cut"] or "0", other_cut=x["other_cut"] or "0",
                          meals=[dict(days=x[m + "_days"] or 0, rate=x[m] or "0", total=fmt(_d(x[m]) * int(x[m + "_days"] or 0))) for m in wf.MEALS], days=_days(x), gross=x["gross"],
                          per_day=fmt(sum((_d(x[m]) for m in wf.MEALS), Decimal(0))), less=fmt(_d(x["gross"]) - _d(x["payable"])), amount=x["payable"],
                          remark=" · ".join(t for t in (wf.leave_text(db, x["id"]) if _d(x["leave_cut"]) else "", x.get("note") or "", x["decision_note"] or "") if t),
                          state="To approve" if st == "Coordinator approved" else "Paid" if st == "Paid" else "Approved", by=x["approved_name"]))
    require(items, "Nothing in this week waits for your approval or is approved.")
    total = lambda state: fmt(sum((_d(i["amount"]) for i in items if (i["state"] == "To approve") == state), Decimal(0)))
    return dict(kind="Fooding", columns="fooding", id=start, items=items, period_from=start, period_to=(date.fromisoformat(start) + timedelta(days=6)).isoformat(),
                paid_state=_paid_state(sum((_d(i["amount"]) for i in items if i["state"] == "Paid"), Decimal(0)), sum((_d(i["amount"]) for i in items), Decimal(0))),
                who="Weekly fooding", about="", ulb="", waiting=any(i["state"] == "To approve" for i in items), amount=total(True), approved_amount=total(False),
                sums=[], owes="0", holds=[], cannot="", note="", checked=[])


def _other(db, u, kind, n):
    table, field, waits, done = OTHER[kind]
    require(other_shown(db, kind, n), "This is not waiting for your approval, and is not approved.")
    r = one(db, f"SELECT * FROM {table} WHERE id=?", (n,))
    row, items, facts, cuts = _other_row(db, kind, r), [], [], []
    if kind == "claim":
        from accounts import detail as claim
        c = claim(db, {"id": 0, "role": "Signatory"}, n)
        items = [dict(id=x["id"], date=x.get("date") or "", description=x.get("description") or x["category"], amount=x["gross"],
                      note=": ".join(t for t in ((x.get("review") or {}).get("decision") or "", (x.get("review") or {}).get("note") or "") if t),
                      refused=(x.get("review") or {}).get("decision") == "Rejected") for x in c["lines"]]
        cuts = [dict(id=x["id"], amount=x["amount"], reason=x["reason"], by=x["reviewer_name"]) for x in c["deduction_rows"] if x["status"] == "Proposed"]
        facts = [["Please check", x] for x in c["flags"]]
    elif kind == "plates":
        facts = [["Plates", str(r["plates"])], ["Rate", r["rate"]], ["Reason", r["reason"]]]
    elif kind == "book":
        items = _book_items(r)
    elif kind == "limit":
        facts = [["Starts", r["effective_from"] or ""], ["From", r["source_note"]]]
    elif kind == "roster":
        facts = [["Note", r["note"]]] if r["note"] else []
    return dict(row, **({} if r[field] in waits else _decided(db, kind, r)), columns="others", other=kind, id=n, items=items, facts=facts, cuts=cuts, waiting=r[field] in waits, version=r.get("version"),
                policy=dict(code=r["code"], params=json.loads(r["params"])) if kind == "limit" else None, checked=[], sums=[], owes="0", holds=[], cannot="Decide each cut below first." if cuts else "", note="")


SHEETS = {"expenses": (rf.EXPENSE, "Expenses"), "wages": (rf.WAGE, "Wages"), "advances": (rf.ADVANCE, "Advances")}


def detail(db, u, kind, ref):
    sign(u)
    if kind == "fooding":
        return _fooding(db, ref)
    require(ref.isdigit() and (kind in SHEETS or kind in OTHER), "This sheet was not found.")
    return _sheet(db, u, *SHEETS[kind], int(ref)) if kind in SHEETS else _other(db, u, kind, int(ref))


def sheet_file(db, u, kind, ref, what):
    """(content, file name, media type) of one sheet. Opening it through detail() first checks that this login may see it."""
    import approver_files as af
    d, u = detail(db, u, kind, ref), dict(u, approver=True)
    if kind == "expenses":
        import supervisor_expenses as se
        if what == "print":
            return se.print_html(db, u, d["id"]), "", "text/html"
        require(what == "xlsx", "This file was not found.")
        return *se.xlsx(db, u, d["id"]), af.XLSX
    if kind == "wages":
        import wage_comparisons as wc
        if what == "counts":
            return wc.xlsx(db, u, d["id"])[0], f"Wage-comparison-WC{d['id']:05d}.xlsx", af.XLSX
        if what == "xlsx":
            return *wc.report(db, u, d["id"]), af.XLSX
    require(what != "counts", "This file was not found.")
    title, facts, columns, lines, foot, total = af.parts(d)
    if what == "print":
        by = f"{d.get('by') or ''} {af.ddmm(d.get('approved_at'))}".strip()
        return af.page(title, facts, columns, lines, foot, total, d["checked"], by), "", "text/html"
    return af.book(title, facts, columns, lines, foot, total), f"{title.replace(' ', '-')}-{ref if kind == 'fooding' else (d.get('period_from') or '') + '-' + ref}.xlsx", af.XLSX


def build_router(user):
    from urllib.parse import quote

    from fastapi.responses import Response

    def send(made):
        raw, name, kind = made
        return Response(raw, media_type=kind, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"} if name else {})

    r = APIRouter(prefix="/api/approver")

    @r.get("")
    def everything(view: str = "waiting", kind: str = "", search: str = "", state: str = "", ulb: str = "", coordinator: str = "", start: str = "", end: str = "",
                   sort: str = "", desc: bool = False, page: int = 0, u=Depends(user)):
        sign(u)
        with connect() as db:
            return lists(db, view, kind, page, search=search, state=state, ulb=ulb, coordinator=coordinator, start=start, end=end, sort=sort, desc=desc)

    @r.get("/list.xlsx")
    def list_excel(view: str = "waiting", kind: str = "", search: str = "", state: str = "", ulb: str = "", coordinator: str = "", start: str = "", end: str = "",
                   sort: str = "", desc: bool = False, u=Depends(user)):
        import approver_files as af
        sign(u)
        with connect() as db:
            return send((*list_file(db, view, kind, search=search, state=state, ulb=ulb, coordinator=coordinator, start=start, end=end, sort=sort, desc=desc), af.XLSX))

    @r.get("/{kind}/{ref}/{what}")
    def one_file(kind: str, ref: str, what: str, u=Depends(user)):
        with connect() as db:
            return send(sheet_file(db, u, kind, ref, what))

    @r.get("/{kind}/{ref}")
    def one_sheet(kind: str, ref: str, u=Depends(user)):
        with connect() as db:
            return detail(db, u, kind, ref)

    return r
