"""Saved bank details for wage payees.

A bank-detail record is a reusable beneficiary account. The account holder can differ from the
employee who did the work (a friend's or family member's account), so the record keeps both names:
* ``name``           account holder name exactly as the bank has it (the existing beneficiary name)
* ``employee_name``  the employee as Scanify / FE / the field sheet shows them
* ``relation``       how the account holder relates to the employee
* ``pc_name``        project coordinator name, which can be filled in later

Every worker's account is chosen on the draft, before the sheet is sent for checking; without one the
reason is written. It can still be changed after the comparison is approved. Assigning bank details never changes
an amount, a count or an approval; it is audited. A bank payment sheet lists the approved payees with
their assigned accounts. It is not a payment record: the actual transfer is recorded under Payments.
"""
import re
from decimal import Decimal

from access import no_bank
from accounts import finance, payer
from database import audit, clean, insert, now, one, require, rows

COLUMNS = {
    "employee_name": "TEXT NOT NULL DEFAULT ''",
    "emp_code": "TEXT NOT NULL DEFAULT ''",
    "ulb": "TEXT NOT NULL DEFAULT ''",
    "source": "TEXT NOT NULL DEFAULT ''",
    "relation": "TEXT NOT NULL DEFAULT ''",
    "pc_name": "TEXT NOT NULL DEFAULT ''",
    "phone": "TEXT NOT NULL DEFAULT ''",
    "note": "TEXT NOT NULL DEFAULT ''",
    "created": "TEXT NOT NULL DEFAULT ''",
    "modified": "TEXT NOT NULL DEFAULT ''",
    "archived": "TEXT",
}
SOURCES = ["Scanify", "FE", "Field supervisor"]  # Scanify = house/plate scanning staff; FE = Scanify FE work records
RELATIONS = ["Self", "Family", "Friend", "Contractor", "Other"]
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def migrate(db):
    if "pc_name" not in {r["name"] for r in db.execute("PRAGMA table_info(wage_comparison)")}:
        db.execute("ALTER TABLE wage_comparison ADD COLUMN pc_name TEXT NOT NULL DEFAULT ''")
    have = {r["name"] for r in db.execute("PRAGMA table_info(beneficiary)")}
    for name, kind in COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE beneficiary ADD COLUMN {name} {kind}")
    db.execute("CREATE INDEX IF NOT EXISTS ix_beneficiary_account ON beneficiary(account_no,ifsc)")
    import wage_payments
    wage_payments.migrate(db)


def _account(value):
    text = re.sub(r"[\s-]", "", str(value or ""))
    require(text.isdigit() and 6 <= len(text) <= 20, "Enter the bank account number (6 to 20 digits).")
    return text


def _ifsc(value):
    text = re.sub(r"\s", "", str(value or "")).upper()
    require(IFSC.match(text), "Enter a valid 11-character IFSC code, for example SBIN0001234.")
    return text


def _choice(value, allowed, default, label):
    text = clean(value, 40) or default
    require(text in allowed, f"Choose a valid {label}.")
    return text


def _public(r, full=False):
    r = dict(r)
    number = r.pop("account_no", "") or ""
    r["last_four"] = number[-4:]
    if full:
        r["account_no"] = number
    return r


def listing(db, u, search=""):
    finance(u)
    sql = ("SELECT b.*,(SELECT group_concat(DISTINCT y.name) FROM wage_comparison_payee y WHERE y.beneficiary=b.id) used_for,"
           "(SELECT count(*) FROM wage_comparison_payee y WHERE y.beneficiary=b.id) uses FROM beneficiary b")
    args = []
    if search:
        like = f"%{clean(search, 100)}%"
        sql += " WHERE b.name LIKE ? OR b.employee_name LIKE ? OR b.emp_code LIKE ? OR b.pc_name LIKE ? OR b.ulb LIKE ? OR b.account_no LIKE ?"
        args = [like] * 6
    # Finance users see the full account number: they need it to check and pay.
    return [_public(r, full=True) for r in rows(db, sql + " ORDER BY b.id DESC LIMIT 1000", args)]


def create(db, u, p):
    payer(u)
    holder = clean(p.get("name"), 200)
    require(holder, "Enter the account holder name as the bank shows it.")
    account, ifsc = _account(p.get("account_no")), _ifsc(p.get("ifsc"))
    require(clean(p.get("bank"), 120), "Enter the bank name, for example STATE BANK OF INDIA.")
    dup = db.execute("SELECT id,name,archived FROM beneficiary WHERE account_no=? AND ifsc=?", (account, ifsc)).fetchone()
    require(not dup, (f"This account is already saved as BD-{dup['id']:05d} ({dup['name']})" +
                      (". It is archived: restore it under Wages → Bank details." if dup and dup["archived"] else ". Select it instead.")) if dup else "")
    employee = clean(p.get("employee_name"), 200) or holder
    relation = _choice(p.get("relation"), RELATIONS, "Self" if employee.casefold() == holder.casefold() else "Other", "relation to the employee")
    stamp = now()
    bid = insert(db, "beneficiary", name=holder, bank=clean(p.get("bank"), 120), account_no=account, ifsc=ifsc,
                 employee_name=employee, emp_code=clean(p.get("emp_code"), 60), ulb=clean(p.get("ulb"), 120),
                 source=_choice(p.get("source"), SOURCES, "Scanify", "source"), relation=relation,
                 pc_name=clean(p.get("pc_name"), 200), phone=clean(p.get("phone"), 20), note=clean(p.get("note"), 1000),
                 created=stamp, modified=stamp)
    audit(db, u["id"], "Saved bank details", "beneficiary", bid, f"{employee} → {holder} ({relation}) ····{account[-4:]} {ifsc}")
    return bid


EDITABLE = ("employee_name", "emp_code", "ulb", "relation", "pc_name", "phone", "note", "bank", "source")


def update(db, u, bid, p):
    """Edit saved bank details, including the account holder, account number and IFSC.

    * Not yet used for a claim or payment: corrected in place (audited, old values kept in the log).
    * Already used for a wage claim, payment, mapping or identity: those records keep the old account.
      The corrected account is saved as new bank details, the old one is archived, and every wage
      sheet payee that used the old account moves to the corrected one.
    Returns the id that now holds the details."""
    payer(u)
    old = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    require(not old["archived"], "Restore these bank details before editing them.")
    changes = {}
    if "name" in p:
        holder = clean(p.get("name"), 200)
        require(holder, "Enter the account holder name as the bank shows it.")
        if holder != old["name"]:
            changes["name"] = holder
    if "account_no" in p:
        account = _account(p.get("account_no"))
        if account != (old["account_no"] or ""):
            changes["account_no"] = account
    if "ifsc" in p:
        ifsc = _ifsc(p.get("ifsc"))
        if ifsc != (old["ifsc"] or ""):
            changes["ifsc"] = ifsc
    for key in EDITABLE:
        if key in p:
            value = clean(p.get(key), 1000 if key == "note" else 200)
            if key == "relation":
                value = _choice(value, RELATIONS, "Other", "relation to the employee")
            if key == "source":
                value = _choice(value, SOURCES, "Scanify", "source")
            if key == "bank":
                require(value, "Enter the bank name.")
            if value != (old[key] or ""):
                changes[key] = value
    require(changes, "Nothing changed.")
    if "account_no" in changes or "ifsc" in changes:
        acc, code = changes.get("account_no", old["account_no"]), changes.get("ifsc", old["ifsc"])
        dup = db.execute("SELECT id,name FROM beneficiary WHERE account_no=? AND ifsc=? AND id!=?", (acc, code, bid)).fetchone()
        require(not dup, f"That account is already saved as BD-{dup['id']:05d} ({dup['name']}). Select it instead." if dup else "")
    show = lambda k, v: ("····" + v[-4:]) if k == "account_no" and v else (v or "—")
    detail = "; ".join(f"{k}: {show(k, old[k])} → {show(k, v)}" for k, v in changes.items())
    bank_changed = any(k in changes for k in ("name", "account_no", "ifsc"))
    fixed = [x for x in _links(db, bid) if "payee" not in x]
    if bank_changed and fixed:
        keep = {k: old[k] for k in ("name", "bank", "account_no", "ifsc", *COLUMNS) if k not in ("archived", "created", "modified")}
        keep.update(changes)
        stamp = now()
        new = insert(db, "beneficiary", **keep, created=stamp, modified=stamp)
        db.execute("UPDATE beneficiary SET archived=?,modified=? WHERE id=?", (stamp, stamp, bid))
        moved = db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE beneficiary=?", (new, bid)).rowcount
        moved += db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE beneficiary=?", (new, bid)).rowcount
        moved += db.execute("UPDATE backdated_plates SET beneficiary=? WHERE beneficiary=? AND status IN ('Waiting for approval','Approved')", (new, bid)).rowcount
        audit(db, u["id"], "Archived bank details (replaced)", "beneficiary", bid, f"Replaced by BD-{new:05d}; kept for {', '.join(fixed)}")
        audit(db, u["id"], "Saved corrected bank details", "beneficiary", new, f"Replaces BD-{bid:05d}: {detail}; {moved} wage sheet payee(s) moved")
        return new
    db.execute("UPDATE beneficiary SET " + ",".join(f"{k}=?" for k in changes) + ",modified=? WHERE id=?", (*changes.values(), now(), bid))
    audit(db, u["id"], "Updated bank details", "beneficiary", bid, detail)
    return bid


def assign_payee(db, u, payee_id, p):
    """Attach saved bank details to a payee on a wage comparison, at any status. Amounts are unchanged."""
    payer(u)
    payee = one(db, "SELECT y.*,l.comparison FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE y.id=?", (payee_id,))
    c = one(db, "SELECT id,status FROM wage_comparison WHERE id=?", (payee["comparison"],))
    require(not db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (payee_id,)).fetchone(),
            f"{payee['name']} is already marked paid. Undo the payment before changing bank details.")
    require(c["status"] not in {"Rejected", "Revised"}, "This comparison is closed. Assign bank details on its current version.")
    bid = p.get("beneficiary") or None
    if bid:
        b = one(db, "SELECT id,name,account_no,ifsc,archived FROM beneficiary WHERE id=?", (bid,))
        require(not b["archived"] or str(bid) == str(payee["beneficiary"]), "These bank details are archived. Restore them first.")
        require(b["account_no"] and b["ifsc"], "These bank details have no account number or IFSC. Save complete bank details.")
        detail = f"{payee['name']} → BD-{b['id']:05d} {b['name']} ····{(b['account_no'] or '')[-4:]}"
    else:
        require(payee["beneficiary"], "No bank details are assigned.")
        detail = f"{payee['name']}: bank details removed"
    db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE id=?", (bid, payee_id))
    if payee["claim"] and bid:
        db.execute("UPDATE claim SET beneficiary=? WHERE id=? AND beneficiary IS NULL", (bid, payee["claim"]))
    audit(db, u["id"], "Assigned bank details", "wage_comparison", c["id"], detail)
    return payee_id


GOOD = "b.archived IS NULL AND b.account_no!='' AND b.ifsc!=''"


def usual_for_supervisor(db, s):
    """The account on this supervisor's latest other sheet, offered as a button. Nothing is offered when that sheet had
    no account, or when either sheet carries another person's name."""
    r = db.execute("SELECT e.beneficiary,e.name,m.name master FROM fs_expense_sheet e JOIN fs_supervisor m ON m.id=e.supervisor WHERE e.supervisor=? AND e.id!=? "
                   "AND coalesce(e.status,'Draft')!='Rejected' AND (e.beneficiary IS NOT NULL OR coalesce(e.status,'Draft')!='Draft') ORDER BY e.period_end DESC,e.id DESC LIMIT 1",
                   (s["supervisor"], s["id"])).fetchone()
    same = lambda a, b: clean(a, 200).casefold() == clean(b, 200).casefold()
    if not r or not r["beneficiary"] or not same(r["name"], r["master"]) or not same(s["name"], r["master"]):
        return None
    b = db.execute(f"SELECT b.id,b.name,b.bank,b.account_no,b.ifsc FROM beneficiary b WHERE b.id=? AND {GOOD}", (r["beneficiary"],)).fetchone()
    return dict(b) if b else None


def _last_accounts(db, cid):
    """(payee, account) for the workers without an account whose account on their latest sheet of the same ULB and wage type is certain.
    A worker linked to a person is matched by that person. Others need the same name and no clash of Scanify ID; two possible accounts give none."""
    from wage_comparisons import _same_name
    c = one(db, "SELECT ulb,app_id,wage_type FROM wage_comparison WHERE id=?", (cid,))
    here = rows(db, "SELECT y.id,y.name,y.person,y.beneficiary,y.claim,l.qr_emp_id code FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE l.comparison=?", (cid,))
    seen = {}  # key -> {sheet: its rows}, oldest sheet first
    for r in rows(db, """SELECT c.id sheet,c.status,y.name,y.person,y.beneficiary,l.qr_emp_id code,c.ulb,c.app_id FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line
            JOIN wage_comparison c ON c.id=l.comparison WHERE c.id!=? AND c.wage_type=? AND c.status NOT IN ('Rejected','Revised') ORDER BY c.period_to,c.id""", (cid, c["wage_type"])):
        if _same_name(r["ulb"]) == _same_name(c["ulb"]) or (c["app_id"] and r["app_id"] == c["app_id"]):
            for key in [("name", _same_name(r["name"]))] + ([("person", r["person"])] if r["person"] else []):
                seen.setdefault(key, {}).setdefault(r["sheet"], []).append(r)

    def last(key):  # a draft on which nobody chose this worker's account yet says nothing
        return next((x for x in reversed(list(seen.get(key, {}).values())) if x[0]["status"] != "Draft" or any(r["beneficiary"] for r in x)), [])
    found = []
    for y in here:
        if y["beneficiary"] or y["claim"]:
            continue
        name = _same_name(y["name"])
        before = last(("person", y["person"]) if y["person"] else ("name", name))
        if not y["person"]:
            twice = sum(_same_name(x["name"]) == name for x in here) > 1
            before = [r for r in before if (r["code"] and r["code"] == y["code"]) or (not twice and not (r["code"] and y["code"]))]
        accounts = {r["beneficiary"] for r in before}
        b = db.execute(f"SELECT b.id,b.name,b.account_no FROM beneficiary b WHERE b.id=? AND {GOOD}", (next(iter(accounts)),)).fetchone() if len(accounts) == 1 and None not in accounts else None
        if b:
            found.append((y, b))
    return found


def use_last_accounts(db, u, cid):
    """The button "Use last time's accounts" on a wage sheet: fills only the workers who have none, and lists each one in the history."""
    payer(u)
    require(one(db, "SELECT status FROM wage_comparison WHERE id=?", (cid,))["status"] not in {"Rejected", "Revised"}, "This sheet is closed.")
    done = []
    for y, b in _last_accounts(db, cid):
        if db.execute("SELECT 1 FROM wage_payment WHERE payee=? AND reversed IS NULL", (y["id"],)).fetchone():
            continue
        db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE id=?", (b["id"], y["id"]))
        done.append(f"{y['name']} \u2192 {b['name']} \u00b7\u00b7\u00b7\u00b7{b['account_no'][-4:]}")
    require(done, "No account from an earlier sheet can be used. Choose each account below.")
    audit(db, u["id"], "Assigned bank details", "wage_comparison", cid, "Same account as last time: " + ", ".join(done))
    return dict(filled=len(done), missing=without_account(db, cid))


def without_account(db, cid):
    """Workers on a wage sheet who are to be paid and have no usable bank account yet."""
    return [r["name"] for r in rows(db, f"SELECT y.name,y.amount FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line LEFT JOIN beneficiary b ON b.id=y.beneficiary AND {GOOD} "
                                        "WHERE l.comparison=? AND y.claim IS NULL AND coalesce(y.hold_note,'')='' AND b.id IS NULL ORDER BY l.position,y.position", (cid,))
            if Decimal(str(r["amount"] or 0)) > 0]


def need_accounts(missing, p):
    """Bank accounts are added before a sheet is sent for checking. Without one, the reason goes into the sheet's history."""
    why = clean(p.get("bank_note"), 300)
    if not missing:
        return ""
    names = ", ".join(missing[:4]) + (f" and {len(missing) - 4} more" if len(missing) > 4 else "")
    require(len(why) >= 3, f"Add the bank account first: {names}. If there is none, write why (for example: paid in cash).")
    return f"No bank account for {names}: {why}"


def suggestions(db, u, name="", code=""):
    """Saved bank details most likely to belong to this payee: same employee code, same employee
    name, or used for the same payee name before."""
    finance(u)
    key = clean(name, 200).casefold()
    code = clean(code, 60)
    found = rows(db, "SELECT DISTINCT b.* FROM beneficiary b LEFT JOIN wage_comparison_payee y ON y.beneficiary=b.id "
                     "WHERE b.archived IS NULL AND ((?!='' AND b.emp_code=?) OR (?!='' AND (lower(b.employee_name)=? OR lower(b.name)=? OR lower(y.name)=?))) ORDER BY b.id DESC",
                 (code, code, key, key, key, key))
    return [_public(r) for r in found]


def payees(db, u, cid):
    finance(u)
    found = rows(db, "SELECT y.id,y.name,y.amount,y.beneficiary,b.archived bank_archived,y.claim,y.hold_note,y.hold_by,l.label,l.position,l.book_ref,l.qr_emp_id,l.scanify_name,"
                    "b.name holder,b.bank,b.account_no,b.ifsc,b.employee_name,b.relation,b.pc_name,"
                    "w.id payment,w.paid_on,w.utr,w.paid_from,w.holder paid_holder,w.account_no paid_account "
                    "FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line LEFT JOIN beneficiary b ON b.id=y.beneficiary "
                    "LEFT JOIN wage_payment w ON w.payee=y.id AND w.reversed IS NULL "
                    "WHERE l.comparison=? ORDER BY l.position,y.position", (cid,))
    if no_bank(u):  # they check the wages; the accounts belong to those who pay
        for x in found:
            x.update({k: None for k in ("beneficiary", "holder", "bank", "account_no", "ifsc", "relation", "utr", "paid_from", "paid_holder", "paid_account")})
    return found


def _short(d):
    y, m, dd = d.split("-")
    return f"{int(dd)}.{int(m)}.{y[2:]}"


def _num(v):
    from decimal import Decimal
    d = Decimal(str(v))
    return int(d) if d == d.to_integral_value() else float(d)


def set_pc_name(db, u, cid, p):
    """PC name belongs to the wage sheet (team / ULB). It can be filled in at any time, even after approval."""
    finance(u)
    c = one(db, "SELECT id,pc_name FROM wage_comparison WHERE id=?", (cid,))
    name = clean(p.get("pc_name"), 200)
    require(name != (c["pc_name"] or ""), "Nothing changed.")
    db.execute("UPDATE wage_comparison SET pc_name=? WHERE id=?", (name, cid))
    audit(db, u["id"], "Set PC name", "wage_comparison", cid, f"{c['pc_name'] or '-'} -> {name or '-'}")
    return cid


def _sheet_rows(db, u, cid, remark="", everyone=False):
    """One row per payee: work details and bank details side by side, as finance pays from them.
    everyone: also those on hold or paid through wage claims, for the wage sheet itself."""
    from decimal import Decimal
    import wage_comparisons as wc
    c = wc.get(db, u, cid)
    banks = {x["id"]: x for x in payees(db, u, cid)}
    fe = c["wage_type"] == "FE wages"
    period = f"{_short(c['period_from'])} to {_short(c['period_to'])}"
    label = (remark or c["wage_type"]).upper()
    out = []
    for line in c["lines"]:
        hm = sl = dd = None
        plate_line = not fe and line["basis"] == "Per plate"
        if plate_line:
            val = lambda *k: sum(line[f"accepted_{x}"] or 0 for x in k)
            hm, sl, dd = val("h", "m"), val("s", "l"), val("d")
        units = line["days"] if line["basis"] in ("Per day", "Per FE unit") else line["accepted_total"]
        qty = _num(units) if units not in (None, "") else ""
        # A held worker is not on the bank sheet.
        direct = [y for y in line["payees"] if everyone or not y["claim"] and not y["hold_note"]]
        for i, y in enumerate(direct):
            b = banks[y["id"]]
            paid = bool(b["payment"])
            holder = (b["paid_holder"] if paid else b["holder"]) or ""
            for_whom = "" if not holder or holder.casefold() == y["name"].casefold() else f" FOR {y['name'].upper()}"
            rate = _num(y["rate"])
            if line["team_rate"] and qty:  # a team wage is saved as each worker's share in rupees: show the rate per plate
                share = Decimal(line["team_rate"]) / len(line["payees"])
                if abs(share * Decimal(str(qty)) - Decimal(y["amount"])) > Decimal("0.51"):
                    share = Decimal(y["amount"]) / Decimal(str(qty))
                rate = _num(round(share, 2))
            out.append(dict(
                ref=f"WC-{cid:05d}", pc=c.get("pc_name") or b["pc_name"] or "", team=line["label"], first=i == 0,
                staff=y["name"], hm=hm if i == 0 else None, sl=sl if i == 0 else None, d=dd if i == 0 else None,
                units=qty, rate=rate, amount=_num(y["amount"]), period=period, ulb=c["ulb"],
                holder=holder, account=(b["paid_account"] if paid else b["account_no"]) or "", ifsc=b["ifsc"] or "", bank=b["bank"] or "",
                payee=y["id"], paid=paid, utr=b["utr"] or "", paid_on=b["paid_on"] or "", paid_from_actual=b["paid_from"] or "",
                relation=b["relation"] or "", missing=not b["beneficiary"],
                particulars=f"{label} FROM {period} ({qty}@{rate}){for_whom}",
                plates=(line["accepted_total"] or 0) if (i == 0 and plate_line) else 0,
                team_rate=line.get("team_rate"), line_id=line["id"], role=line["role"], basis=line["basis"], remarks=line.get("remarks"),
                counts=[line.get("accepted_" + k) for k in ("h", "s", "l", "d", "m")],
                team_size=len(line["payees"]), wage_type=c["wage_type"], hold=y["hold_note"]))
    return c, out


HEAD = ["Sr. No", "PC NAME", "WORKING STAFF", "TEAM / WORKER (sheet)", "H&M", "S&L", "D", "PLATES / UNITS", "RATE", "IN A/C", "PERIOD", "ULB", "",
        "WORKING STAFF NAME", "BANK HOLDER NAME", "RELATION", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "AMOUNT", "PARTICULARS", "WORK PLACE",
        "PAID FROM (BANK/GPAY)", "REMARK", "WAGE SHEET", "PAID ON", "PAYMENT STATUS", "PAYEE ID", "MERGED NARRATION"]
WORK_COLUMNS = 12


def merged(*parts):
    """One narration line for the bank upload: particulars, work place, sheet and remark joined, in capitals."""
    return " - ".join(" ".join(str(p).split()) for p in parts if p and str(p).strip()).upper()


def only(items, keep):
    """The chosen rows of one wage sheet. The first row kept of each team carries the team's plate counts."""
    out, seen, counts = [], set(), {}
    for r in items:
        if r["first"]:
            counts[r["line_id"]] = {k: r[k] for k in ("hm", "sl", "d", "plates")}
    for r in items:
        if r["payee"] in keep:
            first = r["line_id"] not in seen
            seen.add(r["line_id"])
            out.append(dict(r, first=first, **(counts[r["line_id"]] if first else dict(hm=None, sl=None, d=None, plates=0))))
    return out


def _write(title, subtitle, groups, paid_from, remark, note=""):
    """groups: list of (comparison, rows). Work details sit left, bank details right, one row per payee."""
    from decimal import Decimal
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    safe = lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
    book = Workbook()
    sheet = book.active
    sheet.title = "Bank payments"
    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.append([subtitle])
    sheet.append([note or "Work details on the left, bank details on the right. "
                  "After paying, tick these workers in Wages > Pay wages and press Mark paid."])
    sheet.append([])
    sheet.append(HEAD)
    top = sheet.max_row
    work_fill, bank_fill = PatternFill("solid", fgColor="E2EFDA"), PatternFill("solid", fgColor="DDEBF7")
    red = PatternFill("solid", fgColor="F8CBAD")
    for i, cell in enumerate(sheet[top], 1):
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        if HEAD[i - 1]:
            cell.fill = work_fill if i <= WORK_COLUMNS else bank_fill
    thin = Side(style="thin", color="BFBFBF")
    total, plates, teams, others, missing, n = Decimal(0), 0, 0, 0, 0, 0
    approvers = set()
    for c, items in groups:
        if c.get("approved_name"):
            approvers.add(c["approved_name"])
        for r in items:
            n += 1
            if r["first"]:
                teams, others = (teams + 1, others) if r["team_size"] > 1 else (teams, others + 1)
            plates += r["plates"]
            total += Decimal(str(r["amount"]))
            missing += 1 if r["missing"] else 0
            sheet.append([n, safe(r["pc"]), safe(r["staff"]), safe(r["team"]) if r["first"] else "", r["hm"], r["sl"], r["d"] or None,
                          r["units"] if r["first"] else None, r["rate"], r["amount"], r["period"], safe(r["ulb"]), "",
                          safe(r["staff"]), safe(r["holder"]) if not r["missing"] else "BANK DETAILS MISSING", r["relation"],
                          r["account"], r["ifsc"], safe(r["bank"]), r["amount"], safe(r["particulars"]), safe(r["ulb"]),
                          safe(r["paid_from_actual"] or paid_from), safe(remark or ""), r["ref"],
                          _short(r["paid_on"]) if r["paid_on"] else "", "PAID" if r["paid"] else "UNPAID", r["payee"], safe(merged(r["particulars"], r["ulb"], r["ref"], remark))])
            row = sheet.max_row
            sheet.cell(row, 17).number_format = "@"
            for col in range(1, len(HEAD) + 1):
                if HEAD[col - 1]:
                    sheet.cell(row, col).border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if r["missing"] or not r["bank"]:
                for col in (15, 17, 18, 19):
                    sheet.cell(row, col).fill = red
    amount = _num(total)
    sheet.append([])
    sheet.append(["", "", f"No. of teams: {teams}", "", "", "", "", "", "TOTAL", amount] + [""] * 9 + ["TOTAL", amount])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    sheet.append(["", "", f"No. of others: {others}"])
    sheet.append(["", "", f"Total plates: {plates}"])
    sheet.append(["", "", "Average per plate: " + (f"{(total / plates):.2f}" if plates else "-")])
    sheet.append(["", "", f"Payees: {n}" + (f" ({missing} missing bank details)" if missing else "")])
    sheet.append([])
    sheet.append(["", "", "Checked by: Account Dept.", "", "", "", "", "", "", "Approved by: " + ", ".join(sorted(approvers))])
    widths = [6, 16, 26, 26, 7, 7, 5, 10, 7, 10, 18, 20, 2, 26, 26, 10, 20, 13, 26, 10, 46, 20, 14, 14, 11, 11, 12, 9, 70]
    for i, w in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    sheet.freeze_panes = sheet.cell(top + 1, 4)
    out = BytesIO()
    book.save(out)
    return out.getvalue(), total, n


def bank_sheet(db, u, cid, paid_from="", remark=""):
    """Bank payment sheet for one approved wage sheet. Not a payment record."""
    payer(u)
    status = one(db, "SELECT status FROM wage_comparison WHERE id=?", (cid,))["status"]
    require(status == "Approved", "Approve the comparison before preparing its bank payment sheet.")
    c, items = _sheet_rows(db, u, cid, remark)
    require(items, "Nobody on this sheet can be paid now: they are on hold, or paid through wage claims.")
    missing = [x["staff"] for x in items if x["missing"]]
    require(not missing, "Add bank details for: " + ", ".join(missing[:10]) + (" ..." if len(missing) > 10 else ""))
    raw, total, n = _write(f"{c['wage_type'].upper()} - BANK PAYMENT SHEET",
                           f"{c['ulb']} - {items[0]['period'] if items else ''} - WC-{cid:05d}",
                           [(c, items)], clean(paid_from, 60), clean(remark, 60) or c["wage_type"].upper())
    audit(db, u["id"], "Downloaded bank payment sheet", "wage_comparison", cid, f"{n} payees - Rs.{total}")
    return raw


def period_sheet(db, u, start, end, wage_type="", paid_from="", remark="", unpaid_only=True, report=""):
    """One bank payment sheet for every approved wage sheet whose work period lies within start..end.
    report "regular" or "fe": the wage report in the office's own one-sheet format instead, as (bytes, file name).
    Payees still missing bank details are listed and highlighted, so nothing is silently left out."""
    from database import day
    payer(u)
    start, end = day(start), day(end)
    require(start <= end, "Check the dates.")
    sql = "SELECT id FROM wage_comparison WHERE status='Approved' AND period_from>=? AND period_to<=?"
    args = [start, end]
    if wage_type:
        sql += " AND wage_type=?"
        args.append(clean(wage_type, 40))
    if report:
        sql += " AND wage_type" + ("=" if report == "fe" else "!=") + "'FE wages'"
    ids = [r["id"] for r in rows(db, sql + " ORDER BY ulb,id", args)]
    import wage_registers as wr
    extra = wr.wage_sheet_group(db, u, start, end, unpaid_only) if wage_type in ("", "Regular wages") and report != "fe" else None
    require(ids or extra, f"No approved {dict(fe='FE ', regular='regular ').get(report, '')}wage sheets have a work period inside these dates.")
    groups = [_sheet_rows(db, u, i, remark) for i in ids]
    groups = [g for g in groups if g[1]]
    require(groups or extra, "Use the linked wage claims for payment.")
    if unpaid_only:
        groups = [(c, [r for r in items if not r["paid"]]) for c, items in groups]
        groups = [g for g in groups if g[1]]
        require(groups or extra, "Every payee in these approved wage sheets is already marked paid.")
    groups.sort(key=lambda g: (((g[1][0]["pc"] if g[1] else "") or "~").casefold(), g[0]["ulb"]))
    if extra:
        groups.append(extra)
    if report:
        import wage_format
        for i in ids:
            audit(db, u["id"], "Downloaded wage report", "wage_comparison", i, f"{start}..{end}")
        return wage_format.report([r for _, items in groups for r in items], start, end, clean(paid_from, 60), remark=clean(remark, 60).upper(), fe=report == "fe")
    raw, total, n = _write(f"{(wage_type or 'Wages').upper()} - BANK PAYMENT SHEET",
                           f"{_short(start)} to {_short(end)} - {len(ids)} approved wage sheet(s)" + (f" + {len(extra[1])} back-dated plates entr{'y' if len(extra[1]) == 1 else 'ies'}" if extra else ""), groups,
                           clean(paid_from, 60), clean(remark, 60) or (wage_type or "WAGES").upper())
    for i in ids:
        audit(db, u["id"], "Downloaded bank payment sheet", "wage_comparison", i, f"Combined sheet {start}..{end}")
    return raw


def employees(db, u, source="", ulb="", search="", limit=60):
    """Known employees to pick from instead of typing: Scanify employee list, FE work records and
    payees on wage sheets. Each comes with its code and ULB so the form fills itself."""
    finance(u)
    source = clean(source, 40)
    ulb_key = clean(ulb, 120).casefold()
    q = clean(search, 100).casefold()
    out, seen = [], set()

    def add(name, code, place, kind):
        name = clean(name, 200)
        code = str(code or "")
        if code.startswith("["):  # FE rows keep [emp_code, emp_type]
            try:
                code = str((__import__("json").loads(code) or [""])[0] or "")
            except ValueError:
                pass
        if not name:
            return
        if ulb_key and ulb_key not in (place or "").casefold():
            return
        if q and q not in name.casefold() and q not in str(code or "").casefold():
            return
        key = (name.casefold(), str(code or ""), (place or "").casefold(), kind)
        if key not in seen:
            seen.add(key)
            out.append(dict(name=name, code=str(code or ""), ulb=place or "", source=kind))

    if source in ("", "Scanify", "FE"):
        from scanify import worker_type
        workers = rows(db, "SELECT e.name,e.qr_emp_id code,coalesce(nullif(u.local_ulb,''),u.name,e.app_id) ulb FROM scanify_employee e "
                           "LEFT JOIN scanify_ulb u ON u.app_id=e.app_id WHERE e.missing_since IS NULL "
                           "UNION SELECT p.emp_name,p.qr_emp_id,coalesce(nullif(u.local_ulb,''),u.name,s.app_id) FROM scanify_property_count p "
                           "JOIN scanify_snapshot s ON s.id=p.snapshot LEFT JOIN scanify_ulb u ON u.app_id=s.app_id WHERE s.status='Current'")
        for r in workers:
            kind = "FE" if worker_type(r["name"]) == "FE" else "Scanify"
            if source in ("", kind):
                add(r["name"], r["code"], r["ulb"], kind)
    if source in ("", "Field supervisor"):
        for r in rows(db, "SELECT name,code,ulb FROM fs_supervisor WHERE archived IS NULL ORDER BY name COLLATE NOCASE"):
            add(r["name"], r["code"], r["ulb"], "Field supervisor")
    # Payees on earlier wage sheets: FE sheets count as FE, regular sheets as Scanify.
    for r in rows(db, "SELECT DISTINCT y.name,coalesce(nullif(l.book_ref,''),l.qr_emp_id,'') code,c.ulb,c.wage_type FROM wage_comparison_payee y "
                      "JOIN wage_comparison_line l ON l.id=y.line JOIN wage_comparison c ON c.id=l.comparison ORDER BY y.name COLLATE NOCASE"):
        kind = "FE" if r["wage_type"] == "FE wages" else "Scanify"
        if source in ("", kind):
            add(r["name"], r["code"], r["ulb"], kind)
    saved = rows(db, "SELECT lower(employee_name) n,emp_code FROM beneficiary WHERE archived IS NULL")
    names = {s["n"] for s in saved}
    codes = {s["emp_code"] for s in saved if s["emp_code"]}
    for e in out:
        e["has_bank"] = bool(e["name"].casefold() in names or (e["code"] and e["code"] in codes))
    out.sort(key=lambda e: (not (q and e["name"].casefold().startswith(q)), e["name"].casefold()))
    return out[:limit]


def ulbs(db, u):
    finance(u)
    found = rows(db, "SELECT DISTINCT name FROM (SELECT coalesce(nullif(local_ulb,''),name) name FROM scanify_ulb WHERE relevant=1 "
                     "UNION SELECT ulb_name FROM scanify_fe_work UNION SELECT ulb FROM wage_comparison UNION SELECT ulb FROM beneficiary WHERE ulb!='') "
                     "WHERE name IS NOT NULL AND name!='' ORDER BY name COLLATE NOCASE")
    return [r["name"] for r in found]


def _links(db, bid):
    checks = [("wage sheet payee", "SELECT count(*) FROM wage_comparison_payee WHERE beneficiary=?"),
              ("wage claim", "SELECT count(*) FROM claim WHERE beneficiary=?"),
              ("payment", "SELECT count(*) FROM payment WHERE beneficiary=?"),
              ("verified mapping", "SELECT count(*) FROM mapping WHERE beneficiary=?"),
              ("Scanify identity", "SELECT count(*) FROM scanify_identity WHERE beneficiary=?"),
              ("supervisor expense payee", "SELECT count(*) FROM fs_expense_sheet WHERE beneficiary=?"),
              ("supervisor expense payment", "SELECT count(*) FROM fs_payment WHERE beneficiary=?"),
              ("back-dated plates payee", "SELECT count(*) FROM backdated_plates WHERE beneficiary=?")]
    return [f"{n} {label}{'s' if n > 1 else ''}" for label, sql in checks for n in [db.execute(sql, (bid,)).fetchone()[0]] if n]


def remove(db, u, bid):
    """Delete unused bank details. Details already used on a wage sheet, claim or payment are archived
    instead: hidden from the pickers, but kept so earlier sheets still show the account they used."""
    payer(u)
    b = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    links = _links(db, bid)
    label = f"{b['name']} ····{(b['account_no'] or '')[-4:]} {b['ifsc'] or ''}"
    if links:
        require(not b["archived"], "These bank details are already archived.")
        db.execute("UPDATE beneficiary SET archived=?,modified=? WHERE id=?", (now(), now(), bid))
        audit(db, u["id"], "Archived bank details", "beneficiary", bid, f"{label}; kept because used on {', '.join(links)}")
        return dict(deleted=False, archived=True, used_on=links)
    db.execute("DELETE FROM beneficiary WHERE id=?", (bid,))
    audit(db, u["id"], "Deleted bank details", "beneficiary", bid, label)
    return dict(deleted=True, archived=False, used_on=[])


def restore(db, u, bid):
    payer(u)
    b = one(db, "SELECT * FROM beneficiary WHERE id=?", (bid,))
    require(b["archived"], "These bank details are not archived.")
    db.execute("UPDATE beneficiary SET archived=NULL,modified=? WHERE id=?", (now(), bid))
    audit(db, u["id"], "Restored bank details", "beneficiary", bid, b["name"])
    return bid
