"""The two wage sheets in the office's own Excel layout.

* Regular wages: "WAGES / For the period ..." with LIST-2 (other than contractors) and LIST-1 (contractors),
  then the bank payment columns and the voucher narration on the right.
* FE wages: "FE-WEEKLY WAGES", with the bank columns on the right.

Amounts are the approved ones. A cell holds the office's formula only when that formula gives exactly the approved
amount; otherwise it holds the approved amount itself. The answer of every formula is saved in the file too, so the
sheet also shows its figures in Protected View and on a phone, where Excel does not calculate.
"""
import re
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

RED = PatternFill("solid", fgColor="F8CBAD")
MISSING = "BANK DETAILS MISSING"
WHOLE = "#,##0;[Red]#,##0"
SUMS = "#,##0_);(#,##0)"


def _side(name):
    return Side(style=name) if name else None


def _box(left="thin", right="thin", top="thin", bottom="thin"):
    return Border(left=_side(left), right=_side(right), top=_side(top), bottom=_side(bottom))


GRID, MEDIUM = _box(), _box("medium", "medium", "medium", "medium")


def _dec(value):
    return Decimal(str(value or 0))


def _plain(value):
    d = _dec(value)
    return int(d) if d == d.to_integral_value() else float(d)


def _text(value):
    """A number as Excel writes it inside a sentence."""
    d = _dec(value)
    return str(int(d)) if d == d.to_integral_value() else format(d.normalize(), "f")


def _rupee(value):
    return _dec(value).quantize(Decimal(1), rounding=ROUND_HALF_UP)


class _Sheet:
    """Writes cells, and remembers the answer of each formula."""

    def __init__(self, ws, answers):
        self.ws, self.answers = ws, answers.setdefault(ws.title, {})

    def put(self, ref, value, size=12, bold=False, h=None, v="center", wrap=False, border=None, fmt=None, answer=None):
        c = self.ws[ref]
        c.value = value
        if answer is not None:
            self.answers[ref] = answer
        elif isinstance(value, str):
            c.data_type = "s"  # A name or a remark is never a formula.
        c.font = Font(name="Calibri", size=size, bold=bold)
        c.alignment = Alignment(horizontal=h, vertical=v, wrap_text=wrap or None)
        if border:
            c.border = border
        if fmt:
            c.number_format = fmt
        return c

    def value(self, ref):
        return self.answers.get(ref, self.ws[ref].value) or 0

    def total(self, ref, column, first, last, **style):
        cells = [self.value(f"{column}{n}") for n in range(first, last + 1)]
        return self.put(ref, f"=SUM({column}{first}:{column}{last})", answer=_plain(sum(_dec(v) for v in cells if not isinstance(v, str))), **style)

    def merge(self, column, first, last):
        if last > first:
            self.ws.merge_cells(f"{column}{first}:{column}{last}")


def _teams(items):
    """Rows of one team together, in the order given."""
    out = []
    for r in items:
        key = (r["ref"], r.get("line_id"))
        if not out or out[-1][0] != key or "line_id" not in r:
            out.append((key, []))
        out[-1][1].append(r)
    return [rows for _, rows in out]


def _short_period(start, end, year_twice=False):
    (y, m, d), (y2, m2, d2) = start.split("-"), end.split("-")
    first = f"{int(d)}.{int(m)}" + (f".{y[2:]}" if year_twice or y != y2 else "")
    return f"{first} to {int(d2)}.{int(m2)}.{y2[2:]}"


# --- Regular wages ----------------------------------------------------------------------------------------------------

HEADINGS = ["Sr. No.", "Name", "Staff/ Contractor/ Photographer / Supervisor", "ULB ", "No.of Persons", "Scanning (S)", "House Count (H/M)",
            "Street        Count      (ST)", "Liquid       Count  (L)", "Dump Count      (D) ", "Slum Count plates (P)", "CT/PT/U Count",
            "Total Plates       (P)", "Average Per plate(Incl. PG.)", "Plates Amount", "Average per Scanning", "Scanning amount", "Photo-grapher ",
            "Local Supervisor  Wages", "Net Amount", "Remark / Rate Per day ", "Submission Period"]
BANK_HEADINGS = ["DATE", "Payment Dep. on A/c.  ", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "Amount", "Narration", "Work Place", "BANK"]
LISTS = ("LIST-2 OF PLATE WORK (OTHERTHAN CONTRACTORS)", "LIST-1 OF PLATE WORK BY CONTRACTORS", "BACK-DATED PLATES")
WIDTHS = dict(A=9.1, B=45, C=20.4, D=20.6, E=13.4, F=11.3, G=10.4, H=9.1, I=9.1, J=9.1, K=9.1, L=9.1, M=11.1, N=13.1, O=12.3, P=10.1, Q=10.9,
              R=9.1, S=12.3, T=14.9, U=30.9, V=26.7, W=7.6, X=9.1, Y=55.4, Z=27, AA=20, AB=50.1, AC=13, AD=130.4, AE=22.1, AF=11.6, AG=9.1, AH=9.1, AI=30.7)
STAFF = {"Contractor": "Contractor ", "Photographer": "Photographer", "Local supervisor": "Supervisor"}


def _remark(r, team):
    size = len(team) if "line_id" in r else 1
    rate, basis = _text(r["rate"]), r.get("basis", "Per plate")
    if basis == "Per plate":
        same = len({_dec(x["rate"]) for x in team}) == 1
        whole = r.get("team_rate") or (_dec(r["rate"]) * size if same else r["rate"])
        text = f"Plate work @{_text(whole)}/-per plate" if r.get("role") == "Contractor" else f"Plate Work @{_text(whole)}/- per plate"
        if size > 1 and same:
            text += f" ({_text(round(Decimal(100) / size, 1))}% Sharing work)"
    elif basis == "Per day":
        text = f"{_text(r['units'])} days @{rate}/- per day"
    elif basis == "Per FE unit":
        text = f"Scanning @{rate}/-"
    else:
        text = "Fixed amount"
    if "line_id" not in r:
        text = r["team"] + " " + text
    return " ".join(x for x in (text, r.get("remarks"), f"ON HOLD: {r['hold']}" if r.get("hold") else "") if x)


def regular(book, items, start, end, paid_from="", bank=True, note=""):
    """items: approved rows as bank_details._sheet_rows() gives them. Returns the sheet and its formula answers."""
    days = _short_period(start, end)
    if start[:7] == end[:7]:
        days = f"{int(start[8:])}-{int(end[8:])}.{int(end[5:7])}.{end[2:4]}"
    ws = book.create_sheet(f"Wages {days}")
    answers = {}
    s = _Sheet(ws, answers)
    for column, width in WIDTHS.items():
        ws.column_dimensions[column].width = width
    ws.sheet_view.zoomScale = 70
    ws.page_margins.left, ws.page_margins.right, ws.page_margins.top, ws.page_margins.bottom = 0.59, 0.39, 0.59, 0.2
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 0

    def band(row, text, size, line=False):
        for n in range(1, 23):
            ws.cell(row, n).border = _box(None, None, None, "thin") if line else Border()
        s.put(f"A{row}", text, size, True, "center", None, border=_box(None, None, None, "thin") if line else None)
        ws.merge_cells(f"A{row}:V{row}")
        ws.row_dimensions[row].height = {14: 18.75, 16: 21}.get(size, 23.25)

    band(1, "WAGES" + (f"   ({note})" if note else ""), 14)
    band(2, f"For the period {_short_period(start, end, True)} etc.", 16)
    lists = {name: [] for name in LISTS}
    for r in items:
        lists[LISTS[2] if "line_id" not in r else LISTS[1] if r["role"] == "Contractor" else LISTS[0]].append(r)
    row, number, totals = 3, 0, []
    for title, found in lists.items():
        if not found and title == LISTS[2]:
            continue
        contractors = title == LISTS[1]
        band(row, title, 18, True)
        for n in range(1, 23):
            ws.cell(row + 1, n).border = GRID
        ws.row_dimensions[row + 1].height = 21
        s.put(f"G{row + 1}", "Plates", 12, True, "center", border=GRID)
        ws.merge_cells(f"G{row + 1}:N{row + 1}")
        if bank and not totals:
            s.put(f"X{row + 1}", ">> For Bank Payment Purpose : ", 14, True, "left", None)
            s.put(f"AI{row + 1}", ">>For Voucher Purpose :", 14, True, "left", None)
        head = row + 2
        ws.row_dimensions[head].height = 72.75 if contractors else 63.75
        for n, text in enumerate(HEADINGS, 1):
            s.put(f"{get_column_letter(n)}{head}", text, 16 if n in (2, 4, 20) else 12, n != 3, "center", wrap=True, border=GRID)
        if bank:
            for n, text in enumerate(BANK_HEADINGS, 24):
                s.put(f"{get_column_letter(n)}{head}", text, 12 if n == 24 else 13, True, "center", wrap=n > 29, border=GRID)
            s.put(f"AI{head}", "For Vouchers Narration" if totals else "Narration", 13, True, "left")
        first = row = head + 1
        if not found:  # the list stays on the sheet, empty
            for n in range(1, 23):
                ws.cell(row, n).border = GRID
            ws.row_dimensions[row].height = 45
            row += 1
        for team in _teams(found):
            top, last = row, row + len(team) - 1
            for r in team:
                number += 1
                _regular_row(s, r, team, row, top, last, number, start, end, paid_from, bank)
                row += 1
            for column in "CEGHIM" + "".join(c for c in "FJ" if s.value(f"{c}{top}")):
                s.merge(column, top, last)
        size = 14 if contractors else 16
        for column in "ABCDUV":
            ws[f"{column}{row}"].border = _box("thin", "thin", None, "double")
        for column in "EFGHIJKLMOPQRSTN":  # N, the average, needs the totals of O and M
            if column == "P":
                s.put(f"P{row}", None, size, True, border=_box("thin", "thin", None, "double"))
            elif column == "N":
                _average(s, f"N{row}", f"O{row}", f"M{row}", size=size, bold=True, h="center", border=_box("thin", "thin", None, "double"), fmt="#,##0.00_);(#,##0.00)")
            else:
                s.total(f"{column}{row}", column, first, row - 1, size=size, bold=True, h="center", border=_box("thin", "thin", None, "double"), fmt=SUMS)
        ws.row_dimensions[row].height = 30 if contractors else 27
        for n in (1, 2, 3):
            ws.row_dimensions[row + n].height = 21.75
        totals.append((row, first))
        s.put(f"S{row + 2}", "Total :", 12, True, "right", None)
        s.put(f"T{row + 2}", f"=+T{row}", 16, True, "right", None, border=_box(None, None, "thin", "double"), fmt=SUMS, answer=s.value(f"T{row}"))
        row += 4
    add = lambda column: ("=" + "".join(f"+{column}{n}" for n, _ in totals), _plain(sum(_dec(s.value(f"{column}{n}")) for n, _ in totals)))
    row += 1
    for n, (label, formula, answer, fmt) in enumerate([("NET AMOUNT :", *add("T"), SUMS), ("NET PLATES :", *add("M"), SUMS), ("AVERAGE :", None, None, "0.00")]):
        top, bottom = "medium" if n == 0 else None, "medium" if n == 2 else None
        s.put(f"R{row + n}", label, 14, True, border=_box("medium", None, top, bottom))
        ws[f"S{row + n}"].border = _box(None, None, top, bottom)
        style = dict(size=14, bold=True, h="right", border=_box("thin", "medium", top, bottom), fmt=fmt)
        if formula:
            s.put(f"T{row + n}", formula, answer=answer, **style)
        else:
            _average(s, f"T{row + n}", f"T{row}", f"T{row + 1}", **style)
        ws.row_dimensions[row + n].height = 21.75
    for column in "BCE":
        s.put(f"{column}{row + 1}", "Checked by", 16, True, "center")
        s.put(f"{column}{row + 2}", "Account Dept.", 16, True, "center")
    s.put(f"K{row + 1}", "Approved by ", 16, True)
    ws.print_area = f"A1:V{row + 7}"
    row += 9
    s.put(f"D{row}", "Gross :  ", 16, True, "center")
    for column in "EFGHIJKLMOQRST":
        formula, answer = add(column)
        s.put(f"{column}{row}", formula, 14, True, "center", border=_box(None, None, "thin", "double"), fmt=WHOLE, answer=answer)
    _average(s, f"N{row}", f"O{row}", f"M{row}", size=14, bold=True, h="center", border=_box(None, None, "thin", "double"), fmt="0.00")
    if bank:
        firsts, lasts = totals[0][1], totals[-1][0] - 1
        s.total(f"AC{row}", "AC", firsts, lasts, size=12, bold=True, h="center", border=_box(None, None, "thin", "double"), fmt=WHOLE)
        s.put(f"AD{row}", f"=+T{row}-AC{row}", 13, True, "left", None, fmt=WHOLE, answer=_plain(_dec(s.value(f"T{row}")) - _dec(s.value(f"AC{row}"))))
    return ws, answers


def _average(s, ref, amount, plates, **style):
    """Rupees per plate, or an empty cell when there are no plates."""
    count = _dec(s.value(plates))
    s.put(ref, f'=IF({plates}=0,"",{amount}/{plates})', answer=float(_dec(s.value(amount)) / count) if count else "", **style)


def _regular_row(s, r, team, row, top, last, number, start, end, paid_from, bank):
    ws, first = s.ws, row == top
    basis, role = r.get("basis", "Per plate"), r.get("role", "Back-dated")
    plate = basis == "Per plate"
    scanning = role == "Scanning" or basis == "Per FE unit"
    ws.row_dimensions[row].height = 45 if len(r["ulb"]) < 15 else 66
    contractor = role == "Contractor"
    s.put(f"A{row}", number, 14 if contractor else 12, h="center", border=GRID, fmt="0")
    s.put(f"B{row}", r["staff"].upper(), 14 if contractor else 16, True, wrap=len(r["staff"]) > 32, border=GRID, fmt="@")
    s.put(f"D{row}", r["ulb"].upper(), 16, True, "center", wrap=True, border=GRID)
    for column in "CEFGHIJKLM":
        ws[f"{column}{row}"].border = MEDIUM if len(team) > 1 and column in "CEGHIM" else GRID
    if first:
        frame = MEDIUM if len(team) > 1 else GRID
        s.put(f"C{row}", STAFF.get(role) or ("Individual's" if len(team) > 1 else "Individual"), 14 if contractor else 12, h="center", wrap=True, border=frame)
        s.put(f"E{row}", r.get("team_size", 1), 14, h="center", border=frame)
        s.put(f"F{row}", _plain(r["units"]) if scanning else None, 14, h="center", border=GRID)
        house = street = liquid = dump = None
        if plate and not scanning:
            if r.get("counts"):
                h, street, liquid, dump, master = r["counts"]
                house = f"={h}+{master}" if h and master else h or master
                s.put(f"G{row}", house or None, 14, h="center", border=frame, fmt="0", answer=h + master if h and master else None)
            else:
                s.put(f"G{row}", r["plates"], 14, h="center", border=frame, fmt="0")
        for column, count in zip("HIJ", (street, liquid, dump)):
            s.put(f"{column}{row}", count or None, 14, h="center", border=GRID if column == "J" else frame, fmt="0")
        counted = sum(int(_dec(s.value(f"{c}{row}"))) for c in "GHIJ")
        if plate and not scanning:
            s.put(f"M{row}", f"=SUM(G{row}:L{last})", 14, True, "center", border=frame, fmt="0", answer=counted)
    money = dict(size=14, bold=True, h="right", border=GRID, fmt=WHOLE)
    for column in "NOPQRS":
        s.put(f"{column}{row}", None, **money)
    amount, rate = _dec(r["amount"]), _dec(r["rate"])
    column = "O" if plate and not scanning else "Q" if scanning else "R" if role == "Photographer" else "S" if role == "Local supervisor" else ""
    if column:
        counts = f"M{top}" if column == "O" else f"F{top}" if column == "Q" else ""
        by_formula = counts and rate == _dec(_text(rate)) and _rupee(_dec(s.value(counts)) * rate) == amount
        s.put(f"{column}{row}", f"=ROUND({counts}*{_text(rate)},0)" if by_formula else _plain(amount), answer=_plain(amount) if by_formula else None, **money)
        s.put(f"T{row}", f"=+O{row}+R{row}+Q{row}+S{row}", answer=_plain(amount), **money)
    else:
        s.put(f"T{row}", _plain(amount), **money)
    if column == "O":
        _average(s, f"N{row}", f"O{row}", f"M{top}", size=14, bold=True, h="center", border=GRID, fmt="0.00")
        ws[f"N{row}"].font = Font(name="Calibri", size=14, bold=True, underline="single")
    if column == "Q":
        s.put(f"P{row}", _plain(rate), size=14, bold=True, h="center", border=GRID, fmt="0.00")
    remark = _remark(r, team)
    s.put(f"U{row}", remark, 14 if contractor else 12, wrap=True, border=GRID)
    if len(remark) > 75:
        ws.row_dimensions[row].height = max(66, 16 * (len(remark) // 24 + 1))
    s.put(f"V{row}", r["period"], 13, h="center", wrap=True, border=GRID)
    if not bank:
        return
    holder = r["holder"].upper() or MISSING
    other = holder not in (MISSING, r["staff"].upper())
    s.put(f"X{row}", _dots(r["paid_on"]) if r["paid_on"] else None, 11, h="center", border=GRID)
    s.put(f"Y{row}", holder, 14, h="left", border=GRID)
    s.put(f"Z{row}", str(r["account"]), 14, h="center", border=GRID, fmt="@")
    s.put(f"AA{row}", r["ifsc"], 14, h="center", border=GRID)
    s.put(f"AB{row}", r["bank"].upper(), 14, h="center", border=GRID)
    s.put(f"AC{row}", f"=+T{row}", 13, h="center", border=GRID, fmt=WHOLE, answer=_plain(amount))
    if r["missing"]:
        for name in ("Y", "Z", "AA", "AB"):
            ws[f"{name}{row}"].fill = RED
    plates, units = _text(s.value(f"M{top}")), column == "O"
    for_whom = f'IF(OR(B{row}=Y{row},Y{row}="{MISSING}"),"",PROPER(CONCATENATE(" for ",B{row})))'
    s.put(f"AD{row}", f'=CONCATENATE("Wages from ",V{row},' + (f'" (",M{top}," plates), ",' if units else '", ",') + f"U{row},{for_whom})", 13, h="left", wrap=True, border=GRID,
          answer=f"Wages from {r['period']}" + (f" ({plates} plates), " if units else ", ") + remark + (f" for {r['staff']}".title() if other else ""))
    s.put(f"AE{row}", f"=+D{row}", 13, h="center", wrap=True, border=GRID, answer=r["ulb"].upper())
    s.put(f"AF{row}", r["paid_from_actual"] or paid_from or None, 13, h="center", border=GRID)
    for_whom = f'IF(OR(B{row}=Y{row},Y{row}="{MISSING}"),"",CONCATENATE(" for ",B{row}))'
    s.put(f"AI{row}", f'=UPPER(CONCATENATE("Being Wages worked by ",B{row}," for Rs.",T{row},"/- for ",D{row}," ULB from ",V{row},'
          + (f'",",M{top}," ",' if units else '", ",') + f"U{row},{for_whom}))", 14,
          answer=(f"Being Wages worked by {r['staff']} for Rs.{_text(amount)}/- for {r['ulb']} ULB from {r['period']}," + (f"{plates} " if units else " ")
                  + remark + (f" for {r['staff']}" if other else "")).upper())


def _dots(iso):
    y, m, d = iso.split("-")
    return f"{int(d)}.{int(m)}.{y[2:]}"


# --- FE wages ---------------------------------------------------------------------------------------------------------

FE_HEADINGS = ["PC NAME", "REMARK", "WORKING STAFF ", "H&M", "RATE", "S&L", "RATE", "IN A/C.", "PERIOD", "ULB"]
FE_BANK = ["WORKING STAFF NAME ", "BANK HOLDER ACCOUNT ", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "Amount", "Particulars", "Work Place", "Bank/Gpay", "Remark1", "Remark2"]
FE_WIDTHS = dict(A=16.7, B=10, C=48.6, D=7.9, E=7.7, F=7.6, G=7.7, H=14.4, I=25.4, J=28.4, K=9.1, L=34.3, M=34.3, N=18.6, O=13.7, P=30.6, Q=17.1,
                 R=57.1, S=22.1, T=14, U=12.1, V=13.6)


def _adds(*counts):
    """The counts as the office writes them: 68, or =68+50 with its answer."""
    seen = [int(c) for c in counts if c]
    if len(seen) > 1:
        return "=" + "+".join(map(str, seen)), sum(seen)
    return (seen[0] if seen else None), None


def fe_weekly(book, items, start, end, paid_from="", bank=True, note="", remark=""):
    ws = book.create_sheet(f"FE-Working ({_short_period(start, end)})"[:31])
    answers = {}
    s = _Sheet(ws, answers)
    label = remark if remark and remark != "WAGES" else "FE WAGES"
    for column, width in FE_WIDTHS.items():
        ws.column_dimensions[column].width = width
    ws.sheet_view.zoomScale = 85
    ws.freeze_panes = "B4"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "portrait", 9, 1, 0
    ws.page_margins.left = ws.page_margins.right = 0.17
    full = lambda d: f"{int(d[8:])}.{int(d[5:7])}.{d[:4]}"
    for row, text in ((1, "FE-WEEKLY WAGES" + (f"   ({note})" if note else "")), (2, f"{full(start)} TO {full(end)}")):
        for n in range(1, 11):
            ws.cell(row, n).border = GRID
        s.put(f"A{row}", text, 16, True, "center", border=GRID)
        ws.merge_cells(f"A{row}:J{row}")
        ws.row_dimensions[row].height = 21
    for n, text in enumerate(FE_HEADINGS, 1):
        s.put(f"{get_column_letter(n)}3", text, 12 if n == 2 else 14, True, "center", border=GRID)
    if bank:
        for n, text in enumerate(FE_BANK, 12):
            s.put(f"{get_column_letter(n)}3", text, 14, True, "left" if n == 18 else "center", border=GRID)
    ws.row_dimensions[3].height = 18.75
    seen = list(dict.fromkeys(r["pc"].casefold() for r in items))
    items = sorted(items, key=lambda r: seen.index(r["pc"].casefold()))  # each PC's teams together, otherwise as entered
    teams = _teams(items)
    row = 4
    for team in teams:
        row = _fe_team(s, team, row, paid_from, bank, label)
    last, row = row - 1, row + 2
    line = _box(None, None, "thin", "double")
    big = dict(size=16, bold=True)
    s.put(f"C{row}", f"No.of Team : {sum(len(t) > 1 for t in teams)}", h="left", **big)
    for column in "DFH" + ("Q" if bank else ""):
        s.total(f"{column}{row}", column, 4, last, h="right" if column in "HQ" else "center", border=line, fmt="0", **big)
    if bank:
        s.put(f"R{row}", f"=+H{row}-Q{row}", 11, h="left", fmt="0", answer=_plain(_dec(s.value(f"H{row}")) - _dec(s.value(f"Q{row}"))))
    s.put(f"C{row + 1}", f"No.of Others  : {sum(len(t) == 1 for t in teams)}", h="left", **big)
    s.put(f"C{row + 3}", "Total Plates :", h="left", **big)
    s.put(f"H{row + 3}", f"=D{row}+F{row}", h="right", border=GRID, fmt="0", answer=_plain(_dec(s.value(f"D{row}")) + _dec(s.value(f"F{row}"))), **big)
    s.put(f"C{row + 4}", "Average : ", h="left", **big)
    _average(s, f"H{row + 4}", f"H{row}", f"H{row + 3}", h="right", border=GRID, fmt="0.00", **big)
    s.put(f"C{row + 9}", "Checked by", h="center", **big)
    s.put(f"D{row + 9}", "Checked by", h="center", **big)
    s.put(f"I{row + 9}", "Approved by ", h="center", **big)
    s.put(f"C{row + 10}", "Account Dept.", h="center", **big)
    s.put(f"D{row + 10}", "Account Dept.", h="center", **big)
    for n in (row + 9, row + 10):
        ws.merge_cells(f"D{n}:F{n}")
    for n in range(last + 1, row + 12):
        ws.row_dimensions[n].height = 21
    ws.print_area = f"A1:J{row + 11}"
    return ws, answers


def _fe_team(s, team, top, paid_from, bank, label):
    ws, last = s.ws, top + len(team) - 1
    r0 = team[0]
    plate = r0["basis"] == "Per plate"
    same_rate = len({_dec(r["rate"]) for r in team}) == 1
    h, street, liquid, dump, master = r0["counts"]
    hm, hm_answer = _adds(h, master) if plate else (None, None)
    sl, sl_answer = _adds(street, liquid, dump) if plate else (None, None)
    counted = sum(int(c or 0) for c in r0["counts"]) if plate else 0
    big = dict(size=16, h="center", border=GRID)
    for row, r in enumerate(team, top):
        first = row == top
        rate, amount = _dec(r["rate"]), _dec(r["amount"])
        ws.row_dimensions[row].height = 30
        notes = [r.get("remarks") or "", f"Incl. dump {dump}" if plate and dump and first else "", f"ON HOLD: {r['hold']}" if r.get("hold") else ""]
        if not plate:
            notes.insert(0, {"Per day": f"{_text(r['units'])} days @{_text(rate)}", "Per FE unit": f"{_text(r['units'])} units @{_text(rate)}"}.get(r["basis"], "Fixed amount"))
        extra = "  ".join(x for x in notes if x)
        s.put(f"A{row}", r["pc"].upper(), wrap=True, **big)
        s.put(f"B{row}", extra or None, 11 if extra else 16, h="center", wrap=True, border=GRID)
        if len(extra) > 20:
            ws.row_dimensions[row].height = 15 * (len(extra) // 10 + 1)
        s.put(f"C{row}", r["staff"].upper(), 16, h="left", border=GRID)
        s.put(f"D{row}", hm if first else None, answer=hm_answer if first else None, **big)
        s.put(f"F{row}", sl if first else None, answer=sl_answer if first else None, **big)
        for column in "EG":
            s.put(f"{column}{row}", _plain(rate) if plate and (first or not same_rate) else None, **big)
        exact = plate and rate == _dec(_text(rate)) and _rupee(counted * rate) == amount
        if exact and not first and same_rate and s.answers.get(f"H{top}") == _plain(amount):
            formula = f"=+H{row - 1}"
        elif exact:
            formula = f"=ROUND(+(D{top}*E{row})+(F{top}*G{row}),0)"
        else:
            formula = None
        s.put(f"H{row}", formula or _plain(amount), 16, h="right", border=GRID, fmt="0", answer=_plain(amount) if formula else None)
        s.put(f"I{row}", r["period"], **big)
        s.put(f"J{row}", r["ulb"].upper(), **big)
        if not bank:
            continue
        small = dict(size=11, border=GRID)
        holder = r["holder"].upper() or MISSING
        other = holder not in (MISSING, r["staff"].upper())
        s.put(f"L{row}", r["staff"].upper(), **small)
        s.put(f"M{row}", holder, **small)
        s.put(f"N{row}", str(r["account"]), h="center", fmt="@", **small)
        s.put(f"O{row}", r["ifsc"], h="center", **small)
        s.put(f"P{row}", r["bank"].upper(), h="center", **small)
        s.put(f"Q{row}", f"=+H{row}", h="center", fmt="0", answer=_plain(amount), **small)
        if r["missing"]:
            for column in "MNOP":
                ws[f"{column}{row}"].fill = RED
        for_whom = f'IF(OR(L{row}=M{row},M{row}="{MISSING}"),"",CONCATENATE(" FOR ",L{row}))'
        rate_cell = f"E{top}" if same_rate else f"E{row}"
        if plate:
            s.put(f"R{row}", f'=CONCATENATE("FE WAGES FROM ",I{row}," (",(D{top}+F{top}),"@",{rate_cell},")",{for_whom})', h="left",
                  answer=f"FE WAGES FROM {r['period']} ({counted}@{_text(rate)})" + (f" FOR {r['staff'].upper()}" if other else ""), **small)
        else:
            s.put(f"R{row}", f"FE WAGES FROM {r['period']} ({_text(r['units'])}@{_text(rate)})" + (f" FOR {r['staff'].upper()}" if other else ""), h="left", **small)
        s.put(f"S{row}", f"=+J{row}", h="center", answer=r["ulb"].upper(), **small)
        s.put(f"T{row}", (r["paid_from_actual"] or paid_from or "").upper() or None, h="center", **small)
        s.put(f"U{row}", label, h="center", **small)
        s.put(f"V{row}", f"PAID {_dots(r['paid_on'])}" if r["paid"] and r["paid_on"] else None, h="center", **small)
    for column in "DF" + ("EG" if same_rate else ""):
        s.merge(column, top, last)
    return last + 1


# --- Saving -----------------------------------------------------------------------------------------------------------

def report(items, start, end, paid_from="", bank=True, note="", remark="", fe=False):
    """One file with one sheet, like the office's own. Returns (bytes, file name)."""
    from openpyxl import Workbook
    book = Workbook()
    book.remove(book.active)
    if fe:
        ws, answers = fe_weekly(book, items, start, end, paid_from, bank, note, remark)
    else:
        ws, answers = regular(book, items, start, end, paid_from, bank, note)
    name = ("FE-Weekly Wages " if fe else "Wages Sheet ") + _short_period(start, end)
    return save(book, answers), name + (" - not approved" if "NOT APPROVED" in note else "") + ".xlsx"


def save(book, answers):
    """The workbook as bytes, with the answer of each formula written beside it."""
    from xml.sax.saxutils import escape
    out = BytesIO()
    book.save(out)
    if not answers:
        return out.getvalue()
    parts = {f"xl/worksheets/sheet{n}.xml": answers[ws.title] for n, ws in enumerate(book.worksheets, 1) if ws.title in answers}
    done = BytesIO()
    with zipfile.ZipFile(out) as source, zipfile.ZipFile(done, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            raw = source.read(item)
            found = parts.get(item.filename)
            if found:
                def fill(m):
                    answer = found[m["ref"]]
                    kind, value = (' t="str"', escape(answer)) if isinstance(answer, str) else ("", repr(answer))
                    return f'<c r="{m["ref"]}"{m["rest"]}{kind}><f>{m["f"]}</f><v>{value}</v></c>'
                raw = re.sub(r'<c r="(?P<ref>[A-Z]+\d+)"(?P<rest>[^>]*?)><f>(?P<f>.*?)</f><v\s*(?:/>|></v>)</c>', fill, raw.decode("utf8"), flags=re.S).encode("utf8")
            target.writestr(item, raw)
    return done.getvalue()
