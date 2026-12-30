"""Who may open what, checked on the server for every request before any page code runs.

The final approver (the project manager in an office that has its own people for the checks and the payments) only decides:
sheets waiting for the final approval, and sheets already approved. Drafts, sheets still being checked, bill photos,
QR payments, bank accounts, payments, reports and uploads are closed to them.

The Verifier login is the accountant: the second check, with everything the junior accounts team has as well (drafts, bills,
QR payments, bank accounts, payments, reports). Only the first check itself stays with the junior team.
"""
import re

from database import require, rows

ONLY_APPROVES = "Your login is for the final approval only. Accounts does this."


def others_do_it_all(db):
    """True when somebody else can do both checks and the payments, so that the project manager only approves. Until then they have to stand in."""
    have = {r["role"]: r["n"] for r in rows(db, "SELECT p.role,count(*) n FROM person p JOIN account a ON a.person=p.id GROUP BY p.role")}
    return have.get("Accounts", 0) > 0 and (have.get("Verifier", 0) > 0 or have["Accounts"] > 1)


def no_bank(u):
    """Bank accounts and payment details belong to those who pay, not to the one who approves."""
    return bool(u.get("approver"))


def only(u, what, allowed):
    """Inside an action: the final approver may do only these."""
    require(not u.get("approver") or what in allowed, ONLY_APPROVES)


# (method, path, what the number in the path is). Everything else is closed to the final approver.
APPROVER = [(m, re.compile("/api/" + p + r"\Z"), kind) for m, p, kind in (
    ("GET", r"(?:session|state|demo/people|approver)", ""),
    ("POST", r"demo/switch", ""),
    ("GET", r"approver/list\.xlsx", ""),
    ("GET", r"approver/[a-z]+/[0-9-]+(?:/(?:xlsx|counts|print))?", ""),   # approver.py checks the sheet itself
    ("GET", r"review/(?P<entity>[a-z_]+)/(?P<id>[0-9]+)", "sheet"),
    ("POST", r"review/(?P<entity>[a-z_]+)/(?P<id>[0-9]+)/(?:back|remarks)", "sheet"),
    ("POST", r"review/remarks/(?P<id>[0-9]+)/(?:reply|close)", "remark"),
    ("POST", r"supervisor-expenses/(?P<id>[0-9]+)/(?:action|adjust)", "expense"),
    ("POST", r"supervisor-expenses/adjustments/(?P<id>[0-9]+)/remove", "adjustment"),
    ("POST", r"wage-comparisons/(?P<id>[0-9]+)/action", "wage"),
    ("POST", r"wage-comparisons/payees/(?P<id>[0-9]+)/hold", "payee"),
    ("POST", r"advance-requests/(?P<id>[0-9]+)/action", "advance"),
    ("POST", r"weekly-fooding/action", ""),
    ("POST", r"wage-registers/backdated/(?P<id>[0-9]+)", "plates"),
    ("POST", r"claims/(?P<id>[0-9]+)/action", "claim"),
    ("POST", r"fooding-rosters/(?P<id>[0-9]+)/action", "roster"),
    ("POST", r"wage-approval-sheets/(?P<id>[0-9]+)/approve", "book"),
    # Logins and connections: only the project manager can set these up. They show no sheet, bill or payment.
    ("POST", r"records/people", ""),
    ("GET", r"(?:policies|integrations/scanify|scanify/ulbs|whatsapp-inbox)", ""),
    ("POST", r"policies/[0-9]+", ""),
    ("POST", r"(?:integrations/scanify/(?:token|settings|test)|scanify/ulbs/[0-9]+)", ""),
    ("POST", r"(?:whatsapp-inbox/(?:reply-key|meta|attendance|pass-on)|supervisor-links/webhook/secret)", ""),
)]

def gate(db, u, method, path):
    """Raises PermissionError when this login may not use this address. Sets u['approver'] for the code that follows."""
    if u["role"] == "Signatory":
        u["nopay"] = bool(db.execute("SELECT 1 FROM person p JOIN account a ON a.person=p.id WHERE p.role IN ('Accounts','Verifier')").fetchone())
    if u["role"] == "Signatory" and others_do_it_all(db):
        u["approver"] = True
        for m, pattern, kind in APPROVER:
            found = pattern.match(path) if m == method else None
            if found:
                if kind and not _may_see(db, kind, found.groupdict()):
                    raise PermissionError("This sheet is not waiting for your approval, and you have not approved it.")
                return
        raise PermissionError(ONLY_APPROVES)


def _may_see(db, kind, found):
    import approver
    import review_flow as rf
    n = int(found["id"])
    look = lambda sql: db.execute(sql, (n,)).fetchone()
    if kind == "sheet":
        try:
            return approver.shown(db, rf._entity(found["entity"]), n)
        except ValueError:
            return False
    if kind == "remark":
        r = look("SELECT entity,entity_id FROM review_remark WHERE id=?")
        return bool(r) and approver.shown(db, r[0], r[1])
    if kind == "adjustment":
        r = look("SELECT sheet FROM fs_adjust WHERE kind IN ('hold') AND id=?")
        return bool(r) and approver.shown(db, rf.EXPENSE, r[0])
    if kind == "payee":
        r = look("SELECT l.comparison FROM wage_comparison_payee y JOIN wage_comparison_line l ON l.id=y.line WHERE y.id=?")
        return bool(r) and approver.shown(db, rf.WAGE, r[0])
    if kind in ("expense", "wage", "advance"):
        return approver.shown(db, rf._entity(kind), n)
    return approver.other_shown(db, kind, n)
