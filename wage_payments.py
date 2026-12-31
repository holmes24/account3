"""Payments made against approved wage sheets.

After finance transfers the money, Accounts records each payee as paid with the paid date, the
bank UTR / reference and the account it was paid from. This is the payment record for wage-sheet
payees; it does not need team members, mappings or wage claims.

Rules
* Only payees on an approved wage sheet, with bank details assigned, can be marked paid.
* The full rounded amount on the sheet is paid; each payee can be paid once (until reversed).
* A UTR can cover several payees only when they are marked paid together (one bulk transfer).
  A UTR already used in an earlier payment cannot be reused.
* The paid date cannot be in the future.
* A payment is never deleted. Undo marks it reversed with the reason, and the payee becomes unpaid.
* The account paid to is copied onto the payment, so later edits to bank details never change it.
"""
import re
import secrets
from datetime import date
from decimal import Decimal

from accounts import allow_doc, finance, payer
from database import DATA, audit, clean, day, insert, now, one, require, rows

SCHEMA = """
CREATE TABLE IF NOT EXISTS wage_payment(
 id INTEGER PRIMARY KEY, payee INTEGER NOT NULL REFERENCES wage_comparison_payee,
 comparison INTEGER NOT NULL REFERENCES wage_comparison, batch TEXT NOT NULL,
 amount TEXT NOT NULL, paid_on TEXT NOT NULL, utr TEXT NOT NULL, paid_from TEXT NOT NULL DEFAULT '',
 beneficiary INTEGER REFERENCES beneficiary, holder TEXT NOT NULL DEFAULT '', account_no TEXT NOT NULL DEFAULT '',
 ifsc TEXT NOT NULL DEFAULT '', bank TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'Manual',
 author INTEGER REFERENCES person, created TEXT NOT NULL,
 reversed TEXT, reversed_by INTEGER REFERENCES person, reverse_reason TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS ux_wage_payment_active ON wage_payment(payee) WHERE reversed IS NULL;
CREATE INDEX IF NOT EXISTS ix_wage_payment_utr ON wage_payment(utr);
CREATE INDEX IF NOT EXISTS ix_wage_payment_date ON wage_payment(paid_on);
"""


def migrate(db):
    db.executescript(SCHEMA)


def _utr(value):
    text = re.sub(r"\s", "", str(value or "")).upper()
    if not text:
        return ""
    require(4 <= len(text) <= 40 and re.fullmatch(r"[A-Z0-9/_\-.]+", text or "-"),
            "Enter the UTR / reference number (4 to 40 letters or digits).")
    return text


def _paid_on(value):
    when = day(value)
    require(when <= date.today().isoformat(), "The paid date cannot be in the future.")
    return when


def _payee(db, pid):
    payee = one(db, "SELECT y.*,l.comparison,l.label,c.status,c.ulb,c.app_id,c.wage_type,c.period_from,c.period_to,"
                   "b.name holder,b.account_no,b.ifsc,b.bank,b.archived "
                   "FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line JOIN wage_comparison c ON c.id=l.comparison "
                   "LEFT JOIN beneficiary b ON b.id=y.beneficiary WHERE y.id=?", (pid,))
    require(not payee["claim"], f"Use wage claim FL-{payee['claim']} for this payment.")
    return payee


def _check_payee(db, y, paid_on):
    """Not paid before the work began, and not already paid for the same dates on another sheet of this ULB."""
    from wage_comparisons import _dates, paid_twice
    require(paid_on >= y["period_from"], f"The paid date {_ddmm(paid_on)} is before the work began ({_ddmm(y['period_from'])}). Check the date.")
    r = paid_twice(db, y["ulb"], y["app_id"], y["wage_type"], y["period_from"], y["period_to"], [y], skip=(y["comparison"],), paid_only=True)
    require(not r, f"{y['name']} is already paid for {_dates(r)} on wage sheet WC-{r['sheet']:05d}." if r else "")


def _ddmm(value):
    return "/".join(reversed(value.split("-")))


def mark_paid(db, u, p, source="Manual"):
    """items: [{payee, utr}], with one paid_on / paid_from for the whole action.
    The same UTR on several items means one bulk transfer."""
    payer(u)
    items = p.get("items")
    require(isinstance(items, list) and 0 < len(items) <= 2000, "Select the payees to mark as paid.")
    paid_on = _paid_on(p.get("paid_on"))
    paid_from = clean(p.get("paid_from"), 60)
    note = clean(p.get("note"), 500)
    batch = secrets.token_hex(8)
    done, late_total = [], Decimal(0)
    _, late = _split([item.get("payee") for item in items])
    import wage_registers as wr
    for bid in late:  # back-dated plates are ticked in the same list
        row = wr.check_row(db, {"ENTRY ID": f"BP-{bid}", "PAID ON": paid_on}, default_paid_from=paid_from)
        require(not row["reason"], f"{row['worker']}: {row['reason']}")
        wr.pay_row(db, u, row, source)
        late_total += Decimal(row["amount"])
    for item in items:
        if str(item.get("payee")).strip().upper().startswith("BP-"):
            continue
        pid = int(item.get("payee"))
        y = _payee(db, pid)
        who = y["name"]
        require(y["status"] == "Approved", f"{who}: the wage sheet WC-{y['comparison']:05d} is not approved.")
        require(not y["hold_note"], f"{who} is on hold: {y['hold_note']}. Release the hold before paying.")
        require(y["beneficiary"] and y["account_no"], f"{who}: add bank details before marking paid.")
        require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (pid,)).fetchone(), f"{who} is already marked paid.")
        _check_payee(db, y, paid_on)
        utr = _utr(item.get("utr"))
        clash = db.execute("SELECT w.id,y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee "
                           "WHERE w.utr<>'' AND w.utr=? AND w.reversed IS NULL AND w.batch!=? LIMIT 1", (utr, batch)).fetchone()
        require(not clash, f"UTR {utr} is already recorded for {clash['name']}. Check the reference." if clash else "")
        wid = insert(db, "wage_payment", payee=pid, comparison=y["comparison"], batch=batch, amount=y["amount"], paid_on=paid_on,
                     utr=utr, paid_from=paid_from, beneficiary=y["beneficiary"], holder=y["holder"] or "", account_no=y["account_no"] or "",
                     ifsc=y["ifsc"] or "", bank=y["bank"] or "", note=note, source=source, author=u["id"], created=now())
        audit(db, u["id"], "Marked wage paid", "wage_comparison", y["comparison"],
              f"{who} Rs.{y['amount']} paid {paid_on}" + (f" UTR {utr}" if utr else "") + f" to {y['holder']} ····{(y['account_no'] or '')[-4:]}" + (f" from {paid_from}" if paid_from else ""))
        done.append(wid)
    total = sum(Decimal(one(db, "SELECT amount FROM wage_payment WHERE id=?", (w,))["amount"]) for w in done)
    return dict(ids=done, count=len(done) + len(late), total=str(total + late_total))


def hold(db, u, pid, p):
    """Keep one worker's wages back, with the reason, without stopping the others on the sheet."""
    finance(u)
    y = _payee(db, pid)
    on, note = p.get("hold") is not False, clean(p.get("note"), 300)
    require(y["status"] in ("Submitted", "Coordinator confirmed", "Approved"), "A worker can be held once the sheet is sent for checking.")
    require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (pid,)).fetchone(), f"{y['name']} is already marked paid.")
    if on:
        require(not y["hold_note"], f"{y['name']} is already on hold.")
        require(len(note) >= 3, "Write why this payment is held.")
    else:
        require(y["hold_note"], f"{y['name']} is not on hold.")
        require(u["role"] == "Signatory" or y["hold_by"] == u["id"], "Only the person who held this payment, or the project manager, can release it.")
    db.execute("UPDATE wage_comparison_payee SET hold_note=?,hold_by=? WHERE id=?", (note if on else "", u["id"] if on else None, pid))
    audit(db, u["id"], "Held a worker's wages" if on else "Released a worker's wages", "wage_comparison", y["comparison"],
          f"{y['name']} Rs.{y['amount']}" + (f": {note}" if note else ""))
    return dict(id=pid)


def reverse(db, u, wid, p):
    payer(u)
    w = one(db, "SELECT w.*,y.name FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee WHERE w.id=?", (wid,))
    require(not w["reversed"], "This payment is already undone.")
    reason = clean(p.get("reason"), 500)
    require(len(reason) >= 5, "Give the reason for undoing this payment (for example, transfer returned by the bank).")
    db.execute("UPDATE wage_payment SET reversed=?,reversed_by=?,reverse_reason=? WHERE id=?", (now(), u["id"], reason, wid))
    audit(db, u["id"], "Undid wage payment", "wage_comparison", w["comparison"], f"{w['name']} Rs.{w['amount']}" + (f" UTR {w['utr']}" if w["utr"] else "") + f": {reason}")
    return wid


LIST_SQL = """SELECT w.id,w.payee,w.comparison,w.amount,w.paid_on,w.utr,w.paid_from,w.holder,w.account_no,w.ifsc,w.bank,w.note,w.source,
 w.created,w.reversed,w.reverse_reason,y.name payee_name,l.label team,c.ulb,c.wage_type,c.period_from,c.period_to,c.pc_name,
 a.name author_name,r.name reversed_name
 FROM wage_payment w JOIN wage_comparison_payee y ON y.id=w.payee JOIN wage_comparison_line l ON l.id=y.line
 JOIN wage_comparison c ON c.id=w.comparison LEFT JOIN person a ON a.id=w.author LEFT JOIN person r ON r.id=w.reversed_by"""


def listing(db, u, start="", end="", ulb="", wage_type="", search="", include_reversed=False, with_backdated=False):
    finance(u)
    if with_backdated and wage_type == "Back-dated plates":
        import wage_registers as wr
        found = sorted(wr.paid_items(db, start, end, ulb, search), key=lambda x: x["paid_on"], reverse=True)
        return dict(items=found, total=str(sum((Decimal(x["amount"]) for x in found), Decimal(0))), count=len(found))
    where, args = [], []
    if not include_reversed:
        where.append("w.reversed IS NULL")
    if start:
        where.append("w.paid_on>=?"); args.append(day(start))
    if end:
        where.append("w.paid_on<=?"); args.append(day(end))
    if ulb:
        where.append("c.ulb=?"); args.append(clean(ulb, 120))
    if wage_type:
        where.append("c.wage_type=?"); args.append(clean(wage_type, 40))
    if search:
        like = f"%{clean(search, 100)}%"
        where.append("(y.name LIKE ? OR w.holder LIKE ? OR w.utr LIKE ? OR c.pc_name LIKE ?)"); args += [like] * 4
    found = rows(db, LIST_SQL + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY w.paid_on DESC,w.id DESC LIMIT 5000", args)
    if with_backdated and not wage_type:
        import wage_registers as wr
        found = sorted(found + wr.paid_items(db, start, end, ulb, search), key=lambda x: (x["paid_on"], x["created"] or ""), reverse=True)
    total = sum((Decimal(x["amount"]) for x in found if not x["reversed"]), Decimal(0))
    return dict(items=found, total=str(total), count=sum(1 for x in found if not x["reversed"]))


def by_payee(db, cid):
    return {r["payee"]: r for r in rows(db, "SELECT * FROM wage_payment WHERE comparison=? AND reversed IS NULL", (cid,))}


def status_counts(db, u):
    """Per wage sheet: payees, paid payees and paid amount."""
    finance(u)
    found = rows(db, """SELECT l.comparison id, y.amount, y.claim, y.hold_note, w.amount paid_amount, w.paid_on, coalesce(p.name,'') paid_by
                     FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line
                     LEFT JOIN wage_payment w ON w.payee=y.id AND w.reversed IS NULL
                     LEFT JOIN person p ON p.id=w.author""")
    out = {}
    for row in found:
        r = out.setdefault(str(row["id"]), dict(id=row["id"], payees=0, paid=0, paid_amount=0, direct_amount=0, linked=0, held=0))
        if row["claim"]:
            r["linked"] += 1
            continue
        r["payees"] += 1
        r["held"] += bool(row["hold_note"])
        r["direct_amount"] += Decimal(row["amount"])
        if row["paid_amount"] is not None:
            r["paid"] += 1
            r["paid_amount"] += Decimal(row["paid_amount"])
            if row["paid_on"] >= r.get("paid_on", ""):
                r.update(paid_on=row["paid_on"], paid_by=row["paid_by"])
    for r in out.values():
        r["state"] = ("Via claims" if not r["payees"] else "Paid" if r["paid"] == r["payees"]
                      else "Part paid" if r["paid"] else "Unpaid")
    return out


def xlsx(db, u, **filters):
    """The paid list in the same layout as the bank payment sheet, one row per payment, with PAID ON filled in."""
    import bank_details as bd
    import wage_registers as wr
    found = listing(db, u, with_backdated=True, **filters)["items"]
    paid, late, order = {}, {}, {}
    for x in found:  # newest payment first; the workers of one wage sheet stay together
        order.setdefault(x["paid_on"], {}).setdefault(x["comparison"] or 0, []).append(x)
    for cid in dict.fromkeys(x["comparison"] for x in found if x["comparison"]):
        paid[cid] = bd._sheet_rows(db, u, cid, everyone=True)
    if any(x.get("backdated") for x in found):
        head, items = wr.wage_sheet_group(db, u, only=[x["backdated"] for x in found if x.get("backdated")])
        late = {r["payee"]: r for r in items}
    groups = []
    for sheets in order.values():
        for cid, payments in sheets.items():
            if cid:
                by = {x["payee"]: x for x in payments}
                c, items = paid[cid]
                # The account and the bank are those of the payment itself, even if the worker's account was changed later.
                groups.append((c, [dict(r, amount=bd._num(by[r["payee"]]["amount"]), holder=by[r["payee"]]["holder"], account=by[r["payee"]]["account_no"],
                                        ifsc=by[r["payee"]]["ifsc"], bank=by[r["payee"]]["bank"], paid=True, missing=False,
                                        paid_on=by[r["payee"]]["paid_on"], paid_from_actual=by[r["payee"]]["paid_from"])
                                   for r in bd.only(items, by)]))
            else:
                groups.append((head, [late[x["ref"]] for x in payments]))
    start, end = filters.get("start"), filters.get("end")
    when = f"Paid {_ddmm(day(start))} to {_ddmm(day(end))} - " if start and end else f"Paid from {_ddmm(day(start))} - " if start else f"Paid up to {_ddmm(day(end))} - " if end else ""
    return bd._write(f"{(filters.get('wage_type') or 'Wages').upper()} - BANK PAYMENT SHEET", f"{when}{len(found)} payment{'' if len(found) == 1 else 's'}", groups, "",
                     (filters.get("wage_type") or "WAGES").upper(), "Work details on the left, bank details on the right. These payments are already marked paid.")[0]


def due(db, u):
    """Every worker still to be paid from an approved wage sheet, and approved back-dated plates."""
    payer(u)
    found = rows(db, "SELECT y.id,y.name,y.amount,y.hold_note,l.label team,c.id sheet,c.ulb,c.wage_type,c.period_from,c.period_to,c.pc_name,"
                     "b.name holder,b.bank,b.account_no FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line "
                     "JOIN wage_comparison c ON c.id=l.comparison LEFT JOIN beneficiary b ON b.id=y.beneficiary "
                     "WHERE c.status='Approved' AND y.claim IS NULL AND NOT EXISTS(SELECT 1 FROM wage_payment w WHERE w.payee=y.id AND w.reversed IS NULL) "
                     "ORDER BY c.period_to DESC,c.ulb,c.id,l.position,y.position")
    late = rows(db, "SELECT b.id,b.worker name,b.amount,b.ulb,b.work_from,b.work_to,b.added_on,k.name holder,k.bank,k.account_no "
                    "FROM backdated_plates b LEFT JOIN beneficiary k ON k.id=b.beneficiary WHERE b.status='Approved' ORDER BY b.ulb,b.worker,b.id")
    show = lambda r, **more: dict(name=r["name"], amount=r["amount"], ulb=r["ulb"], holder=r["holder"] or "", bank=r["bank"] or "",
                                  last4=(r["account_no"] or "")[-4:], ready=bool(r["account_no"]), **more)
    items = [show(r, id=str(r["id"]), sheet=r["sheet"], team=r["team"], wage_type=r["wage_type"], pc=r["pc_name"] or "", period_from=r["period_from"],
                  period_to=r["period_to"], start=r["period_from"], end=r["period_to"]) for r in found if not r["hold_note"]]
    items += [show(r, id=f"BP-{r['id']}", sheet=None, team="", wage_type="Back-dated plates", pc="", period_from=r["work_from"], period_to=r["work_to"],
                   start=r["added_on"], end=r["added_on"]) for r in late]
    waiting = one(db, "SELECT count(*) n FROM wage_comparison WHERE status IN ('Submitted','Coordinator confirmed')")["n"]
    return dict(items=items, held=sum(bool(r["hold_note"]) for r in found), waiting=waiting)


def chosen_sheet(db, u, payees, paid_from=""):
    """The bank payment sheet for the ticked workers only. Not a payment record."""
    import bank_details as bd
    import wage_registers as wr
    payer(u)
    chosen, late = _split(payees)
    require(0 < len(chosen) + len(late) <= 2000, "Tick the workers to pay first.")
    waiting = {x["id"]: x for x in due(db, u)["items"]}
    gone = [k for k in [str(x) for x in chosen] + [f"BP-{x}" for x in late] if k not in waiting]
    require(not gone, "Some of the ticked workers can no longer be paid. Press Refresh and tick again.")
    groups = []
    for cid in dict.fromkeys(waiting[str(x)]["sheet"] for x in chosen):
        c, items = bd._sheet_rows(db, u, cid)
        groups.append((c, bd.only(items, set(chosen))))
        audit(db, u["id"], "Downloaded bank payment sheet", "wage_comparison", cid, f"{len(groups[-1][1])} ticked workers")
    if late:
        groups.append(wr.wage_sheet_group(db, u, only=late))
    n = len(chosen) + len(late)
    return bd._write("WAGES - BANK PAYMENT SHEET", f"{n} worker{'' if n == 1 else 's'} to pay", groups, clean(paid_from, 60), "WAGES")[0]


def _split(payees):
    """Ids of wage-sheet workers and of back-dated entries (BP-12), as numbers."""
    chosen, late = [], []
    for value in payees:
        m = re.fullmatch(r"(BP-)?(\d{1,12})", str(value).strip().upper())
        require(m, "Select the payees to mark as paid.")
        (late if m[1] else chosen).append(int(m[2]))
    require(len(set(chosen)) == len(chosen) and len(set(late)) == len(late), "A payee is listed twice.")
    return chosen, late


# ---------------------------------------------------------------------------
# Upload the bank payment sheet back after finance has filled in the UTRs
# ---------------------------------------------------------------------------

def _read_sheet(raw):
    from io import BytesIO
    from openpyxl import load_workbook
    book = load_workbook(BytesIO(raw), data_only=True, read_only=True)
    head, out = None, []
    # The payment tab may not be the first one, or the one open when the file was saved.
    for sheet, row in ((s, r) for s in book.worksheets for r in s.iter_rows(values_only=True)):
        cells = ["" if v is None else v for v in row]
        if head is None:
            require("SHEET ID" not in [str(c).strip().upper() for c in cells],
                    "This is a field supervisor expenses bank sheet. Upload it under Expenses > Pay supervisors.")
            require("ENTRY ID" not in [str(c).strip().upper() for c in cells],
                    "This is a back-dated plates bank sheet. Upload it under Wages > Back-dated plates.")
            if "PAYEE ID" in [str(c).strip().upper() for c in cells]:
                head = [str(c).strip().upper() for c in cells]
            continue
        rec = dict(zip(head, cells))
        if str(rec.get("PAYEE ID", "")).strip().isdigit() or re.fullmatch(r"BP-\d+", str(rec.get("PAYEE ID", "")).strip().upper()):
            out.append(rec)
    require(head, "This is not a FieldLedger bank payment sheet. Download the sheet from the app, fill in the PAID ON column, and upload it.")
    return out


def _date_cell(v):
    from datetime import datetime
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    text = str(v or "").strip()
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", text)
    if m:
        d, mo, y = m.groups()
        y = ("20" + y) if len(y) == 2 else y
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return text


def import_preview(db, u, document, default_paid_on="", default_paid_from="", commit=False):
    """Read UTRs from an uploaded bank payment sheet. Preview first; commit marks the ready rows paid."""
    payer(u)
    doc = allow_doc(db, u, document)
    records = _read_sheet((DATA / "files" / doc["digest"]).read_bytes())
    ready, skipped = [], []
    utr_count = {}
    for r in records:
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if utr:
            utr_count[utr] = utr_count.get(utr, 0) + 1
    import wage_registers as wr
    backdated = []
    for r in [x for x in records if str(x["PAYEE ID"]).strip().upper().startswith("BP-")]:
        row = wr.check_row(db, r, default_paid_on, default_paid_from, id_column="PAYEE ID")
        if row:
            shown = dict(payee=row["ref"], name=f"{row['worker']} (back-dated plates {row['ref']})", utr=row["utr"], amount=row["amount"],
                         paid_on=row["paid_on"], paid_from=row["paid_from"], reason=row["reason"])
            (skipped if row["reason"] else ready).append(shown)
            if not row["reason"]:
                backdated.append(row)
    records = [x for x in records if str(x["PAYEE ID"]).strip().isdigit()]
    for r in records:
        pid = int(str(r["PAYEE ID"]).strip())
        name = str(r.get("WORKING STAFF NAME") or r.get("WORKING STAFF") or f"Payee {pid}")
        utr = re.sub(r"\s", "", str(r.get("UTR / REFERENCE", "") or "")).upper()
        if not utr and not str(r.get("PAID ON") or "").strip():
            continue
        row = dict(payee=pid, name=name, utr=utr, amount="", paid_on="", paid_from="", reason="")
        try:
            y = _payee(db, pid)
            row["amount"] = y["amount"]
            sheet_amount = r.get("AMOUNT")
            if sheet_amount not in (None, "") and Decimal(str(sheet_amount)) != Decimal(y["amount"]):
                raise ValueError(f"Amount on the sheet ({sheet_amount}) differs from the approved amount ({y['amount']}).")
            row["paid_on"] = _paid_on(_date_cell(r.get("PAID ON")) or default_paid_on)
            row["paid_from"] = clean(r.get("PAID FROM (BANK/GPAY)") or default_paid_from, 60)
            _utr(utr)
            require(y["status"] == "Approved", "Wage sheet is not approved.")
            require(y["beneficiary"] and y["account_no"], "No bank details assigned.")
            require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (pid,)).fetchone(), "Already marked paid.")
            _check_payee(db, y, row["paid_on"])
            used = db.execute("SELECT 1 FROM wage_payment WHERE utr<>'' AND utr=? AND reversed IS NULL", (utr,)).fetchone()
            require(not used, f"UTR {utr} is already recorded.")
            ready.append(row)
        except (ValueError, LookupError, ArithmeticError) as e:
            row["reason"] = str(e) or "Not found."
            skipped.append(row)
    if commit:
        require(ready, "No rows are ready to mark paid.")
        groups = {}
        for row in ready:
            if not str(row["payee"]).startswith("BP-"):
                groups.setdefault((row["paid_on"], row["paid_from"]), []).append(row)
        count, total = 0, Decimal(0)
        for row in backdated:
            wr.pay_row(db, u, row)
            count += 1
            total += Decimal(row["amount"])
        for (paid_on, paid_from), group in groups.items():
            r = mark_paid(db, u, dict(paid_on=paid_on, paid_from=paid_from, note=f"Imported from {doc['name']}",
                                      items=[dict(payee=x["payee"], utr=x["utr"]) for x in group]), source="Sheet upload")
            count += r["count"]
            total += Decimal(r["total"])
        return dict(count=count, total=str(total), skipped=skipped)
    return dict(ready=ready, skipped=skipped, total=str(sum((Decimal(x["amount"]) for x in ready), Decimal(0))),
                file=doc["name"], utr_shared=[k for k, v in utr_count.items() if v > 1])
