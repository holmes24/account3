"""What a project coordinator can see: the expense and wage sheets of their own field supervisors, to read only.

The office endpoints stay closed to coordinators. These check first that the sheet or the bill belongs to one of the
coordinator's supervisors, and leave out bank account numbers. Checking itself goes through review_flow."""

from database import one, require, rows

OFFICE_ONLY = ("bank account", "payment", "merged")  # history events whose detail names an account holder or another supervisor
READ_AS = "Auditor"  # reads everything, changes nothing, and sees only the last four digits of an account


def coordinator(u):
    require(u["role"] == "PCS", "This page is for a project coordinator's login.")


def supervisors(db, u):
    return {r["id"] for r in rows(db, "SELECT s.id FROM fs_supervisor s JOIN fs_pc c ON c.id=s.pc WHERE c.person=?", (u["id"],))}


def own_sheet(db, u, sheet_id):
    coordinator(u)
    require(one(db, "SELECT supervisor FROM fs_expense_sheet WHERE id=?", (int(sheet_id),))["supervisor"] in supervisors(db, u),
            "This sheet belongs to another coordinator.")
    return dict(u, role=READ_AS)


def expenses(db, u, summary=False):
    import review_flow as rf
    import supervisor_expenses as se
    coordinator(u)
    mine = supervisors(db, u)
    found = se.listing(db, dict(u, role=READ_AS), supervisors=mine, summary=summary)
    turns = {t["id"]: t for t in rf.waiting(db, u) if t["entity"] == rf.EXPENSE}
    for x in found:
        t = turns.get(x["id"]) or {}
        x.update(stage=t.get("stage") or "", mine=bool(t.get("mine")), working_days=t.get("working_days"), late=bool(t.get("late")))
    return dict(items=sorted(found, key=lambda x: (not x["mine"], x["period_start"]), reverse=False), categories=se.CATEGORIES, form_heads=[],
                supervisors=len(mine))


def expense(db, u, sheet_id):
    import supervisor_expenses as se
    s = se.detail(db, own_sheet(db, u, sheet_id), sheet_id)
    last4 = lambda x: dict(x, account_no=str(x.get("account_no") or "")[-4:], ifsc="") if x else x
    s["pay"].update(bank=last4(s["pay"]["bank"]), payments=[last4(x) for x in s["pay"]["payments"]], used_before=[], last_bank=None)
    s.pop("beneficiary", None)
    # History keeps who did what and when. Account holders and another supervisor's code stay with the office.
    for h in s["history"]:
        if any(w in h["event"].lower() for w in OFFICE_ONLY):
            h["detail"] = ""
    # The other sheet in a shared-trip warning can belong to another coordinator's team.
    for found in s["checks"]["lines"].values():
        for x in found:
            x["issues"] = ["The same trip is on another supervisor's sheet. Accounts will check it." if se.TRIP_ELSEWHERE in t else t for t in x["issues"]]
    return s


def bill(db, u, bid):
    import supervisor_bills as sb
    coordinator(u)
    require(one(db, "SELECT supervisor FROM fs_bill WHERE id=?", (int(bid),))["supervisor"] in supervisors(db, u), "This bill belongs to another coordinator.")
    return sb.file(db, dict(u, role=READ_AS), bid)


def wages(db, u):
    import review_flow as rf
    coordinator(u)
    found = rows(db, "SELECT id,wage_type,ulb,period_from,period_to,total,status FROM wage_comparison WHERE pcs=? AND status IN "
                     "('Submitted','Coordinator confirmed','Approved') ORDER BY period_from DESC,id DESC", (u["id"],))
    turns = {t["id"]: t for t in rf.waiting(db, u) if t["entity"] == rf.WAGE}
    for x in found:
        t = turns.get(x["id"]) or {}
        x.update(stage=t.get("stage") or "", open_remarks=t.get("open_remarks") or 0,
                 paid=bool(db.execute("SELECT 1 FROM wage_payment WHERE comparison=? AND reversed IS NULL", (x["id"],)).fetchone()))
    return dict(items=found)


def build_router(user):
    from fastapi import APIRouter, Depends
    from fastapi.responses import FileResponse, HTMLResponse, Response
    from database import connect
    r = APIRouter(prefix="/api/team")

    @r.get("/expenses")
    def get_expenses(summary: bool = False, u=Depends(user)):
        with connect() as db:
            return expenses(db, u, summary)

    @r.get("/expenses/{sheet_id}")
    def get_expense(sheet_id: int, u=Depends(user)):
        with connect() as db:
            return expense(db, u, sheet_id)

    @r.get("/expenses/{sheet_id}/print")
    def get_print(sheet_id: int, u=Depends(user)):
        import supervisor_expenses as se
        with connect() as db:
            return HTMLResponse(se.print_html(db, own_sheet(db, u, sheet_id), sheet_id))

    @r.get("/expenses/{sheet_id}/xlsx")
    def get_xlsx(sheet_id: int, u=Depends(user)):
        import supervisor_expenses as se
        with connect() as db:
            raw, name = se.xlsx(db, own_sheet(db, u, sheet_id), sheet_id)
        return Response(raw, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @r.get("/bills/{bid}/file")
    def get_bill(bid: int, u=Depends(user)):
        with connect() as db:
            path, name = bill(db, u, bid)
        return FileResponse(path, filename=name, content_disposition_type="inline")

    @r.get("/wages")
    def get_wages(u=Depends(user)):
        with connect() as db:
            return wages(db, u)

    return r
