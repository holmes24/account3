"""Excel files and printed pages for the final approver. The same sheets the office uses, without bank accounts."""
import re
from datetime import date
from decimal import Decimal
from html import escape
from io import BytesIO

from database import require
from review_flow import local_day
from weekly_fooding import inr

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def ddmm(v):
    """A date as the office writes it. A stored time is turned into the Indian date first."""
    return "/".join(reversed(str(local_day(v) if len(str(v)) > 10 else v)[:10].split("-"))) if v else ""


def _cell(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v


def book(title, facts, columns, lines, foot=(), total=None):
    """columns: (heading, width). lines: lists of values, amounts as Decimal. total: one more line, in bold."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\\/*?:\[\]]", " ", title)[:31].strip() or "Sheet"
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    for label, value in facts:
        ws.append([_cell(label), _cell(value)])
    ws.append([])
    ws.append([c[0] for c in columns])
    head, line = ws.max_row, Border(*[Side(style="thin", color="BBBBBB")] * 4)
    for c in ws[head]:
        c.font, c.fill, c.border = Font(bold=True), PatternFill("solid", fgColor="DDEBF7"), line
        c.alignment = Alignment(wrap_text=True, vertical="center")
    top, n = Alignment(wrap_text=True, vertical="top"), head  # counted here: ws.max_row looks through the whole sheet each time
    for values in [*lines, *([total] if total else [])]:
        ws.append([_cell(v) for v in values])
        n += 1
        for i, raw in enumerate(values, 1):
            c = ws.cell(n, i)
            c.border, c.alignment = line, top
            if isinstance(raw, Decimal):
                c.number_format = "#,##0.00" if raw != raw.to_integral_value() else "#,##0"
    if total:
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
    if foot:
        ws.append([])
        for label, value in foot:
            ws.append([_cell(label), _cell(value)])
            ws.cell(ws.max_row, 1).font = Font(bold=True)
    for i, (_, width) in enumerate(columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = ws.cell(head + 1, 1)
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def page(title, facts, columns, lines, foot=(), total=None, checked=(), approved=""):
    """One printable page with places to sign."""
    e = lambda v: escape(str(v if v is not None else ""))
    show = lambda v: f"<td class=n>{e(inr(v))}</td>" if isinstance(v, Decimal) else f"<td class={'n' if isinstance(v, int) else 't'}>{e(v)}</td>"
    head = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in facts if v)
    body = "".join("<tr>" + "".join(show(v) for v in line) + "</tr>" for line in lines)
    last = "<tfoot><tr>" + "".join(show(v) for v in total) + "</tr></tfoot>" if total else ""
    table = f"<table class=lines><thead><tr>{''.join(f'<th>{e(c[0])}</th>' for c in columns)}</tr></thead><tbody>{body}</tbody>{last}</table>" if lines else ""
    end = "<table class=foot>" + "".join(f"<tr><td>{e(k)}</td><td class=n>{e(v)}</td></tr>" for k, v in foot) + "</table>" if foot else ""
    signs = "".join(f"<div>{e(c['stage'])}<br><small>{e(c['on_behalf'] or c['by'])}, {ddmm(c['at'])}</small></div>" for c in checked)
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><title>{e(title)}</title><style>
body{{font-family:Inter,"Segoe UI",Arial,sans-serif;color:#111;margin:24px;font-size:12px}} h1{{font-size:17px;margin:0 0 10px}}
table{{border-collapse:collapse}} th,td{{border:1px solid #888;padding:4px 7px;vertical-align:top;text-align:left}} th{{background:#f1f1f1}}
.hdr{{margin-bottom:12px}} .hdr th{{width:140px}} .lines{{width:100%;margin-bottom:12px;overflow-wrap:anywhere}} .n{{text-align:right;white-space:nowrap}} tfoot td{{font-weight:700;background:#f7f7f7}}
.foot td{{min-width:120px}} .foot tr:last-child td{{font-weight:700}} .sign{{display:flex;gap:24px;margin-top:70px}} .sign div{{flex:1;border-top:1px solid #333;padding-top:4px;text-align:center}}
.bar{{margin-bottom:14px}} .bar button{{padding:8px 14px;font:inherit;cursor:pointer}} @media print{{.bar{{display:none}} body{{margin:8mm}} @page{{size:A4 landscape}}}}
</style></head><body><div class=bar><button onclick="window.print()">Print</button></div><h1>{e(title)}</h1><table class=hdr>{head}</table>{table}{end}
<div class=sign>{signs}<div>Authorised signatory{f'<br><small>{e(approved)}</small>' if approved else ''}</div></div></body></html>"""


def _period(x):
    a, b = ddmm(x.get("period_from")), ddmm(x.get("period_to"))
    return a if a == b or not b else f"{a} to {b}"


D = lambda v: Decimal(str(v or 0))


def list_book(found, words):
    """The list on the screen, every page of it, with the chosen filters written at the top."""
    require(found, "Nothing matches these filters, so there is nothing to download.")
    lines = [[i, x["kind"], x["who"], x["about"], x["place"], x["coordinator"], _period(x), D(x["claimed"]) if x.get("claimed") not in (None, "") else "",
              D(x["amount"]) if x["amount"] != "" else "", x["state"], ddmm(x.get("since")) if x["state"] == "To approve" else "",
              ddmm(x.get("approved_at")), x.get("by") or ""] for i, x in enumerate(found, 1)]
    columns = [("Sr.", 6), ("Kind", 12), ("Sheet", 28), ("About", 22), ("ULB", 26), ("Coordinator", 24), ("Period", 25), ("Claimed", 13), ("To pay / approved", 14),
               ("Status", 16), ("Waiting since", 14), ("Approved on", 14), ("Approved by", 20)]
    total = ["", "", "Total", "", "", "", "", "", sum((D(x["amount"]) for x in found), Decimal(0)), "", "", "", ""]
    return book("Sheets for final approval", words, columns, lines, total=total), f"Final-approval-list-{date.today().isoformat()}.xlsx"


def parts(d):
    """Title, facts, columns, lines, foot and total of one fooding, advance or other sheet."""
    facts = [("Sheet", d["who"]), ("ULB", d.get("ulb") or ""), ("Coordinator", d.get("coordinator") or ""), ("Period", _period(d))]
    if d["columns"] == "fooding":
        cols = [("Sr.", 6), ("Name", 28), ("ULB", 20), ("Coordinator", 22)]
        for m in ("Breakfast", "Lunch", "Dinner"):
            cols += [(m + " days", 10), (m + " rate", 10), (m, 11)]
        cols += [("Week total", 12), ("Last leave", 11), ("Other cut", 11), ("Payable", 12), ("Remark", 40), ("Status", 14)]
        lines = [[i, x["name"], x["ulb"], x["coordinator"], *[v for m in x["meals"] for v in (int(m["days"]), D(m["rate"]), D(m["total"]))],
                  D(x["gross"]), D(x["leave_cut"]), D(x["other_cut"]), D(x["amount"]), x["remark"], x["state"]] for i, x in enumerate(d["items"], 1)]
        add = lambda n: sum((x[n] for x in lines), Decimal(0))
        total = ["", "Total", "", ""] + [v for m in range(3) for v in ("", "", add(6 + m * 3))] + [add(13), add(14), add(15), add(16), "", ""]
        return "Weekly fooding list", facts[3:], cols, lines, (), total
    if d["columns"] == "wages":
        g, who = d["grid"], {x["id"]: x for x in d["items"]}
        names = lambda ids: "; ".join(f"{who[i]['name']} {inr(who[i]['amount'])}" + (f" (on hold: {who[i]['held']})" if who[i]["held"] else "") for i in ids)
        blank = lambda v: "" if v is None else v
        cols = [(h, 10) for h in ("Team", "H", "S", "L", "D", "M", "Plates", "Paid", "Rate", "Wages", "Workers", "Remark")]
        lines = [[x["label"], *[blank(x["accepted_" + k]) for k in "hsldm"], blank(x["plates"]) if x["basis"] == "Per plate" else "",
                  x["basis"] + (f", {x['days']} days" if x["days"] else ""), inr(x["team_rate"]) if x["team_rate"] else " / ".join(inr(r) for r in x["rates"]),
                  D(x["wage"]), names(x["payees"]), x["remark"] or ""] for x in g["lines"]]
        foot = [(x["label"], ("- " if x["sign"] == "-" else "") + inr(x["amount"])) for x in d["sums"]] + [("To pay", inr(d["amount"]))]
        return "Wage sheet", [tuple(x) for x in g["facts"]] + [("Period", _period(d))], cols, lines, foot, ["Total", "", "", "", "", "", int(g["plates"]) if str(g["plates"] or "").isdigit() else "", "", "", D(g["total"]), "", ""]
    if d["columns"] == "advances":
        facts += [(k, ddmm(v) if k in ("Date of advance", "Work from", "Work to") else v) for k, v in d["facts"] if v] + [("Amount to give", inr(d["amount"]))]
        if d.get("form"):
            f = d["form"]
            last = f["previous"]
            cols = [("Sr.", 6), ("Item or service", 30), ("Particulars / purpose", 50), ("Quantity", 12), ("Approx. value", 14)]
            lines = [[i, x["item"], x["purpose"], x["quantity"], D(x["value"]) if x["value"] else ""] for i, x in enumerate(f["rows"], 1)]
            foot = [("Asked for", inr(f["total"])), ("Amount to give", inr(d["amount"])), ("Last advance", f"{inr(last['amount'])} on {ddmm(last['date'])}" if last else "None recorded"),
                    ("Earlier advances not settled", inr(d["still_owed"]))]
            return "Bank advance request form", facts, cols, lines, foot, None
        cols = [("Earlier advance given on", 24), ("Amount", 14), ("Bills still to come", 18), ("Late", 10)]
        lines = [[ddmm(x["date"]), D(x["amount"]), D(x["left"]), "Late" if x["overdue"] else ""] for x in d["items"]]
        return "Advance request", facts, cols, lines, [("Earlier advances not settled", inr(d["still_owed"])), ("Amount asked for", inr(d["amount"]))], None
    facts += [("About", d["about"])] + [(k, v) for k, v in d["facts"]]
    cols = [("Date", 13), ("What for", 44), ("Amount", 14), ("Remark", 40)]
    lines = [[ddmm(x["date"]), x["description"], D(x["amount"]), x.get("note") or ""] for x in d["items"]]
    foot = [("Claimed", inr(d["claimed"])), ("Taken off", inr(d["less"])), ("To pay", inr(d["amount"]))] if d["amount"] != "" else []
    return d["about"] or d["kind"], facts, cols, lines, foot, None
