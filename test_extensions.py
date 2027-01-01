"""Scanify integration, wage comparison, expense policy, register and permission tests.

All tests use an isolated temporary database and a mocked Scanify server. Passing
these tests does not show that the live Scanify API works.
"""
import io
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sandbox = tempfile.TemporaryDirectory(prefix="fieldledger-ext-tests-")
os.environ["FIELDLEDGER_DATA"] = sandbox.name
os.environ["SCANIFY_BACKOFF"] = "0"
os.environ["FIELDLEDGER_OCR_ENGINE"] = "tesseract"
os.environ.pop("SCANIFY_TOKEN", None)

import httpx
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

import scanify
from server import app
from database import DATA, connect, transaction

TOKEN = "fixture-token-value-123"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class FakeScanify:
    """A mock provider. Each handler returns synthetic, anonymized data."""

    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()
        self.ulbs = [{"Value": "3076", "Text": "Fixture Nagar Parishad"}, {"Value": "3098", "Text": "Sample Nagar Panchayat"},
                     {"Value": "3196", "Text": "Demo Mahanagar Palika"}]
        self.employees = {"3098": [{"qrEmpId": 13, "qrEmpName": "- Emp One"}, {"qrEmpId": 132, "qrEmpName": "Duplicate Name"},
                                   {"qrEmpId": 113, "qrEmpName": "Duplicate Name"}, {"qrEmpId": 152, "qrEmpName": "Worker P"}],
                          "3076": [{"qrEmpId": 11, "qrEmpName": "Example Worker"}]}
        self.fail_apps = set()
        self.fe = [{"date": "06/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "07/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "07/01/2026", "EmpCode": "SD1235", "EmpName": "HS Test", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 4},
                   {"date": "31/02/2026", "EmpCode": "SD1236", "EmpName": "FE Two", "EmpType": "Day", "ULB_Name": "IT Department", "Total": 1}]
        self.house = [
            {"qrEmpId": 152, "qrEmpName": "Worker P", "isActive": True, "isPartner": False, "HouseCount": 700, "PointCount": 0,
             "DumpCount": 2, "LiquidCount": 30, "StreetCount": 57, "EMPCode": None, "MasterPlateCount": 5,
             "StreetMasterPlateCount": 0, "LiquidMasterPlateCount": 0, "BloodGroup": "O+", "Address": "should not be stored", "LoginId": "x"},
            {"qrEmpId": 132, "qrEmpName": "Duplicate Name", "isActive": True, "isPartner": False, "HouseCount": 650, "PointCount": 0,
             "DumpCount": 0, "LiquidCount": 60, "StreetCount": 87, "EMPCode": None, "MasterPlateCount": 0,
             "StreetMasterPlateCount": 0, "LiquidMasterPlateCount": 0},
            {"qrEmpId": 113, "qrEmpName": "Duplicate Name", "isActive": True, "isPartner": False, "HouseCount": None, "PointCount": 0,
             "DumpCount": 0, "LiquidCount": "x", "StreetCount": 3, "EMPCode": None, "MasterPlateCount": 0,
             "StreetMasterPlateCount": 0},
        ]
        self.status = None
        self.delay = 0
        self.timeout = False

    def __call__(self, request):
        with self.lock:
            self.calls.append(request)
        if self.delay:
            time.sleep(self.delay)
        if self.timeout:
            raise httpx.ReadTimeout("timed out", request=request)
        if request.headers.get("authorization") != "Bearer " + TOKEN:
            return httpx.Response(401, json={"Message": "Authorization has been denied"})
        if self.status:
            return httpx.Response(self.status, text="error")
        path = request.url.path
        if path.endswith("ListAllApp"):
            return httpx.Response(200, json=self.ulbs)
        if path.endswith("UserListByAppId"):
            app_id = request.headers.get("appid")
            if app_id in self.fail_apps:
                return httpx.Response(500, text="server error")
            return httpx.Response(200, json=self.employees.get(app_id, []))
        if path.endswith("GetFEWorkDetailsData"):
            return httpx.Response(200, json=self.fe)
        if path.endswith("GetHouseScanifyDetailsData"):
            return httpx.Response(200, json=self.house)
        return httpx.Response(404)


_FIXTURE = {}


def tearDownModule():
    if _FIXTURE:
        _FIXTURE["context"].__exit__(None, None, None)
    scanify.TRANSPORT = None


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if _FIXTURE:
            for key, value in _FIXTURE.items():
                setattr(cls, key, value)
            return
        cls.fake = FakeScanify()
        scanify.TRANSPORT = httpx.MockTransport(cls.fake)
        cls.context = TestClient(app)
        cls.sig = cls.context.__enter__()
        cls.sig.post("/api/setup", json=dict(name="Fixture Signatory", login="owner", password="test-only-secret")).raise_for_status()
        cls.pcs = cls.put("people", name="Fixture Coordinator", role="PCS", ulb="Sample Nagar Panchayat", login="pcs", password="pcs-only-secret")
        cls.acct_id = cls.put("people", name="Fixture Accounts", role="Accounts", ulb="", login="accounts", password="accounts-only-secret")
        cls.w1 = cls.put("people", name="Worker A", role="FS", pcs=cls.pcs, ulb="Sample Nagar Panchayat", login="worker", password="worker-only-secret")
        cls.w2 = cls.put("people", name="Worker B", role="FS", pcs=cls.pcs, ulb="Sample Nagar Panchayat")
        cls.acct = cls.login("accounts", "accounts-only-secret")
        cls.b1 = cls.put("beneficiaries", cls.acct, name="Worker A", bank="Fixture Bank", ifsc="TEST0000001", account_no="000000011")
        cls.put("mappings", cls.acct, person=cls.w1, beneficiary=cls.b1, note="Fixture mapping")
        cls.field = cls.login("worker", "worker-only-secret")
        cls.coord = cls.login("pcs", "pcs-only-secret")
        cls.doc = cls.upload("evidence.txt", b"Fixture evidence only")
        for key in ("fake", "context", "sig", "pcs", "acct_id", "w1", "w2", "b1", "acct", "field", "coord", "doc"):
            _FIXTURE[key] = getattr(cls, key)

    @classmethod
    def login(cls, name, password):
        client = TestClient(app)
        client.post("/api/login", json=dict(login=name, password=password)).raise_for_status()
        return client

    @classmethod
    def put(cls, resource, client=None, **p):
        r = (client or cls.sig).post("/api/records/" + resource, json=p)
        r.raise_for_status()
        return r.json()["id"]

    @classmethod
    def upload(cls, name, raw, client=None):
        r = (client or cls.sig).post("/api/upload", files={"file": (name, raw)})
        r.raise_for_status()
        return r.json()["files"][0]["id"]

    def ok(self, response):
        self.assertLess(response.status_code, 300, response.text)
        return response.json()

    def checks(self, kind, eid, coordinator=True):
        """Do the first and second check (and the coordinator review, recorded on the coordinator's behalf)."""
        for _ in range(4):
            st = self.ok(self.sig.get(f"/api/review/{kind}/{eid}"))
            if st["stage"] in (None, "Signatory approval") or (st["stage"] == "Coordinator review" and not coordinator):
                return st
            client = self.acct if st["stage"] == "First check" else self.sig
            self.ok(client.post(f"/api/review/{kind}/{eid}/step", json=dict(stage=st["stage"], note="Checked in test")))
        return st

    def wait(self, jid, client=None):
        client = client or self.acct
        for _ in range(200):
            job = client.get(f"/api/scanify/jobs/{jid}").json()
            if job["status"] not in {"Queued", "Running"}:
                return job
            time.sleep(0.05)
        self.fail("Job did not finish")

    def job(self, **p):
        return self.wait(self.ok(self.acct.post("/api/scanify/jobs", json=p))["id"])

    def configure(self):
        if not scanify.token()[0]:
            self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": TOKEN}))

    def sync_basics(self):
        self.configure()
        self.job(kind="ulbs")
        self.job(kind="employees", app_id="3098")


class ScanifyIntegration(Base):
    def test_a_not_configured_and_token_is_never_exposed(self):
        state = self.ok(self.acct.get("/api/integrations/scanify"))
        if not state["token_configured"]:
            self.assertEqual(state["state"], "Not configured")
        self.assertNotEqual(self.acct.post("/api/integrations/scanify/token", json={"token": TOKEN}).status_code, 200,
                            "Only a signatory may set the token")
        self.configure()
        body = self.acct.get("/api/integrations/scanify").text
        self.assertNotIn(TOKEN, body)
        self.assertTrue(json.loads(body)["token_configured"])
        self.assertEqual(json.loads(body)["state"] in {"Not tested", "Cached data available", "Connected", "Last synchronization failed"}, True)

    def test_authentication_failure_keeps_previous_data(self):
        self.sync_basics()
        before = self.acct.get("/api/scanify/ulbs").json()
        self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": "wrong-token-value"}))
        job = self.job(kind="ulbs")
        self.assertEqual(job["status"], "Failed")
        self.assertIn("401", job["error"])
        self.assertNotIn("wrong-token-value", json.dumps(job))
        result = self.ok(self.acct.post("/api/integrations/scanify/test"))
        self.assertFalse(result["ok"])
        self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"] in {"Last synchronization failed", "Cached data available"}, True)
        self.assertEqual(self.acct.get("/api/scanify/ulbs").json(), before)
        self.ok(self.sig.post("/api/integrations/scanify/token", json={"token": TOKEN}))
        self.assertTrue(self.ok(self.acct.post("/api/integrations/scanify/test"))["ok"])
        self.job(kind="ulbs")
        self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"], "Connected")
        with connect() as db:
            dump = "\n".join(str(tuple(r)) for t in ("audit", "scanify_job", "integration_test", "integration_setting") for r in db.execute(f"SELECT * FROM {t}"))
        self.assertNotIn(TOKEN, dump)
        self.assertNotIn("Bearer", dump)

    def test_ulb_import_duplicate_sync_rename_and_disappearance(self):
        self.sync_basics()
        ulbs = self.acct.get("/api/scanify/ulbs").json()
        self.assertEqual({u["app_id"] for u in ulbs} >= {"3076", "3098", "3196"}, True)
        self.ok(self.acct.post("/api/scanify/ulbs/3098", json={"relevant": True, "local_ulb": "Sample Nagar Panchayat"}))
        count = len(self.acct.get("/api/scanify/snapshots?kind=ulbs").json())
        self.job(kind="ulbs")
        self.assertEqual(len(self.acct.get("/api/scanify/snapshots?kind=ulbs").json()), count, "Identical content creates no new snapshot")
        self.assertEqual(len(self.acct.get("/api/scanify/ulbs").json()), len(ulbs), "No duplicate ULBs")
        original = list(self.fake.ulbs)
        self.fake.ulbs = [{"Value": "3098", "Text": "Sample Nagar Panchayat (renamed)"}, {"Value": "3076", "Text": "Fixture Nagar Parishad"}]
        try:
            self.job(kind="ulbs")
        finally:
            self.fake.ulbs = original
        data = {u["app_id"]: u for u in self.acct.get("/api/scanify/ulbs").json()}
        self.assertEqual(data["3098"]["name"], "Sample Nagar Panchayat (renamed)")
        self.assertEqual(data["3098"]["relevant"], 1, "Local relevance survives a rename")
        self.assertEqual(data["3098"]["local_ulb"], "Sample Nagar Panchayat")
        self.assertIsNotNone(data["3196"]["missing_since"], "A ULB missing from the API is kept and marked")
        self.assertEqual(self.acct.get("/api/scanify/ulbs?search=Mahanagar").json()[0]["app_id"], "3196")
        self.job(kind="ulbs")
        self.assertIsNone({u["app_id"]: u for u in self.acct.get("/api/scanify/ulbs").json()}["3196"]["missing_since"])

    def test_employees_custom_header_and_duplicate_names(self):
        self.sync_basics()
        calls = [c for c in self.fake.calls if c.url.path.endswith("UserListByAppId")]
        self.assertEqual(calls[-1].headers["AppId"], "3098")
        self.assertEqual(calls[-1].headers["Authorization"], "Bearer " + TOKEN)
        employees = self.acct.get("/api/scanify/employees?app_id=3098").json()
        dup = [e for e in employees if e["name"] == "Duplicate Name"]
        self.assertEqual(sorted(e["qr_emp_id"] for e in dup), [113, 132])
        self.assertTrue(all(e["duplicate_name"] for e in dup))
        self.job(kind="employees", app_id="3098")
        self.assertEqual(len(self.acct.get("/api/scanify/employees?app_id=3098").json()), len(employees))

    def test_partial_failure_across_relevant_ulbs(self):
        self.sync_basics()
        self.ok(self.acct.post("/api/scanify/ulbs/3098", json={"relevant": True}))
        self.ok(self.acct.post("/api/scanify/ulbs/3076", json={"relevant": True}))
        before = self.acct.get("/api/scanify/employees?app_id=3098").json()
        self.fake.fail_apps = {"3098"}
        try:
            job = self.job(kind="employees")
        finally:
            self.fake.fail_apps = set()
        self.assertEqual(job["status"], "Partially failed")
        self.assertIn("3098", job["error"])
        self.assertEqual(self.acct.get("/api/scanify/employees?app_id=3098").json(), before)
        self.assertTrue(any(e["qr_emp_id"] == 11 for e in self.acct.get("/api/scanify/employees?app_id=3076").json()))
        retry = self.wait(self.ok(self.acct.post(f"/api/scanify/jobs/{job['id']}/retry"))["id"])
        self.assertEqual(retry["status"], "Succeeded")
        self.assertEqual(retry["retry_of"], job["id"])

    def test_identity_mapping_requires_confirmation_and_keeps_history(self):
        self.sync_basics()
        first = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Works under this ID", actual_name="Worker A",
                                                                       person=self.w1, effective_from="2026-01-01", note="Supervisor confirmed by phone")))["id"]
        self.assertNotEqual(self.field.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Self", actual_name="x", effective_from="2026-01-01", note="x")).status_code, 200)
        listed = self.acct.get("/api/scanify/identities?app_id=3098&qr_emp_id=152").json()
        self.assertEqual(listed[0]["status"], "Proposed")
        self.assertEqual(listed[0]["scanify_name"], "Worker P", "The original Scanify name is preserved")
        self.ok(self.acct.post(f"/api/scanify/identities/{first}", json=dict(decision="Confirm", note="Coordinator message ref 12")))
        second = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=152, relation="Works under this ID", actual_name="Worker B",
                                                                        person=self.w2, effective_from="2026-03-01", note="Change confirmed")))["id"]
        self.ok(self.acct.post(f"/api/scanify/identities/{second}", json=dict(decision="Confirm", note="Coordinator message ref 19")))
        rows = {r["id"]: r for r in self.acct.get("/api/scanify/identities?app_id=3098&qr_emp_id=152").json()}
        self.assertEqual(rows[first]["effective_to"], "2026-02-28")
        self.assertIsNone(rows[second]["effective_to"])
        with connect() as db:
            self.assertEqual([m["actual_name"] for m in scanify.identity_on(db, "3098", 152, "2026-02-01")], ["Worker A"])
            self.assertEqual([m["actual_name"] for m in scanify.identity_on(db, "3098", 152, "2026-03-05")], ["Worker B"])
            self.assertEqual(db.execute("SELECT name FROM scanify_employee WHERE app_id='3098' AND qr_emp_id=152").fetchone()[0], "Worker P")

    def test_selected_then_remaining(self):
        self.sync_basics()
        ids = {str(x["Value"]) for x in self.fake.ulbs}
        first = sorted(ids)[0]
        for selection, expected in [({"app_ids": [first]}, {first}), ({"remaining": True}, ids - {first})]:
            start = len(self.fake.calls)
            job = self.job(kind="property_counts", all_ulbs=True, from_date="2026-07-06", to_date="2026-07-12", **selection)
            self.assertEqual(job["status"], "Succeeded", job)
            self.assertEqual({r.headers["AppId"] for r in self.fake.calls[start:] if r.url.path.endswith("GetHouseScanifyDetailsData")}, expected)

    def test_fetch_all_ulbs_for_period(self):
        self.sync_basics()
        for kind, endpoint in [("fe_work","GetFEWorkDetailsData"), ("property_counts","GetHouseScanifyDetailsData")]:
            start = len(self.fake.calls)
            job = self.job(kind=kind, all_ulbs=True, from_date="2026-06-08", to_date="2026-06-14")
            self.assertEqual(job["status"], "Succeeded", job)
            calls = [r for r in self.fake.calls[start:] if r.url.path.endswith(endpoint)]
            self.assertEqual({r.headers["AppId"] for r in calls}, {str(x["Value"]) for x in self.fake.ulbs})
            self.assertTrue(all(r.headers["FromDate"]=="2026-06-08" and r.headers["ToDate"]=="2026-06-14" for r in calls))

    def test_fe_import_dates_duplicates_and_headers(self):
        self.sync_basics()
        job = self.job(kind="fe_work", app_id="3098", from_date="2026-01-01", to_date="2026-11-23", search="")
        self.assertEqual(job["status"], "Succeeded")
        call = [c for c in self.fake.calls if c.url.path.endswith("GetFEWorkDetailsData")][-1]
        self.assertEqual((call.headers["AppId"], call.headers["FromDate"], call.headers["ToDate"], call.headers["SearchString"]), ("3098", "2026-01-01", "2026-11-23", ""))
        snap = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}").json()
        dates = [r["work_date"] for r in snap["records"]]
        self.assertIn("2026-01-06", dates)
        self.assertIn(None, dates, "An impossible date is kept unparsed and flagged")
        duplicates = [r for r in snap["records"] if any("Duplicate" in i for i in r["issues"])]
        self.assertEqual(len(duplicates), 2, "Both duplicate rows are flagged, none discarded")
        summary = {s["emp_code"]: s for s in snap["summary"]}
        self.assertEqual(summary["SD1235"]["days"], 2)
        self.assertEqual(summary["SD1235"]["total"], "4", "Flagged rows are excluded from the period total until reviewed")
        raw = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}/xlsx")
        self.assertEqual(raw.status_code, 200)
        book = load_workbook(io.BytesIO(raw.content))
        self.assertIn("Period summary", book.sheetnames)

    def test_fe_sheet_direct_from_scanify_without_supervisor(self):
        self.sync_basics()
        self.addCleanup(setattr, self.fake, "fe", self.fake.fe)
        self.fake.fe = [{"date":"06/01/2026", "EmpCode":"FE1", "EmpName":"FE Worker", "EmpType":"Day", "ULB_Name":"Fixture", "Total":4}]
        job = self.job(kind="fe_work", app_id="3098", from_date="2026-01-01", to_date="2026-01-31")
        body = dict(ulb="Fixture", app_id="3098", wage_type="FE wages", snapshot=job["snapshot"],
                    period_from="2026-01-01", period_to="2026-01-31",
                    lines=[dict(label="FE Worker", role="FE", book_ref='["FE1","Day"]', basis="Per FE unit",
                                payees=[dict(name="FE Worker", rate="8")])])
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        saved = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))
        self.assertEqual(saved["total"], "32")
        self.assertIsNone(saved["field_doc"])
        for client, action in [(self.acct,"Submit"), (self.sig,"Approve")]:
            if action == "Approve":
                self.checks("wage", cid)
            saved = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))
            self.ok(client.post(f"/api/wage-comparisons/{cid}/action", json=dict(action=action, bank_note="Paid in cash", version=saved["version"], note="Fixture")))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/xlsx").status_code, 200)

    def test_property_counts_validation_privacy_and_mapping(self):
        self.sync_basics()
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": ""}))
        self.assertNotEqual(self.acct.post("/api/scanify/jobs", json=dict(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-31")).status_code, 200,
                            "The House Scanify URL must be configured first")
        self.assertNotEqual(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://scanify.example.com/api/Get/GetHouseScanifyDetailsData"}).status_code, 200)
        self.assertNotEqual(self.acct.post("/api/integrations/scanify/settings", json={"house_url": "https://scanify.example.com/api/Get/GetHouseScanifyDetailsData"}).status_code, 200)
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData"}))
        job = self.job(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-31", user_id="-1")
        self.assertEqual(job["status"], "Succeeded")
        call = [c for c in self.fake.calls if c.url.path.endswith("GetHouseScanifyDetailsData")][-1]
        self.assertEqual((call.headers["UserId"], call.headers["AppId"]), ("-1", "3098"))
        with connect() as db:
            payload = db.execute("SELECT payload FROM scanify_snapshot WHERE id=?", (job["snapshot"],)).fetchone()[0]
        self.assertNotIn("BloodGroup", payload)
        self.assertNotIn("should not be stored", payload)
        snap = self.acct.get(f"/api/scanify/snapshots/{job['snapshot']}").json()
        bad = next(r for r in snap["records"] if r["qr_emp_id"] == 113)
        self.assertIsNone(bad["house"], "Missing counts stay empty, not zero")
        self.assertIsNone(bad["liquid"])
        self.assertTrue(any("LiquidMasterPlateCount is missing" in i for i in bad["issues"]))
        good = next(r for r in snap["records"] if r["qr_emp_id"] == 152)
        self.assertEqual(good["categories"]["H"]["value"], 705)
        self.assertEqual(good["categories"]["S"]["value"], 57)
        self.assertEqual(good["categories"]["M"]["value"], 0)
        record = dict(good, street_master_plate=3, liquid_master_plate=2)
        mapped = scanify.map_counts(record, scanify.SPEC_MAPPING)
        self.assertEqual([mapped[k]["value"] for k in "HSLDM"], [705, 60, 32, 2, 0])

    def test_slow_response_timeout_and_overlapping_snapshots(self):
        self.sync_basics()
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData", "retries": "1"}))
        first = self.job(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")
        self.fake.delay = 0.6
        try:
            started = time.time()
            jid = self.ok(self.acct.post("/api/scanify/jobs", json=dict(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")))["id"]
            self.assertLess(time.time() - started, 0.5, "Starting a sync does not wait for the provider")
            time.sleep(0.2)
            self.assertIn(self.acct.get(f"/api/scanify/jobs/{jid}").json()["status"], {"Queued", "Running"})
            self.assertEqual(self.acct.get("/api/integrations/scanify").json()["state"], "Synchronizing")
            self.wait(jid)
        finally:
            self.fake.delay = 0
        before = len(self.fake.calls)
        self.fake.timeout = True
        try:
            job = self.job(kind="property_counts", app_id="3098", from_date="2026-02-01", to_date="2026-02-28")
        finally:
            self.fake.timeout = False
        self.assertEqual(job["status"], "Failed")
        self.assertEqual(len(self.fake.calls) - before, 2, "One retry after a timeout")
        current = [s for s in self.acct.get("/api/scanify/snapshots?kind=property_counts&app_id=3098").json() if s["from_date"] == "2026-02-01" and s["status"] == "Current"]
        self.assertEqual([s["id"] for s in current], [first["snapshot"]], "A failed sync leaves the last good snapshot current")
        overlap = self.job(kind="property_counts", app_id="3098", from_date="2026-02-15", to_date="2026-03-15")
        detail = self.acct.get(f"/api/scanify/snapshots/{overlap['snapshot']}").json()
        self.assertIn(first["snapshot"], [o["id"] for o in detail["overlaps"]], "Overlapping ranges are reported, not added together")
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"retries": "2"}))

    def test_excel_fallback_and_permissions(self):
        self.sync_basics()
        book = Workbook()
        sheet = book.active
        sheet.append(["Employee ID", "Employee Name", "House Count", "Street Count", "Liquid Count", "Dump Count", "Point Count",
                      "Master Plate Count", "Street Master Plate Count", "Liquid Master Plate Count"])
        sheet.append([501, "Import Worker", 100, 10, 5, 0, 0, 0, 0, 0])
        sheet.append([502, "Import Worker", 90, "", 4, 0, 0, 0, 0, 0])
        out = io.BytesIO()
        book.save(out)
        doc = self.upload("scanify-export.xlsx", out.getvalue(), self.acct)
        result = self.ok(self.acct.post("/api/scanify/import", json=dict(kind="property_counts", doc=doc, app_id="3098", from_date="2026-04-01", to_date="2026-04-07")))
        self.assertTrue(result["new"])
        self.assertTrue(any("StreetCount is missing" in i for i in result["issues"]))
        again = self.ok(self.acct.post("/api/scanify/import", json=dict(kind="property_counts", doc=doc, app_id="3098", from_date="2026-04-01", to_date="2026-04-07")))
        self.assertEqual((again["id"], again["new"]), (result["id"], False), "Duplicate import protection")
        snap = self.acct.get(f"/api/scanify/snapshots/{result['id']}").json()
        self.assertEqual(snap["source"], "Excel import")
        for client in (self.field, self.coord):
            self.assertNotEqual(client.post("/api/scanify/jobs", json=dict(kind="ulbs")).status_code, 200)
            self.assertNotEqual(client.get("/api/scanify/ulbs").status_code, 200)
            self.assertNotEqual(client.get("/api/integrations/scanify").status_code, 200)

    def test_request_validation(self):
        self.configure()
        for body in (dict(kind="fe_work", app_id="abc", from_date="2026-01-01", to_date="2026-01-02"),
                     dict(kind="fe_work", app_id="3098", from_date="2026-02-01", to_date="2026-01-01"),
                     dict(kind="property_counts", app_id="3098", from_date="2026-01-01", to_date="2026-01-02", user_id="all"),
                     dict(kind="unknown")):
            self.assertEqual(self.acct.post("/api/scanify/jobs", json=body).status_code, 400, body)
        self.assertEqual(scanify.iso_from_provider("27/02/2026"), "2026-02-27")
        self.assertIsNone(scanify.iso_from_provider("2026-02-27"))
        with self.assertRaises(ValueError):
            scanify.validate_ulbs({"not": "a list"})


class WageComparisons(Base):
    def team(self, label, counts, payees, accounts=None, **extra):
        keys = ("h", "s", "l", "d", "m")
        return dict(label=label, role="Team" if len(payees) > 1 else "Worker", basis="Per plate", field=dict(zip(keys, counts)),
                    accounts=dict(zip(keys, accounts or counts)), rate_source="Accounts rate card 2026", payees=payees, **extra)

    def manual(self, lines, **extra):
        return {**dict(ulb="Sample Nagar Panchayat", period_from="2026-07-01", period_to="2026-07-07", wage_type="Regular wages",
                       accounts_doc=self.doc, lines=lines), **extra}

    def test_real_example_shared_teams_rounding_and_unique_plates(self):
        body = self.manual([
            self.team("Team 1", (700, 50, 30, 4, 5), [dict(name="Worker A", rate="8", person=self.w1), dict(name="Worker C", rate="8")], accounts=(710, 50, 31, 4, 5)),
            self.team("Team 2", (700, 60, 30, 2, 5), [dict(name="Worker B", rate="7.50", person=self.w2), dict(name="Worker D", rate="7.50")]),
        ])
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertEqual([l["accepted_total"] for l in result["lines"]], [789, 797])
        self.assertEqual([[p["amount"] for p in l["payees"]] for l in result["lines"]], [["6312", "6312"], ["5978", "5978"]])
        self.assertEqual([p["unrounded"] for p in result["lines"][1]["payees"]], ["5977.50", "5977.50"])
        self.assertEqual([l["proposed"] for l in result["lines"]], ["12624", "11956"])
        self.assertEqual((result["unique_plates"], result["workers"], result["total"], result["blocking"]), ("1586", 4, "24580", 0))

    def test_lower_count_per_category_and_accounts_rate(self):
        body = self.manual([self.team("Worker X", (400, 50, 0, 0, 0), [dict(name="Worker X", rate="8")], accounts=(380, 70, 0, 0, 0),
                                      field_rate="9", field_amount="3600")])
        line = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))["lines"][0]
        self.assertEqual((line["accepted"]["h"], line["accepted"]["s"], line["accepted_total"]), (380, 50, 430),
                         "Grand totals are equal (450) but each category uses its lower count")
        self.assertEqual(line["payees"][0]["amount"], "3440")
        self.assertEqual(line["difference"], "-160")
        self.assertTrue(any("Supervisor rate Rs.9 differs" in e for e in line["explanation"]))

    def test_missing_counts_block_and_are_not_zero(self):
        body = self.manual([dict(label="Worker Y", field=dict(h=10, s=None, l=0, d=0, m=0), accounts=dict(h=10, s=5, l=0, d=0, m=0),
                                 rate_source="Rate card", payees=[dict(name="Worker Y", rate="8")])])
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertIsNone(result["lines"][0]["accepted"]["s"])
        self.assertGreater(result["blocking"], 0)
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        c = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=c["version"])).status_code, 400)

    def test_snapshot_comparison_requires_mapping_and_identity(self):
        self.configure()
        self.job(kind="ulbs")
        self.job(kind="employees", app_id="3098")
        self.ok(self.sig.post("/api/integrations/scanify/settings", json={"house_url": "http://localhost:36926/api/Get/GetHouseScanifyDetailsData"}))
        job = self.job(kind="property_counts", app_id="3098", from_date="2026-08-03", to_date="2026-08-09")
        line = dict(label="Team Aniket", qr_emp_id=132, actual_staff="Worker B", field=dict(h=640, s=90, l=60, d=0, m=0),
                    payees=[dict(name="Worker B", rate="8", person=self.w2)])
        body = dict(ulb="Sample Nagar Panchayat", app_id="3098", period_from="2026-08-03", period_to="2026-08-09", snapshot=job["snapshot"], lines=[line])
        wrong = dict(body, period_to="2026-08-10")
        self.assertEqual(self.acct.post("/api/wage-comparisons/preview", json=wrong).status_code, 400, "Snapshot period must match")
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        issues = " ".join(result["issues"])
        self.assertIn("Identity not confirmed", issues)
        self.assertEqual((result["lines"][0]["accepted"]["h"], result["lines"][0]["accepted"]["s"]), (640, 87))
        iid = self.ok(self.acct.post("/api/scanify/identities", json=dict(app_id="3098", qr_emp_id=132, relation="Works under this ID", actual_name="Worker B",
                                                                     person=self.w2, effective_from="2026-08-01", note="Coordinator confirmed")))["id"]
        self.ok(self.acct.post(f"/api/scanify/identities/{iid}", json=dict(decision="Confirm", note="Call ref 7")))
        result = self.ok(self.acct.post("/api/wage-comparisons/preview", json=body))
        self.assertEqual(result["blocking"], 0, result["issues"])
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        c = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=c["version"])))
        self.checks("wage", cid)
        self.assertEqual(self.acct.post("/api/wage-comparisons", json=body).status_code, 400)
        rates = "/api/wage-comparisons/rates?app_id=3098&wage_type=Regular%20wages&start=2026-08-10"
        self.assertEqual(self.ok(self.acct.get(rates)), [])
        self.assertEqual(self.field.get(rates).status_code, 400)
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action",json=dict(action="Approve",version=version)))
        prior = self.ok(self.acct.get(rates))
        self.assertEqual([(r["name"],r["rate"]) for r in prior],[("Worker B","8")])
        self.assertEqual(self.ok(self.acct.get(rates.replace("08-10","08-09"))),[])
        snap = [s for s in self.acct.get("/api/scanify/snapshots?kind=property_counts").json() if s["id"] == job["snapshot"]][0]
        self.assertEqual(snap["locked"], 1, "A snapshot used for approval is locked")

    def test_approval_is_separate_from_claims_and_payments(self):
        body = self.manual([self.team("Team 9", (100, 0, 0, 0, 0), [dict(name="Worker A", rate="8", person=self.w1, beneficiary=self.b1), dict(name="Unlinked Helper", rate="8")])],
                           pcs=self.pcs, period_from="2026-09-01", period_to="2026-09-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v())))
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}", json=dict(body, version=v(), note="Reviewed rates")))
        self.assertEqual(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())).status_code, 400, "Both checks come first")
        self.assertEqual(self.checks("wage", cid)["stage"], "Signatory approval", "A wage sheet does not wait for the coordinator")
        self.assertNotEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())).status_code, 200, "Signatory only")
        with connect() as db:
            claims_before = db.execute("SELECT count(*) FROM claim").fetchone()[0]
            payments_before = db.execute("SELECT count(*) FROM payment").fetchone()[0]
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v(), note="Approved")))
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim").fetchone()[0], claims_before, "Approval creates no claim")
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], payments_before, "Approval records no payment")
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}", json=dict(body, version=v())).status_code, 400, "Approved sheets are not edited silently")
        result = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/claims", json=dict(version=v())))
        self.assertEqual(len(result["created"]), 1)
        self.assertIn("Unlinked Helper", result["skipped"][0])
        linked = next(y for y in self.ok(self.acct.get(f"/api/wage-comparisons/{cid}/payees")) if y["claim"])
        blocked = self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=linked["id"])]))
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("Use wage claim", blocked.json()["detail"])
        payable = next(x for x in self.ok(self.acct.get("/api/v1/payables")) if x["key"] == f"wage-{cid}")
        self.assertEqual(Decimal(payable["left"]), Decimal(800))
        with connect() as db:
            from bank_details import _sheet_rows
            _, direct = _sheet_rows(db, dict(role="Accounts", id=self.acct_id), cid)
            self.assertEqual([r["staff"] for r in direct], ["Unlinked Helper"])
        claim = self.sig.get(f"/api/claims/{result['created'][0]}").json()
        self.assertEqual((claim["stage"], claim["gross"]), ("Submitted", "800"))
        self.assertEqual(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Revise", version=v(), note="change")).status_code, 400)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], payments_before)
        self.assertNotEqual(self.field.get(f"/api/wage-comparisons/{cid}").status_code, 200)

    def test_revision_and_exports(self):
        body = self.manual([self.team("Team R", (50, 5, 0, 0, 0), [dict(name="Worker R", rate="7.50")], accounts=(48, 5, 0, 0, 0))],
                           period_from="2026-10-01", period_to="2026-10-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda i: self.acct.get(f"/api/wage-comparisons/{i}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v(cid))))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v(cid))))
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/xlsx")
        self.assertEqual(raw.status_code, 200)
        sheet = load_workbook(io.BytesIO(raw.content))["Comparison"]
        values = [c.value for row in sheet.iter_rows() for c in row]
        self.assertIn("Total Accepted Plates", values)
        self.assertIn("Payment is recorded separately in Payments; this sheet is not a payment record.", values)
        self.assertIn("398", values, "53 x 7.50 = 397.50 rounds half-up to 398")
        document = self.acct.get(f"/api/wage-comparisons/{cid}/pdf")
        self.assertTrue(document.content.startswith(b"%PDF"))
        new = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Revise", version=v(cid), note="Field book page 4 corrected")))["id"]
        self.assertNotEqual(new, cid)
        revised = dict(body, version=v(new))
        revised["lines"][0]["field"]["h"] = 47
        self.ok(self.acct.post(f"/api/wage-comparisons/{new}", json=revised))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}").json()["status"], "Approved", "The original stays approved until the revision is approved")
        self.ok(self.acct.post(f"/api/wage-comparisons/{new}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v(new))))
        self.checks("wage", new)
        self.ok(self.sig.post(f"/api/wage-comparisons/{new}/action", json=dict(action="Approve", version=v(new))))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}").json()["status"], "Revised")
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{new}").json()["total"], "390")


class BankDetails(WageComparisons):
    """Reusable bank details for wage payees; the account holder may differ from the employee."""
    test_revision_and_exports = test_approval_is_separate_from_claims_and_payments = None
    test_real_example_shared_teams_rounding_and_unique_plates = test_lower_count_per_category_and_accounts_rate = None
    test_missing_counts_block_and_are_not_zero = test_snapshot_comparison_requires_mapping_and_identity = None

    def test_saved_once_reused_and_assigned_after_approval(self):
        bad = dict(bank="Fixture Bank", name="Sunita Pathan", account_no="12ab", ifsc="SBIN0001234")
        self.assertEqual(self.acct.post("/api/bank-details", json=bad).status_code, 400, "Account number is checked")
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(bad, account_no="123456789", ifsc="SBIN123")).status_code, 400, "IFSC is checked")
        self.assertNotEqual(self.field.post("/api/bank-details", json=dict(bad, account_no="123456789")).status_code, 200, "Finance only")
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Sunita Pathan", account_no="1234 5678 9012", ifsc="sbin0001234",
                                                                     bank="SBI", employee_name="Farhan Pathan", relation="Family", source="FE", emp_code="FE-77")))["id"]
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Someone", account_no="123456789012", ifsc="SBIN0001234")).status_code, 400, "Same account is selected, not saved twice")
        saved = next(x for x in self.acct.get("/api/bank-details").json()["items"] if x["id"] == bid)
        self.assertEqual((saved["name"], saved["employee_name"], saved["ifsc"], saved["account_no"]), ("Sunita Pathan", "Farhan Pathan", "SBIN0001234", "123456789012"))
        self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(pc_name="Later Coordinator")))
        self.assertEqual(self.acct.post(f"/api/bank-details/{bid}", json=dict(ifsc="BAD")).status_code, 400, "IFSC is checked on edit")
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?code=FE-77").json()], [bid])

        body = self.manual([self.team("Team B", (10, 0, 0, 0, 0), [dict(name="Farhan Pathan", rate="5"), dict(name="Bhushan Raut", rate="5")])],
                           period_from="2026-11-01", period_to="2026-11-07")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet").status_code, 400, "Every payee needs bank details first")
        payees = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        farhan = next(x for x in payees if x["name"] == "Farhan Pathan")
        bhushan = next(x for x in payees if x["name"] == "Bhushan Raut")
        before = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{farhan['id']}/bank", json=dict(beneficiary=bid)))
        own = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Bhushan Raut", account_no="555566667777", ifsc="HDFC0000123")))["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{bhushan['id']}/bank", json=dict(beneficiary=own)))
        after = self.acct.get(f"/api/wage-comparisons/{cid}").json()
        self.assertEqual((after["status"], after["total"]), (before["status"], before["total"]), "Bank details never change the approved sheet")
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?name=farhan pathan").json()], [bid], "Used before, so it is suggested next time")
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet")
        self.assertEqual(raw.status_code, 200, raw.text)
        values = [c.value for row in load_workbook(io.BytesIO(raw.content))["Bank payments"].iter_rows() for c in row]
        for expected in ("Sunita Pathan", "Farhan Pathan", "123456789012", "SBIN0001234", "Later Coordinator", "Family", 50.0, 100.0):
            self.assertIn(expected, values)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment WHERE beneficiary=?", (bid,)).fetchone()[0], 0, "The sheet records no payment")


    def test_delete_unused_and_archive_used_bank_details(self):
        spare = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Spare Account", account_no="80808080", ifsc="UTIB0000001")))["id"]
        self.assertNotEqual(self.field.post(f"/api/bank-details/{spare}/delete", json={}).status_code, 200, "Finance only")
        self.assertTrue(self.ok(self.acct.post(f"/api/bank-details/{spare}/delete", json={}))["deleted"])
        self.assertNotIn(spare, [x["id"] for x in self.acct.get("/api/bank-details").json()["items"]])
        used = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Used Account", account_no="90909090", ifsc="UTIB0000002")))["id"]
        body = self.manual([self.team("Team Del", (4, 0, 0, 0, 0), [dict(name="Del Worker", rate="5")])], period_from="2026-11-10", period_to="2026-11-11")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        pid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{pid}/bank", json=dict(beneficiary=used)))
        result = self.ok(self.acct.post(f"/api/bank-details/{used}/delete", json={}))
        self.assertEqual((result["deleted"], result["archived"]), (False, True), "Used details are archived, not deleted")
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["holder"], "Used Account", "The sheet keeps its account")
        self.assertEqual(self.acct.get("/api/bank-details/suggest?name=Used Account").json(), [], "Archived details are not suggested")
        self.assertIn("archived", self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="X", account_no="90909090", ifsc="UTIB0000002")).json()["detail"])
        self.ok(self.acct.post(f"/api/bank-details/{used}/restore", json={}))
        self.assertEqual([x["id"] for x in self.acct.get("/api/bank-details/suggest?name=Used Account").json()], [used])

    def test_edit_account_number_in_place_or_as_new_version(self):
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Fixture Bank", name="Typo Holder", account_no="70707070", ifsc="UTIB0000003")))["id"]
        same = self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(name="Right Holder", account_no="70707071", ifsc="UTIB0000004")))["id"]
        self.assertEqual(same, bid, "Unused details are corrected in place")
        row = next(x for x in self.acct.get("/api/bank-details").json()["items"] if x["id"] == bid)
        self.assertEqual((row["name"], row["account_no"], row["ifsc"]), ("Right Holder", "70707071", "UTIB0000004"))
        body = self.manual([self.team("Team Edit", (2, 0, 0, 0, 0), [dict(name="Edit Worker", rate="5")])], period_from="2026-11-12", period_to="2026-11-13")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        pid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["id"]
        self.ok(self.acct.post(f"/api/wage-comparisons/payees/{pid}/bank", json=dict(beneficiary=bid)))
        self.assertEqual(self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(account_no="70707072")))["id"], bid, "Wage sheet use alone still edits in place")
        with connect() as db:
            db.execute("INSERT INTO payment(type,person,beneficiary,amount,date,ref,purpose) VALUES('Bank payment',?,?,'10','2026-11-14','EDIT-REF-1','fixture')", (self.w1, bid))
            db.commit()
        new = self.ok(self.acct.post(f"/api/bank-details/{bid}", json=dict(account_no="70707073")))["id"]
        self.assertNotEqual(new, bid, "Paid account is kept; the correction is a new record")
        items = {x["id"]: x for x in self.acct.get("/api/bank-details").json()["items"]}
        self.assertTrue(items[bid]["archived"])
        self.assertEqual((items[bid]["account_no"], items[new]["account_no"]), ("70707072", "70707073"))
        self.assertEqual(self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()[0]["beneficiary"], new, "Sheet payees move to the corrected account")
        with connect() as db:
            self.assertEqual(db.execute("SELECT beneficiary FROM payment WHERE ref='EDIT-REF-1'").fetchone()[0], bid, "Payment keeps the account it was paid to")

    def test_bank_sheet_side_by_side_period_sheet_and_pc_name(self):
        self.assertEqual(self.acct.post("/api/bank-details", json=dict(name="No Bank", account_no="61616161", ifsc="UTIB0000009")).status_code, 400, "Bank name is required")
        own = self.ok(self.acct.post("/api/bank-details", json=dict(bank="SARASWAT CO-OPERATIVE BANK", name="Ravi Sample", account_no="990000000000123", ifsc="UTIB0000345")))["id"]
        body = self.manual([self.team("Ravi & Asha", (400, 19, 0, 0, 0), [dict(name="Ravi Sample", rate="8"), dict(name="Asha Sample", rate="8")])],
                           period_from="2026-06-08", period_to="2026-06-14")
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/pc-name", json=dict(pc_name="Rohan Kale")))
        for y in self.acct.get(f"/api/wage-comparisons/{cid}/payees").json():
            self.ok(self.acct.post(f"/api/wage-comparisons/payees/{y['id']}/bank", json=dict(beneficiary=own)))
        raw = self.acct.get(f"/api/wage-comparisons/{cid}/bank-sheet?paid_from=YES BANK&remark=FE WAGES")
        self.assertEqual(raw.status_code, 200, raw.text)
        grid = [[c.value for c in row] for row in load_workbook(io.BytesIO(raw.content))["Bank payments"].iter_rows()]
        head = next(r for r in grid if r and r[0] == "Sr. No")
        rows_ = [dict(zip(head, r)) for r in grid if r and isinstance(r[0], int)]
        self.assertEqual(len(rows_), 2, "One row per worker")
        first, second = rows_
        self.assertEqual((first["PC NAME"], first["H&M"], first["S&L"], first["RATE"], first["IN A/C"], first["PERIOD"]), ("Rohan Kale", 400, 19, 8, 3352, "8.6.26 to 14.6.26"))
        self.assertIsNone(second["H&M"], "Team plates are shown once")
        self.assertEqual((second["WORKING STAFF NAME"], second["BANK HOLDER NAME"], second["ACCOUNT NUMBER"], second["BANK"]),
                         ("Asha Sample", "Ravi Sample", "990000000000123", "SARASWAT CO-OPERATIVE BANK"))
        self.assertEqual(second["PARTICULARS"], "FE WAGES FROM 8.6.26 to 14.6.26 (419@8) FOR ASHA SAMPLE")
        self.assertEqual((second["PAID FROM (BANK/GPAY)"], second["REMARK"]), ("YES BANK", "FE WAGES"))
        flat = [c for r in grid for c in r]
        self.assertIn("Total plates: 419", flat)
        week = self.acct.get("/api/bank-sheets?start=2026-06-08&end=2026-06-14")
        self.assertEqual(week.status_code, 200, week.text)
        self.assertIn("Asha Sample", [c.value for row in load_workbook(io.BytesIO(week.content))["Bank payments"].iter_rows() for c in row])
        self.assertEqual(self.acct.get("/api/bank-sheets?start=2030-01-01&end=2030-01-07").status_code, 400)
        self.assertNotEqual(self.field.get("/api/bank-sheets?start=2026-06-08&end=2026-06-14").status_code, 200, "Finance only")

    def _approved_with_bank(self, label, payees, start, end):
        body = self.manual([self.team(label, (10, 0, 0, 0, 0), [dict(name=n, rate="5") for n in payees])], period_from=start, period_to=end)
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v())))
        self.checks("wage", cid)
        self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
        ys = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        for n, y in enumerate(ys):
            bid = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Pay Bank", name=y["name"], account_no=f"4{cid:04d}{n:04d}", ifsc="UTIB0000100")))["id"]
            self.ok(self.acct.post(f"/api/wage-comparisons/payees/{y['id']}/bank", json=dict(beneficiary=bid)))
        return cid, self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()

    def test_revision_rechecks_original_and_shared_payment_references(self):
        cid, workers = self._approved_with_bank("Revision check", ["One", "Two"], "2026-03-08", "2026-03-14")
        def action(sid, step):
            url = f"/api/wage-comparisons/{sid}"
            version = self.ok(self.acct.get(url))["version"]
            client = self.sig if step == "Approve" else self.acct
            return client.post(url+"/action", json=dict(action=step, version=version, note="Review source"))
        revised = self.ok(action(cid, "Revise"))["id"]
        self.ok(action(revised, "Submit"))
        self.checks("wage", revised)
        batch = self.ok(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-03-15",
            items=[dict(payee=w["id"], utr="SHARED8871") for w in workers])))
        blocked = action(revised, "Approve")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("recorded payments", blocked.text)
        self.assertIn("recorded payments", action(cid, "Revise").text)
        self.assertEqual(self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["status"], "Approved")
        def shared():
            return [r for r in self.ok(self.acct.get("/api/reports/payment-checks"))["rows"] if r[1]=="SHARED8871"]
        self.assertEqual(shared(), [], "One bulk reference within wages is valid")
        self.put("payments", self.acct, type="Company QR", person=self.w1, date="2026-03-15", amount="100",
                 ref="shared 8871", purpose="Cross-register example")
        self.assertEqual(len(shared()), 3)
        for wid in batch["ids"]:
            self.ok(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="Bank returned the transfer")))
        self.assertEqual(shared(), [])
        self.ok(action(revised, "Approve"))
        self.assertEqual(self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["status"], "Revised")
        self.assertEqual(self.field.get("/api/reports/payment-checks").status_code, 400)
        self.assertEqual(self.field.get("/api/reports/open-balances").status_code, 400)

    def test_mark_paid_bulk_reverse_and_list(self):
        cid, ys = self._approved_with_bank("Pay Team", ["Pay One", "Pay Two"], "2026-05-04", "2026-05-10")
        a, b = ys
        self.assertNotEqual(self.field.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=a["id"], utr="UTR0001")])).status_code, 200, "Finance only")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2099-01-01", items=[dict(payee=a["id"], utr="UTR0001")])).status_code, 400, "No future dates")
        paid_before = Decimal({m["key"]: m for m in self.acct.get("/api/dashboard").json()["metrics"]}["paid"]["value"])
        r = self.ok(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", paid_from="YES BANK", items=[dict(payee=a["id"], utr="BULK123"), dict(payee=b["id"], utr="BULK123")])))
        self.assertEqual((r["count"], r["total"]), (2, "100"), "One bulk transfer may cover several payees")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-12", items=[dict(payee=a["id"], utr="NEW999")])).status_code, 400, "Paid once")
        status = self.acct.get("/api/wage-payments/status").json()[str(cid)]
        self.assertEqual((status["state"], status["paid"]), ("Paid", 2))
        dash = {m["key"]: m for m in self.acct.get("/api/dashboard").json()["metrics"]}
        self.assertEqual(Decimal(dash["paid"]["value"]) - paid_before, Decimal("100"), "Overview counts wage payments as paid")
        paid = self.acct.get(f"/api/wage-comparisons/{cid}/payees").json()
        self.assertEqual({x["utr"] for x in paid}, {"BULK123"})
        listed = self.acct.get("/api/wage-payments?search=BULK123").json()
        self.assertEqual((listed["count"], listed["total"]), (2, "100"))
        wid = listed["items"][0]["id"]
        self.assertEqual(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="")).status_code, 400, "Reason required")
        self.ok(self.acct.post(f"/api/wage-payments/{wid}/reverse", json=dict(reason="Returned by bank")))
        self.assertEqual(self.acct.get("/api/wage-payments/status").json()[str(cid)]["state"], "Part paid")
        self.assertEqual(self.acct.get("/api/wage-payments?search=BULK123").json()["count"], 1)
        self.assertEqual(self.acct.get("/api/wage-payments?search=BULK123&reversed=1").json()["items"][0]["reverse_reason"] in ("Returned by bank", ""), True)
        query = "?start=2026-05-12&end=2026-05-12&ulb=Sample%20Nagar%20Panchayat"
        ledger = self.ok(self.acct.get("/api/reports/recorded-payments"+query))["rows"]
        self.assertEqual(len([r for r in ledger if r[3] in ("Pay One", "Pay Two")]), 1)
        dash = self.ok(self.acct.get("/api/dashboard"+query))
        self.assertEqual(sum(Decimal(r[-1]) for r in ledger), Decimal(next(m["value"] for m in dash["metrics"] if m["key"]=="paid")))
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        skipped = self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/claims", json=dict(version=version)))["skipped"]
        self.assertEqual(sum("already paid" in reason for reason in skipped), 1)
        cid2, ys2 = self._approved_with_bank("Other Team", ["Other One"], "2026-05-04", "2026-05-10")
        self.assertEqual(self.acct.post("/api/wage-payments", json=dict(paid_on="2026-05-13", items=[dict(payee=ys2[0]["id"], utr="BULK123")])).status_code, 400, "UTR from another transfer is refused")
        raw = self.acct.get("/api/wage-payments/xlsx?search=Pay")
        self.assertEqual(raw.status_code, 200)

    def test_tick_and_pay_wages(self):
        """Pay wages: the due list, the bank sheet of the ticked workers, marking them paid, and the same sheet for the paid ones."""
        import bank_details
        cid, ys = self._approved_with_bank("Tick Team", ["Tick One", "Tick Two"], "2026-01-05", "2026-01-11")
        one_, two = sorted(ys, key=lambda y: y["name"])
        kid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Tick Late", account_no="6677889900", ifsc="SBIN0006677", bank="SBI")))["id"]
        bid = self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Tick Nagar", worker="Tick Late", work_from="2026-01-05", work_to="2026-01-05",
                                                                               added_on="2026-01-09", plates="4", rate="5", reason="Book came late")))["id"]
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="bank", beneficiary=kid)))
        due = lambda: {x["id"]: x for x in self.ok(self.acct.get("/api/wage-payments/due"))["items"]}
        late = f"BP-{bid}"
        self.assertNotIn(late, due(), "Not approved yet")
        self.ok(self.sig.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")))
        found = due()
        self.assertEqual((found[str(one_["id"])]["sheet"], found[str(one_["id"])]["ready"], found[late]["amount"], found[late]["last4"]), (cid, True, "20", "9900"))
        for client in (self.field, self.sig, self.coord):
            self.assertEqual(client.get("/api/wage-payments/due").status_code, 400)
            self.assertEqual(client.get(f"/api/wage-payments/chosen-sheet?payees={two['id']}").status_code, 400)
        def grid(raw):
            self.assertEqual(raw.status_code, 200, raw.text[:300])
            ws = load_workbook(io.BytesIO(raw.content)).active
            self.assertEqual([c.value or "" for c in ws[5]], bank_details.HEAD)
            return [dict(zip(bank_details.HEAD, r)) for r in ws.iter_rows(min_row=6, values_only=True) if isinstance(r[0], int)]
        # Only the ticked ones; the second of a team still shows the team's plates when the first is not ticked.
        before = grid(self.acct.get(f"/api/wage-payments/chosen-sheet?payees={two['id']},{late}&paid_from=YES BANK"))
        self.assertEqual([r["WORKING STAFF NAME"] for r in before], ["Tick Two", "Tick Late"])
        self.assertTrue(before[0]["PLATES / UNITS"])
        self.assertEqual({r["PAYMENT STATUS"] for r in before}, {"UNPAID"})
        self.assertEqual(self.acct.get("/api/wage-payments/chosen-sheet?payees=").status_code, 400)
        self.assertEqual(self.acct.get("/api/wage-payments/chosen-sheet?payees=x").status_code, 400)
        pay = lambda *ids, day="2026-01-13": self.acct.post("/api/wage-payments", json=dict(paid_on=day, paid_from="YES BANK", items=[dict(payee=i) for i in ids]))
        self.assertIn("listed twice", pay(two["id"], str(two["id"])).json()["detail"])
        done = self.ok(pay(str(two["id"]), late))
        self.assertEqual((done["count"], Decimal(done["total"])), (2, Decimal(two["amount"]) + 20))
        self.assertIn("Already marked paid", pay(late).json()["detail"])
        self.assertIn("no longer be paid", self.acct.get(f"/api/wage-payments/chosen-sheet?payees={two['id']}").json()["detail"])
        self.assertEqual({k for k in due() if k in (str(one_["id"]), str(two["id"]), late)}, {str(one_["id"])})
        # One wrong row and nobody is marked.
        self.assertEqual(pay(one_["id"], late).status_code, 400)
        self.assertIn(str(one_["id"]), due())
        # The same sheet after paying, with the account it was really paid to.
        other = self.ok(self.acct.post("/api/bank-details", json=dict(name="Tick Changed", account_no="1010101010", ifsc="SBIN0006677", bank="SBI")))["id"]
        with connect() as db:
            db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE id=?", (other, two["id"])); db.commit()
        after = grid(self.acct.get("/api/wage-payments/xlsx?start=2026-01-13&end=2026-01-13"))
        self.assertEqual({r["WORKING STAFF NAME"] for r in after}, {"Tick Two", "Tick Late"})
        for b in before:
            a = next(r for r in after if r["PAYEE ID"] == b["PAYEE ID"])
            self.assertEqual((a["PAID ON"], a["PAYMENT STATUS"]), ("13.1.26", "PAID"))
            same = [k for k in b if k not in ("Sr. No", "PAID ON", "PAYMENT STATUS", "", "RELATION")]
            self.assertEqual({k: a[k] for k in same}, {k: b[k] for k in same})

    def test_same_wages_are_not_paid_twice(self):
        dates = ("2026-02-02", "2026-02-08")
        cid, ys = self._approved_with_bank("Twice Team", ["Twice Worker"], *dates)
        pay = lambda y, day: self.acct.post("/api/wage-payments", json=dict(paid_on=day, items=[dict(payee=y["id"], utr="")]))
        self.assertIn("before the work began", pay(ys[0], "2020-01-01").json()["detail"])
        self.ok(pay(ys[0], "2026-02-10"))
        one = lambda name: [self.team("Any team", (5, 0, 0, 0, 0), [dict(name=name, rate="8")])]
        post = lambda name, start, end, **more: self.acct.post("/api/wage-comparisons", json=self.manual(one(name), period_from=start, period_to=end, **more))
        again = post("twice  worker.", "2026-02-08", "2026-02-14")
        self.assertEqual(again.status_code, 400)
        self.assertIn(f"already on wage sheet WC-{cid:05d}", again.json()["detail"])
        # Other dates, another ULB and another worker are all fine.
        self.ok(post("Twice Worker", "2026-02-09", "2026-02-14"))
        self.ok(post("Twice Worker", *dates, ulb="Another Nagar Panchayat"))
        other = self.ok(post("Someone Else", *dates))["id"]
        # A sheet saved before this check existed is still stopped when it is sent.
        with connect() as db:
            db.execute("UPDATE wage_comparison_payee SET name='Twice Worker' WHERE line IN (SELECT id FROM wage_comparison_line WHERE comparison=?)", (other,))
            db.commit()
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{other}"))["version"]
        sent = self.acct.post(f"/api/wage-comparisons/{other}/action", json=dict(action="Submit", bank_note="Paid in cash", version=version))
        self.assertEqual(sent.status_code, 400)

    def test_upload_filled_sheet_marks_rows_paid(self):
        cid, ys = self._approved_with_bank("Upload Team", ["Up One", "Up Two"], "2026-04-06", "2026-04-12")
        raw = self.acct.get("/api/bank-sheets?start=2026-04-06&end=2026-04-12")
        self.assertEqual(raw.status_code, 200, raw.text)
        book = load_workbook(io.BytesIO(raw.content))
        sheet = book["Bank payments"]
        head = None
        for row in sheet.iter_rows():
            values = [c.value for c in row]
            if values and values[0] == "Sr. No":
                head = values
                continue
            if head and isinstance(values[0], int):
                rec = dict(zip(head, row))
                if rec["WORKING STAFF NAME"].value == "Up One":
                    rec["PAID ON"].value = "14.4.26"
        out = io.BytesIO(); book.save(out)
        doc = self.upload("filled.xlsx", out.getvalue(), self.acct)
        preview = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertEqual([x["name"] for x in preview["ready"]], ["Up One"])
        self.assertEqual(preview["ready"][0]["paid_on"], "2026-04-14")
        done = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc, commit=True)))
        self.assertEqual(done["count"], 1)
        again = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertEqual((again["ready"], again["skipped"][0]["reason"]), ([], "Already marked paid."))
        unpaid = load_workbook(io.BytesIO(self.acct.get("/api/bank-sheets?start=2026-04-06&end=2026-04-12").content))["Bank payments"]
        names = [c.value for row in unpaid.iter_rows() for c in row]
        self.assertIn("Up Two", names)
        self.assertNotIn("Up One", names, "The weekly sheet lists unpaid rows by default")

    def test_wage_sheets_follow_the_office_layout(self):
        """Same headings, places and formulas as the office's own two sheets, with exactly the approved amounts."""
        def grid(raw, tab, values=True):
            return load_workbook(io.BytesIO(raw), data_only=values)[tab]
        holder = self.ok(self.acct.post("/api/bank-details", json=dict(bank="Layout Bank", name="Chitra Layout", account_no="00880011220033", ifsc="UTIB0000101")))["id"]
        def approve(lines, wage_type):
            body = self.manual(lines, period_from="2026-09-07", period_to="2026-09-13", wage_type=wage_type)
            cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
            v = lambda: self.acct.get(f"/api/wage-comparisons/{cid}").json()["version"]
            draft = self.acct.get(f"/api/wage-comparisons/{cid}/report").content
            self.ok(self.acct.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=v())))
            self.checks("wage", cid)
            self.ok(self.sig.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=v())))
            for y in self.acct.get(f"/api/wage-comparisons/{cid}/payees").json():
                self.ok(self.acct.post(f"/api/wage-comparisons/payees/{y['id']}/bank", json=dict(beneficiary=holder)))
            return cid, draft
        pair = [dict(name="Asha Layout", rate="7.5"), dict(name="Chitra Layout", rate="7.5")]
        contractor = dict(self.team("Gita Layout", (586, 0, 0, 0, 0), [dict(name="Gita Layout", rate="16")]), role="Contractor")
        fe, _ = approve([dict(self.team("FE pair", (201, 0, 0, 0, 0), pair), role="FE")], "Regular wages")
        with connect() as db:  # as an FE wage from Scanify is kept: the team's rate, and each worker's share in rupees
            db.execute("UPDATE wage_comparison SET wage_type='FE wages' WHERE id=?", (fe,))
            db.execute("UPDATE wage_comparison_line SET team_rate='15' WHERE comparison=?", (fe,))
            db.execute("UPDATE wage_comparison_payee SET rate=amount,units='1',unrounded=amount WHERE line IN (SELECT id FROM wage_comparison_line WHERE comparison=?)", (fe,))
            db.commit()
        self.ok(self.acct.post(f"/api/wage-comparisons/{fe}/pc-name", json=dict(pc_name="Layout PC")))
        cid, draft = approve([self.team("Asha and Chitra", (400, 60, 20, 13, 0), pair), contractor], "Regular wages")

        ws = grid(draft, "Wages 7-13.9.26")
        self.assertIn("NOT APPROVED", ws["A1"].value)
        self.assertEqual(ws["Y6"].value, "BANK DETAILS MISSING")

        dates = "?start=2026-09-07&end=2026-09-13&paid_from=YES BANK"
        got = {k: self.acct.get(f"/api/wage-reports/{k}{dates}") for k in ("regular", "fe")}
        self.assertIn('"Wages Sheet 7.9 to 13.9.26.xlsx"', got["regular"].headers["content-disposition"])
        raw, fe_raw = got["regular"].content, got["fe"].content
        self.assertEqual(load_workbook(io.BytesIO(raw)).sheetnames, ["Wages 7-13.9.26"], "One file, one sheet")
        self.assertEqual(load_workbook(io.BytesIO(fe_raw)).sheetnames, ["FE-Working (7.9 to 13.9.26)"], "One file, one sheet")
        self.assertEqual(load_workbook(io.BytesIO(self.acct.get("/api/bank-sheets" + dates).content)).sheetnames, ["Bank payments"])
        self.assertEqual(self.acct.get("/api/wage-reports/fe?start=2030-01-01&end=2030-01-07").status_code, 400)
        self.assertNotEqual(self.field.get("/api/wage-reports/regular" + dates).status_code, 200, "Finance only")
        import wage_comparisons
        with connect() as db:
            seen, full = (wage_comparisons.report(db, u, cid)[0] for u in (dict(id=1, role="Signatory", approver=True), dict(id=1, role="Verifier")))
        self.assertIsNone(load_workbook(io.BytesIO(seen)).active["Z6"].value, "No bank accounts for the final approver")
        self.assertTrue(load_workbook(io.BytesIO(full)).active["Z6"].value, "The accountant sees them")
        ws, formulas = grid(raw, "Wages 7-13.9.26"), grid(raw, "Wages 7-13.9.26", False)
        self.assertEqual((ws["A1"].value, ws["A2"].value), ("WAGES", "For the period 7.9.26 to 13.9.26 etc."))
        self.assertEqual([ws[c + "5"].value.strip() for c in "ABDTUV"], ["Sr. No.", "Name", "ULB", "Net Amount", "Remark / Rate Per day", "Submission Period"])
        self.assertEqual([ws.cell(5, n).value.strip() for n in range(24, 33)],
                         ["DATE", "Payment Dep. on A/c.", "ACCOUNT NUMBER", "IFSC CODE", "BANK", "Amount", "Narration", "Work Place", "BANK"])
        self.assertIn("M6:M7", [str(x) for x in ws.merged_cells.ranges], "Team plates are one cell")
        self.assertEqual([ws[c + "6"].value for c in "GHIJMNOT"], [400, 60, 20, 13, 493, ws["N6"].value, 3698, 3698])
        self.assertEqual((formulas["O7"].value, formulas["T7"].value, formulas["AC7"].value), ("=ROUND(M6*7.5,0)", "=+O7+R7+Q7+S7", "=+T7"))
        self.assertEqual(ws["U6"].value, "Plate Work @15/- per plate (50% Sharing work)")
        self.assertEqual(ws["AD6"].value, "Wages from 7.9.26 to 13.9.26 (493 plates), Plate Work @15/- per plate (50% Sharing work) For Asha Layout")
        self.assertFalse(ws["AD7"].value.endswith("Layout"), "Paid to the worker's own account")
        self.assertEqual((ws["Y6"].value, ws["Z6"].value, ws["AF6"].value), ("CHITRA LAYOUT", "00880011220033", "YES BANK"))
        self.assertTrue(ws["AI6"].value.startswith("BEING WAGES WORKED BY ASHA LAYOUT FOR RS.3698/- FOR "))
        flat = {c.value: c for row in ws.iter_rows() for c in row if c.value is not None}
        self.assertIn("LIST-1 OF PLATE WORK BY CONTRACTORS", flat)
        net = flat["NET AMOUNT :"].row
        self.assertEqual([ws[f"T{net + n}"].value for n in (0, 1)], [3698 * 2 + 9376, 493 + 586])
        gross = flat["Gross :  "].row
        self.assertEqual((ws[f"AC{gross}"].value, ws[f"AD{gross}"].value), (16772, 0), "Bank amounts equal the wages")

        ws, formulas = grid(fe_raw, "FE-Working (7.9 to 13.9.26)"), grid(fe_raw, "FE-Working (7.9 to 13.9.26)", False)
        self.assertEqual((ws["A1"].value, ws["A2"].value), ("FE-WEEKLY WAGES", "7.9.2026 TO 13.9.2026"))
        self.assertEqual([ws.cell(3, n).value.strip() for n in range(1, 11)], ["PC NAME", "REMARK", "WORKING STAFF", "H&M", "RATE", "S&L", "RATE", "IN A/C.", "PERIOD", "ULB"])
        self.assertEqual([ws[c + "4"].value for c in "ACDEH"], ["LAYOUT PC", "ASHA LAYOUT", 201, 7.5, 1508])
        self.assertEqual((formulas["H4"].value, formulas["H5"].value, formulas["Q5"].value), ("=ROUND(+(D4*E4)+(F4*G4),0)", "=+H4", "=+H5"))
        self.assertEqual(ws["R4"].value, "FE WAGES FROM 7.9.26 to 13.9.26 (201@7.5) FOR ASHA LAYOUT")
        self.assertEqual((ws["C8"].value, ws["D8"].value, ws["H8"].value, ws["R8"].value, ws["H11"].value), ("No.of Team : 1", 201, 3016, 0, 201))
        for sheet, file in ((ws, fe_raw), (grid(raw, "Wages 7-13.9.26"), raw)):
            calculated = grid(file, sheet.title, False)
            empty = [c.coordinate for row in calculated.iter_rows() for c in row if c.data_type == "f" and sheet[c.coordinate].value is None and not str(c.value).startswith("=IF(")]
            self.assertEqual(empty, [], "Every formula carries its answer, for Protected View and phones")

    def test_employee_picker_lists_known_employees(self):
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO scanify_ulb(app_id,name,first_seen,last_seen,created,modified) VALUES('9901','Picker Nagar Parishad','x','x','x','x')")
            db.execute("INSERT OR IGNORE INTO scanify_employee(app_id,qr_emp_id,name,first_seen,last_seen,created,modified) VALUES('9901',4411,'Picker Employee','x','x','x','x')")
            db.commit()
        found = self.ok(self.acct.get("/api/bank-details/employees?source=Scanify&search=picker"))
        self.assertIn(dict(name="Picker Employee", code="4411", ulb="Picker Nagar Parishad", source="Scanify", has_bank=False), found["employees"])
        self.assertEqual(self.ok(self.acct.get("/api/bank-details/employees?source=FE&search=picker"))["employees"], [], "Filtered by source")
        self.assertEqual(self.ok(self.acct.get("/api/bank-details/employees?ulb=Other ULB&search=picker"))["employees"], [], "Filtered by ULB")
        self.assertNotEqual(self.field.get("/api/bank-details/employees").status_code, 200, "Finance only")

class ExpensePolicies(Base):
    def test_expense_sheet_audit_and_budget(self):
        self.confirm("auto_band_chart")
        self.put("people", name="Sheet reviewer", role="Auditor", login="sheet-audit", password="review-only-secret")
        reviewer = self.login("sheet-audit", "review-only-secret")
        doc = self.upload("fixture-trip.txt", b"Fixture trip only", self.field)
        cid = self.put("claims", client=self.field, kind="Expenses", person=self.w1, ulb="Sample Nagar Panchayat",
                       title="Trip expenses", start="2026-08-01", end="2026-08-01", stated_total="90",
                       lines=[dict(category="Auto", date="2026-08-01", gross="90", source=doc)])
        path = f"/api/expense-audit/{cid}"
        self.assertNotEqual(self.field.get(path).status_code, 200)
        record = self.ok(reviewer.get(path))
        self.assertEqual(record["stated_total"], "90")
        self.ok(reviewer.post(path+"/budget", json=dict(version=record["version"], allocated="60", reference="Fixture allocation")))
        record = self.ok(reviewer.get(path))
        self.assertEqual(record["budget"]["remaining"], "-30")
        url = path+"/lines/"+str(record["lines"][0]["id"])
        body = dict(version=record["version"], decision="Accepted", passing="50", verified_km="3", source=doc, note="Verified trip distance")
        self.assertEqual(self.ok(reviewer.post(url+"?preview=true", json=body))["eligible"], "50")
        self.ok(reviewer.post(url, json=body))
        self.assertNotEqual(reviewer.post(url, json=body).status_code, 200)
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["projected_balance"],record["balance"]), ("40","50","90"))
        self.assertEqual(record["budget"]["after_review"], "10")
        self.assertEqual(reviewer.get(path+f"/evidence/{doc}").content, b"Fixture trip only")
        self.ok(reviewer.post(url, json={**body,"version":record["version"],"decision":"Clarification requested"}))
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["hold_amount"]), ("0","90"))
        self.ok(reviewer.post(url, json={**body, "version": record["version"]}))
        record = self.ok(reviewer.get(path))
        did = next(d["id"] for d in record["lines"][0]["deductions"] if d["status"] == "Proposed")
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction",
                         version=record["version"], deduction=did)))
        record = self.ok(reviewer.get(path))
        self.assertEqual((record["pending"],record["balance"],record["deductions"]), ("0","50","40"))

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        r = cls.acct.post("/api/policies", json={"load_reference": True})
        r.raise_for_status()
        cls.policies = {p["code"]: p for p in cls.acct.get("/api/policies").json()["policies"] if p["status"] == "Pending confirmation"}

    def confirm(self, code, start="2026-01-01"):
        current = [p for p in self.acct.get("/api/policies").json()["policies"] if p["code"] == code]
        if any(p["status"] == "Confirmed" for p in current):
            return
        pid = next(p["id"] for p in current if p["status"] == "Pending confirmation")
        self.assertNotEqual(self.acct.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from=start, note="x")).status_code, 200, "Signatory only")
        self.ok(self.sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from=start, note="Approved by management, ref FIX-1")))

    def evaluate(self, **line):
        return self.ok(self.acct.post("/api/expenses/evaluate", json={"date": "2026-08-10", **line}))

    def expense(self, lines, when=("2026-08-01", "2026-08-10"), person=None):
        body = dict(kind="Expenses", person=person or self.w1, ulb="Sample Nagar Panchayat", beneficiary=self.b1, title="Fixture expense sheet",
                    start=when[0], end=when[1], lines=lines)
        return self.put("claims", client=self.acct, **body)

    def test_a_pending_policies_are_not_applied(self):
        self.assertIn("petrol_per_km", self.policies)
        result = self.evaluate(category="Petrol", claimed="200", verified_km="80", has_evidence=True, date="2025-12-31")
        self.assertIsNone(result["eligible"])
        self.assertTrue(any("No confirmed" in i for i in result["issues"]))

    def test_reference_example_petrol_deduction_is_proposed_until_approved(self):
        self.confirm("petrol_per_km")
        self.confirm("water_bottle")
        self.confirm("auto_band_chart")
        lines = [dict(date="2026-08-02", category="Petrol", gross="200", source=self.doc, description="Four local journeys of 20 km",
                      fields=dict(tracko_km="80", distance_km="80", bill_number="PB-1001", vendor="Fixture Fuel", bill_date="2026-08-02")),
                 dict(date="2026-08-03", category="Xerox", gross="180", source=self.doc, description="Copies"),
                 dict(date="2026-08-04", category="Travelling", gross="2298", source=self.doc, description="Train and bus"),
                 dict(date="2026-08-05", category="Water bottle", gross="120", description="Six days", fields=dict(days="6")),
                 dict(date="2026-08-06", category="Auto", gross="240", description="Station to office", fields=dict(distance_km="22")),
                 dict(date="2026-08-07", category="Other expenses", gross="290", source=self.doc, description="Courier")]
        cid = self.expense(lines)
        check = self.ok(self.acct.get(f"/api/claims/{cid}/policy-check"))
        self.assertEqual(check["summary"]["claimed"], "3328")
        petrol = next(l for l in check["lines"] if l["category"] == "Petrol")
        self.assertEqual((petrol["eligible"], petrol["proposed_deduction"]), ("169.60", "30.40"))
        other = next(l for l in check["lines"] if l["category"] == "Other expenses")
        self.assertTrue(other["manual_review"], "Other expenses still need their own verification")
        self.assertEqual(next(l for l in check["lines"] if l["category"] == "Auto")["eligible"], "240")
        self.ok(self.acct.post(f"/api/claims/{cid}/policy-deductions", json=dict(version=check["version"], source=self.doc)))
        claim = self.sig.get(f"/api/claims/{cid}").json()
        proposed = [d for d in claim["deduction_rows"] if d["status"] == "Proposed"]
        self.assertEqual([d["amount"] for d in proposed], ["30.40"])
        url = "/api/reports/deduction-report?start=2026-08-02&end=2026-08-02&status="
        ref = f"FL-{cid:05d}"
        self.assertEqual([r[5] for r in self.ok(self.acct.get(url+"proposed"))["rows"] if r[0]==ref], ["30.40"])
        self.assertFalse([r for r in self.ok(self.acct.get(url+"Approved"))["rows"] if r[0]==ref])
        lines = self.ok(self.acct.get("/api/reports/expense-register?start=2026-08-03&end=2026-08-03"))["rows"]
        self.assertEqual([r[5] for r in lines if r[0]==ref], ["Xerox"])
        self.assertEqual(claim["balance"], "3328", "A proposed deduction does not reduce the balance")
        again = self.acct.get(f"/api/claims/{cid}/policy-check").json()
        self.assertEqual(self.acct.post(f"/api/claims/{cid}/policy-deductions", json=dict(version=again["version"], source=self.doc)).status_code, 400, "No duplicate proposals")
        self.assertNotEqual(self.acct.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction", deduction=proposed[0]["id"], version=claim["version"])).status_code, 200)
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve deduction", deduction=proposed[0]["id"], version=claim["version"])))
        self.assertEqual(self.sig.get(f"/api/claims/{cid}").json()["balance"], "3297.60")

    def test_auto_band_boundaries(self):
        self.confirm("auto_band_chart")
        cases = {"1.50": "30", "1.51": "40", "2.50": "40", "2.51": "50", "10.50": "120", "23.50": "250", "0": "30"}
        for km, expected in cases.items():
            self.assertEqual(self.evaluate(category="Auto", claimed="500", claimed_km=km)["eligible"], expected, km)
        self.assertEqual(self.evaluate(category="Auto", claimed="25", claimed_km="1.2")["eligible"], "25", "The lower of claim and band")
        for km in ("23.51", "30", "2.505"):
            result = self.evaluate(category="Auto", claimed="300", claimed_km=km)
            self.assertIsNone(result["eligible"], km)
            self.assertTrue(result["manual_review"])
        self.assertTrue(self.evaluate(category="Auto", claimed="40", claimed_km="2", separate_auto=True)["manual_review"])

    def test_policy_dates_and_car_authorization(self):
        self.confirm("petrol_per_km")
        pid = self.ok(self.acct.post("/api/policies", json=dict(code="petrol_per_km", params={"rate": "2.50"}, source_note="Revised petrol rate memo (fixture)")))["id"]
        self.ok(self.sig.post(f"/api/policies/{pid}", json=dict(decision="Confirm", effective_from="2026-12-01", note="Memo FIX-2")))
        self.assertEqual(self.evaluate(category="Petrol", claimed="500", verified_km="100", has_evidence=True, date="2026-11-30")["eligible"], "212.00")
        self.assertEqual(self.evaluate(category="Petrol", claimed="500", verified_km="100", has_evidence=True, date="2026-12-02")["eligible"], "250.00")
        self.confirm("car_per_km")
        car = self.evaluate(category="Car travel", claimed="700", verified_km="100", has_evidence=True)
        self.assertEqual(car["eligible"], "600")
        self.assertTrue(car["manual_review"])
        self.assertFalse(self.evaluate(category="Car travel", claimed="700", verified_km="100", has_evidence=True, authorization_ref="Director approval 4")["manual_review"])

    def test_duplicate_bills_company_payments_and_accessories(self):
        self.confirm("room_accessory")
        line = dict(date="2026-08-03", category="Stationery", gross="450", source=self.doc, description="Registers",
                    fields=dict(bill_number="INV-77", vendor="Fixture Stores", bill_date="2026-08-03"))
        first = self.expense([line])
        second = self.expense([dict(line, fields=dict(bill_number="inv 77", vendor="Fixture Stores", bill_date="2026-08-03"))], person=self.w2)
        check = self.acct.get(f"/api/claims/{second}/policy-check").json()
        self.assertTrue(any(f"FL-{first:05d}" in i for i in check["lines"][0]["issues"]), check["lines"][0]["issues"])
        preview = self.evaluate(category="Stationery", claimed="450", bill_number="INV-77", vendor="Other vendor", bill_date="2026-08-03", has_evidence=True)
        self.assertTrue(any("also appears" in i for i in preview["issues"]))
        paid = self.evaluate(category="Transportation", claimed="10000", payer="Company QR", has_evidence=True)
        self.assertEqual((paid["eligible"], paid["proposed_deduction"]), ("0", "10000"))
        fan = self.evaluate(category="Room accessories", item="Fan", qty="3", claimed="3900", unit_price="1300", has_evidence=True)
        self.assertEqual(fan["eligible"], "2500")
        self.assertTrue(self.evaluate(category="Room accessories", item="Cooler", claimed="4000", has_evidence=True)["manual_review"])

    def test_water_and_fooding_overlap(self):
        self.confirm("water_bottle")
        self.confirm("fooding_daily_rate")
        self.expense([dict(date="2026-08-20", category="Fooding", basis="Claimed amount", gross="210", description="Travel day meals", fields=dict(days="1"))],
                     when=("2026-08-20", "2026-08-20"))
        water = self.expense([dict(date="2026-08-20", category="Water bottle", gross="20", description="One bottle", fields=dict(days="1"))],
                             when=("2026-08-20", "2026-08-21"))
        check = self.acct.get(f"/api/claims/{water}/policy-check").json()
        self.assertTrue(any("Fooding also claimed" in i for i in check["lines"][0]["issues"]))
        native = self.evaluate(category="Water bottle", claimed="20", days="1", native_place="yes")
        self.assertEqual(native["eligible"], "0")
        food = self.evaluate(category="Fooding", claimed="300", days="1", unit_rate="250")
        self.assertIsNone(food["eligible"], "Rs.250 is not one of the confirmed SOP rates")
        self.assertEqual(self.evaluate(category="Fooding", claimed="700", days="2", unit_rate="310")["eligible"], "620")


class IntakeReview(Base):
    def test_document_metadata_corrections_and_verification(self):
        did = self.upload("expense whatsapp.txt", b"Expense sheet fixture: total 3328", self.acct)
        dup = self.upload("copy of sheet.txt", b"Expense sheet fixture: total 3328", self.field)
        review = self.ok(self.acct.get(f"/api/documents/{did}/review"))
        self.assertEqual(review["meta"]["status"], "Unverified")
        self.assertIn(dup, [d["id"] for d in review["duplicates"]], "Same file from another sender is flagged")
        self.assertIn("sender", review["missing"])
        self.assertEqual(self.acct.post(f"/api/documents/{did}/review", json=dict(action="Verify")).status_code, 400)
        self.ok(self.acct.post(f"/api/documents/{did}/review", json=dict(sender="Field employee (fixture)", received_at="2026-11-12T16:01",
                                                                        source_channel="WhatsApp (downloaded manually)", doc_type="Expense sheet",
                                                                        ulb="Sample Nagar Panchayat", person=self.w1, period_from="2026-08-11", period_to="2026-08-20",
                                                                        values={"total": "3328"})))
        self.ok(self.acct.post(f"/api/documents/{did}/review", json=dict(values={"total": "3330"}, action="Verify")))
        review = self.ok(self.acct.get(f"/api/documents/{did}/review"))
        self.assertEqual(review["meta"]["status"], "Verified")
        self.assertTrue(any(h["field"] == "value:total" and h["old"] == "3328" and h["new"] == "3330" for h in review["history"]))
        self.assertEqual(self.acct.post(f"/api/documents/{did}/review", json=dict(sender="changed")).status_code, 400, "Verified details are not silently edited")
        self.assertNotEqual(self.field.post(f"/api/documents/{dup}/review", json=dict(sender="x")).status_code, 200)
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim WHERE title LIKE '%whatsapp%'").fetchone()[0], 0)


class RegistersAndPayments(Base):
    def approve(self, cid):
        v = lambda: self.sig.get(f"/api/claims/{cid}").json()["version"]
        self.ok(self.acct.post(f"/api/claims/{cid}/action", json=dict(action="Verify", version=v())))
        self.ok(self.sig.post(f"/api/claims/{cid}/action", json=dict(action="Approve", version=v(), note="Fixture approval")))

    def expense(self, gross, when="2026-06-10"):
        return self.put("claims", client=self.acct, kind="Expenses", person=self.w1, ulb="Sample Nagar Panchayat", beneficiary=self.b1, title="Fixture claim",
                        start=when, end=when, lines=[dict(date=when, category="Stationery", gross=gross, source=self.doc, description="Fixture")])

    def payment(self, typ, amount, ref, when="2026-06-12", client=None, **extra):
        extra = {"person": self.w1, "beneficiary": self.b1, **extra}
        return self.put("payments", client=client or self.acct, type=typ, date=when, amount=amount, purpose="Fixture", ref=ref, **extra)

    def test_management_comparison_boundaries_permissions_and_export(self):
        for i, (when, amount) in enumerate([("2024-02-26", "500"), ("2024-02-27", "10.05"),
                                           ("2024-02-28", "0.08"), ("2024-02-29", "1.11"),
                                           ("2024-03-01", "3.02"), ("2024-03-02", "400")]):
            self.payment("Company QR", amount, f"LEAP-TEST-{i}", when=when)
        qs = "?start=2024-02-29&end=2024-03-01&ulb=Sample%20Nagar%20Panchayat"
        route = "/api/management/payments"
        data = self.ok(self.acct.get(route+qs))
        self.assertEqual((data["previous_start"], data["previous_end"], data["counts"]),
                         ("2024-02-27", "2024-02-28", [2, 2]))
        self.assertEqual(data["total"], dict(label="Recorded payments", previous="10.13", current="4.13", change="-6.00"))
        self.assertEqual(data["sources"][0]["change"], "-6.00")
        self.assertEqual(self.ok(self.acct.get(route+qs.replace("Sample", "Other")))["locations"], [])
        self.assertEqual(self.field.get(route+qs).status_code, 400)
        for start in ("2024-03-02", "2022-01-01", "2024-02-30", "0001-01-01"):
            self.assertEqual(self.acct.get(route+qs.replace("2024-02-29", start)).status_code, 400)
        report = "/api/reports/payment-comparison"+qs
        self.assertEqual(self.ok(self.acct.get(report))["rows"][0][-3:], ["10.13", "4.13", "-6.00"])
        book = load_workbook(io.BytesIO(self.acct.get(report+"&format=xlsx").content))
        self.assertEqual(list(book.active.values)[-1][-3:], (10.13, 4.13, -6))

    def test_advance_deadline_overdue_and_settlement(self):
        person = self.put("people", name="Advance Holder", role="FS", pcs=self.pcs, ulb="Sample Nagar Panchayat")
        bank = self.put("beneficiaries", self.acct, name="Advance Holder", bank="Fixture Bank", ifsc="TEST0000002", account_no="000000022")
        self.put("mappings", self.acct, person=person, beneficiary=bank, note="Fixture mapping")
        old = self.payment("Advance issued", "2000", "ADV-OLD-1", when="2026-01-05", person=person, beneficiary=bank)
        fresh = self.payment("Advance issued", "1000", "ADV-NEW-1", when=date.today().isoformat(), person=person, beneficiary=bank)
        reg = self.ok(self.acct.get("/api/registers/advances")).get("advances")
        rows = {a["ref"]: a for a in reg}
        self.assertEqual(rows["ADV-OLD-1"]["due"], "2026-01-12", "Seven days from actual issuance")
        self.assertTrue(rows["ADV-OLD-1"]["overdue"])
        self.assertFalse(rows["ADV-NEW-1"]["overdue"])
        claim = self.put("claims", client=self.acct, kind="Expenses", person=person, ulb="Sample Nagar Panchayat", beneficiary=bank, title="Settlement",
                         start="2026-01-10", end="2026-01-10", lines=[dict(date="2026-01-10", category="Stationery", gross="1500", source=self.doc, description="Fixture")])
        self.approve(claim)
        self.put("allocations", client=self.acct, payment=old, claim=claim, amount="1500")
        rows = {a["ref"]: a for a in self.acct.get("/api/registers/advances").json()["advances"]}
        self.assertEqual((rows["ADV-OLD-1"]["settled"], rows["ADV-OLD-1"]["outstanding"]), ("1500", "500"))
        self.assertIn("Expenses submitted", rows["ADV-OLD-1"]["status"])
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM claim WHERE title LIKE '%salary%'").fetchone()[0], 0, "No automatic salary deduction")

    def test_duplicate_references_partial_payments_and_allocation_limits(self):
        claim = self.expense("1000")
        self.approve(claim)
        pay = self.payment("Bank payment", "600", "UTR-FIX-0001")
        self.assertEqual(self.acct.post("/api/records/payments", json=dict(type="Bank payment", person=self.w1, beneficiary=self.b1, date="2026-06-12", amount="5", purpose="x", ref=" utr-fix-0001 ")).status_code, 409)
        self.put("allocations", client=self.acct, payment=pay, claim=claim, amount="400")
        self.assertEqual(self.acct.post("/api/records/allocations", json=dict(payment=pay, claim=claim, amount="300")).status_code, 400, "Cannot exceed what remains of the payment")
        status = {p["ref"]: p for p in self.acct.get("/api/registers/payments").json()}
        self.assertEqual((status["UTR-FIX-0001"]["status"], status["UTR-FIX-0001"]["unallocated"]), ("Partially allocated", "200"))
        payable = {p["claim"]: p for p in self.acct.get("/api/registers/payables").json()}
        self.assertEqual(payable[claim]["remaining"], "600")
        employee = self.payment("Employee paid", "300", "QR-EMP-77")
        self.assertNotEqual(self.acct.post("/api/records/allocations", json=dict(payment=employee, claim=claim, amount="300")).status_code, 200, "Employee QR never settles")
        company = self.payment("Company QR", "600", "QR-CO-77")
        self.put("allocations", client=self.acct, payment=company, claim=claim, amount="600")
        self.assertEqual(self.sig.get(f"/api/claims/{claim}").json()["stage"], "Paid")
        self.assertNotEqual(self.acct.post("/api/records/allocations", json=dict(payment=pay, claim=claim, amount="1")).status_code, 200, "No duplicate settlement")
        status = {p["ref"]: p for p in self.acct.get("/api/registers/payments").json()}
        self.assertTrue(status["QR-EMP-77"]["status"].startswith("Employee-paid"))

    def test_private_server_and_report_boundaries(self):
        from private_server import hostname, create_owner
        self.assertEqual(hostname("Ledger.Example.TS.net"), "ledger.example.ts.net")
        for invalid in ("", "*", "public.*.com", "https://example.com", "example.com:443"):
            with self.assertRaises(ValueError):
                hostname(invalid)
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_owner("Second", "other", "not-a-real-login")
        self.assertEqual(self.field.get("/api/reports/recorded-payments").status_code, 400)
        self.assertEqual(self.acct.get("/api/reports/recorded-payments?start=2026-07-01&end=2026-06-01").status_code, 400)

    def test_dashboard_keeps_amounts_separate_and_reports_export(self):
        claim = self.expense("750", when="2026-05-02")
        self.approve(claim)
        dash = self.ok(self.acct.get("/api/dashboard"))
        metrics = {m["key"]: m for m in dash["metrics"]}
        self.assertIn("approved_payable", metrics)
        self.assertIn("paid", metrics)
        self.assertNotEqual(metrics["approved_payable"]["value"], metrics["paid"]["value"])
        for name in self.acct.get("/api/reports").json():
            for fmt_ in ("json", "xlsx", "pdf"):
                response = self.acct.get(f"/api/reports/{name}?format={fmt_}")
                self.assertEqual(response.status_code, 200, f"{name} {fmt_}: {response.text[:200]}")
            if fmt_ == "pdf":
                self.assertTrue(response.content.startswith(b"%PDF"))
        audit = self.ok(self.acct.get("/api/audit?search=Allocated"))
        self.assertIsInstance(audit, list)

    def test_unauthorized_financial_actions_and_auditor(self):
        auditor = self.put("people", name="Fixture Auditor", role="Auditor", ulb="", login="auditor", password="auditor-only-secret")
        self.assertNotEqual(self.acct.post("/api/records/people", json=dict(name="x", role="Auditor", login="aud2", password="auditor-only-secret")).status_code, 200,
                            "Only a signatory creates an auditor")
        aud = self.login("auditor", "auditor-only-secret")
        self.assertEqual(aud.get("/api/reports/payment-register").status_code, 200)
        self.assertEqual(aud.get("/api/audit").status_code, 200)
        self.assertEqual(aud.get("/api/dashboard").status_code, 200)
        for path, body in (("/api/records/payments", dict(type="Bank payment", person=self.w1, beneficiary=self.b1, date="2026-06-01", amount="1", purpose="x", ref="AUD-1")),
                           ("/api/scanify/jobs", dict(kind="ulbs")), ("/api/policies", dict(load_reference=True)),
                           ("/api/wage-comparisons", dict()), ("/api/payment-batches", dict(name="x", claims=[]))):
            self.assertIn(aud.post(path, json=body).status_code, {400, 401, 403}, path)
            self.assertIn(self.field.post(path, json=body).status_code, {400, 401, 403}, path)
        for path in ("/api/dashboard", "/api/registers/payments", "/api/audit", "/api/reports/expense-register"):
            self.assertNotEqual(self.field.get(path).status_code, 200, path)
            self.assertNotEqual(self.coord.get(path).status_code, 200, path)
        claim = self.expense("10")
        self.assertNotEqual(self.field.post(f"/api/claims/{claim}/action", json=dict(action="Verify", version=self.sig.get(f"/api/claims/{claim}").json()["version"])).status_code, 200)
        v = self.sig.get(f"/api/claims/{claim}").json()["version"]
        self.ok(self.acct.post(f"/api/claims/{claim}/action", json=dict(action="Verify", version=v)))
        v = self.sig.get(f"/api/claims/{claim}").json()["version"]
        self.assertEqual(self.acct.post(f"/api/claims/{claim}/action", json=dict(action="Approve", version=v, note="x")).status_code, 400, "Accounts cannot authorize")


class FoodingWeeks(Base):
    def roster(self, week="2026-08-03", adjustment="0"):
        from datetime import date as d, timedelta
        begin = d.fromisoformat(week)
        days = [dict(date=(begin + timedelta(days=i)).isoformat(), breakfast=True, lunch=True, dinner=i < 5, reason="") for i in range(7)]
        body = dict(person=self.w1, ulb="Sample Nagar Panchayat", week_start=week, days=days, rates=dict(breakfast="50", lunch="80", dinner="80"),
                    note="Rates per coordinator message (fixture)", previous_adjustment=adjustment)
        if adjustment != "0":
            body.update(previous_week="2026-07-27", adjustment_reason="Absent on 30 July")
        return self.ok(self.acct.post("/api/fooding-rosters", json=body))["id"]

    def act(self, client, rid, action, **extra):
        v = self.acct.get(f"/api/fooding-rosters/{rid}").json()["version"]
        return client.post(f"/api/fooding-rosters/{rid}/action", json=dict(action=action, version=v, **extra))

    def test_next_week_requires_review_and_approvals_record_no_payment(self):
        rid = self.roster(adjustment="80")
        roster = self.acct.get(f"/api/fooding-rosters/{rid}").json()
        self.assertEqual((roster["gross"], roster["payable"]), ("1310", "1230"))
        self.ok(self.act(self.acct, rid, "Submit"))
        self.assertEqual(self.act(self.coord, rid, "Confirm").status_code, 400, "An adjustment needs the coordinator's note")
        self.ok(self.act(self.coord, rid, "Confirm", note="Absence confirmed"))
        self.assertNotEqual(self.act(self.acct, rid, "Approve").status_code, 200)
        with connect() as db:
            before = db.execute("SELECT count(*) FROM payment").fetchone()[0]
        self.ok(self.act(self.sig, rid, "Approve", note="Approved"))
        with connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment").fetchone()[0], before)
        nxt = self.ok(self.acct.post(f"/api/fooding-rosters/{rid}/next-week"))["id"]
        copy = self.acct.get(f"/api/fooding-rosters/{nxt}").json()
        self.assertEqual((copy["week_start"], copy["status"], copy["adjustment"]), ("2026-08-10", "Draft", "0"))
        self.assertTrue(copy["payload"]["review_required"])
        self.assertEqual(self.act(self.acct, nxt, "Submit").status_code, 400, "Copied eligibility must be reviewed")
        days = copy["payload"]["days"]
        days[2].update(breakfast=0, lunch=0, dinner=0, reason="Leave")
        self.ok(self.acct.post(f"/api/fooding-rosters/{nxt}/edit", json=dict(version=copy["version"], days=days, rates=copy["payload"]["rates"],
                                                                         note="Copied; Wednesday leave")))
        self.assertEqual(self.acct.get(f"/api/fooding-rosters/{nxt}").json()["gross"], "1100")
        self.ok(self.act(self.acct, nxt, "Submit", eligibility_reviewed=True, note="Checked leave with coordinator"))
        self.assertEqual(self.acct.post(f"/api/fooding-rosters/{nxt}/edit", json=dict(version=99, days=days)).status_code, 400)
        raw = self.acct.get(f"/api/fooding-rosters/{rid}/xlsx")
        self.assertEqual(raw.status_code, 200)


class SupervisorExpenses(Base):
    def test_renamed_draft_confirmation(self):
        url = "/api/supervisor-expenses"
        def make(name,amount,details):
            body = dict(new_supervisor=dict(name=name,pc_name="Merge PC",ulb="Test"),
                        period_start="2026-12-09",period_end="2026-12-16",
                        lines=[dict(date="2026-12-10",amounts={"Xerox":amount},details=details)])
            return self.ok(self.acct.post(url,json=body))["id"]
        dst = make("Merge A","50",{})
        src = make("Merge B","80",dict(cuts={"Xerox":"20"},category_qr={"Xerox":"30"}))
        get = lambda i:self.ok(self.acct.get(f"{url}/{i}"))
        self.assertFalse(get(dst)["renamed_pairs"])
        self.ok(self.acct.post(f"{url}/{src}",json=dict(version=get(src)["version"],name="Merge A")))
        pair = get(dst)["renamed_pairs"][0]
        self.assertEqual(get(src)["renamed_pairs"],[pair])
        body = dict(into=dst,version=pair["version"],into_version=pair["into_version"])
        merge = lambda **extra:self.acct.post(f"{url}/{src}/merge",json={**body,**extra})
        self.assertEqual(merge().status_code,400)
        self.assertEqual(merge(confirm_move=pair,version=0).status_code,400)
        self.ok(merge(confirm_move=pair))
        s=get(dst)
        self.assertEqual((len(s["lines"]),s["total"],s["settlement"]["payable"]),(2,"130","80"))
        self.assertFalse(s["renamed_pairs"])

    def test_overlapping_sheets_merge_delete_and_large_amounts(self):
        new = dict(name="Overlap Sup", pc_name="Overlap PC", ulb="Panvel")
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=new, period_start="2026-10-11", period_end="2026-10-20",
                                                                         lines=[dict(date="2026-10-20", description="test", amounts={"Other": "100000", "Xerox": "10"})])))
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["supervisor"]
        flags = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["checks"]["lines"]
        self.assertTrue(any("1,00,000" in i and "typing slip" in i for r in next(iter(flags.values())) for i in r["issues"]), "Large single amount is flagged")
        bill = dict(supervisor=sup, period_start="2026-10-11", period_end="2026-10-18", lines=[dict(date="2026-10-18", amounts={"Stationery": "5"})])
        r = self.acct.post("/api/supervisor-expenses", json=bill)
        self.assertEqual(r.status_code, 400, "Overlapping period needs a choice")
        self.assertIn("overlaps", r.json()["detail"])
        found = self.ok(self.acct.get(f"/api/supervisor-expenses/find?supervisor={sup}&start=2026-10-11&end=2026-10-18"))
        self.assertEqual([o["id"] for o in found["overlaps"]], [a["id"]])
        added = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(bill, into_sheet=a["id"])))
        self.assertEqual(added["id"], a["id"])
        wider = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup, period_start="2026-10-05", period_end="2026-10-12", into_sheet=a["id"],
                                                                             lines=[dict(date="2026-10-05", amounts={"Auto": "30"})])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{wider['id']}"))
        self.assertEqual((s["period_start"], s["period_end"], s["total"]), ("2026-10-05", "2026-10-20", "100045"), "Adding stretches the period")
        b = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(bill, overlap="separate")))
        self.assertNotEqual(b["id"], a["id"])
        self.assertEqual([o["id"] for o in self.ok(self.acct.get(f"/api/supervisor-expenses/{b['id']}"))["overlaps"]], [a["id"]])
        m = self.ok(self.acct.post(f"/api/supervisor-expenses/{b['id']}/merge", json=dict(into=a["id"])))
        merged = self.ok(self.acct.get(f"/api/supervisor-expenses/{m['id']}"))
        self.assertEqual(merged["total"], "100050")
        self.assertIn(self.acct.get(f"/api/supervisor-expenses/{b['id']}").status_code, (400, 404))
        self.assertIn("Merged", merged["history"][0]["event"])
        wb = Workbook(); ws = wb.active; ws.append(["Date", "Description", "Xerox"]); ws.append(["20/10/2026", "test", 10])
        buf = io.BytesIO(); wb.save(buf)
        self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=str(sup), period_start="2026-10-05", period_end="2026-10-20"),
                               files={"file": ("s.xlsx", buf.getvalue(), XLSX)}))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{a['id']}/delete", json=dict(reason="test entry")))
        self.assertIn(self.acct.get(f"/api/supervisor-expenses/{a['id']}").status_code, (400, 404), "A sheet with an upload can still be deleted")

    def test_supervisor_sheet_is_approved_and_paid_like_wages(self):
        from openpyxl import load_workbook
        new = dict(name="Pay Sup", pc_name="Pay PC", ulb="Panvel")
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=new, period_start="2026-09-01", period_end="2026-09-07",
                                                                         lines=[dict(date="2026-09-02", description="copies", amounts={"Xerox": "300", "Courier": "200"})])))
        sid = a["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["blockers"]), ("Draft", []))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Draft cannot be approved")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=s["version"])))
        locked = self.acct.post(f"/api/supervisor-expenses/{sid}", json=dict(version=s["version"] + 1, note="x"))
        self.assertEqual(locked.status_code, 400)
        self.assertIn("sent for approval", locked.json()["detail"])
        r = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-09-01", period_end="2026-09-07",
                                                                lines=[dict(date="2026-09-03", amounts={"Xerox": "5"})]))
        self.assertEqual(r.status_code, 400, "No bill can be added to a sheet waiting for approval")
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Checks come first")
        self.checks("expense", sid)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400, "Accounts cannot approve")
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="checked bills")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["approved_amount"], s["pay"]["balance"]), ("Unpaid", "500", "500"))
        pay = dict(signed_sheet=True, paid_on="2026-09-10", paid_from="YES BANK", items=[dict(sheet=sid, utr="FSUTR0001", amount="200")])
        due = lambda: next((x for x in self.ok(self.acct.get("/api/supervisor-payments/due"))["items"] if x["id"] == sid), None)
        self.assertEqual((due()["ready"], due()["balance"]), (False, "500"))
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=pay).status_code, 400, "Bank account needed first")
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").status_code, 400)
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Pay Sup", account_no="12345678901", ifsc="SBIN0001234", bank="STATE BANK OF INDIA",
                                                                    source="Field supervisor")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bid)))
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").status_code, 200)
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(pay, signed_sheet=False)).status_code, 400)
        self.assertEqual((due()["ready"], due()["last4"], "account_no" in due()), (True, "8901", False))
        self.ok(self.acct.post("/api/supervisor-payments", json=pay))
        self.assertEqual((due()["paid"], due()["balance"]), ("200", "300"))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["paid"], s["pay"]["balance"]), ("Part paid", "200", "300"))
        open_rows = self.ok(self.acct.get("/api/reports/open-balances"))["rows"]
        self.assertEqual(next(r[6:] for r in open_rows if r[0]==f"FS-{sid:05d}"), ["500", "200", "300", "0"])
        # The same approved amount, transfer and balance must reach the read API.
        key = f"expense-{sid}"
        outstanding = self.ok(self.acct.get("/api/v1/payables"))
        item = next(x for x in outstanding if x["key"] == key)
        self.assertEqual((item["state"], item["approved"], item["paid"], item["left"]),
                         ("Part paid", "500", "200", "300"))
        query = dict(type="expense", status="Part paid", q=s["name"])
        work = self.ok(self.acct.get("/api/v1/work", params=query))
        self.assertIn(key, {x["key"] for x in work["items"]})
        self.assertEqual(self.ok(self.field.get("/api/v1/work", params=query))["items"], [])
        ledger = self.ok(self.acct.get("/api/v1/ledger", params={"q": "FSUTR0001"}))
        self.assertEqual(ledger["total"], 1)
        self.assertEqual(ledger["items"][0]["record_id"], sid)
        totals = self.ok(self.acct.get("/api/v1/ledger/total", params={"q": "FSUTR0001"}))
        self.assertEqual((totals["total"], totals["count"]), ("200", 1))
        for route in ("payables", "ledger", "ledger/total"):
            self.assertIn(self.field.get("/api/v1/" + route).status_code, (400, 403))
        over = self.acct.post("/api/supervisor-payments", json=dict(pay, items=[dict(sheet=sid, utr="FSUTR0002", amount="301")]))
        self.assertIn("more than", over.json()["detail"])
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(pay, items=[dict(sheet=sid, utr="FSUTR0001")])).status_code, 400, "UTR reuse")
        self.assertIn("Cancel those payments", self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="redo")).json()["detail"])
        # The rest is paid by uploading the filled bank payment sheet (weekly sheet).
        one = self.acct.get(f"/api/supervisor-payments/chosen-sheet?sheets={sid}")
        self.assertEqual(one.status_code, 200)
        cells = [c.value for r in load_workbook(io.BytesIO(one.content)).active.iter_rows() for c in r]
        self.assertIn("12345678901", cells)
        self.assertNotIn("upload", " ".join(str(c) for c in cells).lower())
        self.assertEqual(self.acct.get("/api/supervisor-payments/chosen-sheet?sheets=").status_code, 400)
        raw = self.acct.get("/api/supervisor-payments/bank-sheet?start=2026-09-01&end=2026-09-30")
        self.assertEqual(raw.status_code, 200)
        book = load_workbook(io.BytesIO(raw.content)); ws = book.active
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "SHEET ID" in row)
        names = [c.value for c in ws[head]]
        row = next(r for r in ws.iter_rows(min_row=head + 1) if r[names.index("SHEET ID")].value == sid)
        self.assertEqual(row[names.index("AMOUNT")].value, 300)
        row[names.index("PAID ON")].value = "12.9.26"
        out = io.BytesIO(); book.save(out)
        doc = self.upload("fs-filled.xlsx", out.getvalue(), self.acct)
        self.assertIn("Expenses > Pay supervisors", self.acct.post("/api/wage-payments/import", json=dict(document=doc)).json()["detail"])
        preview = self.ok(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc)))
        self.assertEqual([(x["sheet"], x["amount"], x["paid_on"]) for x in preview["ready"]], [(sid, "300", "2026-09-12")])
        self.assertEqual(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc, commit=True)).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-payments/import", json=dict(document=doc, commit=True, signed_sheet=True)))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["balance"]), ("Paid", "0"))
        listed = self.ok(self.acct.get("/api/supervisor-payments?search=Pay%20Sup"))
        self.assertEqual((listed["count"], listed["total"]), (2, "500"))
        self.assertEqual(self.acct.get("/api/supervisor-payments/xlsx").status_code, 200)
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses?pc=Pay%20PC"))["items"] if x["id"] == sid)
        self.assertEqual(row["state"], "Paid")
        first = next(x for x in listed["items"] if x["utr"] == "FSUTR0001")
        self.assertEqual(self.acct.post(f"/api/supervisor-payments/{first['id']}/reverse", json=dict(reason="no")).status_code, 400, "Reason needed")
        self.ok(self.acct.post(f"/api/supervisor-payments/{first['id']}/reverse", json=dict(reason="returned by bank")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["balance"]), ("Part paid", "200"))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/delete", json=dict(reason="x")).status_code, 400, "Approved sheet cannot be deleted")
        self.assertIn("Waiting for approval", self.ok(self.acct.get("/api/supervisor-payments/counts")))

    def test_real_settlement_nilesh_wavare_aug_2026(self):
        """The paper settlement of 18-22 Aug 2026: 5872.31 less 418 cuts, less 2000 advance, less 3000 QR = 454.31 (kept exact: rounding is off)."""
        from openpyxl import load_workbook
        L = lambda d, desc, amounts, cuts=None, km=None, mode="": dict(date=f"2026-08-{d}", description=desc, amounts=amounts, payment_mode=mode,
                                                                    details=dict(**({"cuts": cuts} if cuts else {}), **({"km": km} if km else {})))
        lines = [L(18, "Wanadongri (DMART) to Railway station", {"Water bottle": "20", "Auto": "292.31", "Fooding": "150"}, {"Fooding": "10"}),
                 L(19, "CSMT to Panvel station", {"Travelling": "20", "Water bottle": "60", "Hotel / Lodge": "1000", "Fooding": "310"}),
                 L(19, "Panvel station to Shiva Complex", {"Auto": "60"}, {"Auto": "24"}, "1.4"),
                 L(19, "Shiva Complex to PMC", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(19, "PMC to Shiva complex", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(20, "Shiva Complex to PMC", {"Water bottle": "60", "Auto": "80", "Hotel / Lodge": "1000", "Fooding": "310"}, {"Auto": "20"}, "3"),
                 L(20, "PMC to Office Kharghar, Taloja", {"Auto": "200"}, {"Auto": "68"}, "9.3"),
                 L(20, "Office Kharghar, Taloja to Shiva Complex", {"Auto": "200"}, {"Auto": "68"}, "9.3"),
                 L(21, "Shiva Complex to PMC", {"Water bottle": "60", "Auto": "90", "Hotel / Lodge": "1000", "Fooding": "310"}, {"Auto": "30"}, "3"),
                 L(21, "PMC to Shiva complex", {"Auto": "90"}, {"Auto": "30"}, "3"),
                 L(21, "Shiva complex to Panvel station", {"Auto": "60"}, {"Auto": "24"}, "1.4"),
                 L(22, "Panvel station to CSMT", {"Travelling": "20"}),
                 L(22, "Nagpur Railway station to DMART Hingna", {"Auto": "300"}, {"Auto": "84"}, "16.8")]
        bad = self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", pc_name="Nilesh PC"), period_start="2026-08-18",
                             period_end="2026-08-22", lines=[dict(lines[1], date="2026-07-19")]))
        self.assertIn("outside the expense period", bad.json()["detail"], "19-07 typed for 19-08 is caught")
        over = self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", pc_name="Nilesh PC"), period_start="2026-08-18",
                              period_end="2026-08-22", lines=[L(19, "x", {"Auto": "60"}, {"Auto": "61"})]))
        self.assertIn("more than", over.json()["detail"])
        sid = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Nileshkumar Wavare", phone="9112194711", ulb="Panvel", pc_name="Nilesh PC"),
                                                                           period_start="2026-08-18", period_end="2026-08-22", submitted_on="2026-09-04", lines=lines)))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        st = s["settlement"]
        self.assertEqual((s["total"], st["deductions"], st["passed"]), ("5872.31", "418", "5454.31"))
        self.assertEqual(s["category_totals"]["Auto"], "1552.31")
        self.assertIsNone(st["last_paid"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/last-paid", json=dict(date="2026-08-18", amount="3201", period_start="2026-07-29", period_end="2026-08-02")))
        adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=s["supervisor"], date="2026-08-17", amount="2,000", reference="Prior-period advance")))["id"]
        by_pc = self.ok(self.acct.get("/api/reports/supervisor-advances-by-pc?format=json"))["rows"]
        self.assertEqual(by_pc[-1][0], "Total")
        self.assertIn("2000", [str(r[4]).replace(",", "").split(".")[0] for r in by_pc[:-1]])
        self.assertTrue(self.ok(self.acct.get("/api/reports/supervisor-advances?format=json"))["rows"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="advance", advance=adv)))
        too_much = self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="5000"))
        self.assertIn("more than", too_much.json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="3000", reference="Hotel bill QR")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        st = s["settlement"]
        self.assertEqual((st["advance"], st["company_qr"], st["net"], st["round_off"], st["payable"]), ("2000", "3000", "454.31", "0", "454.31"))
        self.assertEqual(s["checks"]["payable_total"], "454.31")
        self.assertEqual((st["last_paid"]["amount"], st["last_paid"]["period_end"], st["last_notes"]), ("3201", "2026-08-02", []))
        self.assertEqual([a["outstanding"] for a in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={s['supervisor']}"))["items"]], ["0"])
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/cancel", json=dict(reason="")).json()["detail"])
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses?pc=Nilesh%20PC"))["items"] if x["id"] == sid)
        self.assertEqual((row["payable"], row["deductions"], row["advance"]), ("454.31", "418", "2000"))
        ws = load_workbook(io.BytesIO(self.acct.get(f"/api/supervisor-expenses/{sid}/xlsx").content)).active
        foot = {r[1]: r[2] for r in ws.iter_rows(values_only=True) if r[1]}
        self.assertEqual((foot["Less deductions"], foot["Net payable"], foot["PAYABLE"]), (-418, 454.31, 454.31))
        self.assertNotIn("Rounded off", foot)
        self.assertEqual(foot["Account holder"], "Bank account not chosen yet")
        bank = self.ok(self.acct.post("/api/bank-details", json=dict(name="Expense Payee", bank="Test Bank", account_no="001234567890123456", ifsc="SBIN0001234", employee_name="Expense Payee")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bank["id"])))
        raw = self.acct.get(f"/api/supervisor-expenses/{sid}/xlsx").content
        foot = {r[1]: r[2] for r in load_workbook(io.BytesIO(raw)).active.iter_rows(values_only=True) if r[1]}
        self.assertEqual([foot[k] for k in ("Account holder", "Bank name", "Account number", "IFSC")],
                         ["Expense Payee", "Test Bank", "001234567890123456", "SBIN0001234"])
        import supervisor_expenses
        self.assertEqual(sum(float(x["amount"]) for x in supervisor_expenses.parse_sheet(raw)), float(s["total"]))
        self.assertIn("001234567890123456", self.acct.get(f"/api/supervisor-expenses/{sid}/print").text)
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print")
        self.assertEqual(page.status_code, 200)
        self.assertIn("PAYABLE TO SUPERVISOR", page.text)
        self.assertIn("₹454.31", page.text)
        self.assertIn("Authorised signatory", page.text)
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", sid)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2026-08-21", amount="1")).status_code, 400, "Locked once sent")
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["pay"]["approved_amount"], "454.31")
        # The next sheet shows this payment as the last paid expense, and warns when its dates go back into the paid period.
        bid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Nileshkumar Wavare", account_no="99887766554", ifsc="SBIN0001234", bank="STATE BANK OF INDIA",
                                                                    source="Field supervisor")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=bid)))
        bank = load_workbook(io.BytesIO(self.acct.get(f"/api/supervisor-expenses/{sid}/bank-sheet").content)).active
        head = next(i for i, r in enumerate(bank.iter_rows(values_only=True), 1) if r and "SHEET ID" in r)
        names = [c.value for c in bank[head]]
        vals = [c.value for c in bank[head + 1]]
        self.assertEqual((vals[names.index("DEDUCTIONS")], vals[names.index("ADVANCE ADJUSTED")], vals[names.index("AMOUNT")]), (418, 2000, 454.31))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-09-12", items=[dict(sheet=sid, utr="NWUTR454")])))
        conflict = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-08-22",
            period_end="2026-08-30", overlap="separate", lines=[L(25, "Copies", {"Xerox":"40"})]))
        self.assertEqual(conflict.status_code,400)
        self.assertIn("overlap approved",conflict.text)
        nxt = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=s["supervisor"], period_start="2026-08-23", period_end="2026-08-30",
                                                                           overlap="separate", lines=[L(25, "Copies", {"Xerox": "40"})])))["id"]
        n = self.ok(self.acct.get(f"/api/supervisor-expenses/{nxt}"))["settlement"]
        self.assertEqual((n["last_paid"]["source"], n["last_paid"]["date"], n["last_paid"]["amount"]), ("app", "2026-09-12", "454.31"))
        self.assertFalse(n["last_notes"], "Starts after the last paid period")

    def test_hold_release_and_advance_return(self):
        mk = lambda sup, a, b, d, amt: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Hold Sup", pc_name="Hold PC"))), period_start=a, period_end=b,
            lines=[dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt})])))["id"]
        first = mk(None, "2026-09-01", "2026-09-05", "2026-09-02", "1000.40")
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["supervisor"]
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="300")).json()["detail"])
        self.assertIn("more than", self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="2000", note="Bill to verify")).json()["detail"])
        hold = self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/adjust", json=dict(kind="hold", amount="300", note="Hotel bill to verify")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]
        self.assertEqual((st["hold"], st["net"], st["payable"]), ("300", "700.40", "700.40"))
        second = mk(sup, "2026-09-06", "2026-09-10", "2026-09-07", "500")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["open_holds"], [], "A draft's hold is not offered yet")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", first)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["pay"]["approved_amount"], "700.40")
        holds = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["open_holds"]
        self.assertEqual([(h["sheet"], h["left"]) for h in holds], [(first, "300")])
        self.assertIn("Only", self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="release", hold=holds[0]["id"], amount="400")).json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="release", hold=holds[0]["id"])))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]
        self.assertEqual((st["release"], st["payable"], st["open_holds"]), ("300", "800", []))
        # Advance: part taken off a sheet, part returned in cash; the rest cannot be returned twice.
        adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-08-31", amount="1000")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}/adjust", json=dict(kind="advance", advance=adv, amount="600")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["settlement"]["payable"], "200")
        self.assertIn("before", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-08-30", amount="100")).json()["detail"])
        self.assertIn("Only", self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-09-12", amount="500")).json()["detail"])
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{adv}/return", json=dict(date="2026-09-12", amount="400", mode="Cash")))["outstanding"], "0")
        a = next(x for x in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}"))["items"] if x["id"] == adv)
        self.assertEqual((a["adjusted"], a["recovered"], a["outstanding"]), ("600", "400", "0"))
        ledger = self.ok(self.acct.get("/api/reports/advance-reconciliation"))["rows"]
        row = next(r for r in ledger if r[0] == f"FA-{adv}")
        self.assertEqual(row[7:], ["1000", "0", "600", "400", "0", "600"], "Draft is reserved but still outstanding")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}&open=1"))["items"], [])
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/adjustments/{hold['adjustment']}/remove", json={}).status_code, 400, "An approved sheet's hold stays")

    def test_cash_upi_cheque_payments_pay_now_statement_and_late_bills(self):
        mk = lambda sup, a, b, lines: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Mode Sup", pc_name="Mode PC"))), period_start=a, period_end=b, lines=lines)))["id"]
        line = lambda d, amt, **x: dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt}, **x)
        first = mk(None, "2026-10-01", "2026-10-05", [line("2026-10-02", "1000", details=dict(bill_pending=True, bill_note="hotel to send bill")),
                                                       dict(date="2026-10-03", description="Copies", amounts={"Xerox": "40"})])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        sup = s["supervisor"]
        self.assertEqual((s["lines"][0]["details"]["bill_pending"], s["bills_awaited"]), (True, 1))
        # Pay now, settle later: money given before the sheet is an advance of kind "Paid before bill".
        self.assertIn("what was paid for", self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-10-02", amount="600", kind="Paid before bill")).json()["detail"])
        paid_now = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-10-02", amount="600", kind="Paid before bill",
                                                                                       mode="UPI", note="Hotel at Panvel, paid on the spot")))["id"]
        cash_adv = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-09-01", amount="300", mode="Cash")))["id"]
        items = {a["id"]: a for a in self.ok(self.acct.get(f"/api/supervisor-expenses/advances?supervisor={sup}"))["items"]}
        self.assertEqual((items[paid_now]["kind"], items[paid_now]["mode"], items[cash_adv]["mode"]), ("Paid before bill", "UPI", "Cash"))
        self.assertTrue(items[cash_adv]["overdue"], "An advance older than 7 days with nothing settled is overdue")
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [paid_now])
        adj = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["adjustments"]
        self.assertEqual((adj[0]["advance_kind"], self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))["settlement"]["payable"]), ("Paid before bill", "440"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{cash_adv}/return", json=dict(date="2026-10-04", amount="100", mode="cash")))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/advances/{cash_adv}/return", json=dict(date="2026-10-04", amount="1", mode="Gold")).status_code, 400)
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", first)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{first}/action", json=dict(action="Approve")))
        # Part paid in cash with no voucher and no bank account, the rest by UPI; a bank transfer still needs the bank account.
        self.assertIn("bank account", self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", items=[dict(sheet=first, utr="UTR12345")])).json()["detail"])
        self.assertEqual(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", mode="Barter", items=[dict(sheet=first)])).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-06", mode="Cash", paid_to="Mode Sup", items=[dict(sheet=first, amount="200")])))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-10-07", mode="UPI", paid_from="GPay", items=[dict(sheet=first)])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        self.assertEqual((s["pay"]["state"], s["pay"]["paid"]), ("Paid", "440"))
        self.assertEqual([(x["mode"], x["utr"], x["holder"]) for x in s["pay"]["payments"]], [("Cash", "", "Mode Sup"), ("UPI", "", "Mode Sup")])
        self.assertIn("by Cash", " ".join(str(h["detail"]) for h in s["history"]))
        listed = self.ok(self.acct.get("/api/supervisor-payments?mode=UPI"))["items"]
        self.assertEqual([x["sheet"] for x in listed if x["sheet"] == first], [first])
        ws = load_workbook(io.BytesIO(self.acct.get("/api/supervisor-payments/xlsx").content)).active
        # Same columns as the sheet downloaded before paying, now with the paid date.
        import supervisor_payments
        self.assertEqual([c.value or "" for c in ws[5]], supervisor_payments.HEAD)
        self.assertNotIn("UTR", " ".join(str(c.value) for c in ws[5]))
        paid = [r for r in ws.iter_rows(min_row=6, values_only=True) if isinstance(r[0], int)]
        self.assertEqual([(r[10], r[11], r[18], r[20], r[22], r[23]) for r in paid if r[24] == first],
                         [(440, 200, 240, "UPI, GPay", "07/10/2026", "PAID"), (440, None, 200, "Cash", "06/10/2026", "PART PAID")])
        self.assertEqual(next(r[18] for r in ws.iter_rows(min_row=6, values_only=True) if r[17] == "TOTAL"), sum(r[18] for r in paid))
        # The bill comes after payment: the photo is filed against the paid line; amounts and payment stay as they were.
        awaited = self.ok(self.acct.get(f"/api/supervisor-expenses/bills-awaited?supervisor={sup}"))["items"]
        self.assertEqual([(x["description"], x["total"], x["state"], x["note"]) for x in awaited], [("Hotel", "1000", "Paid", "hotel to send bill")])
        from PIL import Image
        png = io.BytesIO(); Image.new("RGB", (63, 40), "white").save(png, "PNG")
        photo = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("hotel-bill.png", png.getvalue(), "image/png"))))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{photo}/attach", json=dict(line=awaited[0]["id"])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{first}"))
        d = s["lines"][0]["details"]
        self.assertEqual((d.get("bill_pending"), d["bill_received"]["photo"], s["bills_awaited"], s["pay"]["state"], s["total"]), (None, photo, 0, "Paid", "1040"))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/bills-awaited?supervisor={sup}"))["items"], [])
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{photo}/attach", json=dict(line=awaited[0]["id"])).status_code, 400, "Filed once")
        xerox = s["lines"][1]["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="pending", note="xerox shop slip")))
        self.assertIn("why", self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="clear")).json()["detail"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{xerox}/bill", json=dict(action="clear", note="shop gives no slip, PC confirmed")))
        # One statement: advances and how they were settled, and every sheet with what is paid.
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        self.assertTrue(st["history"])
        self.assertEqual({x["sheet"] for x in st["history"]}, {first})
        self.assertEqual(st["breakdown"]["advance"], "600")
        t = st["totals"]
        self.assertEqual((t["given"], t["adjusted"], t["returned"], t["outstanding"], t["overdue"], t["paid"], t["to_pay"]), ("900", "600", "100", "200", "200", "440", "0"))
        self.assertEqual((t["net_side"], t["net"]), ("supervisor holds", "200"))
        self.assertEqual([e["what"] for e in st["entries"]], ["Advance given", "Paid before bill", "Money returned by supervisor", "Taken off expense sheet"])
        self.assertEqual(st["entries"][-1]["balance"], "200")
        self.assertEqual([(x["id"], [p["mode"] for p in x["pays"]]) for x in st["sheets"]], [(first, ["Cash", "UPI"])])
        # A line still waiting for its bill keeps that mark through a later correction; a received bill is kept too.
        second = mk(sup, "2026-10-10", "2026-10-12", [line("2026-10-11", "500", details=dict(bill_pending=True))])
        s2 = self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{second}", json=dict(version=s2["version"], reason="amount", lines=[dict(s2["lines"][0], amounts={"Hotel / Lodge": "450"})])))
        self.assertTrue(self.ok(self.acct.get(f"/api/supervisor-expenses/{second}"))["lines"][0]["details"]["bill_pending"])
        # A rejected sheet stays in the list, but its figures are left out of the statement's totals.
        before = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{second}/action", json=dict(action="Reject", note="Entered twice")))
        after = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        self.assertEqual(float(before["breakdown"]["total"]) - float(after["breakdown"]["total"]), 450)
        self.assertEqual(len(after["sheets"]), len(before["sheets"]))
        self.assertEqual(after["totals"]["to_pay"], before["totals"]["to_pay"])

    def test_cancel_pay_now_line_photo_and_paid_excel_by_mode(self):
        mk = lambda sup, a, b, lines: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(
            **(dict(supervisor=sup) if sup else dict(new_supervisor=dict(name="Extras Sup", pc_name="Extras PC"))), period_start=a, period_end=b, lines=lines)))["id"]
        hotel = lambda d, amt, **x: dict(date=d, description="Hotel", amounts={"Hotel / Lodge": amt}, **x)
        sheet = mk(None, "2026-11-01", "2026-11-05", [hotel("2026-11-02", "1000"), hotel("2026-11-03", "500", details=dict(bill_pending=True, bill_note="Hotel sends the GST bill on Monday"))])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        sup = s["supervisor"]
        # A pay-now entered twice by mistake: cancelling it puts the money back on the draft sheet, with the reason in its history.
        twice = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-02", amount="400", kind="Paid before bill",
                                                                                    mode="Cash", note="Hotel paid on the spot")))["id"]
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [twice])
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["payable"], "1100")
        self.assertIn("reason", self.acct.post(f"/api/supervisor-expenses/advances/{twice}/cancel", json=dict(reason="")).json()["detail"])
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-expenses/advances/{twice}/cancel", json=dict(reason="entered twice")))["sheets"], [sheet])
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual((s["settlement"]["payable"], s["settlement"]["adjustments"]), ("1500", []))
        self.assertIn("entered twice", " ".join(str(h["detail"]) for h in s["history"]))
        # Once the sheet is approved, a pay-now taken off it cannot be cancelled until the sheet goes back to draft.
        kept = self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-02", amount="300", kind="Paid before bill",
                                                                                   mode="Cash", note="Hotel advance on the spot")))["id"]
        matched = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["settlement"]["adjustments"]
        self.assertEqual([row["advance"] for row in matched], [kept])
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sheet}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", sheet)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sheet}/action", json=dict(action="Approve")))
        self.assertIn("approved", self.acct.post(f"/api/supervisor-expenses/advances/{kept}/cancel", json=dict(reason="wrong")).json()["detail"])
        # A bill photo uploaded straight on a line: a waiting line becomes received; another line keeps its photo. Amounts never change.
        from PIL import Image
        def png(colour):
            b = io.BytesIO(); Image.new("RGB", (40, 30), colour).save(b, "PNG"); return b.getvalue()
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        first, waiting = s["lines"][0]["id"], s["lines"][1]["id"]
        self.assertIn("photo", self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("bill.txt", b"x", "text/plain"))).json()["detail"])
        a = self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{waiting}/photo", files=dict(file=("late.png", png("white"), "image/png"))))["bill"]
        b = self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("room.png", png("blue"), "image/png"))))["bill"]
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/lines/{first}/photo", files=dict(file=("again.png", png("blue"), "image/png"))).status_code, 400)
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        d0, d1 = s["lines"][0]["details"], s["lines"][1]["details"]
        self.assertEqual((d0["bill_photos"], d1["bill_photos"], d1["bill_received"]["photo"], d1.get("bill_pending")), ([b], [a], a, None))
        self.assertEqual((s["status"], s["total"], s["bills_awaited"]), ("Approved", "1500", 0))
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/bills/{b}/file").status_code, 200)
        # Paid Excel follows the "How paid" filter.
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-11-06", mode="Cash", items=[dict(sheet=sheet, amount="200")])))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-11-07", mode="UPI", items=[dict(sheet=sheet, utr="UPI55443322")])))
        def modes(q):
            ws = load_workbook(io.BytesIO(self.acct.get("/api/supervisor-payments/xlsx" + q).content)).active
            return sorted({r[20].split(",")[0] for r in ws.iter_rows(min_row=6, values_only=True) if isinstance(r[0], int) and not r[15]})
        self.assertEqual(modes("?mode=Cash"), ["Cash"])
        self.assertEqual(modes("?mode=UPI"), ["UPI"])
        self.assertEqual(modes(""), ["Cash", "UPI"])

    def test_settling_a_later_upload_replaces_the_undecided_one(self):
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Re Upload Sup", pc_name="Re PC"), period_start="2026-08-01",
                                                                         period_end="2026-08-05", lines=[dict(date="2026-08-02", description="test", amounts={"Xerox": "10"})])))
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["supervisor"]
        def up():
            wb = Workbook(); ws = wb.active; ws.append(["Date", "Description", "Xerox"]); ws.append(["02/08/2026", "test", 10])
            buf = io.BytesIO(); wb.save(buf)
            return self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=str(sup), period_start="2026-08-01", period_end="2026-08-05"),
                                          files={"file": ("1.xlsx", buf.getvalue(), XLSX)}))["id"]
        first = up()
        self.assertIn("compared", " ".join(self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))["pay"]["blockers"]))
        second = up()
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{second}/settle", json={}))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{a['id']}"))
        self.assertEqual(s["pay"]["blockers"], [])
        self.assertEqual(s["pay"]["compared"]["id"], second)
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{first}"))["status"], "Replaced")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{a['id']}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", a['id'])

    def test_bill_photos_are_checked_before_they_reach_a_sheet(self):
        import supervisor_bills as sb
        self.assertEqual(sb.guess("Medical 15/12/2026 75/-")["category"], "Medical")
        self.assertEqual(sb.guess("Petrol 15/12/2026 75/-")["category"], "Petrol")
        self.assertEqual(sb.guess("झेरॉक्स १५/१२/२०२६ ३०/-")["date"], "2026-12-15")
        noisy = "Date 15/12/2026\n& 30.00\nXEROX CENTRE\nDate 15/12/2026\n% 30.00 OO"
        pending = sb._row(dict(status="To check", text=noisy, uploaded_at="2026-12-16", guess="{}"))
        self.assertEqual(pending["guess"]["amount"], "30.00")
        self.assertTrue(pending["guess"]["review_amount"])
        self.assertFalse(sb.guess(noisy + "\n40.00")["amount"])
        self.assertEqual(sb.guess("TICKET TYPE: SJT\nDATE : 29-10-2026\nFARE : INR 30"), dict(date="2026-10-29", category="Travelling", amount="30"))
        self.assertEqual(sb.guess("Trip details\nTrip Fare = 1068.07")["amount"], "1068.07")
        # Printed receipts laid out as tables: the total line wins, "Amount (₹)" read as "(2)" is ignored, words are a fallback.
        self.assertEqual(sb.guess("Date : 07-12-2026\n| S. No. | Description | Amount (2) |\n| 1 | Xerox Charges 20.00\nTotal Amount | 20.00 |"),
                         dict(date="2026-12-07", category="Xerox", amount="20.00"))
        self.assertEqual(sb.guess("Total Amount\nAmount in Words : Twenty Rupees Only.")["amount"], "20")
        self.assertEqual(sb.guess("Amount in words: One Hundred Thirty Five Rupees Only")["amount"], "135")
        self.assertEqual(sb.guess("Sub total 100\nGST 18\nGrand Total : 1,180.00")["amount"], "1180.00")
        self.assertEqual(sb.guess("Total Amount\n₹ 450")["amount"], "450")
        # Made-up tickets. A crossed zero is read as 8, a date is cut or joined to the time, and the ticket is read twice.
        rail = "INDIAN RAILWAYS\nJourney Should Commence within 1 hour\nUTS: X Rs. {}\nSAC:996411\nR1 {}"
        self.assertEqual(sb.guess(rail.format("18/-", "14/12/202614.28") + "\n" + rail.format("(10/-", "4/12/2026 14:28")),
                         dict(date="2026-12-14", category="Travelling", amount="10"))
        self.assertEqual(sb.guess(rail.format("10/-", "14/12/2026") + "\n" + rail.format("15/-", "14/12/2026"))["amount"], "",
                         "Two different fares are not guessed between")
        metro = "TICKET TYPE: SJT TICKET TYPE: SJT\nDATE 15-12-2026\nFARE INR 30 FASE INR 30\n"
        two = sb.guess(metro + "[2 tickets in this photo: 30 + 30]")
        self.assertEqual((two["amount"], two["tickets"], two["review_amount"]), ("60", 2, True))
        self.assertEqual(sb.guess(metro + "[2 tickets in this photo]")["amount"], "")
        from unittest import mock
        with mock.patch("intake.tesseract_text", return_value=metro):
            from PIL import Image
            self.assertIn("[2 tickets in this photo: 30 + 30]", sb._ticket_text(Image.new("RGB", (60, 40), "white"), metro + metro),
                          "The same two tickets read again are not counted again")
        # A shop rule, a stray digit beside "Total" and a rupee sign read as 2 are not amounts.
        self.assertEqual(sb.guess("DELIVERY RECEIPT\nUnloading charges\nTotal ns 2 aa\nrs.10/- per day will be charged per parcel")["amount"], "")
        self.assertEqual(sb.guess("Auto ride\n15 Dec 3:35PM\n2141.47 - Bajaj RE\n2141.47 - Bajaj RE")["amount"], "")
        self.assertTrue(sb.guess("EXPENSES Name & Contact: X  Expenses Period: 26-10-26 to 31-10-26")["whole_sheet"])
        sup = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Photo Supervisor", pc_name="Photo PC", ulb="Panvel")))["supervisor"]
        from PIL import Image
        png = io.BytesIO(); Image.new("RGB", (60, 40), "white").save(png, "PNG")
        up = lambda name: self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=(name, png.getvalue(), "image/png"))))
        first = up("ticket.png")
        monthly = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup,
            period_start="2026-10-01", period_end="2026-10-28",
            lines=[dict(date="2026-10-01",description="Copies",amounts={"Xerox":"10"})])))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{monthly}/action",json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", monthly)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{monthly}/action",json=dict(action="Approve")))
        self.assertTrue(up("ticket-again.png")["duplicate"], "The same photo twice is not added twice")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("notes.txt", b"x", "text/plain"))).status_code, 400)
        items = self.ok(self.acct.get(f"/api/supervisor-expenses/bills?supervisor={sup}"))["items"]
        self.assertEqual([x["status"] for x in items], ["To check"])
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/bills/{first['id']}/file").status_code, 200)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="", amount="30")).status_code, 400, "Category needed")
        blocked = self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add",
            json=dict(date="2026-10-28", category="Travelling", amount="30"))
        self.assertEqual(blocked.status_code,400)
        self.assertIn("overlap approved",blocked.text)
        out = self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="Travelling", amount="30", description="Pendhar to Belapur")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{out['id']}"))
        self.assertNotEqual(out["id"], monthly)
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{monthly}"))["pay"]["approved_amount"], "10")
        self.assertEqual((s["total"], s["lines"][0]["amounts"], s["lines"][0]["note"]), ("30", {"Travelling": "30"}, "Bill photo: ticket.png"))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{first['id']}/add", json=dict(date="2026-10-29", category="Travelling", amount="30")).status_code, 400, "Added only once")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/bills/drafts?supervisor={sup}"))["items"][0]["id"], out["id"])
        png2 = io.BytesIO(); Image.new("RGB", (61, 40), "white").save(png2, "PNG")
        second = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("slip.png", png2.getvalue(), "image/png"))))
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{second['id']}/add", json=dict(date="2026-10-31", category="Xerox", amount="24", into_sheet=out["id"])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{out['id']}"))
        self.assertEqual((s["total"], s["period_start"], s["period_end"]), ("54", "2026-10-29", "2026-10-31"), "Added to the same draft sheet, period widened")
        png3 = io.BytesIO(); Image.new("RGB", (62, 40), "white").save(png3, "PNG")
        third = self.ok(self.acct.post("/api/supervisor-expenses/bills", data=dict(supervisor=str(sup)), files=dict(file=("dup.png", png3.getvalue(), "image/png"))))
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/skip", json=dict(note="")).status_code, 400, "Reason needed")
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/skip", json=dict(note="duplicate")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/bills/{third['id']}/reopen", json={}))

    def test_typed_names_match_or_create_people(self):
        a = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Typed Supervisor", pc_name="Typed PC", ulb="Panvel", phone="98200 33333")))
        self.assertRegex(a["code"], r"^FS-\d{4}$")
        self.assertEqual((a["pc_name"], a["ulb"]), ("Typed PC", "Panvel"))
        again = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="typed supervisor")))
        self.assertEqual(again["supervisor"], a["supervisor"], "Same name is matched, not duplicated")
        other = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Typed Supervisor", pc_name="Another PC")))
        self.assertNotEqual(other["supervisor"], a["supervisor"], "Same name under another PC is a different person")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/resolve", json=dict(fs_name="Brand New Person")).status_code, 400, "A new supervisor needs a PC")
        pc = self.ok(self.acct.post("/api/supervisor-expenses/resolve", json=dict(pc_name="typed pc")))
        self.assertIsNone(pc["supervisor"])
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual(people[pc["person"]]["role"], "PCS")
        self.assertEqual(people[a["person"]]["pcs"], pc["person"])
        self.ok(self.acct.post("/api/records/claims", json=dict(person=pc["person"], kind="Expenses", start="2026-10-11", end="2026-10-20", ulb="Panvel",
                                                                title="PC's own claim", lines=[dict(category="Auto", date="2026-10-12", basis="Claimed amount", qty="1", gross="40")])))

    def test_manual_pcs_and_supervisors_feed_the_expense_register(self):
        pc = self.ok(self.acct.post("/api/supervisor-expenses/pcs", json=dict(name="Nilesh Sir", phone="98200 11111", ulb="Panvel")))
        self.assertRegex(pc["code"], r"^PC-\d{4}$")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/pcs", json=dict(name="nilesh sir")).status_code, 400, "No duplicate PCs")
        fs = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Prakash Eronkar", phone="98200 22222", ulb="Panvel", pc_name="Nilesh Sir")))
        self.assertRegex(fs["code"], r"^FS-\d{4}$")
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual((people[pc["person"]]["role"], people[pc["person"]]["name"]), ("PCS", "Nilesh Sir"))
        self.assertEqual((people[fs["person"]]["role"], people[fs["person"]]["pcs"], people[fs["person"]]["ulb"]), ("FS", pc["person"], "Panvel"))
        claim = self.ok(self.acct.post("/api/records/claims", json=dict(person=fs["person"], kind="Expenses", start="2026-10-11", end="2026-10-20",
                                                                        title="Expenses 11-20 Oct", lines=[dict(category="Water can", date="2026-10-12", basis="Claimed amount", qty="1", gross="50")])))
        self.assertTrue(claim["id"])
        self.ok(self.acct.post(f"/api/supervisor-expenses/supervisors/{fs['id']}", json=dict(name="Prakash Balasaheb Eronkar")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/pcs/{pc['id']}", json=dict(ulb="Panvel Municipal Corporation")))
        people = {p["id"]: p for p in self.ok(self.acct.get("/api/state"))["people"]}
        self.assertEqual(people[fs["person"]]["name"], "Prakash Balasaheb Eronkar", "Edits reach the expense register")
        self.assertEqual(people[pc["person"]]["ulb"], "Panvel Municipal Corporation")
        listed = self.ok(self.acct.get("/api/supervisor-expenses/pcs"))["items"]
        self.assertEqual(next(x for x in listed if x["id"] == pc["id"])["supervisors"], 1)
        self.ok(self.acct.post(f"/api/supervisor-expenses/pcs/{pc['id']}", json=dict(archived=True)))
        self.assertNotIn(pc["id"], [x["id"] for x in self.ok(self.acct.get("/api/supervisor-expenses/pcs"))["items"]])

    def test_bill_creates_then_updates_same_period_with_history(self):
        opts = self.ok(self.acct.get("/api/supervisor-expenses/options"))
        self.assertIn("Room accessories", opts["categories"])
        self.assertIn("Company QR (paid by company)", opts["payment_modes"])
        self.assertIn("Fixture Coordinator", opts["pcs"], "PCS logins are offered as PCs")
        bill = dict(new_supervisor=dict(name="Ravi Supervisor", phone="98765 43210", ulb="Sample Nagar Panchayat", pc_name="PC Meena"),
                    period_start="2026-11-01", period_end="2026-11-30", submitted_on="2026-12-01", bill="Bill 1",
                    lines=[dict(date="2026-11-03", description="Petrol to ward 4", amounts={"Petrol": "200", "Xerox": "35.50"}, payment_mode="Paid by QR code", note="QR to pump"),
                           dict(date="2026-11-05", description="Water can", amounts={"Water can": "40"}, payment_mode="Cash")])
        first = self.ok(self.acct.post("/api/supervisor-expenses", json=bill))
        self.assertFalse(first["updated"])
        sup = self.ok(self.acct.get("/api/supervisor-expenses/options"))["supervisors"]
        ravi = next(x for x in sup if x["name"] == "Ravi Supervisor")
        self.assertRegex(ravi["code"], r"^FS-\d{4}$")
        self.assertEqual(ravi["pc_name"], "PC Meena")
        self.assertIn("PC Meena", self.ok(self.acct.get("/api/supervisor-expenses/options"))["pcs"])
        second = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=ravi["id"], period_start="2026-11-01", period_end="2026-11-30", bill="Bill 2",
                                                                              lines=[dict(date="2026-11-20", description="Mattress", amounts={"Mattress": "650"}, payment_mode="Paid by QR code")])))
        self.assertTrue(second["updated"])
        self.assertEqual(second["id"], first["id"], "Same supervisor and period updates the existing sheet")
        other = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=ravi["id"], period_start="2026-12-01", period_end="2026-12-31",
                                                                             lines=[dict(date="2026-12-02", amounts={"Auto": "60"})])))
        self.assertNotEqual(other["id"], first["id"], "A different period gets its own sheet")
        sheet = self.ok(self.acct.get(f"/api/supervisor-expenses/{first['id']}"))
        self.assertEqual(sheet["total"], "925.50")
        self.assertEqual(sheet["category_totals"]["Petrol"], "200")
        self.assertEqual(sheet["category_totals"]["Mattress"], "650")
        self.assertEqual(len(sheet["lines"]), 3)
        self.assertEqual(sheet["version"], 2)
        self.assertEqual([h["event"] for h in sheet["history"]], ["Added bill to supervisor expense sheet", "Created supervisor expense sheet"])
        # Edit one line, remove another, with a reason; history records before and after.
        lines = [dict(x) for x in sheet["lines"] if x["description"] != "Water can"]
        lines[0]["amounts"] = {"Petrol": "250", "Xerox": "35.50"}
        stale = self.acct.post(f"/api/supervisor-expenses/{first['id']}", json=dict(version=1, lines=lines))
        self.assertEqual(stale.status_code, 400, "Stale edits are refused")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{first['id']}", json=dict(version=2, lines=lines, reason="Bill corrected")))
        sheet = self.ok(self.acct.get(f"/api/supervisor-expenses/{first['id']}"))
        self.assertEqual(sheet["total"], "935.50")
        h = sheet["history"][0]["detail"]
        self.assertEqual((h["total_before"], h["total_after"], h["reason"]), ("925.50", "935.50", "Bill corrected"))
        self.assertEqual(len(h["changed"]), 1); self.assertEqual(len(h["removed"]), 1)
        listed = self.ok(self.acct.get("/api/supervisor-expenses?pc=PC Meena"))["items"]
        self.assertEqual({x["total"] for x in listed}, {"935.50", "60"})
        raw = self.acct.get(f"/api/supervisor-expenses/{first['id']}/xlsx")
        self.assertEqual(raw.status_code, 200)
        ws = load_workbook(io.BytesIO(raw.content)).active
        self.assertIn("TOTAL", [r[1] for r in ws.iter_rows(values_only=True)])
        labels = [r[1] for r in ws.iter_rows(values_only=True) if r[1]]
        self.assertEqual(labels[labels.index("PAYABLE") + 1], "BANK DETAILS (PAY TO)")

    def test_validation_and_permissions(self):
        base = dict(new_supervisor=dict(name="Check Sup", pc_name="PC Check"), period_start="2026-10-01", period_end="2026-10-31")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-11-02", amounts={"Petrol": "10"})])).status_code, 400, "Date outside period")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Petrol": ""})])).status_code, 400, "Needs an amount")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Biryani": "10"})])).status_code, 400, "Unknown category")
        self.assertEqual(self.acct.post("/api/supervisor-expenses", json=dict(base, new_supervisor=dict(name="No PC"), lines=[dict(date="2026-10-02", amounts={"Petrol": "1"})])).status_code, 400, "PC required")
        self.assertNotIn("Check Sup", [x["name"] for x in self.acct.get("/api/supervisor-expenses/supervisors").json()["items"]], "Failed bills do not leave a supervisor behind")
        self.assertNotEqual(self.field.get("/api/supervisor-expenses").status_code, 200, "Field logins cannot read")
        self.assertNotEqual(self.coord.post("/api/supervisor-expenses", json=dict(base, lines=[dict(date="2026-10-02", amounts={"Petrol": "1"})])).status_code, 200, "PCS logins cannot write")
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Stable Sup", pc_name="PC Check")))["id"]
        code = next(x["code"] for x in self.ok(self.acct.get("/api/supervisor-expenses/supervisors"))["items"] if x["id"] == sid)
        self.ok(self.acct.post(f"/api/supervisor-expenses/supervisors/{sid}", json=dict(name="Stable Supervisor", pc_name="PC Other")))
        renamed = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses/supervisors"))["items"] if x["id"] == sid)
        self.assertEqual((renamed["code"], renamed["name"], renamed["pc_name"]), (code, "Stable Supervisor", "PC Other"), "Code stays stable")
        self.assertEqual(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="stable supervisor", pc_name="pc other")).status_code, 400, "No duplicate under the same PC")

    def test_lines_are_checked_against_expense_rules(self):
        self.acct.post("/api/policies", json={"load_reference": True})
        sheet = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Rule Sup", pc_name="PC Rules"),
            period_start="2026-07-01", period_end="2026-07-31", lines=[
                dict(date="2026-07-02", description="Auto to ward", amounts={"Auto": "120"}, payment_mode="Cash", details=dict(km="3", separate_auto=True)),
                dict(date="2026-07-03", description="Fan", amounts={"Room accessories": "3750"}, payment_mode="Paid by QR code", details=dict(qty="3")),
                dict(date="2026-07-04", description="Petrol", amounts={"Petrol": "100"}, details=dict(km="20")),
                dict(date="2026-07-05", description="Copies", amounts={"Xerox": "30"})])))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        c = s["checks"]
        by_desc = {l["description"]: c["lines"][str(l["id"])] for l in s["lines"]}
        auto = by_desc["Auto to ward"][0]
        self.assertEqual((auto["eligible"], auto["over"]), ("50", "70"))
        self.assertTrue(any("QR" in i for i in auto["issues"]) and any("senior" in i for i in auto["issues"]))
        fan = by_desc["Fan"][0]
        self.assertEqual(fan["eligible"], "2500")
        self.assertTrue(any("allows 2" in i for i in fan["issues"]))
        self.assertEqual(by_desc["Copies"], [], "No rule, no flag")
        self.assertGreater(Decimal(c["over_limit"]), Decimal("1300"))
        self.assertEqual(s["lines"][0]["details"], {"km": "3", "separate_auto": True})

    def test_company_qr_and_shared_trips(self):
        opts = self.ok(self.acct.get("/api/supervisor-expenses/options"))
        company = next(m for m in opts["payment_modes"] if m.startswith("Company QR"))
        own = next(m for m in opts["payment_modes"] if m.startswith("Own QR"))
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Trip One", pc_name="PC Trips"),
            period_start="2026-10-11", period_end="2026-10-20", lines=[
                dict(date="2026-10-15", description="Pendhur to Belapur", amounts={"Travelling": "60"}, payment_mode="Cash", note="Shreyesh was with me"),
                dict(date="2026-10-16", description="34 boxes sent to Nagpur office", amounts={"Courier": "10000"}, payment_mode=company),
                dict(date="2026-10-16", description="Porter charges", amounts={"Other": "800"}, payment_mode=own)])))["id"]
        b = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Trip Two", pc_name="PC Trips"),
            period_start="2026-10-11", period_end="2026-10-20", lines=[
                dict(date="2026-10-15", description="Pendhur - Belapur", amounts={"Travelling": "60"}),
                dict(date="2026-10-15", description="Panvel to Kharghar", amounts={"Travelling": "40"})])))["id"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{a}"))
        c = s["checks"]
        self.assertEqual((c["company_paid"], c["payable_total"], c["shared_trips"]), ("10000", "860", 1))
        by_desc = {l["description"]: c["lines"][str(l["id"])] for l in s["lines"]}
        self.assertIn("Trip Two", by_desc["Pendhur to Belapur"][0]["issues"][0])
        self.assertIn("not payable", by_desc["34 boxes sent to Nagpur office"][0]["issues"][0])
        self.assertEqual(by_desc["Porter charges"], [])
        other = self.ok(self.acct.get(f"/api/supervisor-expenses/{b}"))
        self.assertEqual(other["checks"]["shared_trips"], 1, "Only the matching route is flagged")

    def _xlsx(self, rows):
        wb = Workbook(); ws = wb.active
        ws.append(["Field supervisor expense form"]); ws.append(["Name", "Upload Sup"]); ws.append([])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO(); wb.save(buf); return buf.getvalue()

    def test_irregular_receipts_across_drafts(self):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Late sender", pc_name="PC")))["id"]
        def receipt(date, value):
            return self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start=date,
                period_end=date, lines=[dict(date=date, description="Auto", amounts={"Auto":value})])))["id"]
        first = receipt("2026-12-03", "80")
        raw = self._xlsx([["Date","Particulars","Auto"],["03/12/2026","Auto",80],["05/12/2026","Auto",30]])
        url = "/api/supervisor-expenses/uploads"
        uid = self.ok(self.acct.post(url, data=dict(supervisor=sid, period_start="2026-12-01",period_end="2026-12-15"),
            files={"file":("sheet.xlsx",raw,XLSX)}))["id"]
        url += f"/{uid}"
        second = receipt("2026-12-05","30")
        self.assertTrue(self.ok(self.acct.get(url))["stale"])
        self.assertEqual(self.ok(self.acct.post(url+"/recompare",json={}))["counts"]["Match"],2)
        result = self.ok(self.acct.post(url+"/settle",json={}))
        self.assertEqual(result["total"],"110")
        for source in (first, second):
            self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{source}"))["total"],"0")
        uid = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-12-01",period_end="2026-12-20"),
            files={"file":("again.xlsx",raw,XLSX)}))["id"]
        later = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual(later["final_total"], "0")
        self.assertTrue(all(row["recorded"]["protected"] for row in later["rows"]))

    def test_uploaded_sheet_is_compared_and_settled(self):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="Upload Sup", pc_name="PC Upload")))["id"]
        sheet = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30", lines=[
            dict(date="2026-09-02", description="Petrol", amounts={"Petrol": "300", "Xerox": "20"}, payment_mode="Paid by QR code"),
            dict(date="2026-09-04", description="Courier docs", amounts={"Courier": "80"}),
            dict(date="2026-09-06", description="Auto to office", amounts={"Auto": "50"})])))["id"]
        raw = self._xlsx([["Date", "Particulars", "Petrol", "Xerox", "Courier", "Auto", "Stationary", "Total", "Mode of payment"],
                          ["02/09/2026", "Petrol", 300, 20, None, None, None, 320, "QR"],
                          ["04/09/2026", "Courier docs", None, None, 90, None, None, 90, "Cash"],
                          ["10/09/2026", "Pens", None, None, None, None, "45", 45, "Cash"],
                          ["03/10/2026", "Late", 10, None, None, None, None, 10, ""],
                          [None, "TOTAL", 310, 20, 90, None, 45, 465, None]])
        bad = self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                             files={"file": ("x.xlsx", b"not excel", "application/octet-stream")})
        self.assertEqual(bad.status_code, 400)
        uid = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                                     files={"file": ("sup.xlsx", raw, XLSX)}))["id"]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual(d["counts"], {"Match": 2, "Amount differs": 1, "Only in upload": 1, "Only in records": 1, "Outside period": 1})
        self.assertEqual((d["recorded_total"], d["uploaded_total"]), ("450", "465"))
        self.assertEqual(d["undecided"], 3)
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}).status_code, 400, "Every row needs a decision")
        rid = {r["kind"]: r["id"] for r in d["rows"]}
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions={rid["Outside period"]: dict(choice="include")})).status_code, 400)
        d = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions={
            rid["Amount differs"]: dict(choice="custom", amount="85", note="Receipt shows 85"), rid["Only in upload"]: dict(choice="include"),
            rid["Only in records"]: dict(choice="exclude")})))
        self.assertEqual((d["undecided"], d["final_total"]), (0, "450"))
        # Choosing the bank account meanwhile changes no expense, so the decisions stay and the sheet can be saved.
        holder = self.ok(self.acct.post("/api/bank-details", json=dict(name="Compare Holder", bank="TEST BANK", account_no="000011113344", ifsc="TEST0000001")))["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sheet}/bank", json=dict(beneficiary=holder)))
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual((d["stale"], d["undecided"]), (False, 0))
        r = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))
        self.assertEqual((r["sheet"], r["total"]), (sheet, "450"))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))["pay"]["bank"]["id"], holder)
        final = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(final["total"], "450")
        self.assertEqual((final["category_totals"]["Courier"], final["category_totals"]["Stationery"], final["category_totals"]["Auto"]), ("85", "45", "0"))
        self.assertEqual(final["history"][0]["event"], "Settled with uploaded supervisor sheet")
        self.assertEqual(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}/file").content, raw, "Upload kept as received")
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}).status_code, 400, "Settles once")
        # A later edit makes an open comparison stale until compared again.
        uid2 = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30"),
                                      files={"file": ("sup2.xlsx", raw, XLSX)}))["id"]
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-30",
                                                                    lines=[dict(date="2026-09-20", amounts={"Other": "5"})])))
        self.assertTrue(self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid2}"))["stale"])
        self.assertFalse(self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid2}/recompare"))["stale"])
        # Category + Amount layout, for a period with no recorded sheet yet.
        raw2 = self._xlsx([["Date", "Description", "Category", "Amount"], ["2026-08-03", "Water", "Water can", "40"], ["2026-08-04", "Room", "Room accessories", "120"]])
        uid3 = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-08-01", period_end="2026-08-31"),
                                      files={"file": ("long.xlsx", raw2, XLSX)}))["id"]
        d3 = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid3}"))
        self.assertEqual(d3["counts"]["Only in upload"], 2)
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid3}/decide", json=dict(decisions={r["id"]: dict(choice="include") for r in d3["rows"]})))
        new_sheet = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid3}/settle", json={}))["sheet"]
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{new_sheet}"))["total"], "160")
        self.assertNotEqual(self.coord.post(f"/api/supervisor-expenses/uploads/{uid3}/settle", json={}).status_code, 200)

    def _compare(self, name, bills, sheet):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name=name, pc_name="PC Likely")))["id"]
        saved = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-10",
            lines=[dict(date=d, description=t, amounts={c: a}) for d, c, a, t in bills])))["id"]
        raw = self._xlsx([["Date", "Description", "Category", "Amount"], *[[d, t, c, a] for d, c, a, t in sheet]])
        uid = self.ok(self.acct.post("/api/supervisor-expenses/uploads", data=dict(supervisor=sid, period_start="2026-09-01", period_end="2026-09-10"),
                                     files={"file": ("likely.xlsx", raw, XLSX)}))["id"]
        return saved, f"/api/supervisor-expenses/uploads/{uid}", self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))

    def test_the_same_expense_written_differently_is_confirmed_once(self):
        saved, url, d = self._compare("Likely Sup",
            [("2026-09-02", "Water bottle", "40", ""), ("2026-09-02", "Water bottle", "40", ""), ("2026-09-03", "Travelling", "30", ""),
             ("2026-09-04", "Xerox", "50", ""), ("2026-09-06", "Medical", "70", ""), ("2026-09-08", "Auto", "90", "")],
            [("2026-09-02", "Water bottle", "80", ""), ("2026-09-03", "Metro", "30", ""), ("2026-09-05", "Xerox", "50", ""),
             ("2026-09-06", "Courier", "70", ""), ("2026-09-08", "Auto", "95", "")])
        why = {r["group"]: r["why"] for r in d["rows"] if r["group"]}
        self.assertEqual(sorted(why.values()), ["Our 2 bills add up to the supervisor's ₹80.", "Same date and amount. Our head is Travelling, theirs is Metro.",
                                                "Same head and amount. The supervisor wrote it one day later."])
        self.assertTrue(all(r["decision"] is None for r in d["rows"]), "A person confirms; nothing is decided by itself")
        self.assertEqual([r["kind"] for r in d["rows"] if not r["group"]], ["Only in upload", "Only in records", "Amount differs"], "Medical is not Courier")
        self.assertEqual(self.acct.post(url + "/decide", json=dict(same=[99])).status_code, 400)
        d = self.ok(self.acct.post(url + "/decide", json=dict(same=list(why))))
        self.assertEqual((d["final_total"], d["undecided"]), ("160", 3), "Our bills once, theirs not added again")
        d = self.ok(self.acct.post(url + "/decide", json=dict(undo=[1])))
        self.assertGreater(d["undecided"], 3)
        self.ok(self.acct.post(url + "/decide", json=dict(same=[1])))
        rest = {r["id"]: dict(choice="recorded" if r["kind"] == "Amount differs" else "include" if r["recorded"] else "exclude") for r in d["rows"] if not r["group"]}
        self.ok(self.acct.post(url + "/decide", json=dict(decisions=rest)))
        self.assertEqual(self.ok(self.acct.post(url + "/settle", json={}))["total"], "320")
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{saved}"))["total"], "320")

    def test_likely_rows_can_be_kept_apart(self):
        saved, url, d = self._compare("Apart Sup", [("2026-09-04", "Xerox", "50", "")], [("2026-09-05", "Xerox", "50", "")])
        d = self.ok(self.acct.post(url + "/decide", json=dict(apart=[1])))
        self.assertTrue(all(r["apart"] for r in d["rows"]))
        self.assertTrue(all(r["apart"] for r in self.ok(self.acct.get(url))["rows"]), "The answer is kept")
        d = self.ok(self.acct.post(url + "/decide", json=dict(same=[1])))
        # Deciding one row by itself also keeps them apart, and the other row waits for its own decision.
        theirs = next(r for r in d["rows"] if r["uploaded"])
        d = self.ok(self.acct.post(url + "/decide", json=dict(decisions={theirs["id"]: dict(choice="include")})))
        self.assertEqual((d["undecided"], d["final_total"]), (1, "50"))
        ours = next(r for r in d["rows"] if r["recorded"])
        self.ok(self.acct.post(url + "/decide", json=dict(decisions={ours["id"]: dict(choice="include")})))
        self.assertEqual(self.ok(self.acct.post(url + "/settle", json={}))["total"], "100")

    def test_an_open_comparison_from_before_gets_the_suggestions(self):
        import database
        saved, url, d = self._compare("Older Sup", [("2026-09-03", "Travelling", "30", "")], [("2026-09-03", "Metro", "30", "")])
        old = [{k: v for k, v in r.items() if k not in ("group", "why", "apart")} for r in d["rows"]]
        with database.connect() as db:
            db.execute("UPDATE fs_upload SET rows=? WHERE id=?", (json.dumps(old), int(url.rsplit("/", 1)[1])))
        self.assertEqual({r["group"] for r in self.ok(self.acct.get(url))["rows"]}, {1})
        self.assertEqual(self.ok(self.acct.post(url + "/decide", json=dict(same=[1])))["final_total"], "30")

    def test_the_sheet_list_reads_each_date_of_trips_once(self):
        import supervisor_expenses as se
        for n in range(3):
            sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name=f"Trip Sup {n}", pc_name="PC Trips")))["id"]
            self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sid, period_start="2026-07-01", period_end="2026-07-10",
                lines=[dict(date="2026-07-02", description="Nashik to Pune", amounts={"Travelling": "100"}) for _ in range(2)])))
        import database
        with database.connect() as db:
            asked = []
            db.set_trace_callback(lambda q: asked.append(q) if "l.date=" in q else None)
            found = se.listing(db, dict(role="Accounts"), search="Trip Sup", page=0)
            db.set_trace_callback(None)
        self.assertEqual((found["count"], len(asked)), (3, 1))
        self.assertTrue(all(x["flagged"] == 2 for x in found["items"]), "Each trip is still found on the other sheets")


class OfficeRoles(Base):
    """The office process: the junior accounts team checks, the accountant (Verifier) does the second check with full access,
    the coordinator reviews their own team, the project manager (Signatory) approves."""

    team, manual = WageComparisons.team, WageComparisons.manual

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "ver" not in _FIXTURE:
            cls.put("people", name="Fixture Verifier", role="Verifier", ulb="", login="verifier", password="verifier-only-secret")
            _FIXTURE["ver"] = cls.login("verifier", "verifier-only-secret")
        cls.ver = _FIXTURE["ver"]

    def no(self, response, words=""):
        self.assertIn(response.status_code, (400, 403), response.text)
        self.assertIn(words, response.json()["detail"])

    def step(self, client, kind, eid, stage, **p):
        return client.post(f"/api/review/{kind}/{eid}/step", json=dict(stage=stage, note="Checked", **p))

    def stage(self, kind, eid):
        return self.ok(self.acct.get(f"/api/review/{kind}/{eid}"))["stage"]

    def mine(self, client):
        if client is self.sig:  # the final approver has their own list
            word = {"expenses": "fs_expense_sheet", "wages": "wage_comparison", "advances": "fs_advance_ask"}
            refs = [x["ref"].split("/") for x in self.ok(client.get("/api/approver"))["items"]]
            return {(word[k], int(n)) for k, n in refs if k in word}
        return {(x["entity"], x["id"]) for x in self.ok(client.get("/api/review/waiting"))["items"] if x["mine"]}

    def wage(self, start, end):
        body = self.manual([self.team("Team R", (100, 0, 0, 0, 0), [dict(name="Payee One", rate="8", beneficiary=self.b1), dict(name="Payee Two", rate="8", beneficiary=self.b1)])],
                           pcs=self.pcs, period_from=start, period_to=end)
        cid = self.ok(self.acct.post("/api/wage-comparisons", json=body))["id"]
        self.act(self.acct, cid, "Submit")
        return cid, body

    def act(self, client, cid, action, **p):
        version = self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        return self.ok(client.post(f"/api/wage-comparisons/{cid}/action", json=dict(action=action, version=version, **p)))

    def expense(self, name, start, end, **details):
        sid = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name="Roles PC"), period_start=start, period_end=end,
                      lines=[dict(date=start, description="Hotel", amounts={"Hotel / Lodge": "500"}, details=details)])))["id"]
        with connect() as db:
            db.execute("UPDATE fs_pc SET person=? WHERE name='Roles PC'", (self.pcs,))
            db.commit()
        return sid

    def test_wage_steps_belong_to_their_login(self):
        cid, _ = self.wage("2026-10-01", "2026-10-07")
        key = ("wage_comparison", cid)
        self.assertEqual([key in self.mine(c) for c in (self.acct, self.ver, self.sig, self.coord)], [True, False, False, False])
        self.no(self.step(self.ver, "wage", cid, "First check"), "junior accounts team")
        self.ok(self.step(self.acct, "wage", cid, "First check"))
        self.assertEqual([key in self.mine(c) for c in (self.acct, self.ver, self.sig, self.coord)], [False, True, False, False])
        self.no(self.step(self.acct, "wage", cid, "Second check"), "done by the accountant")
        self.no(self.ver.post(f"/api/wage-comparisons/{cid}/action", json=dict(action="Approve", version=1)))
        self.ok(self.step(self.ver, "wage", cid, "Second check"))
        self.assertEqual([key in self.mine(c) for c in (self.acct, self.ver, self.sig, self.coord)], [False, False, True, False])
        # The Signatory asks the coordinator; the coordinator is told, answers, and the approval waits for the question to be closed.
        rid = self.ok(self.sig.post(f"/api/review/wage/{cid}/remarks", json=dict(kind="Question for coordinator", text="Why 40 plates less?")))["id"]
        told = [x for x in self.ok(self.coord.get("/api/review/notices"))["items"] if x.get("remark") == rid]
        self.assertEqual((told[0]["mine"], told[0]["action"]), (True, "Answer it"))
        self.assertFalse(next(x for x in self.ok(self.acct.get("/api/review/notices"))["items"] if x.get("remark") == rid)["mine"])
        self.ok(self.coord.get(f"/api/review/wage/{cid}/summary"))
        self.ok(self.coord.post(f"/api/review/remarks/{rid}/reply", json=dict(text="Two days of rain")))
        self.ok(self.sig.post(f"/api/review/remarks/{rid}/close", json={}))
        self.act(self.sig, cid, "Approve")

    def test_send_back_repeats_only_the_later_check(self):
        cid, _ = self.wage("2026-10-08", "2026-10-14")
        self.ok(self.step(self.acct, "wage", cid, "First check"))
        self.ok(self.step(self.ver, "wage", cid, "Second check"))
        back = lambda c, note: c.post(f"/api/review/wage/{cid}/back", json=dict(note=note))
        self.no(back(self.ver, "Not with me"), "not with you")
        self.no(back(self.sig, ""), "Write what")
        self.ok(back(self.sig, "Rate must be 7"))
        st = self.ok(self.ver.get(f"/api/review/wage/{cid}"))
        self.assertEqual((st["stage"], st["can"]["back"]), ("Second check", "First check"))
        self.assertIn("Rate must be 7", st["sent_back"]["text"])
        self.ok(back(self.ver, "Count the plates again"))
        self.assertEqual(self.stage("wage", cid), "First check")
        self.no(back(self.acct, "Nowhere to go"), "not with you")

    def test_hold_one_worker(self):
        cid, body = self.wage("2026-10-15", "2026-10-21")
        self.ok(self.step(self.acct, "wage", cid, "First check"))
        self.ok(self.step(self.ver, "wage", cid, "Second check"))
        payees = lambda: {y["name"]: y for y in self.ok(self.acct.get(f"/api/wage-comparisons/{cid}/payees"))}
        hold = lambda c, name, **p: c.post(f"/api/wage-comparisons/payees/{payees()[name]['id']}/hold", json=p)
        self.no(hold(self.sig, "Payee One", hold=True, note=""), "Write why")
        self.no(hold(self.coord, "Payee One", hold=True, note="not allowed"))
        self.ok(hold(self.sig, "Payee One", hold=True, note="Field book not received"))
        self.ok(self.sig.post(f"/api/review/wage/{cid}/back", json=dict(note="Reduce the rate")))
        # A corrected sheet keeps the hold; the held worker cannot be dropped from it unnoticed.
        lines = [dict(body["lines"][0], payees=[dict(body["lines"][0]["payees"][0], rate="7"), dict(body["lines"][0]["payees"][1], rate="7")])]
        version = lambda: self.ok(self.acct.get(f"/api/wage-comparisons/{cid}"))["version"]
        gone = [dict(lines[0], payees=lines[0]["payees"][1:])]
        self.no(self.ver.post(f"/api/wage-comparisons/{cid}", json=dict(body, lines=gone, version=version(), note="Rate reduced")), "is on hold")
        self.ok(self.ver.post(f"/api/wage-comparisons/{cid}", json=dict(body, lines=lines, version=version(), note="Rate reduced")))
        self.assertEqual(payees()["Payee One"]["hold_note"], "Field book not received")
        self.checks_by_login(cid)
        self.act(self.sig, cid, "Approve")
        pay = lambda name: self.acct.post("/api/wage-payments", json=dict(paid_on="2026-10-22", items=[dict(payee=payees()[name]["id"])]))
        self.no(pay("Payee One"), "on hold")
        with connect() as db:
            from bank_details import _sheet_rows
            self.assertEqual([r["staff"] for r in _sheet_rows(db, dict(role="Accounts", id=self.acct_id), cid)[1]], ["Payee Two"])
        self.ok(pay("Payee Two"))
        self.assertEqual(self.ok(self.acct.get("/api/wage-payments/status"))[str(cid)]["held"], 1)
        self.no(hold(self.acct, "Payee One", hold=False), "Only the person")
        self.ok(hold(self.sig, "Payee One", hold=False))
        self.ok(pay("Payee One"))

    def checks_by_login(self, cid):
        while (stage := self.stage("wage", cid)) != "Signatory approval":
            self.ok(self.step(self.acct if stage == "First check" else self.ver, "wage", cid, stage))

    def test_expense_keeps_the_coordinator_and_needs_a_reason_for_a_missing_bill(self):
        sid = self.expense("Roles Sup One", "2026-10-01", "2026-10-05", bill_pending=True)
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.no(self.step(self.acct, "expense", sid, "First check"), "Write why the bill is not submitted")
        line = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["lines"][0]["id"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/lines/{line}/bill", json=dict(action="pending", note="Hotel sends it on Monday")))
        self.ok(self.step(self.acct, "expense", sid, "First check"))
        self.ok(self.step(self.ver, "expense", sid, "Second check"))
        key = ("fs_expense_sheet", sid)
        self.assertEqual([key in self.mine(c) for c in (self.acct, self.ver, self.sig, self.coord)], [False, False, False, True])
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))
        self.assertIn(key, self.mine(self.sig))
        self.no(self.ver.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))

    def test_coordinator_login_is_the_pc_typed_on_the_bill(self):
        mk = lambda name, pc: self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name=pc), period_start="2026-10-11", period_end="2026-10-12",
                                      lines=[dict(date="2026-10-11", description="Copies", amounts={"Xerox": "20"})])))["id"]
        # The login first, the bill later; and the bill first, the login later.
        first = self.put("people", name="Early Login PC", role="PCS", ulb="", login="early-pc", password="early-only-secret")
        a, b = mk("Early Sup", "early login pc"), mk("Late Sup", "Late Login PC")
        late = self.put("people", name="Late Login PC", role="PCS", ulb="", login="late-pc", password="late-only-secret")
        with connect() as db:
            import review_flow
            self.assertEqual([review_flow.sheet(db, "fs_expense_sheet", x)["coordinator"] for x in (a, b)], [first, late])
            self.assertEqual(db.execute("SELECT count(*) FROM person WHERE name IN ('Early Login PC','Late Login PC','early login pc')").fetchone()[0], 2)

    def test_coordinator_reads_only_their_own_sheets(self):
        sid = self.expense("Team Sup", "2027-05-01", "2027-05-10")
        other = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name="Other Team Sup", pc_name="Another PC"), period_start="2027-05-01", period_end="2027-05-10",
                        lines=[dict(date="2027-05-01", description="Hotel", amounts={"Hotel / Lodge": "300"})])))["id"]
        with connect() as db:
            db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE id=?", (self.b1, sid))
            for x, km in ((sid, "Panvel station to Kalamboli depot"), (other, "Panvel station to Kalamboli depot by bus")):
                db.execute("INSERT INTO fs_expense_line(sheet,created,date,description,amounts,payment_mode,note,details) VALUES(?,'2027-05-03','2027-05-03',?,'{\"Travelling\": \"77\"}','','','{}')", (x, km))
            owner = {r["id"]: r["supervisor"] for r in db.execute("SELECT id,supervisor FROM fs_expense_sheet")}
            number = db.execute("SELECT account_no FROM beneficiary WHERE id=?", (self.b1,)).fetchone()[0]
            bills = [db.execute("INSERT INTO fs_bill(supervisor,name,digest,status,sheet,uploaded_at,guess) VALUES(?,?,?,?,?,?,?)",
                                (owner[x], "bill.jpg", "team-test-bill", "Added", x, "2027-05-02T00:00:00+00:00", "{}")).lastrowid for x in (sid, other)]
            db.commit()
        (DATA / "files").mkdir(exist_ok=True)
        (DATA / "files" / "team-test-bill").write_bytes(b"photo")
        listed = {x["id"]: x for x in self.ok(self.coord.get("/api/team/expenses"))["items"]}
        self.assertEqual(listed[sid]["state"], "Draft", "A sheet is visible before it is sent for checking")
        self.assertNotIn(other, listed)
        shown = self.coord.get(f"/api/team/expenses/{sid}")
        self.assertEqual(self.ok(shown)["lines"][0]["total"], "500.00" if "500.00" in shown.text else "500")
        self.assertEqual(self.coord.get(f"/api/team/bills/{bills[0]}/file").content, b"photo")
        pages = [shown.text, self.coord.get(f"/api/team/expenses/{sid}/print").text, self.coord.get("/api/team/expenses").text]
        self.assertIn("Same trip is on Other Team Sup's sheet", self.acct.get(f"/api/supervisor-expenses/{sid}").text)
        self.assertIn("The same trip is on another supervisor's sheet", shown.text)
        self.assertNotIn("Other Team Sup", shown.text)
        version = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["version"]
        with connect() as db:
            holder = dict(db.execute("SELECT name,ifsc FROM beneficiary WHERE id=?", (self.b1,)).fetchone())
            import supervisor_expenses as se
            u = dict(db.execute("SELECT * FROM person WHERE role='Accounts' LIMIT 1").fetchone())
            se._history(db, u, sid, version, "Bank account chosen", f"Pay to {holder['name']} ····0001 {holder['ifsc']}")
            db.commit()
        self.assertIn(holder["ifsc"], self.acct.get(f"/api/supervisor-expenses/{sid}").text)
        told = self.ok(self.coord.get(f"/api/team/expenses/{sid}"))["history"]
        self.assertIn("Bank account chosen", [h["event"] for h in told])
        self.assertNotIn(holder["ifsc"], json.dumps(told))
        for text in pages:
            self.assertNotIn(number, text, "A coordinator never sees a full account number")
        for path in (f"expenses/{other}", f"expenses/{other}/print", f"expenses/{other}/xlsx", f"bills/{bills[1]}/file"):
            self.no(self.coord.get("/api/team/" + path), "another coordinator")
        self.no(self.coord.get(f"/api/supervisor-expenses/{sid}"))
        for client, words in ((self.acct, "coordinator's login"), (self.ver, "coordinator's login"), (self.sig, "final approval only")):
            self.no(client.get("/api/team/expenses"), words)
        self.assertEqual(self.anon.get("/api/team/expenses").status_code if hasattr(self, "anon") else 401, 401)
        for step in ("Submit", "Return"):  # with the reason for no bank account
            version = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["version"]
            self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action=step, note="More bills", version=version, bank_note="Paid in cash")))
        self.assertIn(sid, {x["id"] for x in self.ok(self.coord.get("/api/team/expenses"))["items"]})
        self.ok(self.coord.get("/api/team/wages"))

    def test_hold_while_checking_and_only_accounts_answers_for_the_coordinator(self):
        sid = self.expense("Hold Sup", "2027-06-01", "2027-06-10")
        get = lambda: self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        hold = lambda client, amount: client.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="hold", amount=amount, note="Hotel bill to verify", version=get()["version"]))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=get()["version"])))
        self.ok(hold(self.ver, "50"))  # The accountant can hold an amount already during the first check.
        jid = next(a["id"] for a in get()["settlement"]["adjustments"] if a["amount"] in ("50", "50.00"))
        self.ok(self.ver.post(f"/api/supervisor-expenses/adjustments/{jid}/remove", json=dict(version=get()["version"])))
        self.ok(hold(self.acct, "100"))
        self.assertEqual(self.stage("expense", sid), "First check")
        self.ok(self.step(self.acct, "expense", sid, "First check"))
        self.no(hold(self.acct, "50"))
        self.ok(self.step(self.ver, "expense", sid, "Second check"))
        self.assertTrue(self.ok(self.ver.get(f"/api/review/expense/{sid}"))["can"]["coordinator"], "The accountant may write down a telephone answer")
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))
        self.no(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", date="2027-06-02", amount="10", version=get()["version"])))
        self.ok(hold(self.sig, "50"))
        self.assertEqual(self.stage("expense", sid), "Signatory approval", "A hold keeps the checks that are done")
        jid = next(a["id"] for a in get()["settlement"]["adjustments"] if a["amount"] in ("50", "50.00"))
        self.ok(self.sig.post(f"/api/supervisor-expenses/adjustments/{jid}/remove", json=dict(version=get()["version"])))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="", version=get()["version"])))
        self.assertEqual(float(get()["pay"]["approved_amount"]), 400)
        self.no(hold(self.sig, "10"))

    def test_a_held_amount_never_exceeds_what_is_passed(self):
        sid = self.expense("Over Hold Sup", "2027-07-01", "2027-07-10")
        get = lambda: self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=get()["version"])))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="hold", amount="400", note="Hotel bill to verify", version=get()["version"])))
        line = get()["lines"][0]
        head = next(iter(line["amounts"]))
        cut = lambda amount: {str(line["id"]): dict(description=line["description"], amounts=line["amounts"], cuts={head: amount})}
        before = get()
        self.no(self.acct.post(f"/api/review/expense/{sid}/lines", json=dict(version=before["version"], edits=cut("500"))), "more than the passed amount")
        self.no(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="First check", version=before["version"], edits=cut("500"))), "more than the passed amount")
        self.assertEqual((get()["version"], get()["lines"][0]["details"].get("cuts")), (before["version"], line["details"].get("cuts")), "A refused cut changes nothing")
        self.ok(self.acct.post(f"/api/review/expense/{sid}/lines", json=dict(version=before["version"], edits=cut("60"))))
        self.assertEqual(float(get()["checks"]["payable_total"]), 40)
        for client, stage in ((self.acct, "First check"), (self.ver, "Second check"), (self.coord, "Coordinator review")):
            self.ok(self.step(client, "expense", sid, stage))
        # A minus that got in some other way is still stopped at the final approval.
        with connect() as db:
            db.execute("UPDATE fs_expense_line SET details=json_set(details,'$.cuts',json(?)) WHERE id=?", (json.dumps({head: "500"}), line["id"]))
            db.commit()
        self.no(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="", version=get()["version"])), "more than the passed amount")

    def test_only_the_coordinator_or_accounts_answers_a_question(self):
        sid = self.expense("Question Sup", "2027-08-01", "2027-08-10")
        version = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["version"]
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=version)))
        self.no(self.sig.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Question for coordinator", text="Too early")), "not waiting for your approval")
        for client, stage in ((self.acct, "First check"), (self.ver, "Second check"), (self.coord, "Coordinator review")):
            self.ok(self.step(client, "expense", sid, stage))
        ask = lambda: self.ok(self.sig.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Question for coordinator", text="Was the hotel needed?")))["id"]
        answer = lambda client, rid: client.post(f"/api/review/remarks/{rid}/reply", json=dict(text="Yes, night work"))
        one, two, three = ask(), ask(), ask()
        todo = lambda client: self.ok(client.get(f"/api/review/expense/{sid}"))["to_do"]
        self.assertEqual(todo(self.coord)["action"], "Answer it")
        self.assertIsNone(todo(self.sig))
        self.no(answer(self.sig, one), "Only Accounts")
        self.ok(answer(self.coord, one))
        self.ok(answer(self.acct, two))
        self.ok(answer(self.ver, three))
        self.assertIsNone(todo(self.coord))
        self.assertIn("Close it", todo(self.sig)["action"])

    def test_accountant_has_everything_the_junior_team_has(self):
        duties = lambda c: {k: v for k, v in self.ok(c.get("/api/session"))["user"]["duties"].items() if k != "old_balance"}
        self.assertEqual([self.ok(c.get("/api/session"))["user"]["duties"]["old_balance"] for c in (self.acct, self.ver, self.sig, self.coord)], [True, True, False, False])
        self.assertEqual(duties(self.ver), dict(check=False, verify=True, coordinate=False, approve=False, pay=True, only_approves=False))
        self.assertEqual(duties(self.acct), dict(check=True, verify=False, coordinate=False, approve=False, pay=True, only_approves=False))
        self.assertEqual(duties(self.sig), dict(check=False, verify=False, coordinate=False, approve=True, pay=False, only_approves=True))
        self.assertEqual(duties(self.coord), dict(check=False, verify=False, coordinate=True, approve=False, pay=False, only_approves=False))
        sid = self.expense("Open Draft Sup", "2026-05-01", "2026-05-10")
        cid, _ = self.wage("2026-05-01", "2026-05-07")
        for path in (f"supervisor-expenses/{sid}", f"supervisor-expenses/{sid}/print", f"supervisor-expenses/{sid}/xlsx", f"wage-comparisons/{cid}", f"wage-comparisons/{cid}/payees",
                     f"wage-comparisons/{cid}/report", f"review/expense/{sid}", f"review/wage/{cid}/summary", "review/timeline", "dashboard", "expense-exceptions", "wage-registers/backdated",
                     "audit", "bank-details", "wage-payments/status", "supervisor-payments", "weekly-fooding/summary", "weekly-fooding?week_start=2026-05-04", "qr-inbox", "supervisor-expenses/uploads",
                     "payment-batches", "policies", "state"):
            mine, theirs = self.ver.get("/api/" + path), self.acct.get("/api/" + path)
            self.assertEqual(mine.status_code, theirs.status_code, path)
            if "json" in theirs.headers.get("content-type", "") and path != "state":
                keep = lambda r: json.dumps(r.json(), sort_keys=True)
                if not path.startswith(("review/", "dashboard")):
                    self.assertEqual(keep(mine), keep(theirs), path)
        a, b = (self.ok(c.get("/api/state")) for c in (self.acct, self.ver))
        self.assertEqual({k: len(v) for k, v in a.items() if isinstance(v, list)}, {k: len(v) for k, v in b.items() if isinstance(v, list)})
        self.assertIn(sid, {x["id"] for x in self.ok(self.ver.get("/api/supervisor-expenses"))["items"]})
        self.assertIn(cid, {x["id"] for x in self.ok(self.ver.get("/api/wage-comparisons"))})
        self.ok(self.ver.post("/api/bank-details", json=dict(name="Accountant Payee", account_no="123456789012", ifsc="TEST0000001", bank="Test Bank")))
        # The final approval and giving out office logins stay with the project manager.
        self.no(self.ver.post("/api/records/people", json=dict(name="N", role="Accounts")))
        self.no(self.ver.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))

    def test_accountant_corrects_before_and_at_the_second_check_then_pays(self):
        sid = self.expense("Accountant Sup", "2026-02-01", "2026-02-10")
        get = lambda: self.ok(self.ver.get(f"/api/supervisor-expenses/{sid}"))
        can = lambda c: self.ok(c.get(f"/api/review/expense/{sid}"))["can"]
        def lower(client, amount):
            line = get()["lines"][0]
            head = next(iter(line["amounts"]))
            return client.post(f"/api/review/expense/{sid}/lines", json=dict(version=get()["version"], edits={str(line["id"]): dict(amounts={head: amount})}))
        self.ok(self.ver.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash", version=get()["version"])))
        self.assertEqual((can(self.ver)["check"], can(self.ver)["correct"], can(self.ver)["back"]), (False, True, None))
        self.assertNotIn(("fs_expense_sheet", sid), self.mine(self.ver))
        self.ok(lower(self.ver, "450"))
        self.no(self.step(self.ver, "expense", sid, "First check"), "junior accounts team")
        self.assertEqual(self.stage("expense", sid), "First check", "A correction does not finish the first check")
        self.ok(self.step(self.acct, "expense", sid, "First check"))
        self.assertIn(("fs_expense_sheet", sid), self.mine(self.ver))
        self.assertFalse(can(self.acct)["correct"])
        self.no(lower(self.acct, "470"), "accountant")
        self.ok(lower(self.ver, "400"))
        self.ok(self.step(self.ver, "expense", sid, "Second check"))
        self.assertFalse(can(self.ver)["correct"])
        self.no(lower(self.ver, "300"), "not at first or second check")
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))
        pay = lambda: self.ver.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-05-12", mode="Cash", items=[dict(sheet=sid, amount="400")]))
        self.no(pay())
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", version=get()["version"])))
        self.ok(self.ver.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=self.b1)))
        self.ok(pay())
        self.assertEqual(get()["pay"]["state"], "Paid")

    def test_approver_filters_full_sheet_and_files_without_bank_accounts(self):
        sid = self.expense("Filter Sup", "2025-10-01", "2025-10-10")
        cid, _ = self.wage("2025-10-01", "2025-10-07")
        with connect() as db:
            db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE id=?", (self.b1, sid))
            db.execute("UPDATE wage_comparison_payee SET beneficiary=? WHERE line IN (SELECT id FROM wage_comparison_line WHERE comparison=?)", (self.b1, cid))
            bank = db.execute("SELECT account_no,ifsc,name FROM beneficiary WHERE id=?", (self.b1,)).fetchone()
            db.commit()
        files = [f"approver/{k}/{n}/{w}" for k, n in (("expenses", sid), ("wages", cid)) for w in ("xlsx", "print")] + [f"approver/wages/{cid}/counts"]
        for f in files:  # still a draft, or in the first check
            self.no(self.sig.get("/api/" + f), "not waiting for your approval")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        for kind, eid in (("expense", sid), ("wage", cid)):
            self.ok(self.step(self.acct, kind, eid, "First check"))
            self.ok(self.step(self.ver, kind, eid, "Second check"))
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))

        def text(raw):
            if raw[:2] != b"PK":
                return raw.decode("latin-1").split("\nxref\n")[0]
            return " ".join(str(v) for ws in load_workbook(io.BytesIO(raw)) for r in ws.iter_rows(values_only=True) for v in r if v is not None)
        for f in files:
            r = self.sig.get("/api/" + f)
            self.assertEqual(r.status_code, 200, f)
            body = text(r.content)
            for secret in (bank["account_no"], bank["ifsc"], "BANK DETAILS"):
                self.assertNotIn(secret, body, f)
        self.assertIn(bank["account_no"], text(self.acct.get(f"/api/supervisor-expenses/{sid}/xlsx").content))  # Accounts pays, so it is there
        self.no(self.acct.get(f"/api/approver/expenses/{sid}/xlsx"), "Only the project manager")
        self.no(self.sig.get(f"/api/approver/expenses/{sid}/counts"), "not found")

        d = self.ok(self.sig.get(f"/api/approver/expenses/{sid}"))
        self.assertEqual(sum(float(d["grid"]["totals"][h]) for h in d["grid"]["heads"]), float(d["grid"]["total"]))
        w = self.ok(self.sig.get(f"/api/approver/wages/{cid}"))
        self.assertEqual(sum(float(x["wage"]) for x in w["grid"]["lines"]), float(w["grid"]["total"]))

        def refs(**q):
            return {x["ref"] for x in self.ok(self.sig.get("/api/approver", params=dict(dict(view="all"), **q)))["items"]}
        e, w = f"expenses/{sid}", f"wages/{cid}"
        self.assertTrue({e, w} <= refs())
        self.assertEqual({e, w} & refs(kind="Expenses"), {e})
        self.assertEqual({e, w} & refs(start="2025-10-08", end="2025-10-31"), {e})
        self.assertFalse({e, w} & refs(end="2025-09-30"))
        self.assertFalse({e, w} & refs(state="Paid"))
        self.assertEqual({e, w} & refs(state="To approve", search="filter sup"), {e})
        row = next(x for x in self.ok(self.sig.get("/api/approver", params=dict(view="all")))["items"] if x["ref"] == e)
        self.assertIn(e, refs(ulb=row["place"], coordinator=row["coordinator"]))
        self.assertNotIn(e, refs(coordinator="Nobody"))
        self.no(self.sig.get("/api/approver?start=2025-11-01&end=2025-10-01"), "after the last date")
        self.no(self.sig.get("/api/approver?state=Draft"), "status")
        raw = self.sig.get("/api/approver/list.xlsx", params=dict(view="all", search="filter sup"))
        self.assertEqual(raw.status_code, 200)
        self.assertIn("Filter Sup", text(raw.content))
        self.no(self.sig.get("/api/approver/list.xlsx?search=nobody-here"), "nothing to download")

    def test_approver_files_hide_payment_references_and_keep_typed_text(self):
        import approver
        import approver_files as af
        sid = self.expense("Reference Sup", "2025-08-01", "2025-08-10")
        with connect() as db:
            db.execute("UPDATE fs_expense_line SET description='=1+1' WHERE sheet=?", (sid,))
            db.commit()
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="qr", amount="10", date="2025-08-03", reference="UTRSECRET99")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.ok(self.step(self.acct, "expense", sid, "First check"))
        self.ok(self.step(self.ver, "expense", sid, "Second check"))
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))
        raw = self.sig.get(f"/api/approver/expenses/{sid}/xlsx").content
        cells = [c for ws in load_workbook(io.BytesIO(raw)) for r in ws.iter_rows() for c in r if c.value is not None]
        self.assertFalse([c for c in cells if "UTRSECRET99" in str(c.value)])
        self.assertEqual({c.data_type for c in cells if c.value == "=1+1"}, {"s"})
        self.assertNotIn("UTRSECRET99", self.sig.get(f"/api/approver/expenses/{sid}/print").text)
        self.assertIn("UTRSECRET99", self.acct.get(f"/api/supervisor-expenses/{sid}/print").text)
        with connect() as db:  # rows made only for this check, and taken back
            me = db.execute("SELECT id,name FROM person ORDER BY id LIMIT 1").fetchone()
            n = db.execute("INSERT INTO claim(kind,person,pcs,ulb,start,end,title,stage,creator,created) VALUES('Expenses',?,?,'East','2025-08-01','2025-08-02','Site visit','Verified',?,'2025-08-03T20:30:00+00:00')", (me[0], me[0], me[0])).lastrowid
            made = approver.sheet_file(db, dict(id=me[0], role="Signatory", name=""), "claim", str(n), "xlsx")
            self.assertEqual(load_workbook(io.BytesIO(made[0])).active.title, "Expenses request  Site visit")
            found = lambda **f: approver.find(db, "waiting", **f)[0]
            self.assertIn(f"claim-{n}", [x["key"] for x in found(coordinator=me[1])])
            for ulb, name in (("Left ULB", "Left"), ("Right ULB", "Right")):
                staff = db.execute("INSERT INTO fooding_staff(name,ulb,pcs,created,modified) VALUES(?,?,?,'2025-08-01','2025-08-01')", (name, ulb, me[0])).lastrowid
                db.execute("INSERT INTO fooding_item(staff,week_start,week_end,ulb,pcs,gross,payable,stage,decision,decided_at,created,modified) VALUES(?,'2025-08-04','2025-08-10',?,?,'700','700','Sent','Approved','2025-08-11T05:00:00+00:00','2025-08-11','2025-08-11')", (staff, ulb, me[0]))
            week = lambda **f: [(x["amount"], x["who"]) for x in found(kind="Fooding", start="2025-08-04", end="2025-08-10", **f)]
            self.assertEqual((week(), week(ulb="Left ULB")), ([("1400", "2 people")], [("700", "1 person")]))
            db.execute("INSERT INTO backdated_plates(ulb,worker,work_from,work_to,plates,rate,amount,reason,added_on,status,created) VALUES('U','Big','2025-08-01','2025-08-02',1,'5','99000','late','2025-08-03','Waiting for approval','2025-08-03')")
            self.assertEqual(found(sort="amount", desc=True)[0]["who"], "Big")
            db.execute("INSERT INTO wage_approval_sheet(ulb,period,payload,status,created) VALUES('U','Jan: 1-7','{}','Submitted','2025-08-03')")
            self.assertFalse([x for x in found(start="2020-01-01", end="2020-01-31")])
            db.rollback()
        self.assertEqual((af.ddmm("2026-02-01T20:30:00+00:00"), af.ddmm("2026-02-01")), ("02/02/2026", "01/02/2026"))

    def test_approver_figures_leave_out_held_pay_and_find_people_in_fooding(self):
        import approver
        cid, _ = self.wage("2026-06-01", "2026-06-07")
        for client, stage in ((self.acct, "First check"), (self.ver, "Second check")):
            self.ok(self.step(client, "wage", cid, stage))
        whole = self.ok(self.sig.get(f"/api/approver/wages/{cid}"))
        payee = whole["items"][0]
        self.ok(self.sig.post(f"/api/wage-comparisons/payees/{payee['id']}/hold", json=dict(hold=True, note="Count not clear")))
        now = self.ok(self.sig.get(f"/api/approver/wages/{cid}"))
        left = float(whole["amount"]) - float(payee["amount"])
        self.assertAlmostEqual(float(now["amount"]), left)
        row = [x for x in self.ok(self.sig.get("/api/approver"))["items"] if x["ref"] == f"wages/{cid}"][0]
        self.assertAlmostEqual(float(row["amount"]), left)
        self.assertEqual([c["on_behalf"] for c in now["checked"]], ["", ""])
        self.assertIn("Held back", self.sig.get(f"/api/approver/wages/{cid}/print").text)
        self.act(self.sig, cid, "Approve")  # the same money after the approval, on the list, the sheet and the files
        row = next(x for x in self.ok(self.sig.get("/api/approver?view=approved"))["items"] if x["ref"] == f"wages/{cid}")
        self.assertAlmostEqual(float(row["amount"]), left)
        self.assertAlmostEqual(float(row["less"]), float(payee["amount"]))
        self.assertAlmostEqual(float(self.ok(self.sig.get(f"/api/approver/wages/{cid}"))["amount"]), left)
        for what in ("xlsx", "counts"):
            book = load_workbook(io.BytesIO(self.sig.get(f"/api/approver/wages/{cid}/{what}").content))
            self.assertIn("to pay now", " ".join(str(c) for r in book.worksheets[0].iter_rows(values_only=True) for c in r if c).lower(), what)
        # A back-dated entry shows the day it was approved and whether it is paid; every one is listed.
        with connect() as db:
            for i in range(205):
                db.execute("INSERT INTO backdated_plates(ulb,worker,work_from,work_to,plates,rate,amount,reason,added_on,status,decided_by,decided_at,created) "
                           "VALUES('ULB',?,'2026-01-01','2026-01-02',10,'5','50','late','2026-02-01','Approved',?,'2026-06-20T10:00:00+00:00','2026-02-01T10:00:00+00:00')", (f"Old Plates {i}", self.ok(self.sig.get("/api/session"))["user"]["id"]))
            found = [x for x in approver.approved(db) if x["who"].startswith("Old Plates")]
            db.rollback()
        self.assertEqual((len(found), found[0]["approved_at"][:10], found[0]["paid_state"]), (205, "2026-06-20", "Not paid yet"))

    def test_final_approver_sees_only_what_waits_or_is_approved(self):
        sid = self.expense("Approver Sup", "2026-04-01", "2026-04-10")
        cid, _ = self.wage("2026-04-01", "2026-04-07")
        with connect() as db:
            db.execute("UPDATE fs_expense_sheet SET beneficiary=? WHERE id=?", (self.b1, sid))
            db.commit()
        closed = "final approval only"
        for path in ("supervisor-expenses", f"supervisor-expenses/{sid}", "supervisor-expenses/bills", "supervisor-expenses/bills/1/file", "supervisor-expenses/uploads", "supervisor-expenses/advances",
                     "qr-inbox", "qr-inbox/1/image", "bank-details", "supervisor-payments", "wage-payments", "wage-payments/status", "wage-comparisons", f"wage-comparisons/{cid}", "advance-requests",
                     "weekly-fooding", "weekly-fooding/summary", "expense-exceptions", "review/waiting", "review/notices", "reports", "management/payments", "export", "audit", "documents/1", "team/expenses", "reports/payment-checks",
                     "bank-sheets", "supervisor-submissions/wages", "whatsapp-inbox/1/file", "supervisor-links", "registers/advances"):
            r = self.sig.get("/api/" + path)
            if r.status_code == 404:  # no such page for anybody
                self.assertEqual(self.acct.get("/api/" + path).json(), dict(detail="Not Found"), path)
                continue
            self.assertEqual((r.status_code, closed in r.text), (403, True), path)
        for path, body in (("payment-batches", {}), ("wage-payments", dict(items=[])), ("supervisor-payments", dict(items=[])), ("weekly-fooding/pay", dict(items=[])), ("records/beneficiaries", dict(name="X")),
                           ("records/payments", {}), ("supervisor-expenses", {}), ("wage-comparisons", {}), ("advance-requests", {}), ("records/claims", {}), ("bank-details", {})):
            r = self.sig.post("/api/" + path, json=body)
            self.assertEqual((r.status_code, closed in r.text), (403, True), path)
        state = self.ok(self.sig.get("/api/state"))
        self.assertEqual([state[k] for k in ("claims", "payments", "documents", "beneficiaries", "mappings")], [[]] * 5)
        listed = lambda **q: {x["ref"]: x for x in self.ok(self.sig.get("/api/approver", params=q))["items"]}
        refs = (f"expenses/{sid}", f"wages/{cid}")
        def hidden():
            seen = {**listed(), **listed(view="approved")}
            self.assertFalse(set(refs) & set(seen))
            for ref in refs:
                self.no(self.sig.get("/api/approver/" + ref), "not waiting for your approval")
                self.no(self.sig.get("/api/review/" + ref), "not waiting for your approval")
        hidden()  # a draft, and a sheet waiting for the first check
        self.ok(self.ver.get(f"/api/supervisor-expenses/{sid}"))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        for kind, eid in (("expense", sid), ("wage", cid)):
            self.ok(self.step(self.acct, kind, eid, "First check"))
        hidden()
        self.ok(self.ver.get(f"/api/supervisor-expenses/{sid}"))
        self.assertIn(cid, {x["id"] for x in self.ok(self.ver.get("/api/wage-comparisons"))})
        for kind, eid in (("expense", sid), ("wage", cid)):
            self.ok(self.step(self.ver, kind, eid, "Second check"))
        self.ok(self.step(self.coord, "expense", sid, "Coordinator review"))
        waiting = listed()
        self.assertEqual([float(waiting[r]["amount"]) for r in refs], [500, 1600])
        self.assertEqual({x["stage"] for x in waiting[refs[0]]["checked"]}, {"First check", "Second check", "Coordinator review"})
        with connect() as db:
            bank = dict(db.execute("SELECT account_no,ifsc FROM beneficiary WHERE id=?", (self.b1,)).fetchone())
        for ref in refs:
            one = self.sig.get("/api/approver/" + ref)
            self.assertTrue(self.ok(one)["waiting"])
            for secret in (bank["account_no"], bank["ifsc"], "photo", "account_no", "upi"):
                self.assertNotIn(secret, one.text)
        version = self.ok(self.sig.get("/api/approver/" + refs[0]))["version"]
        for action in ("Return", "Submit", "Delete", "Reopen"):
            self.no(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action=action, note="Not theirs", version=version)), closed)
        self.no(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="advance", amount="5", note="Not theirs", version=version)))
        self.no(self.step(self.sig, "expense", sid, "Second check"))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve", note="", version=version)))
        self.act(self.sig, cid, "Approve")
        done = listed(view="approved")
        self.assertEqual([done[r]["paid_state"] for r in refs], ["Not paid yet"] * 2)
        self.assertFalse(set(refs) & set(listed()))
        self.ok(self.acct.post("/api/supervisor-payments", json=dict(signed_sheet=True, paid_on="2026-05-12", mode="Cash", items=[dict(sheet=sid, amount="200")])))
        self.assertEqual(self.ok(self.sig.get("/api/approver/" + refs[0]))["paid_state"], "Part paid")
        self.assertIn(refs[0], listed(view="approved", kind="Expenses", search="approver sup"))
        self.no(self.acct.get("/api/approver"))

    def test_bank_account_is_added_before_checking(self):
        # Expenses: refused without an account, or sent with the reason, which stays in the history.
        sid = self.expense("Bank First Sup", "2025-02-01", "2025-02-10")
        get = lambda n: self.ok(self.acct.get(f"/api/supervisor-expenses/{n}"))
        send = lambda n, **p: self.acct.post(f"/api/supervisor-expenses/{n}/action", json=dict(action="Submit", version=get(n)["version"], **p))
        self.no(send(sid), "Add the bank account first: Bank First Sup")
        self.no(send(sid, bank_note=" "), "write why")
        self.assertEqual(get(sid)["pay"]["status"], "Draft")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/bank", json=dict(beneficiary=self.b1)))
        self.ok(send(sid))
        # The next sheet of the same supervisor offers that account; another supervisor's does not.
        nxt = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=get(sid)["supervisor"], period_start="2025-02-11", period_end="2025-02-20",
                      lines=[dict(date="2025-02-11", description="Hotel", amounts={"Hotel / Lodge": "300"})])))["id"]
        self.assertIsNone(get(nxt)["pay"]["bank"], "Never filled in by itself")
        self.assertEqual(get(nxt)["pay"]["last_bank"]["id"], self.b1)
        self.no(send(nxt), "Add the bank account first")
        self.ok(send(nxt, bank_note="Paid in cash"))
        self.assertIsNotNone(get(nxt)["pay"]["last_bank"])
        seen = self.coord.get(f"/api/team/expenses/{nxt}")
        self.assertIsNone(self.ok(seen)["pay"]["last_bank"])
        self.assertNotIn("Paid in cash", seen.text)
        self.assertIn("No bank account for Bank First Sup: Paid in cash", str(get(nxt)["history"]))
        self.assertEqual([h["event"] for h in get(nxt)["history"] if "Paid in cash" in str(h["detail"])], ["Bank account not added"], "Coordinators do not see it")
        self.assertIsNone(get(self.expense("Bank Other Sup", "2025-02-01", "2025-02-10"))["pay"]["last_bank"])
        # Wages: every worker who is paid.
        def wages(start, end, *payees):
            return self.ok(self.acct.post("/api/wage-comparisons", json=self.manual([self.team("Team B", (100, 0, 0, 0, 0), [dict(name=n, rate="8", **x) for n, x in payees])],
                           pcs=self.pcs, period_from=start, period_to=end)))["id"]
        sheet = lambda c: self.ok(self.acct.get(f"/api/wage-comparisons/{c}"))
        accounts = lambda c: {y["name"]: y["beneficiary"] for line in sheet(c)["lines"] for y in line["payees"]}
        wsend = lambda c, **p: self.acct.post(f"/api/wage-comparisons/{c}/action", json=dict(action="Submit", version=sheet(c)["version"], **p))
        one_ = wages("2025-02-03", "2025-02-09", ("Bank Worker A", dict(beneficiary=self.b1)), ("Bank Worker B", {}))
        self.assertEqual(accounts(one_), {"Bank Worker A": self.b1, "Bank Worker B": None})
        self.no(wsend(one_), "Add the bank account first: Bank Worker B")
        self.ok(wsend(one_, bank_note="Passbook comes on Monday"))
        self.assertIn("Passbook comes on Monday", str(sheet(one_)["history"]))
        two = wages("2025-02-10", "2025-02-16", ("Bank Worker A", {}), ("Bank Worker C", {}))
        self.assertEqual(accounts(two), {"Bank Worker A": None, "Bank Worker C": None}, "Never filled in by itself")
        self.assertEqual(sheet(two)["no_account"], ["Bank Worker A", "Bank Worker C"])
        last = lambda c: self.acct.post(f"/api/wage-comparisons/{c}/last-accounts", json={})
        self.assertEqual(self.ok(last(two)), dict(filled=1, missing=["Bank Worker C"]))
        self.assertEqual(accounts(two), {"Bank Worker A": self.b1, "Bank Worker C": None})
        payee = next(y["id"] for line in sheet(two)["lines"] for y in line["payees"] if y["name"] == "Bank Worker C")
        self.ok(self.ver.post(f"/api/wage-comparisons/payees/{payee}/bank", json=dict(beneficiary=self.b1)))
        self.ok(wsend(two))
        # Two workers with one name on the last sheet: nobody's account is guessed.
        def twins(start, end, a, b):
            return self.ok(self.acct.post("/api/wage-comparisons", json=self.manual(
                [self.team("Row " + n, (100, 0, 0, 0, 0), [dict(name="Bank Twin", rate="8", beneficiary=x)]) for n, x in (("1", a), ("2", b))], pcs=self.pcs, period_from=start, period_to=end)))["id"]
        twins("2025-02-17", "2025-02-23", self.b1, None)
        self.no(last(twins("2025-02-24", "2025-03-02", None, None)), "No account from an earlier sheet")
        # Last week's draft with one twin's account still open: not guessed either.
        self.no(last(wages("2025-03-03", "2025-03-09", ("Bank Twin", {}))), "No account from an earlier sheet")
        # A worker sent without an account last time is not given an older one.
        three = wages("2025-03-10", "2025-03-16", ("Bank Worker A", {}))
        self.ok(wsend(three, bank_note="Account closed"))
        self.no(last(wages("2025-03-17", "2025-03-23", ("Bank Worker A", {}))), "No account from an earlier sheet")

    def test_without_junior_accounts_the_accountant_checks_first(self):
        import review_flow as rf
        cid, _ = self.wage("2025-03-03", "2025-03-09")
        with connect() as db:
            person = lambda role: dict(db.execute("SELECT p.* FROM person p JOIN account a ON a.person=p.id WHERE p.role=?", (role,)).fetchone())
            db.execute("UPDATE person SET role='Auditor' WHERE id IN (SELECT person FROM account) AND role='Accounts'")
            ver, sig = person("Verifier"), person("Signatory")
            turn = lambda u: rf.is_turn(db, u, rf.WAGE, rf.sheet(db, rf.WAGE, cid), rf.current_stage(db, rf.WAGE, cid), rf.steps(db, rf.WAGE, cid), rf.duties(db, u))
            names = lambda: rf.people(db, rf.WAGE, rf.sheet(db, rf.WAGE, cid), rf.steps(db, rf.WAGE, cid))
            self.assertEqual((turn(ver), turn(sig), names()["First check"]), (True, False, [ver["name"]]))
            rf.record(db, ver, rf.WAGE, cid, dict(stage="First check"))
            self.assertEqual((turn(ver), turn(sig), names()["Second check"]), (False, True, [sig["name"]]))
            with self.assertRaisesRegex(ValueError, "Someone else"):
                rf.record(db, ver, rf.WAGE, cid, dict(stage="Second check"))
            rf.record(db, sig, rf.WAGE, cid, dict(stage="Second check"))
            self.assertEqual(rf.current_stage(db, rf.WAGE, cid), rf.SIGN)
            db.rollback()

    def test_signatory_stands_in_only_while_nobody_else_can(self):
        import access
        with connect() as db:
            db.execute("UPDATE person SET role='Auditor' WHERE id IN (SELECT person FROM account) AND role IN ('Verifier') ")
            extra = db.execute("SELECT count(*) FROM person p JOIN account a ON a.person=p.id WHERE p.role='Accounts'").fetchone()[0] > 1
            self.assertEqual(access.others_do_it_all(db), extra)
            u = dict(id=0, role="Signatory", name="")
            db.execute("UPDATE person SET role='Auditor' WHERE id IN (SELECT person FROM account) AND role='Accounts' AND id!=?", (self.acct_id,))
            access.gate(db, u, "GET", "/api/supervisor-expenses")
            self.assertEqual((u["nopay"], u.get("approver")), (True, None), "Checks, but never pays")
            db.execute("UPDATE person SET role='Auditor' WHERE id=?", (self.acct_id,))
            access.gate(db, u, "GET", "/api/supervisor-payments")
            self.assertFalse(u["nopay"])
            db.rollback()

    def test_advance_from_request_to_payment(self):
        self.expense("Roles Sup Two", "2026-11-01", "2026-11-02")
        team = self.ok(self.coord.get("/api/advance-requests/supervisors"))["items"]
        sup = next(x["id"] for x in team if x["name"] == "Roles Sup Two")
        with connect() as db:
            other = db.execute("SELECT s.id FROM fs_supervisor s LEFT JOIN fs_pc c ON c.id=s.pc WHERE coalesce(c.person,0)!=?", (self.pcs,)).fetchone()
        ask = dict(supervisor=sup, amount="5,000", needed_on="2026-11-03", purpose="Travel and hotel, Sample Nagar")
        if other:
            self.no(self.coord.post("/api/advance-requests", json=dict(ask, supervisor=other[0])), "from the list")
        self.no(self.field.post("/api/advance-requests", json=ask))
        self.no(self.coord.post("/api/advance-requests", json=dict(ask, purpose="")), "what the advance is for")
        aid = self.ok(self.coord.post("/api/advance-requests", json=ask))["id"]
        self.no(self.acct.post("/api/advance-requests", json=ask), "already waiting")
        get = lambda: self.ok(self.acct.get(f"/api/advance-requests/{aid}"))
        do = lambda c, action, **p: c.post(f"/api/advance-requests/{aid}/action", json=dict(action=action, version=get()["version"], **p))
        self.assertIn(("fs_advance_ask", aid), self.mine(self.acct))
        self.no(do(self.sig, "approve"))
        self.no(do(self.acct, "pay", mode="Cash", date="2026-05-12"), "not approved")
        self.ok(self.step(self.acct, "advance", aid, "First check"))
        self.no(do(self.acct, "change", amount="4000", note="Too much"), "accountant")
        self.no(do(self.ver, "change", amount="4000"), "why")
        self.ok(do(self.ver, "change", amount="4000", note="Earlier advance is open"))
        self.ok(self.step(self.ver, "advance", aid, "Second check"))
        self.assertEqual(self.stage("advance", aid), "Signatory approval", "No coordinator step for an advance")
        self.no(do(self.ver, "approve"))
        self.ok(do(self.sig, "approve"))
        self.no(do(self.sig, "pay", mode="Cash", date="2026-05-12"))
        self.ok(do(self.ver, "pay", mode="UPI", date="2026-05-12"))  # The UPI transaction ID is optional.
        paid = get()
        self.assertEqual((paid["status"], paid["asked"], paid["amount"], paid["paid_mode"], paid["still_owed"]), ("Paid", "5000", "4000", "UPI", "0"), "An advance is not its own earlier advance")
        with connect() as db:
            import supervisor_settlement
            self.assertEqual([float(x["outstanding"]) for x in supervisor_settlement.advances(db, dict(role="Accounts"), sup, open_only=True)], [4000], "It stays owed on the Advances list")
        self.no(do(self.acct, "pay", mode="Cash", date="2026-05-12"), "already paid")
        self.assertIn(aid, [x["id"] for x in self.ok(self.coord.get("/api/advance-requests?all=1"))["items"]])


    def test_advance_form_like_the_paper_one(self):
        self.expense("Form Sup", "2026-11-01", "2026-11-02")
        sup = next(x["id"] for x in self.ok(self.acct.get("/api/advance-requests/supervisors"))["items"] if x["name"] == "Form Sup")
        url = "/api/advance-requests"
        today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
        form = dict(supervisor=sup, needed_on=(today - timedelta(days=2)).isoformat(), location="Sample Nagar", period_from="2026-11-10", period_to="2026-11-12",
                    items=[dict(item="Food", purpose="breakfast, lunch", quantity="3 days", value="1,050"), dict(item="Local travel", purpose="site visits", quantity="", value="900"),
                           dict(item="Return by bus", purpose="", quantity="", value=""), {}])
        self.no(self.acct.post(url, json=dict(form, items=[dict(item="Food", value="")])), "at least one row")
        self.no(self.acct.post(url, json=dict(form, items=[dict(item="", value="50")])), "what the amount is for")
        self.no(self.acct.post(url, json=dict(form, period_to="2026-11-09")), "period")
        # The form arrives as a photo with the supervisor's bills. It is used here, and is no longer a bill to check.
        from PIL import Image
        import supervisor_bills
        buf = io.BytesIO(); Image.new("RGB", (60, 90), "white").save(buf, "PNG")
        with transaction() as db:
            text = "BANK ADVANCE NEQUEST FORM\nDate of Advance Total (Aprox.) Rs.1950"
            bill = supervisor_bills.upload(db, dict(id=self.accounts_id(), role="Accounts"), sup, "form.png", buf.getvalue(), auto=True, text=text)["id"]
            kept = json.loads(db.execute("SELECT guess FROM fs_bill WHERE id=?", (bill,)).fetchone()[0])
        self.assertTrue(kept["advance_form"])
        self.assertEqual(kept["amount"], "", "An advance form never becomes an expense")
        self.assertEqual([(x["id"], x["form"]) for x in self.ok(self.acct.get(url + "/received"))["items"]], [(bill, True)])
        self.no(self.coord.get(url + "/received"))
        aid = self.ok(self.acct.post(url, json=dict(form, photo=bill)))["id"]
        self.assertEqual(self.ok(self.acct.get(url + "/received"))["items"], [])
        a = self.ok(self.acct.get(f"{url}/{aid}"))
        self.assertEqual((a["asked"], a["location"], len(a["rows"]), a["late"], a["previous"]), ("1950", "Sample Nagar", 3, 2, None))
        self.assertEqual(self.acct.get(f"{url}/{aid}/photo").status_code, 200)
        self.no(self.field.get(f"{url}/{aid}/photo"))
        self.ok(self.step(self.acct, "advance", aid, "First check"))
        self.ok(self.step(self.ver, "advance", aid, "Second check"))
        seen = self.ok(self.sig.get(f"/api/approver/advances/{aid}"))
        self.assertEqual((seen["form"]["total"], len(seen["form"]["rows"])), ("1950", 3))
        self.assertNotIn("account_no", json.dumps(seen))
        self.assertEqual(self.sig.get(f"/api/approver/advances/{aid}/print").status_code, 200)
        do = lambda c, action, **p: c.post(f"{url}/{aid}/action", json=dict(action=action, version=self.ok(self.acct.get(f"{url}/{aid}"))["version"], **p))
        self.no(do(self.sig, "approve", amount="2500", note="More"), "or less")
        self.no(do(self.sig, "approve", amount="1500"), "why less")
        self.ok(do(self.sig, "approve", amount="1500", note="Two days only"))
        self.ok(do(self.acct, "pay", mode="UPI", date="2026-11-10"))
        paper = self.acct.get(f"{url}/{aid}/form").text
        for words in ("BANK ADVANCE REQUEST FORM", "Sample Nagar", "Asked for Rs. 1,950. Approved Rs. 1,500", "within 7 Days"):
            self.assertIn(words, paper)
        # The next form shows this one as the last advance, and the expenses sent for it.
        last = lambda: self.ok(self.acct.get(f"{url}/previous?supervisor={sup}"))["previous"]
        self.assertEqual((last()["amount"], last()["date"], last()["period_to"], last()["sent_on"]), ("1500", "2026-11-10", "2026-11-12", ""))
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=sup, period_start="2026-11-10", period_end="2026-11-12", lines=[dict(date="2026-11-10", amounts=dict(Xerox="300"))])))
        self.assertTrue(last()["sent_on"])
        self.assertGreater(Decimal(last()["sent_amount"]), 0)

    def test_advance_form_is_read_from_its_photo(self):
        from datetime import date
        import advance_reader as ar
        near = date(2026, 6, 9)
        # Slashes read as 1 or lost, "to" glued on, one reading that lost a figure: the days still come out once.
        when, start, end = ar.read_days(["08/06/2026", "0810612026", "Q8/06/26"], ["09106126t0 11106126", "09/06/26 to 11/06/26"], near)
        self.assertEqual((str(when), str(start), str(end)), ("2026-06-08", "2026-06-09", "2026-06-11"))
        self.assertEqual(ar.read_days(["scrawl", "41012"], ["", "1206"], near), (None, None, None), "Nothing is guessed")
        # Amounts count only when the rows make the written total.
        self.assertEqual(ar.read_money([dict(value0="600", value1="900", total="1501"), dict(value0="600", value1="900", total="1500/-")]), ({0: 600, 1: 900}, 1500))
        self.assertEqual(ar.read_money([dict(value0="600", value1="900", total="1800")] * 3), ({}, 0))
        self.assertEqual(ar.read_money([dict(value0="600")] * 3), ({}, 0))
        self.assertEqual(ar.read_item(["Fooding breakfst lunch"]), ("Food", "breakfast, lunch"))
        self.assertEqual(ar.near_place(["Sampel Nagr"], ["Sample Nagar Parishad", "Other Town"]), "Sample Nagar Parishad")
        # A page on its side is turned before it is read; a wide one that is not the form costs one reading only.
        flat = lambda t, x, y, w=150: dict(text=t, score=1, box=[[x, y], [x + w, y], [x + w, y + 20], [x, y + 20]])
        page = [flat(t, 100, 40 * i) for i, t in enumerate(ar.LABELS.values())]
        end_on = [dict(b, box=[[y, x] for x, y in b["box"]]) for b in page]
        from PIL import Image
        from unittest.mock import patch
        im = Image.new("RGB", (40, 20), "white")
        with patch("photo_reader.one_size", side_effect=[end_on, page]) as asked:
            self.assertEqual(ar.upright(im)[2], 90)
            self.assertEqual(asked.call_count, 2)
        with patch("photo_reader.one_size", side_effect=[[flat("Hotel bill", 0, 0)]]) as asked:
            self.assertEqual(ar.upright(im)[1], {})
        # It reaches the form on screen through the text kept with the photo.
        self.expense("Photo Form Sup", "2026-06-01", "2026-06-02")
        sup = next(x["id"] for x in self.ok(self.acct.get("/api/advance-requests/supervisors"))["items"] if x["name"] == "Photo Form Sup")
        said = dict(turn=90, date="2026-06-08", period_from="", period_to="", rows=[dict(item="Food", purpose="", quantity="", value="600")], total="600", place=["nothing"])
        buf = io.BytesIO(); Image.new("RGB", (60, 90), "white").save(buf, "PNG")
        import supervisor_bills
        import field_interakt
        with patch("advance_reader.read", return_value=said):
            text = ar.add_to_text(buf.getvalue(), ".png", "unreadable", False)
        self.assertEqual(ar.add_to_text(b"not a photo", ".png", "shop bill", False), "shop bill")
        self.assertEqual(field_interakt.tag_of("Advance form"), "advance")
        with patch("supervisor_bills.read_text", return_value="unreadable"):
            self.assertTrue(supervisor_bills.advance_form(field_interakt.prepare(buf.getvalue(), "advance")["text"]), "The word advance is enough")
        with transaction() as db:
            bill = supervisor_bills.upload(db, dict(id=self.accounts_id(), role="Accounts"), sup, "side.png", buf.getvalue(), auto=True, text=text)["id"]
        got = self.ok(self.acct.get(f"/api/advance-requests/received?supervisor={sup}"))["items"][0]
        self.assertEqual((got["form"], got["read"]["date"], got["read"]["rows"][0]["value"], got["read"]["location"]), (True, "2026-06-08", "600", ""))
        shown = self.acct.get(f"/api/advance-requests/received/{bill}/picture")
        self.assertEqual(Image.open(io.BytesIO(shown.content)).size, (90, 60), "Shown the right way up")
        self.no(self.coord.get(f"/api/advance-requests/received/{bill}/picture"))
        aid = self.ok(self.acct.post("/api/advance-requests", json=dict(supervisor=sup, needed_on="2026-06-08", location="Sample", period_from="2026-06-09", period_to="2026-06-11",
                                                                       items=got["read"]["rows"], photo=bill)))["id"]
        self.assertEqual(Image.open(io.BytesIO(self.acct.get(f"/api/advance-requests/{aid}/picture").content)).size, (90, 60))
        self.no(self.field.get(f"/api/advance-requests/{aid}/picture"))

    def accounts_id(self):
        with connect() as db:
            return db.execute("SELECT id FROM person WHERE role='Accounts' LIMIT 1").fetchone()[0]


class Migration(Base):
    def test_upgrade_preserves_existing_records(self):
        import sqlite3
        import database
        from pathlib import Path
        legacy = tempfile.TemporaryDirectory(prefix="fieldledger-legacy-", ignore_cleanup_errors=True)
        path = Path(legacy.name) / "accounts.sqlite3"
        con = sqlite3.connect(path)
        con.executescript(database.SCHEMA)
        con.execute("INSERT INTO person(id,name,role,pcs,ulb) VALUES(1,'Legacy signatory','Signatory',NULL,'')")
        con.execute("INSERT INTO claim(id,kind,person,pcs,ulb,beneficiary,start,end,title,stage,creator,created) VALUES(1,'Expenses',1,NULL,'Old ULB',NULL,'2025-01-01','2025-01-02','Legacy claim','Approved',1,'2025-01-03')")
        con.execute("INSERT INTO line(id,claim,date,category,description,qty,unit_rate,basis,gross) VALUES(1,1,'2025-01-01','Travel','Old','1','0','Claimed amount','123.45')")
        con.execute("INSERT INTO payment(id,type,person,amount,date,ref,purpose) VALUES(1,'Bank payment',1,'123.45','2025-01-05','LEGACY-1','Old')")
        con.execute("INSERT INTO allocation VALUES(1,1,'123.45')")
        con.commit()
        con.close()
        original = database.DATA
        try:
            database.DATA = Path(legacy.name)
            database.init()
            database.init()
            with database.connect() as db:
                self.assertEqual(db.execute("SELECT title,stage FROM claim").fetchall()[0][:], ("Legacy claim", "Approved"))
                self.assertEqual(db.execute("SELECT gross FROM line").fetchone()[0], "123.45")
                self.assertEqual(db.execute("SELECT ref FROM payment").fetchone()[0], "LEGACY-1")
                self.assertEqual(db.execute("SELECT amount FROM allocation").fetchone()[0], "123.45")
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertTrue({"scanify_snapshot", "wage_comparison", "policy", "document_meta", "fooding_roster"} <= tables)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 8)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            database.DATA = original
            legacy.cleanup()


class ProcessSheetDec2026(Base):
    """charan's "Process New implements" sheet: checking stages, remarks, time limit, expense and wage additions."""

    def _sheet(self, name, start="2026-11-02", end="2026-11-07", **line):
        a = self.ok(self.acct.post("/api/supervisor-expenses", json=dict(new_supervisor=dict(name=name, pc_name=name + " PC", ulb="Panvel"),
                                                                       period_start=start, period_end=end,
                                                                       lines=[dict(date=start, description="copies", amounts={"Xerox": "300"}, **line)])))
        return a["id"]

    def test_rejected_qr_never_reduces_another_bill(self):
        url = "/api/supervisor-expenses"
        sid = self.ok(self.acct.post(url,json=dict(new_supervisor=dict(name="QR cut test",pc_name="Test PC",ulb="Test"),
            period_start="2026-11-01",period_end="2026-11-10",lines=[
            dict(date="2026-11-01",amounts={"Xerox":"30"},details={"category_qr":{"Xerox":"5"}}),
            dict(date="2026-11-02",amounts={"Auto":"100"})])))["id"]
        get = lambda: self.ok(self.acct.get(f"{url}/{sid}"))
        self.assertEqual(get()["settlement"]["payable"],"125")
        line = next(x["id"] for x in get()["lines"] if x["date"]=="2026-11-01")
        for body in [dict(reason="Duplicate receipt"),dict(action="cut")]:
            self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty",json=body))
            self.assertEqual(get()["settlement"]["payable"],"100")
        self.assertEqual(get()["settlement"]["qr_lines"],"5")

    def test_local_expense_checks(self):
        from database import DATA
        flag = DATA / ".single-checker-test"
        sid = self._sheet("Local checks")
        url = f"/api/review/expense/{sid}"
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action",json=dict(action="Submit", bank_note="Paid in cash")))
        self.ok(self.sig.post(url+"/step",json=dict(stage="First check")))
        self.assertFalse(self.ok(self.sig.get(url))["can"]["check"])
        flag.touch()
        self.addCleanup(flag.unlink)
        self.assertTrue(self.ok(self.sig.get(url))["can"]["check"])
        self.ok(self.sig.post(url+"/step",json=dict(stage="Second check")))
        self.assertEqual(self.ok(self.sig.get(url))["stage"],"Coordinator review")

    def test_xerox_manual_then_auto_same_draft(self):
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sid = self._sheet("Receipt modes","2025-11-03","2025-11-09")
        get = lambda:self.ok(self.acct.get(f"{url}/{sid}"))
        sup = get()["supervisor"]
        text = "XEROX CENTRE\nDate 05/11/2025\nDate 05/11/2025\n50.00, 0.00"
        def send(auto):
            with patch("supervisor_bills._ocr",return_value=text), patch("supervisor_bills._xerox_total",return_value="50.00"):
                return self.ok(self.acct.post(url+"/bills",data=dict(supervisor=sup,auto=auto),
                    files={"file":("receipt.png",b"sample receipt modes","image/png")}))
        pending = send(False)
        self.assertIn("Manual",pending["review_reason"])
        self.assertEqual(float(get()["total"]),300)
        added = send(True)
        self.assertEqual(added["id"],pending["id"])
        self.assertEqual(added["added"]["sheet"],sid)
        self.assertEqual(added["added"]["start"],"2025-11-03")
        self.assertTrue(send(True)["duplicate"])
        self.assertEqual(float(get()["total"]),350)

    def test_historical_review_beyond_first_500(self):
        import review_flow as rf
        from database import transaction
        sid = self._sheet("Timeline archive test","2020-01-01","2020-01-10")
        with transaction() as db:
            db.execute("SAVEPOINT history_test")
            db.execute("""WITH RECURSIVE days(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM days WHERE n<501)
                INSERT INTO fs_expense_sheet(supervisor,period_start,period_end,name,created,modified)
                SELECT e.supervisor,date('2021-01-01','+'||n||' days'),date('2021-01-01','+'||n||' days'),
                    e.name,e.created,e.modified FROM days,fs_expense_sheet e WHERE e.id=?""",(sid,))
            records = rf.timeline(db, {"role":"Accounts"}, "Expenses", "2020-01-05", "2020-01-05")
            self.assertIn(sid, [r["id"] for r in records])
            import supervisor_expenses as se
            page = se.listing(db, {"role":"Accounts"}, search="Timeline archive test",page=10)
            self.assertEqual((page["count"],len(page["items"])),(502,2))
            db.execute("ROLLBACK TO history_test")
            db.execute("RELEASE history_test")

    def test_active_approved_period_and_receipt_review(self):
        from supervisor_bills import guess
        from database import transaction
        g = guess("Xerox\nDate 12/12/2025\nRs 3O/-", "2025-12-13")
        self.assertEqual((g["amount"],g["review_amount"]), ("30",True))
        self.assertEqual(guess("Xerox\n12/12/2025\nRs 3O/-\nINR 40", "2025-12-13")["amount"], "")
        self.assertEqual(guess("Xerox\n12/12/2025\n₹ I5O.OO", "2025-12-13")["amount"], "150.00")
        sid = self._sheet("Approval boundary", "2025-12-01", "2025-12-10")
        url = "/api/supervisor-expenses"
        page = self.ok(self.acct.get(url+"?page=0&search=Approval%20boundary"))
        self.assertEqual((page["count"],page["items"][0]["id"]), (1,sid))
        sup = page["items"][0]["supervisor"]
        with transaction() as db:
            db.execute("UPDATE fs_expense_sheet SET status='Approved' WHERE id=?", (sid,))
        result = self.acct.post(url,json=dict(supervisor=sup,period_start="2025-12-10",
            period_end="2025-12-20",overlap="separate",lines=[dict(date="2025-12-10",amounts={"Xerox":"40"})]))
        self.assertEqual(result.status_code,400)
        self.assertIn("overlap approved",result.text)

    def test_archived_month_does_not_lock_new_receipt_cycle(self):
        from database import transaction, now
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sid = self._sheet("Archived month", "2025-12-01", "2025-12-31")
        original = self.ok(self.acct.get(f"{url}/{sid}"))
        sup = original["supervisor"]
        with transaction() as db:
            db.execute("UPDATE fs_expense_sheet SET status='Approved' WHERE id=?", (sid,))
            db.execute("INSERT INTO fs_sheet_archive VALUES(?,?,?)", (sid, original["version"], now()))
            db.execute("INSERT INTO fs_cycle VALUES(?,?,?)",(f"sup:{sup}", "2025-12-09", "2025-12-16"))
        self.ok(self.acct.post(url,json=dict(supervisor=sup,period_start="2025-12-01",period_end="2025-12-10",
            lines=[dict(date="2025-12-05",amounts={"Xerox":"40"})])))
        with patch("supervisor_bills._ocr",return_value="Xerox\nDate 15/12/2025\nTotal INR 30"):
            result=self.ok(self.acct.post(url+"/bills",data=dict(supervisor=sup,auto=True),
                files={"file":("new.png",b"new period receipt","image/png")}))
        self.assertEqual((result["added"]["start"],result["added"]["end"]),("2025-12-11","2025-12-20"))
        self.assertEqual(self.ok(self.acct.get(f"{url}/{sid}"))["version"],original["version"])

    def test_receipt_routing(self):
        from unittest.mock import patch
        url = "/api/supervisor-expenses"
        sup = self.ok(self.acct.post(url+"/resolve",json=dict(fs_name="Auto check",pc_name="Test PC",ulb="Receipt test")))["supervisor"]
        def send(text, client=self.acct, owner=sup):
            with patch("supervisor_bills._ocr",return_value=text):
                return client.post(url+"/bills",data=dict(supervisor=owner,auto="true"),files={"file":("test.png",text.encode(),"image/png")})
        clear = "Xerox\r\nDate 05-11-2025\r\nTotal INR 30\r\n"
        self.assertEqual(send(clear,self.field).status_code,400)
        self.assertEqual(self.ok(send(clear))["added"]["end"],"2025-11-10")
        self.assertTrue(self.ok(send(clear))["duplicate"])
        for text in [clear+" ",clear+"\nTotal INR 40",clear+"\nUPI",clear.replace("Total","Estimate"),"unreadable"]:
            self.assertNotIn("added",self.ok(send(text)))
        hotel="HOTEL STAY\nDate : 06/11/2025\n1 Room Charge 1 100.00 100.00\nSub Total : ₹100.00\nPayment Mode : Cash Total ₹"
        self.assertNotIn("added",self.ok(send(hotel+"700.00")))
        self.assertEqual(self.ok(send(hotel+"100.00"))["added"]["amount"],"100.00")
        # A UPI bill is added too, and its line says so. The QR is linked to it later.
        paid=self.ok(send("Xerox\nDate 07-11-2025\nTotal INR 45\nPayment Mode : UPI"))["added"]
        line=[x for x in self.ok(self.acct.get(f"{url}/{paid['sheet']}"))["lines"] if x["date"]=="2025-11-07"][0]
        self.assertIn("Paid by UPI",line["note"])
        self.assertNotIn("added",self.ok(send("Xerox\nDate 08-11-2025\nTotal INR 45\nPaid by company")))
        # A ticket has a fare and no total: added only when both readers saw the same.
        import supervisor_bills as sb
        ticket=lambda day,no="250903784521",fare="30.00": f"Metro Rail\nTicket No : {no}\nDate : {day}-11-2025\nFare ₹{fare}\nPayment Mode : UPI"
        best=lambda day: f"\n[Read from the photo: date 2025-11-{day}, amount 30.00, for Travelling]"
        self.assertNotIn("added",self.ok(send(ticket("08")+best("08"))))
        self.assertEqual(self.ok(send(ticket("08")+best("08")+"\n"+sb.SAME_FARE))["added"]["category"],"Travelling")
        for two in (ticket("09")+"\n"+ticket("09","250903784599"), ticket("09")+"\n"+ticket("09",fare="40.00"), ticket("09")+"\nTotal ₹35.00"):
            self.assertNotIn("added",self.ok(send(two+best("09")+"\n"+sb.SAME_FARE)))
        with patch("supervisor_bills._tesseract",return_value=ticket("09")):
            g=sb.guess(ticket("09")+best("09"))
            self.assertIn(sb.SAME_FARE,sb._confirm_fare(b"",".png",ticket("09")+best("09"),g))
        with patch("supervisor_bills._tesseract",return_value=ticket("09",fare="80.00")):
            self.assertNotIn(sb.SAME_FARE,sb._confirm_fare(b"",".png",ticket("09")+best("09"),g))
        sid=self._sheet("Already checking","2025-10-01","2025-10-10")
        owner=self.ok(self.acct.get(f"{url}/{sid}"))["supervisor"]
        self.ok(self.acct.post(f"{url}/{sid}/action",json=dict(action="Submit", bank_note="Paid in cash")))
        self.assertNotIn("added",self.ok(send(clear.replace("11-2025","10-2025"),owner=owner)))

    def test_rupee_sign_read_as_a_letter_still_shows_the_total(self):
        import photo_reader as pr, supervisor_bills as sb
        self.assertEqual(pr.tidy("Rate (र) Amount (र)"), "Rate (₹) Amount (₹)")
        self.assertEqual(pr.tidy("रु 100 रक्कम र 5"), "रु 100 रक्कम ₹ 5")
        read = "\n".join(map(pr.tidy, ["HOTEL DREAM STAY", "Date : 24/12/2026", "1 Room Charge 1 100.00 100.00",
                                       "Sub Total : र100.00", "Payment Mode : Cash Total र100.00"]))
        self.assertTrue(sb._clear(read, sb.guess(read)))

    def test_photo_reader_picks_only_what_both_readings_agree_on(self):
        import photo_reader as pr
        import supervisor_bills as sb
        def block(text, x, y, wide=80, high=20):
            return dict(text=text, score=.9, box=[[x, y], [x + wide, y], [x + wide, y + high], [x, y + high]])
        def photo(*lines):
            return [block(t, 100 + 200 * i, 50 + 40 * n) for n, line in enumerate(lines) for i, t in enumerate(line)]
        when = date.today().replace(day=1)
        d, m, y = f"{when:%d}", f"{when:%m}", f"{when:%y}"
        def best(*passes):
            return sb.guess(pr.reading([photo(*p) for p in passes]))
        slip = lambda day, price: [[day], ["Hamali", price], ["34 boxes"], [price]]
        got = best(slip(f"{d}/{m}/{y}", "800"), slip(f"{d}|{m}|{y}", "800"))
        self.assertEqual((got["date"], got["category"], got["amount"]), (when.isoformat(), "Porter & labour", "800"))
        self.assertTrue(got["review_amount"])
        # A slash written by hand and read as 1, and a Marathi 50.
        got = best([[f"{d}1{m}1{y}"], ["पानी", "yoπ"], ["Yoh"]])
        self.assertEqual((got["date"], got["category"], got["amount"]), (when.isoformat(), "Water bottle", "50"))
        # The two readings disagree, so nothing is offered.
        got = best(slip(f"{d}/{m}/{y}", "800"), slip(f"{d}/{m}/{y}", "300"))
        self.assertEqual(got["amount"], "")
        # Two dates: two slips in one photo.
        got = best([[f"{d}/{m}/{y}"], ["Water", "50"], [f"{when - timedelta(days=20):%d/%m/%y}"], ["Water", "50"]])
        self.assertEqual((got["date"], got["amount"]), ("", ""))
        bus = best([["म.रा.मा.प.म"], [f"0013451{d}/{m}/{y} 17:09"], ["फुल 1x2५५.००"], ["रोख = ३ २५५.००"]])
        self.assertEqual((bus["date"], bus["category"], bus["amount"]), (when.isoformat(), "Travelling", "255.00"))

    def test_photo_of_the_expenses_format_is_read_box_by_box(self):
        """A tilted photo for the 21st to the 31st: empty boxes stay empty, and the eleventh date is not taken as the total."""
        import io
        from unittest import mock
        from PIL import Image, ImageDraw, ImageFont
        import photo_reader
        import sheet_reader
        from expense_format import HEADS
        im = Image.new("L", (2400, 3000), 235)
        d = ImageDraw.Draw(im)
        font = ImageFont.load_default(26)
        left, step, top, high = 700, 130, 300, 42
        y = lambda r: top + (r - 8) * high
        for r in range(8, 64):
            d.line((40, y(r), left + 12 * step, y(r)), fill=20, width=3)
        for x in [40, *(left + c * step for c in range(13))]:
            d.line((x, y(8), x, y(63)), fill=20, width=3)
        for r, name in [(8, "Date"), *((r, h[1]) for r, h in HEADS.items()), (62, "Total :")]:
            d.text((50, y(r) + 6), name[:42], fill=10, font=font)
        petrol, auto, words = 10, 35, []
        figures = {(petrol, 0): "106", (auto, 1): "150", (auto, 10): "60", (petrol, 11): "106", (auto, 11): "210",
                   (62, 0): "106", (62, 1): "150", (62, 10): "60", **{(8, c): f"{21 + c}/12" for c in range(11)}, (8, 11): "Total"}
        for (r, c), text in figures.items():
            d.text((left + c * step + 25, y(r) + 5), text, fill=30, font=font)
            words.append((text, left + c * step + 60, y(r) + high / 2))
        tilt = 1.0
        photo = io.BytesIO()
        im.rotate(tilt, Image.BICUBIC, fillcolor=235).save(photo, "PNG")

        def seen(gray, size):  # The figures' places on the straightened photo, as the reader gives them.
            return [dict(text=t, score=1, box=[[(x + a) / 2.4, (v + b) / 2.4] for a, b in ((-30, -14), (30, -14), (30, 14), (-30, 14))]) for t, x, v in words]
        with mock.patch.object(photo_reader, "available", return_value=True), mock.patch.object(photo_reader, "one_size", side_effect=seen):
            got = sheet_reader.read(photo.getvalue(), "2026-12-21", "2026-12-31")
            self.assertEqual([(x["date"], x["category"], x["amount"], x["agrees"]) for x in got["rows"]],
                             [("2026-12-21", "Petrol", "106", True), ("2026-12-22", "Auto", "150", True), ("2026-12-31", "Auto", "60", True)])
            with self.assertRaisesRegex(ValueError, "21/12 to 31/12"):
                sheet_reader.read(photo.getvalue(), "2026-12-01", "2026-12-10")

    def test_misread_dates_do_not_move_the_amounts_by_a_day(self):
        from sheet_reader import _moved
        self.assertEqual(_moved({1: [2, 4], 0: [5, 8]}), (0, False))  # As read once: two columns one day late, two right.
        self.assertEqual(_moved({1: [2, 4]}), (0, False))
        self.assertEqual(_moved({}), (0, False))
        self.assertEqual(_moved({0: [5, 7], 3: [1]}), (0, True))
        self.assertEqual(_moved({2: [0, 1, 2], 0: [5]}), (2, True))

    def test_real_handwriting_in_a_ruled_expense_sheet(self):
        """Words as the free reader gives them for photos of hand-filled sheets: 401- is 40/-, and remarks run across the columns."""
        import photo_reader as pr, table_sheets as ts
        from datetime import date, timedelta
        self.assertEqual(["40"], ts.figures("40/-"))
        self.assertEqual("175", ts.figures("1751-")[0])
        self.assertEqual("2100", ts.figures("2.100/-")[0])
        self.assertEqual("201", ts.figures("\u0968\u0966|")[0])
        self.assertEqual([], ts.figures("shop"))
        days = [date(2026, 8, 11) + timedelta(days=n) for n in range(10)]
        self.assertEqual((["2026-08-13"], True), ts.day_in(["13108"], days))
        self.assertIsNone(ts.day_in(["2026"], days))
        heads = [n for n, _ in pr._HEADS]
        def sheet(cells, dates):
            words = [dict(column=c, y=50, x=.5, text=n, score=1) for c, n in enumerate(["Date", "Descriptions", "Petrol", "Xerox", "Travelling Exp.", "Water Bottle", "Water Can",
                     "Traning", "Courier", "Auto", "Mattress", "Stationery", "Room Accessories", "Other Exp."])]
            words += [dict(column=0, y=y, x=.5, text=t, score=1) for y, t in dates]
            words += [dict(column=heads.index(n) + 2, y=y, x=.5, text=t, score=1) for n, y, t in cells]
            return dict(columns=14, rows=[20, 80, 180, 280, 380, 480, 580], height=600, cells=[words, [dict(w) for w in words]])
        dates = [(130, "13108"), (230, "14108"), (330, "20/08")]
        read = lambda cells: ts.expense(sheet(cells, dates), "2026-08-11", "2026-08-20", pr._HEADS)
        got = read([("Auto", 130, "401-"), ("Auto", 230, "201-"), ("Auto", 330, "201-"), ("Auto", 530, "801-"), ("Travelling", 230, "1751-"), ("Travelling", 330, "70/-"), ("Travelling", 530, "2451-")])
        self.assertEqual({("2026-08-13", "Auto", "40"), ("2026-08-14", "Auto", "20"), ("2026-08-20", "Auto", "20"), ("2026-08-14", "Travelling", "175"), ("2026-08-20", "Travelling", "70")},
                         {(x["date"], x["category"], x["amount"]) for x in got["rows"]})
        self.assertTrue(all(x["agrees"] for x in got["rows"]))
        # One digit was read wrongly. The total shows which, and the column is still marked for checking.
        got = read([("Other", 130, "290"), ("Other", 230, "230"), ("Other", 330, "250"), ("Other", 530, "830")])
        self.assertEqual({"290", "250"}, {x["amount"] for x in got["rows"]})
        self.assertFalse(any(x["agrees"] for x in got["rows"]))
        # A column that does not match its total, or has none, is never called sure.
        got = read([("Petrol", 130, "50"), ("Petrol", 230, "70"), ("Petrol", 530, "500"), ("Auto", 330, "142")])
        self.assertFalse(any(x["agrees"] for x in got["rows"]))
        self.assertIn("add up to \u20b9120", " ".join(got["notes"]))

    def test_real_handwriting_in_a_ruled_wage_sheet(self):
        import table_sheets as ts
        words = [(1, 85, "TEAM NAME"), (1, 145, "Sample One"), (1, 200, "Sample Two"), (1, 300, "Sample Six")]
        words += [(c, 105, f"{21 + c}/02/2026") for c in range(2, 8)] + [(8, 105, "/ /2026")]
        words += [(c, 150, str(v)) for c, v in zip(range(2, 8), (104, 98, 100, 103, 103, 91))] + [(8, 145, "599 Total")] + [(2, 300, "\u0968\u0966"), (3, 300, "5")]
        cells = [dict(column=c, y=y, x=.5, text=t, score=1) for c, y, t in words]
        got = ts.wage(dict(columns=9, rows=[23, 53, 85, 120, 170, 222, 274, 326, 378], height=400, cells=[cells, cells]), "2026-02-23", "2026-03-01")
        self.assertEqual(["Sample One & Sample Two", "Sample Six"], [w["name"] for w in got["workers"]])
        self.assertEqual("599", got["workers"][0]["total"])
        self.assertEqual([True, False], [w["agrees"] for w in got["workers"]])
        self.assertEqual({"2026-02-23": "20", "2026-02-24": "5"}, got["workers"][1]["days"])

    def test_bent_ruled_table_is_found_and_read(self):
        import photo_reader as pr
        from PIL import Image, ImageDraw, ImageFont
        if not pr.interpreter():
            self.skipTest("The photo reader is not installed.")
        im = Image.new("L", (1600, 1100), 235)
        draw, font = ImageDraw.Draw(im), ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf" if os.name == "nt" else "DejaVuSans.ttf", 34)
        edges = [100 + 160 * n for n in range(10)][:10]
        bend = lambda x, y: (x * .93 + y * .05, y + x * .02 + 12 * ((x - 800) / 800) ** 2)
        for x in edges:
            draw.line([bend(x, y) for y in range(100, 901, 20)], fill=30, width=4)
        for y in range(100, 901, 100):
            draw.line([bend(x, y) for x in range(100, 1541, 20)], fill=30, width=4)
        for c in range(9):
            draw.text(bend(edges[c] + 40, 230), str(120 + c * 10), font=font, fill=30)
        self.addCleanup(pr._stop)
        got = pr.table(im, 9)
        self.assertEqual(9, got["columns"])
        self.assertEqual({(c, str(120 + c * 10)) for c in range(1, 9)}, {(w["column"], w["text"]) for w in got["cells"][0]})
        self.assertIsNone(pr.table(im, 14))

    def test_photo_reader_older_expense_sheet(self):
        import photo_reader as pr
        def block(text, x, y):
            return dict(text=text, score=.9, box=[[x - 20, y - 8], [x + 20, y - 8], [x + 20, y + 8], [x - 20, y + 8]])
        heads = dict(Petrol=300, Xerox=350, Travelling=400, Bottle=450, Courier=500, Auto=550, Accessories=600)
        def sheet(second_auto):
            b = [block(t, x, 100) for t, x in heads.items()]
            b += [block("26-10-26", 100, 150), block("27-10-26", 100, 200), block("TOTAL", 180, 300)]
            b += [block("300", 400, 150), block("1149", 400, 200), block("1449", 400, 300)]
            b += [block("50", 550, 142), block("80", 550, 158), block(second_auto, 550, 200), block("170", 550, 300)]
            return b + [block("230", 600, 150), block("290", 600, 200), block("580", 600, 300)]
        found = pr._form([sheet("4o"), sheet("90")], "2026-10-26", "2026-10-31")
        rows = {(r["date"][-2:], r["category"]): (r["amount"], r["agrees"]) for r in found["rows"]}
        self.assertEqual(rows, {("26", "Travelling"): ("300", True), ("27", "Travelling"): ("1149", True),
                                ("26", "Auto"): ("130", True), ("27", "Auto"): ("40", True),
                                ("26", "Room accessories"): ("230", False), ("27", "Room accessories"): ("290", False)})
        self.assertIsNone(pr._form([[block("Water", 100, 100)]], "2026-10-26", "2026-10-31"))

    def test_wage_sheet_photo_goes_to_the_comparison(self):
        import photo_reader as pr
        def block(text, x, y):
            return dict(text=text, score=.9, box=[[x - 25, y - 10], [x + 25, y - 10], [x + 25, y + 10], [x - 25, y + 10]])
        def sheet(second="77", total="140"):
            b = [block("ULB :", 60, 40), block("Demo Town", 200, 40), block("14/12/26 to 16/12/26", 200, 70), block("Name of worker", 100, 120)]
            b += [block(t, 300 + 80 * i, 120) for i, t in enumerate(["14/12", "15/12", "16/12", "Total"])]
            b += [block("Worker One", 100, 160), block("63", 300, 160), block(second, 380, 160), block("-", 460, 160), block(total, 540, 160)]
            b += [block("Worker", 80, 200), block("Two", 140, 200), block("10", 300, 200), block("2o", 380, 200), block("5", 460, 200), block("40", 540, 200)]
            return b + [block("Total", 100, 240), block("73", 300, 240), block("180", 540, 240)]
        got = pr._wage([sheet("71"), sheet("77")], "", "")
        self.assertEqual((got["ulb"], got["start"], got["end"]), ("Demo Town", "2026-12-14", "2026-12-16"))
        self.assertEqual([(w["name"], list(w["days"].values()), w["agrees"]) for w in got["workers"]],
                         [("Worker One", ["63", "77"], True), ("Worker Two", ["10", "20", "5"], False)])
        self.assertIsNone(pr._wage([[block("Water", 100, 100)]], "2026-12-14", "2026-12-16"))
        # The photo a supervisor sent opens with who sent it, and its counts go into the wage sheet.
        import field_links as fl
        import supervisor_expenses as se
        from database import transaction
        sid = self._sheet("Wage photo fixture", "2026-10-01", "2026-10-10")
        owner = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["supervisor"]
        with transaction() as db:
            me = dict(db.execute("SELECT * FROM person WHERE role='Accounts'").fetchone())
            form = fl.send_paper(db, me, se._supervisor(db, owner), dict(kind="wage", period_start="2026-12-14", period_end="2026-12-16", ulb="Demo Town"), "WhatsApp.jpg", b"not a real photo")["id"]
            doc = db.execute("SELECT doc FROM fs_form WHERE id=?", (form,)).fetchone()[0]
            db.execute("UPDATE document SET status='Ready for review',result=? WHERE id=?", (json.dumps(dict(method="Local OCR", text="", wage=got)), doc))
        read = self.ok(self.acct.get(f"/api/wages/field-source?doc={doc}"))
        self.assertEqual([(r["identity"], r["total_plates"]) for r in read["records"]], [("Worker One", "140"), ("Worker Two", "35")])
        self.assertIn("Worker Two: the days add up to 35 but the sheet says 40", read["warnings"][1])
        view = self.ok(self.acct.get(f"/api/documents/{doc}/review"))
        self.assertEqual((view["meta"]["sender"], view["meta"]["doc_type"], view["meta"]["ulb"], view["meta"]["source_channel"]),
                         ("Wage photo fixture", "Wage sheet", "Demo Town", "WhatsApp Business"))
        self.ok(self.acct.post(f"/api/documents/{doc}/review", json=dict(view["meta"], action="Verify")))
        self.assertEqual(next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == form)["plates_read"], "175")

    def test_qr_read_from_a_poor_photo(self):
        import zxingcpp
        from PIL import Image, ImageFilter
        import qr_inbox
        code = Image.fromarray(zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode,
            "upi://pay?pa=test@demo&pn=Sample%20Shop&am=40.00&cu=INR&tn=sample")).convert("L").resize((420, 420))
        page = Image.new("L", (900, 1200), 225)
        page.paste(code, (240, 380))
        def read(im):
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=60)
            return qr_inbox.read_image(buf.getvalue())[1:4]
        good = ("Sample Shop", "test@demo", "40")
        self.assertEqual(read(page), good)
        self.assertEqual(read(page.filter(ImageFilter.GaussianBlur(5.5))), good)
        self.assertEqual(read(page.point(lambda v: 200 + int(v * .08))), good)
        self.assertEqual(read(Image.new("L", (900, 1200), 225)), ("", "", ""))

    def test_qr_advance_is_taken_off_once(self):
        import zxingcpp
        from PIL import Image
        sheets, url = "/api/supervisor-expenses", "/api/qr-advances"
        sid = self._sheet("QR advance fixture")
        sheet = lambda: self.ok(self.acct.get(f"{sheets}/{sid}"))
        sup, before = sheet()["supervisor"], Decimal(sheet()["settlement"]["payable"])
        def upload(n, note="", date="2026-11-02"):
            buf = io.BytesIO()
            Image.fromarray(zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode, f"upi://pay?pa=shop{n}@upi&pn=Shop%20{n}")).save(buf, format="PNG")
            q = self.ok(self.acct.post("/api/qr-inbox", data=dict(token=f"qa{n}", supervisor=sup, date=date), files={"file": ("q.png", buf.getvalue(), "image/png")}))["id"]
            with transaction() as db:
                db.execute("UPDATE fs_qr_upload SET note=? WHERE id=?", (note, q))
            return q
        one_, two = upload(1, "Supervisor asks for ₹50 · xerox"), upload(2, "30/-")
        mine = lambda: {q["id"]: q for q in self.ok(self.acct.get(url))["waiting"] if q["supervisor"] == sup}
        self.assertEqual({k: v["asked"] for k, v in mine().items()}, {one_: "50", two: "30"})
        give = lambda client=self.acct, **p: client.post(url, json=dict(dict(upload=one_, asked="50", amount="30", confirmed=True, confirmed_with="Sample PC", date="2026-11-02",
                                                                         reason="Coordinator agreed to this much only", mode="UPI"), **p))
        for bad, words in ((dict(confirmed=False), "coordinator"), (dict(confirmed_with=""), "coordinator"), (dict(reason=""), "Write why"), (dict(amount="0"), ""), (dict(date="2099-01-01"), "future")):
            r = give(**bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn(words, r.json()["detail"])
        self.assertEqual(give(self.field).status_code, 400)
        self.assertEqual(len(mine()), 2, "A refused payment changes nothing")
        made = self.ok(give())
        self.assertEqual(made["sheet"], sid)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]), before - 30, "₹30 is taken off as an advance")
        self.assertEqual(give().status_code, 400, "The same QR is not paid twice")
        self.assertEqual(set(mine()), {two})
        # The same QR can never be used again as a company payment: nothing is left on it, and linking or confirming it is refused.
        inbox = lambda **p: self.ok(self.acct.get("/api/qr-inbox", params=dict(supervisor=sup, **p)))["items"]
        self.assertNotIn(one_, [q["id"] for q in inbox(status="remaining")])
        self.assertEqual(self.acct.post("/api/qr-inbox/confirm", json=dict(items=[dict(id=one_, amount="30")])).status_code, 400)
        line = dict(date="2026-11-03", amounts=dict(Xerox="30"), details=dict(category_qr=dict(Xerox="30")), qr_picks=dict(Xerox={str(one_): "30"}))
        r = self.acct.post(sheets, json=dict(supervisor=sup, period_start="2026-11-02", period_end="2026-11-07", lines=[line]))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]), before - 30)
        given = lambda: next(x for x in self.ok(self.acct.get(url))["given"] if x["id"] == made["id"])
        self.assertEqual((given()["asked"], given()["amount"], given()["less"], given()["sheets"][0]["sheet"]), ("50", "30", "20", sid))
        # Cancelling puts the money back on the sheet and the QR back in the list.
        self.ok(self.acct.post(f"{sheets}/advances/{made['id']}/cancel", json=dict(reason="Paid by mistake")))
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]), before)
        self.assertEqual(set(mine()), {one_, two})
        again = self.ok(give(asked="50", amount="50", reason=""))
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]), before - 50)
        self.assertNotEqual(again["id"], made["id"])

    def test_qr_inbox_confirm_and_reconcile(self):
        import zxingcpp
        from PIL import Image
        import supervisor_expenses as se
        from database import transaction
        with transaction() as db:
            se.sync_all(db)
        url = "/api/qr-inbox"
        sheets = "/api/supervisor-expenses"
        sid = self._sheet("Inbox matching fixture", details=dict(category_qr=dict(Xerox="40")))
        sheet = lambda: self.ok(self.acct.get(f"{sheets}/{sid}"))
        sup = sheet()["supervisor"]
        def upload(token, date="2026-11-02", client=self.acct, supervisor=sup):
            image = Image.fromarray(zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode,
                "upi://pay?pa=fixture@upi&pn=Demo%20Shop&am=300&ifsc=TEST0001000"))
            buf = io.BytesIO()
            image.save(buf,format="PNG")
            return client.post(url,data=dict(token=token,supervisor=supervisor,date=date),
                               files={"file":("qr.png",buf.getvalue(),"image/png")})
        self.assertEqual(upload("spoof",client=self.field).status_code,400)
        own = self.ok(upload("own",client=self.field,supervisor=0))
        q = self.ok(upload("inbox-1"))
        self.assertEqual(q["merchant"],"Demo Shop")
        self.assertEqual(q["id"],self.ok(upload("inbox-1"))["id"])
        self.assertEqual(upload("again").status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],1)
        self.assertEqual(self.ok(self.field.get(url))["items"][0]["id"],own["id"])
        self.assertEqual(self.field.get(f"{url}/{q['id']}/image").status_code,400)
        confirm = lambda *items:self.acct.post(url+"/confirm",json=dict(items=items))
        payment = dict(id=q["id"],amount="300",reference="demoRef01")
        self.assertEqual(self.field.post(url+"/confirm",json=dict(items=[payment])).status_code,400)
        self.assertEqual(self.ok(confirm(payment))["linked"],0)
        self.assertGreaterEqual(self.ok(self.acct.get("/api/expense-exceptions"))["unmatched"],1)
        self.assertEqual(self.field.get("/api/expense-exceptions").status_code,400)
        self.assertEqual(confirm(payment).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),260)
        self.assertFalse(sheet()["lines"][0].get("qr_links"))
        second = self.ok(upload("second",date="2026-11-03"))["id"]
        third = self.ok(upload("third",date="2026-11-04"))["id"]
        two = dict(id=second,amount="75")
        three = dict(id=third,amount="125")
        self.assertEqual(confirm(two,dict(three,reference="demoref01")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],2)
        self.assertEqual(self.ok(confirm(two,three))["linked"],0)
        def add(date,value,**kwargs):
            return self.acct.post(sheets,json=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07",
                lines=[dict(date=date,amounts=dict(Xerox=value),**kwargs)]))
        self.ok(add("2026-11-03","75"))
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],50000)
        selection = dict(details=dict(category_qr=dict(Xerox="125")),qr_picks=dict(Xerox={str(third):"125"}))
        self.ok(add("2026-11-05","175",**selection))
        self.assertEqual(add("2026-11-05","175",**selection).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),385)
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],37500)
        self.assertEqual(len(sheet()["lines"]),3)
        # Compare a consolidated sheet. Confirmed payments remain unlinked until Finance picks the lines.
        wb = Workbook()
        ws = wb.active
        ws.append(["Date","Particulars","Xerox","Metro"])
        ws.append(["02/11/2026","copies",300,None])
        ws.append(["03/11/2026","copies",75,None])
        ws.append(["05/11/2026","copies",175,None])
        ws.append(["07/11/2026","trip",None,75])
        buf = io.BytesIO()
        wb.save(buf)
        uid = self.ok(self.acct.post(sheets+"/uploads",data=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07"),
            files={"file":("report.xlsx",buf.getvalue(),XLSX)}))["id"]
        path = sheets+f"/uploads/{uid}"
        comparison = self.ok(self.acct.get(path))
        # ₹40 manually entered can be linked, while the registered ₹125 stays reserved.
        self.assertEqual(comparison["rows"][0]["qr_manual"], "40")
        self.assertEqual(comparison["rows"][0]["qr_capacity"], "300")
        self.assertEqual(comparison["rows"][2]["qr_capacity"], "50")
        metro = next(row["id"] for row in comparison["rows"] if row["category"]=="Metro")
        self.ok(self.acct.post(path+"/decide",json=dict(decisions={str(metro):dict(choice="include")})))
        assign = lambda *parts:self.acct.post(path+"/settle",json=dict(qr_allocations=parts))
        def part(qid,row,value):
            return dict(id=qid,row=row,amount=value)
        self.assertEqual(assign(part(own["id"],metro,"10")).status_code,400)
        self.assertEqual(assign(part(q["id"],metro,"80")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],37500)
        self.ok(assign(part(q["id"],1,"260"),part(q["id"],metro,"40"),part(second,metro,"35")))
        self.assertEqual(sheet()["lines"][0]["qr_recorded"], {"Xerox":"260"})
        self.assertEqual(sheet()["lines"][0]["details"]["category_qr"], {"Xerox":"260"})
        self.assertEqual(sheet()["qr_inbox"]["unallocated"],4000)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),165)
        self.assertEqual(len(sheet()["lines"][-1]["qr_links"]["Metro"]),2)
        # Only pending or partly used QRs appear. A failed save must not confirm a payment.
        fourth = self.ok(upload("fourth",date="2026-11-06"))["id"]
        def remaining():
            return self.ok(self.acct.get(url,params=dict(status="remaining",supervisor=sup,search="TEST0001000")))["items"]
        self.assertEqual({r["id"] for r in remaining()}, {second,fourth})
        info = dict(amount="50",verified=False)
        def inline(qid,value):
            return dict(details=dict(category_qr=dict(Xerox=value)),
                        qr_picks=dict(Xerox={str(qid):dict(amount=value,confirmation=info)}))
        self.assertEqual(add("2026-11-06","50",**inline(fourth,"50")).status_code,400)
        info["verified"] = True
        self.assertEqual(add("2026-11-06","50",**inline(own["id"],"50")).status_code,400)
        self.assertEqual(add("2026-11-06","60",**inline(fourth,"60")).status_code,400)
        self.assertEqual(sheet()["qr_inbox"]["pending"],1)
        split = [dict(date="2026-11-06",amounts=dict(Xerox=v),**inline(fourth,v)) for v in ("20","25")]
        self.ok(self.acct.post(sheets,json=dict(supervisor=sup,period_start="2026-11-02",period_end="2026-11-07",lines=split)))
        entry = next(r for r in remaining() if r["id"]==fourth)
        self.assertEqual((entry["paid"],entry["available"],entry["vpa"]),(5000,500,"fixture@upi"))
        self.assertEqual(add("2026-11-06","5",**inline(fourth,"5")).status_code,400)
        self.assertEqual(Decimal(sheet()["settlement"]["payable"]),165)

    def test_qr_register(self):
        url = "/api/supervisor-expenses"
        sid = self._sheet("QR Register")
        sheet = lambda: self.ok(self.acct.get(f"{url}/{sid}"))
        s = sheet()
        sup = s["supervisor"]
        body = dict(token="company", supervisor=sup, ulb="Panvel", date="2026-11-02", category="Xerox",
                    amount="70", bank="Bank", beneficiary="Print shop", sheet=sid, version=s["version"], line=s["lines"][0]["id"])
        post = lambda **kw: self.acct.post(url+"/qr", json={**body, **kw})
        self.ok(post())
        self.ok(post())
        self.assertEqual(sheet()["lines"][0]["details"]["category_qr"]["Xerox"], "70")
        advance = self.ok(self.acct.post(url+"/advances", json=dict(supervisor=sup, date=body["date"], amount="100",
                            kind="Advance for QR payments", note="Copies")))["id"]
        before = sheet()
        self.ok(post(token="adv", advance=advance, funding="advance", amount="90", version=before["version"]))
        self.assertEqual(before["settlement"]["net"], sheet()["settlement"]["net"])
        self.assertEqual(post(token="extra", advance=advance, funding="advance", amount="20", version=sheet()["version"]).status_code,400)
        self.ok(post(token="travel", line=None, category="Travelling", version=sheet()["version"]))
        self.assertEqual(len(sheet()["lines"]),2)
        register = self.ok(self.acct.get(url+"/qr"))
        items = [x for x in register["items"] if x["sheet"]==sid]
        self.assertEqual(len(items),3)
        self.assertEqual(next(x for x in register["advances"] if x["id"]==advance)["left"], "10")
        direct = next(x for x in items if not x["advance"] and x["category"]=="Xerox")
        self.ok(self.acct.post(f"{url}/qr/{direct['id']}/undo", json={}))
        self.assertFalse(sheet()["lines"][0]["details"].get("category_qr"))
        self.ok(post(token="fresh", sheet=None, line=None, date="2026-12-04", period_start="2026-12-01", period_end="2026-12-10"))

    def test_pc_deduction_recheck(self):
        sid = self._sheet("PC deduction")
        url = f"/api/review/expense/{sid}"
        action = f"/api/supervisor-expenses/{sid}/action"
        self.ok(self.acct.post(action, json=dict(action="Submit", bank_note="Paid in cash")))
        def check(client, stage, **data):
            st = self.ok(client.get(url))
            self.assertEqual(st["stage"], stage)
            return self.ok(client.post(url+"/step", json=dict(stage=stage, version=st["sheet"]["version"], **data)))["stage"]
        key = str(self.ok(self.acct.get(url))["editable"][0]["id"])
        check(self.acct, "First check", edits={key:dict(cuts={"Xerox":"10"})})
        check(self.sig, "Second check", edits={key:dict(description="Copies verified")})
        self.assertEqual(check(self.acct, "Coordinator review", note="PC verified copies", edits={key:dict(cuts={"Xerox":"40"})}), "First check")
        self.assertEqual(self.sig.post(action, json=dict(action="Approve")).status_code, 400)
        check(self.acct, "First check", decision="accounts")
        self.assertEqual(check(self.sig, "Second check", decision="pc"), "Signatory approval")
        self.ok(self.sig.post(action, json=dict(action="Approve")))
        self.assertEqual(self.ok(self.acct.get(url+"/summary"))["deductions"], "40")

    def test_checking_stages_remarks_and_approval(self):
        sid = self._sheet("Stage Sup")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        self.assertEqual(st["stage"], "First check")
        self.assertEqual([x["stage"] for x in st["stages"]], ["First check", "Second check", "Coordinator review", "Signatory approval"])
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).status_code, 400)
        self.assertEqual(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check")).status_code, 400, "Stages go in order")
        # A "checked" note is saved against the stage, sends no notice and never holds approval.
        nid = self.ok(self.acct.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Checked, OK (note only)", text="Bills matched with Tracko")))["id"]
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        note = next(x for x in st["remarks"] if x["id"] == nid)
        self.assertEqual((note["status"], note["stage"], st["open_remarks"]), ("Note", "First check", 0))
        self.assertFalse(any(i["type"] == "remark" and i["remark"] == nid for i in self.ok(self.sig.get("/api/review/notices"))["items"]))
        self.assertEqual(self.acct.post(f"/api/review/remarks/{nid}/close", json={}).status_code, 400)
        # A bill is corrected in the expense lines while checking; the check itself stays open.
        lines, sheet = f"/api/review/expense/{sid}/lines", self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        line = sheet["lines"][0]
        head, was = next(iter(line["amounts"].items()))
        fix = lambda amount, cut, version: dict(version=version, edits={str(line["id"]): dict(description="Read again", amounts=dict(line["amounts"], **{head: amount}), cuts={head: cut} if cut else {})})
        self.assertEqual(self.acct.post(lines, json=fix("5", "6", sheet["version"])).status_code, 400, "A deduction cannot be more than the bill")
        self.assertEqual(self.ok(self.acct.post(lines, json=fix("5", "1", sheet["version"])))["changed"], 1)
        self.assertEqual(self.acct.post(lines, json=fix("7", "", sheet["version"])).status_code, 400, "An old copy of the sheet cannot overwrite")
        after = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        now_line = next(x for x in after["lines"] if x["id"] == line["id"])
        self.assertEqual((Decimal(now_line["amounts"][head]), now_line["details"]["cuts"][head], now_line["description"]), (Decimal(5), "1", "Read again"))
        self.assertEqual(self.ok(self.acct.get(f"/api/review/expense/{sid}"))["stage"], "First check")
        back = dict(version=after["version"], edits={str(line["id"]): dict(description=line["description"], amounts=line["amounts"], cuts=line["details"].get("cuts", {}))})
        self.ok(self.acct.post(lines, json=back))
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="First check", note="bills seen")))
        self.assertEqual(self.acct.post(lines, json=dict(back, version=after["version"] + 1)).status_code, 400, "The first checker cannot edit at the second check")
        r = self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check"))
        self.assertIn("Someone else", r.json()["detail"], "The first checker cannot do the second check")
        self.ok(self.sig.post(f"/api/review/expense/{sid}/step", json=dict(stage="Second check")))
        self.assertEqual(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Coordinator review")).status_code, 400, "On behalf needs what they said")
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="Coordinator review", note="PC confirmed on call")))
        # A remark from the Signatory holds approval until it is answered and closed.
        rid = self.ok(self.sig.post(f"/api/review/expense/{sid}/remarks", json=dict(kind="Hold", text="Hold xerox until the bill is checked", row_ref="02/11/2026 copies")))["id"]
        n = self.ok(self.acct.get("/api/review/notices"))
        self.assertTrue(any(i["type"] == "remark" and i["remark"] == rid and i["action"] == "Answer it" for i in n["items"]))
        self.assertIn("still open", self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).json()["detail"])
        self.ok(self.acct.post(f"/api/review/remarks/{rid}/reply", json=dict(text="Bill checked, original seen")))
        self.assertEqual(self.acct.post(f"/api/review/remarks/{rid}/close", json={}).status_code, 400, "Only the writer or a Signatory closes")
        self.ok(self.sig.post(f"/api/review/remarks/{rid}/close", json={}))
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")))
        st = self.ok(self.acct.get(f"/api/review/expense/{sid}"))
        self.assertIsNone(st["stage"])
        self.assertTrue(all(x["done"] for x in st["stages"]))
        rows_ = self.ok(self.acct.get("/api/review/timeline?kind=Expenses"))["items"]
        row = next(x for x in rows_ if x["id"] == sid)
        self.assertTrue(row["First check"] and row["Second check"] and row["Coordinator review"] and row["approved"])
        self.assertIn("for Stage Sup PC", row["Coordinator review"]["by"])
        self.assertEqual(self.acct.get("/api/review/timeline.xlsx").status_code, 200)
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print").text
        self.assertIn("Second check", page)

    def test_return_to_draft_starts_checks_again(self):
        sid = self._sheet("Return Sup")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.ok(self.acct.post(f"/api/review/expense/{sid}/step", json=dict(stage="First check")))
        # An advance given inside the period while the sheet was waiting is taken off when the sheet comes back to draft.
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["supervisor"]
        self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-04", amount="500")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="bill missing")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]
        # The whole ₹500 comes off a ₹300 sheet: it goes ₹200 into minus, and that ₹200 stays owed on the advance.
        self.assertEqual((st["advance"], st["payable"], st["excess"]), ("500", "0", "200"))
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-expenses"))["items"] if x["id"] == sid)
        self.assertEqual((row["total"], row["less"], row["net_payable"], row["payable"]), ("300", "500", "-200", "0"))
        adv = next(a for a in self.ok(self.acct.get("/api/supervisor-expenses/advances"))["items"] if a["supervisor"] == sup)
        self.assertEqual((adv["adjusted"], adv["outstanding"]), ("300", "200"))
        stmt = self.ok(self.acct.get(f"/api/supervisor-expenses/statement/{sup}"))
        self.assertEqual(stmt["totals"]["outstanding"], "200")
        self.assertEqual(stmt["entries"][-1]["balance"], "200")
        # It can be sent for checking in minus; a second take-off of the same advance on this sheet is refused.
        self.assertIn("in minus", self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="advance", advance=adv["id"])).json()["detail"])
        # Taken off by hand: opening, sending for checking or returning to draft does not put it back.
        jid = next(j["id"] for j in st["adjustments"] if j["kind"] == "advance")
        self.ok(self.acct.post(f"/api/supervisor-expenses/adjustments/{jid}/remove", json={}))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Return", note="advance check")))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["advance"], "0")
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.assertEqual(self.ok(self.acct.get(f"/api/review/expense/{sid}"))["stage"], "First check")

    def test_working_days_skip_sundays_and_holidays(self):
        import review_flow as rf
        from datetime import date
        # Fri 4 Dec 2026 -> Wed 9 Dec 2026: Sat, Mon, Tue, Wed = 4 (Sunday skipped); a holiday on Monday makes it 3.
        self.assertEqual(rf.working_days(date(2026, 12, 4), date(2026, 12, 9), set()), 4)
        self.assertEqual(rf.working_days(date(2026, 12, 4), date(2026, 12, 9), {"2026-12-07"}), 3)
        self.ok(self.acct.post("/api/review/holidays", json=dict(day="2026-12-25", name="Christmas")))
        self.assertTrue(any(h["day"] == "2026-12-25" for h in self.ok(self.acct.get("/api/review/holidays"))["items"]))

    def test_expense_additions(self):
        sid = self._sheet("Extra Sup", start="2026-11-09", end="2026-11-14")
        self.ok(self.acct.post(f"/api/review/expense/{sid}/received", json=dict(received_at="2026-11-16T10:30")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertTrue(s["received_at"].startswith("2026-11-16T05:00"), "Stored in UTC")
        line = s["lines"][0]["id"]
        self.assertEqual(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="")).status_code, 400)
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="Date overwritten on the bill")))
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/narration", json=dict(text="Xerox of survey forms, 600 pages")))
        self.ok(self.acct.post(f"/api/review/expense/{sid}/final-remark", json=dict(text="₹50 cut on instruction of Nilesh sir")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        d = s["lines"][0]["details"]
        self.assertEqual((d["bill_faulty"]["reason"], d["narration"]), ("Date overwritten on the bill", "Xerox of survey forms, 600 pages"))
        self.assertTrue(any("faulty" in i for r in s["checks"]["lines"][str(line)] for i in r["issues"]))
        self.assertEqual(s["final_remark"], "₹50 cut on instruction of Nilesh sir")
        page = self.acct.get(f"/api/supervisor-expenses/{sid}/print").text
        self.assertIn("16/11/2026 10:30 AM", page)
        self.assertIn("FAULTY BILL", page)
        self.assertIn("Narration / remark", page)
        st = s["settlement"]
        self.assertEqual((st["faulty_hold"], st["payable"]), ("300", "0"), "A faulty bill's amount is held automatically")
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(faulty=False)))
        self.assertEqual(self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]["payable"], "300", "Bill is fine now releases it")
        # Old balance: Signatory only, with a reason, and it comes off the payable.
        self.assertEqual(self.acct.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100", note="old advance")).status_code, 400)
        self.assertEqual(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100")).status_code, 400)
        self.ok(self.sig.post(f"/api/supervisor-expenses/{sid}/adjust", json=dict(kind="oldbal", amount="100", note="Advance of 02/10 not settled")))
        st = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["settlement"]
        self.assertEqual((st["old_balance"], st["payable"]), ("100", "200"))
        # Advance for QR payments is its own kind and needs what it is for.
        sup = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["supervisor"]
        self.assertEqual(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-20", amount="500", kind="Advance for QR payments")).status_code, 400)
        self.ok(self.acct.post("/api/supervisor-expenses/advances", json=dict(supervisor=sup, date="2026-11-20", amount="500", kind="Advance for QR payments",
                                                                            note="Daily auto and xerox by QR, 20 to 26 Nov", mode="Cash")))

    def test_faulty_bill_blocks_approval_until_decided(self):
        sid = self._sheet("Faulty Sup", start="2026-11-23", end="2026-11-28")
        line = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))["lines"][0]["id"]
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(reason="Repeated bill")))
        self.ok(self.acct.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Submit", bank_note="Paid in cash")))
        self.checks("expense", sid)
        r = self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve"))
        self.assertIn("faulty", r.json()["detail"])
        self.ok(self.acct.post(f"/api/review/expense-line/{line}/faulty", json=dict(action="cut")))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        self.assertEqual((s["settlement"]["deductions"], s["settlement"]["faulty_hold"]), ("300", "0"), "Don't pay cuts the line")
        self.assertNotIn("faulty", self.sig.post(f"/api/supervisor-expenses/{sid}/action", json=dict(action="Approve")).json()["detail"], "Decided, so no longer blocking")

    def test_petrol_on_tracko_km(self):
        sid = self._sheet("Petrol Sup", start="2026-11-16", end="2026-11-21")
        body = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        r = self.acct.post("/api/supervisor-expenses", json=dict(supervisor=body["supervisor"], period_start="2026-11-16", period_end="2026-11-21", into_sheet=sid,
                                                                lines=[dict(date="2026-11-17", description="Panvel to Uran", amounts={"Petrol": "300"},
                                                                            details=dict(km="120", tracko_km="100", pay_km="110"))]))
        self.assertIn("Say who told you", r.json()["detail"])
        self.ok(self.acct.post("/api/supervisor-expenses", json=dict(supervisor=body["supervisor"], period_start="2026-11-16", period_end="2026-11-21", into_sheet=sid,
                                                                    lines=[dict(date="2026-11-17", description="Panvel to Uran", amounts={"Petrol": "300"},
                                                                                details=dict(km="120", tracko_km="100"))])))
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sid}"))
        petrol = next(x for x in s["lines"] if "Petrol" in x["amounts"])
        issues = [i for r in s["checks"]["lines"][str(petrol["id"])] for i in r["issues"]]
        self.assertTrue(any("Tracko shows 100 km (difference 20 km)" in i for i in issues), issues)

    def test_bank_sheet_has_merged_narration(self):
        import supervisor_payments as sp
        self.assertIn("MERGED NARRATION", sp.HEAD)
        import bank_details as bd
        self.assertEqual(bd.HEAD[-2:], ["PAYEE ID", "MERGED NARRATION"])
        self.assertEqual(bd.merged("FE WAGES FROM 1.1.26 to 7.1.26 (99@5)", "Aarmori", "WC-00001", ""), "FE WAGES FROM 1.1.26 TO 7.1.26 (99@5) - AARMORI - WC-00001")

    def test_entry_books_and_backdated_plates(self):
        for n in ("101", "102", "105"):
            self.ok(self.acct.post("/api/wage-registers/books", json=dict(ulb="Uran", staff="Rajesh", book_no=n, issued_on="2026-11-01")))
        self.assertEqual(self.acct.post("/api/wage-registers/books", json=dict(ulb="Uran", staff="Rajesh", book_no="101")).status_code, 400)
        data = self.ok(self.acct.get("/api/wage-registers/books?ulb=Uran"))
        self.assertEqual([g["book_no"] for g in data["gaps"] if g["ulb"] == "Uran"], ["103", "104"])
        first = data["items"][0]["id"]
        self.ok(self.acct.post(f"/api/wage-registers/books/{first}", json=dict(action="received", received_on="2026-11-09", period_from="2026-11-02", period_to="2026-11-08")))
        self.assertEqual(len(self.ok(self.acct.get("/api/wage-registers/books?ulb=Uran&status=Given out"))["items"]), 2)
        self.assertEqual(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Uran", worker="Rahul", work_from="2026-11-03", plates="20", rate="5", reason="")).status_code, 400)
        bid = self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Uran", worker="Rahul", work_from="2026-11-03", work_to="2026-11-04",
                                                                               added_on="2026-11-20", plates="21", rate="7.5", reason="Book came late")))["id"]
        row = self.ok(self.acct.get("/api/wage-registers/backdated"))["items"][0]
        self.assertEqual((row["amount"], row["days_late"]), ("158", 16))
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")).status_code, 400, "Signatory approves")
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="paid", reference="UTR1")).status_code, 400, "Approve first")
        self.ok(self.sig.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")))
        self.assertIn("bank account", self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="paid", reference="UTR1")).json()["detail"])
        self.assertEqual(self.acct.get("/api/wage-registers/backdated.xlsx").status_code, 200)

    def test_backdated_plates_paid_through_bank_sheet(self):
        from io import BytesIO
        from openpyxl import load_workbook
        kid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Sita Pawar", account_no="5566778899", ifsc="SBIN0005566", bank="SBI",
                                                                     employee_name="Ravi Pawar", relation="Family", ulb="Karjat")))["id"]
        new = lambda w, n: self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Karjat", worker=w, work_from="2026-11-03", work_to="2026-11-05",
                                                                                            added_on="2026-11-20", plates=n, rate="8", reason="Book came late")))["id"]
        a, b = new("Ravi Pawar", "5"), new("Mohan Kale", "10")
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{a}", json=dict(action="bank", beneficiary=kid)))
        for x in (a, b):
            self.ok(self.sig.post(f"/api/wage-registers/backdated/{x}", json=dict(action="approve")))
        r = self.acct.get("/api/wage-registers/backdated/bank-sheet.xlsx?paid_from=YES BANK")
        self.assertEqual(r.status_code, 200, r.text)
        book = load_workbook(BytesIO(r.content))
        ws = book.active
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "ENTRY ID" in row)
        names = [c.value for c in ws[head]]
        rows = {ws.cell(i, names.index("ENTRY ID") + 1).value: i for i in range(head + 1, ws.max_row + 1) if ws.cell(i, names.index("ENTRY ID") + 1).value}
        ra, rb = rows[f"BP-{a:05d}"], rows[f"BP-{b:05d}"]
        cell = lambda row, name: ws.cell(row, names.index(name) + 1).value
        self.assertEqual((cell(ra, "BANK HOLDER NAME"), cell(ra, "ACCOUNT NUMBER"), cell(ra, "AMOUNT")), ("Sita Pawar", "5566778899", 40))
        self.assertEqual(cell(ra, "PARTICULARS"), "BACK-DATED PLATES FROM 3.11.26 to 5.11.26 (5@8) FOR RAVI PAWAR")
        self.assertEqual(cell(ra, "MERGED NARRATION"), f"BACK-DATED PLATES FROM 3.11.26 TO 5.11.26 (5@8) FOR RAVI PAWAR - KARJAT - BP-{a:05d} - BACK-DATED PLATES")
        self.assertEqual(cell(rb, "BANK HOLDER NAME"), "BANK DETAILS MISSING")
        # Fill both UTRs and upload: the entry without a bank account is skipped, the other is paid with the account copied.
        ws.cell(ra, names.index("PAID ON") + 1).value = "21.11.26"
        self.assertNotIn("UTR / REFERENCE", names)
        ws.cell(rb, names.index("PAID ON") + 1).value = "21.11.26"
        out = BytesIO(); book.save(out)
        doc = self.upload("bp.xlsx", out.getvalue(), client=self.acct)
        self.assertIn("back-dated", self.acct.post("/api/wage-payments/import", json=dict(document=doc)).json()["detail"], "Wrong upload place is named")
        pre = self.ok(self.acct.post("/api/wage-registers/backdated/import", json=dict(document=doc)))
        self.assertEqual([x["id"] for x in pre["ready"]], [a])
        self.assertIn("bank account", pre["skipped"][0]["reason"])
        self.ok(self.acct.post("/api/wage-registers/backdated/import", json=dict(document=doc, commit=True)))
        row = next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == a)
        self.assertEqual((row["status"], row["reference"], row["paid_on"], row["paid_account"], row["holder"]), ("Paid", "", "2026-11-21", "5566778899", "Sita Pawar"))
        self.assertEqual(self.acct.post(f"/api/wage-registers/backdated/{a}", json=dict(action="bank", beneficiary=None)).status_code, 400, "Paid entry keeps its account")
        records = self.ok(self.acct.get("/api/reports/recorded-payments?ulb=Karjat&start=2026-11-21&end=2026-11-21"))["rows"]
        self.assertEqual([r[-1] for r in records if r[2]==f"BP-{a}"], ["40"])
        # By hand, once the bank account is picked; cancel puts it back to approved.
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="bank", beneficiary=kid)))
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="paid", reference="YESB0003", paid_on="2026-11-22", paid_from="YES BANK")))
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{b}", json=dict(action="unpay", note="returned by bank")))
        self.assertEqual(next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == b)["status"], "Approved")
        self.assertEqual(self.acct.post(f"/api/bank-details/{kid}/delete", json={}).json().get("deleted"), False, "Used account is archived, not deleted")

    def test_backdated_plates_on_weekly_wage_sheet_and_paid_wages(self):
        from io import BytesIO
        from openpyxl import load_workbook
        kid = self.ok(self.acct.post("/api/bank-details", json=dict(name="Kiran More", account_no="7788990011", ifsc="SBIN0007788", bank="SBI",
                                                                     employee_name="Kiran More", relation="Self", ulb="Alibag")))["id"]
        bid = self.ok(self.acct.post("/api/wage-registers/backdated", json=dict(ulb="Alibag", worker="Kiran More", work_from="2026-10-05", work_to="2026-10-05",
                                                                               added_on="2026-10-20", plates="9", rate="6", reason="Book came late")))["id"]
        self.ok(self.acct.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="bank", beneficiary=kid)))
        self.ok(self.sig.post(f"/api/wage-registers/backdated/{bid}", json=dict(action="approve")))
        r = self.acct.get("/api/bank-sheets?start=2026-10-19&end=2026-10-25&rows=unpaid")
        self.assertEqual(r.status_code, 200, r.text)
        book = load_workbook(BytesIO(r.content))
        ws = book["Bank payments"]
        head = next(i for i, row in enumerate(ws.iter_rows(values_only=True), 1) if row and "PAYEE ID" in row)
        names = [c.value for c in ws[head]]
        at = next(i for i in range(head + 1, ws.max_row + 1) if ws.cell(i, names.index("PAYEE ID") + 1).value == f"BP-{bid:05d}")
        cell = lambda name: ws.cell(at, names.index(name) + 1).value
        self.assertEqual((cell("BANK HOLDER NAME"), cell("AMOUNT"), cell("PARTICULARS")), ("Kiran More", 54, "BACK-DATED PLATES FROM 5.10.26 (9@6)"))
        self.assertIn(f"BP-{bid:05d}", cell("MERGED NARRATION"))
        ws.cell(at, names.index("PAID ON") + 1).value = "21.10.26"
        out = BytesIO(); book.save(out)
        doc = self.upload("weekly.xlsx", out.getvalue(), client=self.acct)
        pre = self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc)))
        self.assertIn(f"BP-{bid:05d}", [x["payee"] for x in pre["ready"]])
        self.ok(self.acct.post("/api/wage-payments/import", json=dict(document=doc, commit=True)))
        paid = self.ok(self.acct.get("/api/wage-payments?wage_type=Back-dated plates"))["items"]
        self.assertEqual([(x["backdated"], x["utr"], x["holder"]) for x in paid if x["backdated"] == bid], [(bid, "", "Kiran More")])
        self.assertTrue(any(x.get("backdated") == bid for x in self.ok(self.acct.get("/api/wage-payments"))["items"]), "Shows with the other wages")
        self.assertEqual(self.acct.get("/api/wage-payments/xlsx").status_code, 200)
        row = next(x for x in self.ok(self.acct.get("/api/wage-registers/backdated"))["items"] if x["id"] == bid)
        self.assertEqual((row["status"], row["reference"]), ("Paid", ""), "And on the Back-dated plates tab")

    def test_coordinator_login_sees_only_own_sheets(self):
        r = self.coord.get("/api/review/notices")
        self.assertEqual(r.status_code, 200)
        sid = self._sheet("Other Coord Sup", start="2026-11-23", end="2026-11-28")
        self.assertEqual(self.coord.get(f"/api/review/expense/{sid}/summary").status_code, 400, "Not this coordinator's sheet")
        self.assertEqual(self.field.get("/api/review/notices").status_code, 400)


class SupervisorLinks(Base):
    """The private phone link: what a supervisor sends arrives in the flow Accounts already use."""

    def make(self, name, **extra):
        sid = self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(dict(name=name, pc_name="Link PC", ulb="Sample Nagar Panchayat"), **extra)))["id"]
        path = self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="create")))["path"]
        return sid, TestClient(app), path + "/api/"

    @staticmethod
    def picture(shade, size=(400, 300)):
        from PIL import Image
        buf = io.BytesIO(); Image.new("RGB", size, (shade, 120, 90)).save(buf, "PNG")
        return buf.getvalue()

    def shoot(self, phone, api, fid, shade):
        return self.ok(phone.post(api + "photos", data=dict(form=fid), files={"file": ("bill.png", self.picture(shade), "image/png")}))["id"]

    @staticmethod
    def entry(n, date, category, amount, **extra):
        return dict(dict(id=f"e{n}", date=date, category=category, amount=amount, description="", km="", paid="me", bill="", photos=[]), **extra)

    def fill(self, phone, api, fid, data, send=True):
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        version = self.ok(phone.post(f"{api}forms/{fid}", json=dict(version=f["version"], data=data)))["version"]
        if send:
            self.ok(phone.post(f"{api}forms/{fid}/send", json=dict(version=version)))
        return self.ok(phone.get(f"{api}forms/{fid}"))

    def test_dates_are_read_from_the_sheet_photo(self):
        from unittest.mock import patch
        import sheet_dates
        from datetime import date

        def seen(*rows):
            """Reader blocks: one list of (x, text) for each line."""
            return [dict(text=t, score=.9, box=[[x, y], [x + 9 * len(t), y], [x + 9 * len(t), y + 20], [x, y + 20]])
                    for y, row in zip(range(20, 2000, 40), rows) for x, t in row]
        cycles = [(f"2026-{m:02d}-{a:02d}", f"2026-{m:02d}-{b:02d}") for m in range(12, 7, -1)
                  for a, b in ((21, 30 if m in (9, 11) else 31), (11, 20), (1, 10))]
        find = lambda *readings, **more: sheet_dates.find(readings, cycles, date(2026, 12, 29), **more)
        clear = seen([(500, "Expenses Period : 11-10-26 520-10-26")])
        self.assertEqual(find(clear), ("2026-10-11", "2026-10-20"), "A stray stroke before the second date")
        unusual = seen([(500, "Expenses Period: 15-10-26 to 24-10-26")])
        self.assertIsNone(find(unusual), "Not one of the usual periods, so one reading is not enough")
        self.assertEqual(find(unusual, unusual), ("2026-10-15", "2026-10-24"))
        self.assertIsNone(find(clear, seen([(500, "Expenses Period: 11-09-26 20-09-26")])), "The two readings differ")
        self.assertIsNone(find(seen([(500, "Expenses Period: 11-10-26 31-10-26")]), seen([(500, "Expenses Period: 11-10-26 31-10-26")]), longest=14))
        row = [(200 + 90 * n, f"{d}/12") for n, d in enumerate(range(11, 21))]
        self.assertEqual(find(seen([(20, "Date"), *row, (1300, "Total")])), ("2026-12-11", "2026-12-20"))
        self.assertIsNone(find(seen([(20, "Date"), *row[:4]])), "Too few days")
        rough = seen([(500, "Expenses Period : 118l26.T0.20/2126")], [(500, "Submited Date 22l08l26")])
        self.assertEqual(find(rough), ("2026-08-11", "2026-08-20"), "The period and the day it was handed in agree")
        self.assertIsNone(find(rough[1:]), "One unclear place is not enough")
        self.assertIsNone(find(seen([(50, "Hotel bill 14/10/2026"), (400, "Rs 250")])))

        sid, phone, api = self.make("Dates Owner")
        ask = lambda kind="expense": phone.post(api + "sheet-dates", data=dict(kind=kind), files={"file": ("sheet.png", self.picture(31), "image/png")})
        with patch("photo_reader.available", return_value=True), patch("photo_reader.one_size", return_value=clear) as reader, patch("field_links.today", return_value=date(2026, 12, 29)):
            self.assertEqual(self.ok(ask())["period"], ["2026-10-11", "2026-10-20"])
            self.assertEqual(reader.call_count, 1, "The heading alone was enough")
        with patch("photo_reader.available", return_value=False):
            self.assertIsNone(self.ok(ask("wage"))["period"])
        self.assertEqual(self.ok(phone.get(api + "home"))["forms"], [], "Nothing is saved")
        self.assertEqual(phone.post("/f/" + "x" * 24 + "/api/sheet-dates", data=dict(kind="wage"), files={"file": ("a.png", self.picture(32), "image/png")}).status_code, 403)

    def test_link_is_private_and_can_be_changed(self):
        sid, phone, api = self.make("Link Owner")
        self.assertEqual(phone.get(api[:-5]).status_code, 200)
        home = self.ok(phone.get(api + "home"))
        self.assertEqual((home["name"], home["forms"], len(home["periods"]), len(home["weeks"])), ("Link Owner", [], 3, 3))
        self.assertTrue(all(a <= b for a, b in home["periods"] + home["weeks"]))
        self.assertTrue(self.ok(phone.get(api + "ulbs"))["items"] is not None)
        self.assertEqual(phone.get("/api/supervisor-links").status_code, 401, "The link is not a login")
        for client in (self.field, self.coord):
            self.assertGreaterEqual(client.get("/api/supervisor-links").status_code, 400)
            self.assertGreaterEqual(client.post(f"/api/supervisor-links/{sid}", json=dict(action="renew")).status_code, 400)
        bad = phone.get("/f/" + "x" * 24 + "/api/home")
        self.assertEqual((bad.status_code, bad.json()["link"]), (403, "off"))
        new = self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="renew")))["path"]
        self.assertEqual(phone.get(api + "home").status_code, 403, "The old link stops")
        self.ok(phone.get(new + "/api/home"))
        self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="off")))
        self.assertEqual(phone.get(new + "/api/home").status_code, 403)
        row = next(x for x in self.ok(self.acct.get("/api/supervisor-links"))["items"] if x["supervisor"] == sid)
        self.assertEqual((row["state"], row["path"]), ("Off", ""))
        self.assertEqual(self.ok(self.acct.post(f"/api/supervisor-links/{sid}", json=dict(action="on")))["path"], new)
        self.assertEqual(self.acct.post("/api/supervisor-links/address", json=dict(address="javascript:alert(1)")).status_code, 400)
        self.assertEqual(self.ok(self.acct.post("/api/supervisor-links/address", json=dict(address="https://sheets.example.com/")))["address"], "https://sheets.example.com")
        self.ok(self.acct.post("/api/supervisor-links/address", json=dict(address="")))

    def test_outside_server_shows_only_the_links(self):
        import field_server
        _, _, api = self.make("Outside Sup")
        out = TestClient(field_server.app)
        self.ok(out.get(api + "home"))
        for path in ("/", "/api/session", "/api/supervisor-links", "/static/app.js", "/docs", "/openapi.json", "/api/supervisor-expenses"):
            self.assertEqual(out.get(path).status_code, 404, path)
        self.assertEqual(out.get(api + "home").headers["cache-control"], "no-store")

    def test_expense_sheet_from_phone_to_final_sheet(self):
        sid, phone, api = self.make("Phone Sup")
        _, other, other_api = self.make("Other Phone")
        fid = self.ok(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20")))["id"]
        self.assertTrue(self.ok(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20")))["existing"])
        self.assertEqual(phone.post(api + "forms", json=dict(kind="expense", period_start="2026-03-15", period_end="2026-03-25")).status_code, 400, "Overlapping dates")
        one_, two = self.shoot(phone, api, fid, 10), self.shoot(phone, api, fid, 200)
        self.assertEqual(other.get(f"{other_api}forms/{fid}").status_code, 400, "Not another supervisor's sheet")
        self.assertEqual(other.get(f"{other_api}photos/{one_}").status_code, 400)
        self.assertEqual(phone.get(f"{api}photos/{one_}").headers["content-type"], "image/jpeg")
        e = self.entry
        bad = self.fill(phone, api, fid, dict(entries=[e(1, "2026-03-25", "Auto", "50")]), send=False)
        self.assertEqual(phone.post(f"{api}forms/{fid}/send", json=dict(version=bad["version"])).status_code, 400, "Outside the dates")
        self.assertEqual(phone.post(f"{api}forms/{fid}", json=dict(version=1, data=dict(entries=[]))).status_code, 400, "Changed on another phone")
        data = dict(note="Please pay soon", entries=[e(1, "2026-03-12", "Auto", "50", km="7", photos=[one_], bill="photo"), e(2, "2026-03-11", "Lunch", "120.50", bill="none"),
                                                     e(3, "2026-03-13", "Hotel / Lodge", "900", bill="later"), e(4, "2026-03-13", "Xerox", "30", paid="company", photos=[two])])
        f = self.fill(phone, api, fid, data)
        self.assertEqual((f["state"]["key"], f["total"], f["count"], f["can_change"], f["editing"]), ("received", "1100.50", 4, True, False))
        # Changed before Accounts started: the new one replaces it.
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        data["entries"][1]["amount"] = "110"
        self.assertEqual(self.ok(phone.get(f"{api}forms/{fid}"))["state"]["key"], "changing")
        self.fill(phone, api, fid, data)
        with connect() as db:
            states = [tuple(r) for r in db.execute("SELECT id,status FROM fs_upload WHERE supervisor=? ORDER BY id", (sid,))]
        self.assertEqual([s for _, s in states], ["Replaced", "Open"])
        uid = states[-1][0]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        self.assertEqual((d["counts"]["Only in upload"], d["from_link"], len(d["photos"])), (4, True, 2))
        # Sent back with a reason, corrected and sent again.
        back = f"/api/supervisor-submissions/expenses/{uid}/return"
        self.assertEqual(self.acct.post(back, json=dict(reason="")).status_code, 400)
        self.assertGreaterEqual(self.field.post(back, json=dict(reason="Not allowed")).status_code, 400)
        self.ok(self.acct.post(back, json=dict(reason="Hotel bill says 850")))
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual((f["state"]["key"], f["note"]), ("returned", "Hotel bill says 850"))
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        data["entries"][2]["amount"] = "850"
        self.fill(phone, api, fid, data)
        with connect() as db:
            uid = db.execute("SELECT id FROM fs_upload WHERE supervisor=? AND status='Open'", (sid,)).fetchone()[0]
        d = self.ok(self.acct.get(f"/api/supervisor-expenses/uploads/{uid}"))
        rid = {r["uploaded"]["category"]: r["id"] for r in d["rows"]}
        pick = {i: dict(choice="include") for i in rid.values()}
        pick[rid["Xerox"]] = dict(choice="exclude")
        self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/decide", json=dict(decisions=pick)))
        self.assertFalse(self.ok(phone.get(f"{api}forms/{fid}"))["can_change"])
        self.assertEqual(phone.post(f"{api}forms/{fid}/reopen").status_code, 400, "Accounts have started")
        sheet = self.ok(self.acct.post(f"/api/supervisor-expenses/uploads/{uid}/settle", json={}))["sheet"]
        s = self.ok(self.acct.get(f"/api/supervisor-expenses/{sheet}"))
        self.assertEqual(s["total"], "1010")
        with connect() as db:
            bills = {r["digest"]: dict(r) for r in db.execute("SELECT b.*,l.amounts FROM fs_bill b LEFT JOIN fs_expense_line l ON l.id=b.line WHERE b.supervisor=?", (sid,))}
            mine = {r["id"]: r["digest"] for r in db.execute("SELECT id,digest FROM fs_form_photo WHERE form=?", (fid,))}
        self.assertEqual((bills[mine[one_]]["status"], json.loads(bills[mine[one_]]["amounts"])), ("Added", {"Auto": "50"}))
        self.assertEqual(bills[mine[two]]["status"], "Not added")
        self.assertEqual(self.ok(phone.get(f"{api}forms/{fid}"))["state"]["key"], "checking")
        # The bill that was to come later.
        late = self.ok(phone.get(api + "home"))["late"]
        self.assertEqual([(x["category"], x["amount"]) for x in late], [("Hotel / Lodge", "850")])
        self.assertEqual(other.post(other_api + "bills", data=dict(line=late[0]["id"]), files={"file": ("h.png", self.picture(77), "image/png")}).status_code, 400)
        self.ok(phone.post(api + "bills", data=dict(line=late[0]["id"]), files={"file": ("h.png", self.picture(77), "image/png")}))
        self.assertEqual(self.ok(phone.get(api + "home"))["late"], [])
        # Excel of the same dates cannot sneak in a second sheet.
        self.assertEqual(phone.post(api + "paper", data=dict(kind="expense", period_start="2026-03-11", period_end="2026-03-20"),
                                    files={"file": ("x.xlsx", b"bad", XLSX)}).status_code, 400)

    def test_interakt_signed_delivery(self):
        import hashlib
        import hmac
        import field_interakt as wa
        from field_server import app as field_app
        from unittest.mock import patch
        sid, phone, path = self.make("Interakt QA")
        number = "919999000071"
        self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json={"phone":number}))
        payload = dict(type="message_received",timestamp="2026-03-24T21:10:00",data=dict(
            customer=dict(channel_phone_number=number),
            message=dict(id="fixture-signed-qr", message_content_type="Image", message="QR",
                         media_url="https://example.org/fixture.jpg")))
        body = json.dumps(payload).encode()
        headers = {"Interakt-Signature":"sha256="+hmac.new(b"fixture",body,hashlib.sha256).hexdigest()}
        provider = TestClient(field_app)
        with patch.dict(os.environ, FIELD_INTERAKT_SECRET="fixture"), patch.object(wa,"fetch",return_value=self.picture(99)):
            self.assertEqual(provider.post("/interakt",content=body).status_code,403)
            for _ in range(2):
                self.ok(provider.post("/interakt",content=body,headers=headers))
            for _ in range(50):
                home = self.ok(phone.get(path+"home"))
                if home["qrs"]:
                    break
                time.sleep(.1)
        self.assertEqual(len(home["qrs"]),1)
        self.assertEqual(home["qrs"][0]["date"],"2026-03-25")
        self.assertEqual(home["qrs"][0]["status"],"pending")
        self.assertEqual(provider.get("/api/session").status_code,404)
        self.ok(self.acct.post(f"/api/supervisor-links/{sid}",json=dict(action="off")))
        with connect() as db:
            self.assertIsNone(wa.sender(db,number))

    def test_whatsapp_words_strangers_replies_and_moving(self):
        import hashlib
        import hmac
        import field_interakt as wa
        from field_server import app as field_app
        from unittest.mock import patch
        self.assertEqual([wa.tag_of(x) for x in ("QR", "bills today", "मज़दूरी शीट", "\u092e\u095b\u0926\u0942\u0930\u0940", "खर्च", "hello", "")],
                         ["qr", "bill", "wage", "wage", "expense", "", ""])
        with connect() as db:
            sid = db.execute("SELECT id FROM fs_supervisor WHERE id NOT IN (SELECT supervisor FROM fs_link)").fetchone()
        sid = sid["id"] if sid else self.ok(self.acct.post("/api/supervisor-expenses/supervisors", json=dict(name="No Link Yet", pc_name="Demo PC", ulb="Sample Nagar Panchayat")))["id"]
        number, stranger = "919999000072", "919999000099"
        provider, n = TestClient(field_app), [0]
        def message(phone, kind, text, image=None):
            n[0] += 1
            body = json.dumps(dict(type="message_received", timestamp="2026-03-24T08:10:00", data=dict(customer=dict(channel_phone_number=phone, traits=dict(name="Some Person")),
                message=dict(id=f"words-{n[0]}", message_content_type=kind, message=text, media_url=image)))).encode()
            self.ok(provider.post("/interakt", content=body, headers={"Interakt-Signature": "sha256=" + hmac.new(b"fixture", body, hashlib.sha256).hexdigest()}))
        def settled(count):
            for _ in range(80):
                jobs = [j for j in self.ok(self.acct.get("/api/whatsapp-inbox"))["jobs"] if j["supervisor"] == sid]
                if len(jobs) == count and all(j["state"] in ("Received", "Check") and j["replied"] for j in jobs):
                    return jobs
                time.sleep(.1)
            self.fail(f"Not finished: {jobs}")
        pictures, replies = {}, []
        def answer(phone, words):
            replies.append((phone, words))
            return "Sent"
        with patch.dict(os.environ, FIELD_INTERAKT_SECRET="fixture"), patch.object(wa, "fetch", side_effect=lambda url: pictures[url]), \
                patch.object(wa, "send_reply", side_effect=answer), patch("supervisor_bills.read_text", return_value=""):
            # A number nobody linked is shown to Accounts; its photo is not opened and it gets no reply.
            message(stranger, "Image", "", "https://example.org/never-opened.jpg")
            box = self.ok(self.acct.get("/api/whatsapp-inbox"))
            self.assertEqual([(u["phone"], u["name"], u["messages"]) for u in box["unknown"]], [(stranger, "Some Person", 1)])
            self.assertEqual(self.field.get("/api/whatsapp-inbox").status_code, 400)
            # WhatsApp works for a supervisor who was never given a link.
            self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json=dict(phone=stranger)))
            self.assertEqual(self.ok(self.acct.get("/api/whatsapp-inbox"))["unknown"], [])
            self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json=dict(phone=number)))
            # "Wages" written first, then the photo without words.
            pictures["https://example.org/1.jpg"] = self.picture(171)
            message(number, "Text", "मज़दूरी 16/03/2026 to 21/03/2026")
            message(number, "Image", "", "https://example.org/1.jpg")
            job = settled(1)[0]
            self.assertEqual((job["kind"], job["can_move"], job["replied"]), ("wage", False, "Sent"))
            with connect() as db:
                f = db.execute("SELECT period_start,period_end FROM fs_form WHERE supervisor=? AND kind='wage'", (sid,)).fetchone()
                db.execute("DELETE FROM fs_interakt_hint"); db.commit()
            self.assertEqual(tuple(f), ("2026-03-16", "2026-03-21"))
            # A photo with no words that cannot be read is a bill to check. Accounts say it is an expense sheet.
            pictures["https://example.org/2.jpg"] = self.picture(172)
            message(number, "Image", "", "https://example.org/2.jpg")
            job = settled(2)[0]
            self.assertEqual((job["kind"], job["now_state"], job["can_move"]), ("bill", "To check", True))
            self.assertEqual(self.acct.get(f"/api/whatsapp-inbox/{job['id']}/file").headers["content-type"], "image/jpeg")
            url = f"/api/whatsapp-inbox/{job['id']}/move"
            self.assertEqual(self.acct.post(url, json=dict(kind="bill")).status_code, 400)
            self.assertEqual(self.acct.post(url, json=dict(kind="other")).status_code, 400)
            self.assertIn("Expense sheet", self.ok(self.acct.post(url, json=dict(kind="expense", start="2026-03-11", end="2026-03-20")))["result"])
            self.assertEqual(self.acct.post(url, json=dict(kind="qr")).status_code, 400, "Already filed as a sheet")
            with connect() as db:
                bills = db.execute("SELECT json_extract(guess,'$.whole_sheet') whole FROM fs_bill WHERE supervisor=?", (sid,)).fetchall()
            self.assertEqual([b["whole"] for b in bills], [1])
            # A file that cannot be opened waits for Accounts, and the supervisor is told so.
            pictures["https://example.org/3.jpg"] = b"not a photo"
            message(number, "Image", "Bill", "https://example.org/3.jpg")
            job = settled(3)[0]
            self.assertEqual((job["state"], bool(job["has_file"]), job["can_move"]), ("Check", False, False))
        self.assertEqual([p for p, _ in replies], [number] * 3)
        self.assertIn("Wage sheet received", replies[0][1])
        self.assertIn("Bill received", replies[1][1])
        said = wa.reply_words("bill", "Received", "Bill #19 • ₹20.00 added to draft")
        self.assertIn("We have received your bill of ₹20.", said)
        self.assertIn("₹20.50.", wa.reply_words("bill", "Received", "Bill #19 • ₹20.50 added to draft"))
        for unsure in ("Bill #18 • check in Bill photos", "Duplicate bill • already received"):
            self.assertNotIn("₹", wa.reply_words("bill", "Received", unsure))
        self.assertIn("Accounts will check", replies[2][1])

    def test_ruled_receipt_is_read_without_its_lines(self):
        import intake
        import supervisor_bills as sb
        from PIL import Image, ImageDraw
        from unittest.mock import patch
        im = Image.new("RGB", (1500, 900), (218, 212, 228))
        draw = ImageDraw.Draw(im)
        for y in (300, 450):
            draw.line((20, y, 1480, y + 6), fill=(20, 30, 140), width=5)
        draw.line((700, 300, 700, 450), fill=(20, 30, 140), width=5)
        draw.line((300, 350, 330, 400), fill=(20, 30, 140), width=6)
        clean = sb._without_lines(im)
        self.assertEqual([clean.getpixel(p) for p in ((400, 302), (1000, 453), (700, 380))], [255] * 3, "The ruled lines are gone")
        self.assertEqual(clean.getpixel((315, 375)), 0, "A pen stroke stays")
        first = "RECEIPT\nTotal : \u00a5 39.00\n"
        full = "RECEIPT\nDate : 22/03/2026\nWater 1 39.00 39.00\nTotal : & 39.00\n"
        def read(one, two):
            with patch.object(intake, "tesseract_text", return_value=two):
                return sb._table_text(im, one)
        self.assertEqual(read(first, full), full)
        self.assertEqual(read(full, "never used"), full)
        self.assertIn(sb.CHECK_AMOUNT, read(first, full.replace("39.00", "89.00")), "The two readings disagree")
        self.assertIn(sb.CHECK_AMOUNT, read("RECEIPT", "22/03/2026\nWater 39.00\nTotal 239.00"), "Total seen only once")
        self.assertEqual(read("RECEIPT", "Total 777"), "RECEIPT", "A lone figure from an unclear photo is not suggested")
        sid, _, _ = self.make("Ruled Receipt QA")
        def send(n, text):
            with patch("supervisor_bills.read_text", return_value=text):
                return self.ok(self.acct.post(f"/api/supervisor-links/import/{sid}", data=dict(caption="Bill"), files={"file": ("r.png", self.picture(n))}))["result"]
        self.assertIn("added to draft", send(181, full))
        self.assertIn("check in Bill photos", send(60, full.replace("39.00", "49.00") + sb.CHECK_AMOUNT))
        room = "HOTEL DEMO\nDate : 21/03/2026\n1 Room Charge | 1 100.00 100.00\n| SubTotal: 100.00\n\"Payment Mode : Cash Total : 100.00\n"
        self.assertIn("added to draft", send(230, room), "How it was paid is printed before the total")
        self.assertIn("check in Bill photos", send(100, room.replace("Cash", "UPI").replace("21/03", "20/03")))
        self.assertIn("check in Bill photos", send(140, room.replace("Cash", "Cash Advance").replace("21/03", "19/03")))
        slip = "CASH RECEIPT\nDate: 18/03/2026\nXerox / Photocopy ik 20.00 20.00\nTotal Amount ~20.00\n"
        self.assertIn("added to draft", send(200, slip), "The rupee sign was read as ~")
        self.assertIn("check in Bill photos", send(120, slip.replace("~20.00", "~720.00").replace("18/03", "17/03")), "The total must still fit the prices")

    def test_whatsapp_photos_without_words_are_told_apart(self):
        import field_interakt as wa
        import supervisor_bills as sb
        from unittest.mock import patch
        bill = "Demo Shop\nDate: 22/03/2026\nXerox copies 34 x 2.50\nTotal: Rs. 85.00"
        merchant = (b"png", "Demo Shop", "demo.shop@example", "", "")
        def what(text, qr=None, plain="", caption=""):
            with patch.object(wa.qr_inbox, "read_image", return_value=qr or (b"png", "", "", "", "")), \
                    patch.object(sb, "read_text", return_value=text), patch.object(sb, "plain_text", return_value=plain), \
                    patch.object(wa.fl, "today", return_value=date(2026, 3, 25)):
                x = wa.prepare(self.picture(140), caption)
            return x["kind"], x.get("period")
        self.assertEqual(what("Scan and pay\nRs. 250.00", merchant), ("qr", None))
        self.assertEqual(what(bill, merchant), ("bill", []), "A bill with a payment QR printed on it")
        self.assertEqual(what(bill), ("bill", []))
        self.assertEqual(what("WAGE SHEET\nWeek : 16/03/2026 to 22/03/2026"), ("wage", ["2026-03-16", "2026-03-22"]))
        self.assertEqual(what("ULB : Demo\nWeek : 46/03/2026 to 22/03/2026", plain="Name | 16/03 | 17/03 | 18/03 | 19/03 | 20/03 | 21/03 | 22/03 | Total"),
                         ("wage", ["2026-03-16", "2026-03-22"]), "No heading, and the week is read from the columns")
        self.assertEqual(what("WAGE SHEET", plain="16/03 17/03 19/03 20/03 21/03"), ("wage", []), "A missing day is not guessed")
        self.assertEqual(what("EXPENSES SHEET"), ("expense", []))
        self.assertEqual(what("EXPENSES SHEET 01/03/2026 to 10/03/2026", caption="Expense 11/03/2026 to 20/03/2026"), ("expense", []), "The supervisor's own dates win")
        self.assertTrue(sb._adds_up(bill, "85.00"))
        self.assertTrue(sb._adds_up("Pen 10.00\nFile 20.00\nTotal 30.00", "30.00"))
        self.assertTrue(sb._adds_up("Auto\nTotal 70", "70"))
        wrong = "Date : 21/03/2026\nCourier 1 95.00 95.00\nTotal : 75.00"
        self.assertFalse(sb._adds_up(wrong, "75.00"))
        sid, _, _ = self.make("Told Apart QA")
        with patch.object(sb, "read_text", return_value=wrong):
            self.assertIn("check in Bill photos", self.ok(self.acct.post(f"/api/supervisor-links/import/{sid}", data=dict(caption="Bill"), files={"file": ("c.png", self.picture(20))}))["result"])
        with connect() as db:
            g = json.loads(db.execute("SELECT guess FROM fs_bill WHERE supervisor=?", (sid,)).fetchone()[0])
        self.assertEqual((g["amount"], g["review_reason"]), ("", sb.MISMATCH), "A misread total is not offered")

    def test_sheet_dates_that_are_half_read_are_never_guessed(self):
        import field_interakt as wa
        from unittest.mock import patch
        week = ["2026-03-16", "2026-03-22"]
        with patch.object(wa.fl, "today", return_value=date(2026, 3, 25)):
            for text in ("Name 1603 17/03 18/03 19/03 20/03 21/03 Total\nName | 16/03 | 17/03 | 18/03 | 1903 | 43/03 | 21/03 | 22/03 | Total",
                         "Week : 46/43/2026 to 22/03/2026\nName 16/03 17/03 18/03 19/03 20/03 21/03 Total",
                         "Week : 16/03/2026 to 22/03/2026\nName 17/03 18/03 19/03 20/03 21/03"):
                self.assertEqual(wa.sheet_period(text), week, text)
            for text in ("Date m2 |o2h2. [p42 [psh2. [062", "Name 17/03 18/03 19/03", "Week : 01/03/2026 to 07/03/2026\nName 16/03 17/03 18/03 19/03 20/03",
                         "16/03 17/03 18/03 19/03 20/03\n02/03 03/03 04/03 05/03 06/03"):
                self.assertEqual(wa.sheet_period(text), [], text)
        sid, _, _ = self.make("Unclear Sheet QA")
        with self.assertRaisesRegex(ValueError, "dates on this sheet are not clear"), wa.transaction() as db:
            wa.route(db, sid, "f" * 64, "", "2026-03-25", dict(kind="expense", data=self.picture(77), name="WhatsApp.jpg", text="EXPENSES SHEET", days=[], period=[], town=""))

    def test_photos_are_read_from_the_attendance_website(self):
        import field_attendance as fa
        import field_interakt as wa
        from unittest.mock import patch
        sid, _, _ = self.make("Attendance Reader QA")
        self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json=dict(phone="919999000078")))
        token, real, asked, refuse = "a" * 40 + ".b.c", httpx.Client, [], []
        def record(event, phone, **more):
            return dict(dict(event_id=event, sender_phone=phone, media_url=f"https://example.org/{event}.jpg", caption="", received_at_utc="2026-03-25T05:00:00"), **more)
        listed = [record("at-1", "919999000078", caption="Bill"), record("at-2", "918888800000"), record("at-3", "919999000078", media_url=None)]
        def site(request):
            asked.append((request.method, request.url.path))
            if request.url.path == "/api/auth/login":
                good = json.loads(request.content) == dict(username="office", password="right-one")
                return httpx.Response(200, json=dict(access_token=token)) if good else httpx.Response(401)
            if refuse or request.headers["authorization"] != "Bearer " + token:
                return httpx.Response(401)
            if "include_coordinator_attendance" in request.url.params:
                return httpx.Response(403)
            return httpx.Response(200, json=dict(records=listed))
        def start(who, password, address="https://attendance.example.org/login"):
            return who.post("/api/whatsapp-inbox/attendance", json=dict(address=address, login="office", password=password))
        with patch.object(fa, "client", side_effect=lambda: real(transport=httpx.MockTransport(site))), patch.object(wa, "fetch", return_value=self.picture(35)), \
                patch("supervisor_bills.read_text", return_value="Demo\nDate: 24/03/2026\nXerox\nTotal: 45.00"):
            self.assertEqual(start(self.acct, "right-one").status_code, 400)
            self.assertEqual(start(self.sig, "wrong").status_code, 400)
            self.assertEqual(start(self.sig, "right-one", "http://attendance.example.org").status_code, 400)
            self.assertEqual(self.ok(start(self.sig, "right-one"))["found"], 1, "Only the linked number's photo")
            self.assertEqual(fa.look()["found"], 0, "Taken only once")
            for _ in range(80):
                jobs = [j for j in self.ok(self.acct.get("/api/whatsapp-inbox"))["jobs"] if j["supervisor"] == sid]
                if jobs and jobs[0]["state"] == "Received":
                    break
                time.sleep(.1)
            self.assertEqual([(j["kind"], "added to draft" in j["result"]) for j in jobs], [("bill", True)])
            box = self.ok(self.acct.get("/api/whatsapp-inbox"))
            self.assertEqual((box["attendance"]["found"], box["attendance"]["problem"]), (1, ""))
            self.assertNotIn("918888800000", json.dumps(box), "Attendance staff never show here")
            self.assertEqual((box["attendance"]["seen"]["listed"], box["attendance"]["seen"]["registered"]), (1, []))
            self.assertEqual(box["attendance"]["seen"]["anyone"], "2026-03-25T05:00:00")
            listed[0]["employee_id"] = "E1"
            fa.look()
            self.assertEqual(self.ok(self.acct.get("/api/whatsapp-inbox"))["attendance"]["seen"]["registered"], ["0078"], "Registered for attendance: photos can be lost")
            refuse.append(1)
            self.assertIn("sign in again", fa.look()["problem"])
            self.assertEqual({m for m, p in asked if p != "/api/auth/login"}, {"GET"}, "It only looks")
            kept = b"".join(f.read_bytes() for f in (fa.DATA / "secrets").iterdir())
            self.assertNotIn(b"right-one", kept)
            self.assertNotIn(token, json.dumps(box))
            self.ok(self.sig.post("/api/whatsapp-inbox/attendance", json=dict(stop=True)))
            self.assertIsNone(self.ok(self.acct.get("/api/whatsapp-inbox"))["attendance"])
            self.assertFalse(fa.PASS_FILE.exists())

    def test_whatsapp_number_shared_with_attendance(self):
        import hashlib
        import hmac
        import field_interakt as wa
        from field_server import app as field_app
        from unittest.mock import patch
        sid, _, _ = self.make("Shared Number QA")
        number, worker, url = "919999000074", "919999000075", "https://attendance.example.org/webhook/interakt"
        self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json=dict(phone=number)))
        self.assertEqual(self.acct.post("/api/whatsapp-inbox/pass-on", json=dict(address=url)).status_code, 400)
        for bad in ("http://attendance.example.org/x", "https://user:pw@attendance.example.org/x", "attendance"):
            self.assertEqual(self.sig.post("/api/whatsapp-inbox/pass-on", json=dict(address=bad)).status_code, 400)
        self.ok(self.sig.post("/api/whatsapp-inbox/pass-on", json=dict(address=url)))
        provider, got, real, code = TestClient(field_app), [], httpx.Client, [200]
        def client(**options):
            def reply(request):
                got.append((str(request.url), request.content, request.headers["interakt-signature"]))
                return httpx.Response(code[0], json={})
            return real(transport=httpx.MockTransport(reply))
        def send(phone, name, kind="message_received", key=b"fixture"):
            body = json.dumps(dict(type=kind, timestamp="2026-03-24T08:10:00", data=dict(customer=dict(channel_phone_number=phone),
                message=dict(id=name, message_content_type="Text", message="hello")))).encode()
            sign = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
            return provider.post("/interakt", content=body, headers={"Interakt-Signature": sign}).status_code, (url, body, sign)
        try:
            with patch.dict(os.environ, FIELD_INTERAKT_SECRET="fixture"), patch.object(wa.httpx, "Client", side_effect=client):
                self.assertEqual(send(number, "shared-1")[0], 200)
                self.assertEqual(got, [], "A linked supervisor's message stays here")
                status, sent = send(worker, "shared-2")
                self.assertEqual((status, got), (200, [sent]), "Passed on untouched, with its own signature")
                self.assertEqual(send("4412", "shared-3")[0], 200)
                self.assertEqual(send(worker, "shared-4", "message_api_sent")[0], 200)
                self.assertEqual(send(worker, "shared-5", key=b"forged")[0], 403)
                self.assertEqual(len(got), 3, "A forged message is never passed on")
                body = json.dumps(dict(type="message_received", timestamp="2026-03-24T08:10:00", data=dict(customer=dict(channel_phone_number="919999000076"),
                    message=dict(id="shared-7", message_content_type="Text", message="hello")))).encode()
                sign = "sha256=" + hmac.new(b"fixture", body, hashlib.sha256).hexdigest()
                self.assertEqual(provider.post("/interakt", content=body, headers={"Interakt-Signature": sign, "X-Passed-On": "attendance"}).status_code, 200)
                self.assertEqual(len(got), 3, "A message handed over by attendance is not sent back to it")
                code[0] = 500
                self.assertEqual(send(worker, "shared-6")[0], 502, "Interakt must learn that it did not arrive")
            box = self.ok(self.sig.get("/api/whatsapp-inbox"))
            self.assertEqual((box["passing"]["passed"], box["passing"]["failed"]), (3, 1))
            self.assertNotIn(worker, [x["phone"] for x in box["unknown"]], "Attendance staff are not listed in FieldLedger")
            self.assertIsNone(self.ok(self.acct.get("/api/whatsapp-inbox"))["passing"])
        finally:
            self.ok(self.sig.post("/api/whatsapp-inbox/pass-on", json=dict(address="")))
            with connect() as db:
                db.execute("DELETE FROM fs_interakt_unknown WHERE phone='919999000076'"); db.commit()
        self.assertIsNone(self.ok(self.sig.get("/api/whatsapp-inbox"))["passing"])

    def test_whatsapp_straight_from_meta(self):
        import hashlib
        import hmac
        import field_interakt as wa
        import field_whatsapp as fw
        from field_server import app as field_app
        from unittest.mock import patch
        sid, phone_page, path = self.make("Meta QA")
        other, _, _ = self.make("Meta Hidden QA")
        number, hidden, token, secret = "919999000061", "IN.90000000000000000061", "T" * 60, "ab" * 16
        self.ok(self.acct.post(f"/api/supervisor-links/interakt/{sid}", json=dict(phone=number)))
        real, asked, bad, pictures = httpx.Client, [], [], {"m1": self.picture(181), "m2": self.picture(182), "m3": self.picture(183)}
        def meta(request):
            path = request.url.path.split("/", 2)[2]
            asked.append((request.method, path, json.loads(request.content) if request.content else None))
            self.assertEqual(request.headers["authorization"], "Bearer " + token)
            if bad:
                return httpx.Response(401, json=dict(error=dict(code=190)))
            if path == "11111111111":
                return httpx.Response(200, json=dict(display_phone_number="+91 99990 00060", verified_name="Demo Bills", status="PENDING" if ("POST", "11111111111/register") not in [a[:2] for a in asked] else "CONNECTED"))
            if path in ("22222222222/subscribed_apps", "11111111111/register"):
                return httpx.Response(200, json=dict(success=True))
            if path == "11111111111/messages":
                return httpx.Response(200, json=dict(messages=[dict(id="wamid.out")]))
            if path in pictures:
                return httpx.Response(200, json=dict(url=f"https://lookaside.fbsbx.com/{path}"))
            return httpx.Response(404, json=dict(error=dict(code=100)))
        def fetch(url, extra=None):
            self.assertEqual(extra, {"Authorization": "Bearer " + token})
            return pictures[url.rsplit("/", 1)[1]]
        details = dict(phone_id="11111111111", account_id="22222222222", token=token, secret=secret)
        provider = TestClient(field_app)
        def deliver(*messages, to="11111111111", key=secret, contacts=(), statuses=()):
            body = json.dumps(dict(object="whatsapp_business_account", entry=[dict(id="22222222222", changes=[dict(field="messages", value=dict(
                messaging_product="whatsapp", metadata=dict(phone_number_id=to), contacts=list(contacts), messages=list(messages), statuses=list(statuses)))])])).encode()
            return provider.post("/meta", content=body, headers={"X-Hub-Signature-256": "sha256=" + hmac.new(key.encode(), body, hashlib.sha256).hexdigest()}).status_code
        def photo(n, sender=number, **more):
            return dict(dict(id=f"wamid.{n}", timestamp="1774386600", type="image", image=dict(id=n, mime_type="image/jpeg", caption="QR"), **{"from": sender} if sender else {}), **more)
        def jobs(who=sid):
            return [j for j in self.ok(self.acct.get("/api/whatsapp-inbox"))["jobs"] if j["supervisor"] == who]
        def until(test):
            for _ in range(80):
                if test():
                    return
                time.sleep(.1)
            self.fail("Not finished: " + json.dumps(jobs() + jobs(other)))
        post = lambda who, data: who.post("/api/whatsapp-inbox/meta", json=data)
        try:
            with patch.object(fw, "client", side_effect=lambda: real(transport=httpx.MockTransport(meta))), patch.object(wa, "fetch", side_effect=fetch):
                self.assertEqual(deliver(photo("m1")), 503, "Nothing is taken before it is set up")
                self.assertEqual(post(self.acct, details).status_code, 400, "Only a Signatory")
                bad.append(1)
                self.assertIn("did not accept", post(self.sig, details).json()["detail"])
                bad.clear()
                self.assertFalse(self.ok(self.sig.get("/api/whatsapp-inbox"))["meta"]["on"], "Refused details are not kept")
                self.assertEqual(self.ok(post(self.sig, details))["status"], "PENDING")
                self.assertEqual(self.ok(post(self.sig, dict(pin="123456")))["status"], "CONNECTED")
                self.assertEqual(post(self.sig, dict(pin="12")).status_code, 400)
                box = self.ok(self.sig.get("/api/whatsapp-inbox"))
                self.assertNotIn(token, json.dumps(box)); self.assertNotIn(secret, json.dumps(box))
                self.assertNotIn("verify", self.ok(self.acct.get("/api/whatsapp-inbox"))["meta"])
                # Meta checks the address.
                ask = {"hub.mode": "subscribe", "hub.challenge": "12345", "hub.verify_token": box["meta"]["verify"]}
                self.assertEqual(provider.get("/meta", params=ask).text, "12345")
                self.assertEqual(provider.get("/privacy").status_code, 404)
                with fw.transaction() as db:
                    db.executemany("INSERT INTO fs_link_setting VALUES(?,?)", [("privacy_name", "Test & Co"), ("privacy_contact", "office@example.com")])
                page = provider.get("/privacy")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Test &amp; Co", page.text)
                self.assertIn("mailto:office@example.com", page.text)
                self.assertEqual(provider.get("/meta", params=dict(ask, **{"hub.verify_token": "wrong"})).status_code, 403)
                self.assertTrue(self.ok(self.sig.get("/api/whatsapp-inbox"))["meta"]["checked"])
                self.ok(post(self.sig, dict(replies=True)))
                # Wrong signature, another number, and odd messages.
                self.assertEqual(deliver(photo("m1"), key="cd" * 16), 403)
                self.assertEqual(deliver(photo("m1"), to="33333333333"), 200)
                self.assertEqual(jobs(), [])
                # The same delivery twice is one record, and one odd message does not stop the next.
                for _ in range(2):
                    self.assertEqual(deliver(dict(id="wamid.odd", type="image"), photo("m1", from_user_id="IN.700")), 200)
                until(lambda: jobs() and jobs()[0]["replied"])
                self.assertEqual([(j["kind"], j["state"], j["replied"]) for j in jobs()], [("qr", "Received", "Sent")])
                self.assertEqual(self.ok(phone_page.get(path + "home"))["qrs"][0]["date"], "2026-03-25")
                self.assertEqual([a[2] for a in asked if a[1].endswith("/messages")], [dict(messaging_product="whatsapp", recipient_type="individual", to="+" + number,
                    context=dict(message_id="wamid.m1"), type="text", text=dict(body=wa.reply_words("qr", "Received", "")),
                    biz_opaque_callback_data=f"reply-{jobs()[0]['id']}")])
                # Meta says later whether the reply reached the phone.
                def told(**status):
                    mark = f"reply-{jobs()[0]['id']}"
                    self.assertEqual(deliver(statuses=[dict(id="wamid.r1", biz_opaque_callback_data=mark, **status)]), 200)
                    return jobs()[0]["replied"]
                self.assertEqual(told(status="sent"), "Sent")
                self.assertEqual(told(status="delivered"), "Delivered")
                self.assertEqual(told(status="failed", errors=[dict(code=131026, title="No", error_data=dict(details="Undeliverable."))]),
                                 "Not delivered: Undeliverable. (Meta error 131026)")
                # The access token ends: the photo waits, Accounts are told, and a new token brings it in.
                bad.append(1)
                self.assertEqual(deliver(photo("m2", None, from_user_id="IN.700")), 200)
                until(lambda: self.ok(self.acct.get("/api/whatsapp-inbox"))["meta"]["problem"])
                until(lambda: jobs()[0]["state"] == "Waiting" and "Trying again" in jobs()[0]["result"])
                bad.clear()
                self.ok(post(self.sig, dict(token=token)))
                until(lambda: jobs()[0]["replied"])
                self.assertEqual((len(jobs()), jobs()[0]["state"]), (2, "Received"), "The hidden number is still the same person")
                self.assertEqual(self.ok(self.acct.get("/api/whatsapp-inbox"))["meta"]["problem"], "")
                # Someone whose number was never seen: shown to Accounts, linked, then known when the number appears.
                self.assertEqual(deliver(photo("m3", None, from_user_id=hidden), contacts=[dict(user_id=hidden, profile=dict(name="Hidden Person"))]), 200)
                self.assertIn((hidden, "Hidden Person"), [(u["phone"], u["name"]) for u in self.ok(self.acct.get("/api/whatsapp-inbox"))["unknown"]])
                self.ok(self.acct.post(f"/api/supervisor-links/interakt/{other}", json=dict(phone=hidden)))
                self.assertEqual(deliver(photo("m3", None, id="wamid.m3b", from_user_id=hidden)), 200)
                until(lambda: jobs(other) and jobs(other)[0]["replied"])
                self.assertEqual([a[2]["recipient"] for a in asked if a[1].endswith("/messages") and "recipient" in a[2]], [hidden])
                self.assertEqual(deliver(dict(id="wamid.t", timestamp="1774386600", type="text", text=dict(body="hello"), from_user_id=hidden, **{"from": "919999000062"})), 200)
                with connect() as db:
                    self.assertEqual(wa.sender(db, "919999000062"), other)
        finally:
            self.ok(post(self.sig, dict(stop=True)))
        self.assertEqual(deliver(photo("m1")), 503)

    def test_whatsapp_reply_is_one_short_message(self):
        import field_interakt as wa
        from unittest.mock import patch
        self.assertEqual(self.acct.post("/api/whatsapp-inbox/reply-key", json=dict(key="A" * 20)).status_code, 400)
        self.assertEqual(wa.send_reply("919999000073", "x"), "")
        self.ok(self.sig.post("/api/whatsapp-inbox/reply-key", json=dict(key="fixture-key-000001")))
        seen = []
        real = httpx.Client
        def client(**options):
            def reply(request):
                seen.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
                return httpx.Response(200, json=dict(result=True)) if len(seen) == 1 else httpx.Response(500)
            return real(transport=httpx.MockTransport(reply))
        with patch.object(wa.httpx, "Client", side_effect=client):
            self.assertEqual([wa.send_reply("919999000073", "Bill received."), wa.send_reply("919999000073", "Again")], ["Sent", "Not sent"])
        self.assertEqual(seen[0], (wa.REPLY_URL, "Basic fixture-key-000001",
                                   dict(countryCode="+91", phoneNumber="9999000073", type="Text", data=dict(message="Bill received."))))
        self.assertNotIn("fixture-key", json.dumps(self.ok(self.sig.get("/api/whatsapp-inbox"))))
        self.ok(self.sig.post("/api/whatsapp-inbox/reply-key", json=dict(key="")))
        self.assertFalse(self.ok(self.sig.get("/api/whatsapp-inbox"))["replies"])

    def test_whatsapp_manual_case(self):
        from unittest.mock import patch
        sid, phone, path = self.make("Import QA")
        other, other_phone, opath = self.make("Another QA")
        def send(name, raw, caption=""):
            return self.acct.post(f"/api/supervisor-links/import/{sid}",data={"caption":caption},files={"file":(name,raw)})
        with patch("supervisor_bills.read_text",return_value="Xerox\n24/03/2026\nTotal 45"):
            self.assertIn("added to draft",self.ok(send("receipt.png",self.picture(124),"Bill"))["result"])
            self.assertIn("Duplicate",self.ok(send("receipt.png",self.picture(124),"Bill"))["result"])
        self.assertEqual(self.ok(other_phone.get(opath+"home"))["bills"],[])
        with patch("supervisor_bills.read_text",return_value=""):
            self.assertIn("check in Bill photos",self.ok(send("blur.png",self.picture(125),"Bill"))["result"])
        self.assertEqual(self.ok(phone.get(path+"home"))["bills"][0]["tab"],"unclear")
        def sheet(head,row):
            w=Workbook()
            w.active.append(head)
            w.active.append(row)
            buf=io.BytesIO()
            w.save(buf)
            return buf.getvalue()
        raw=sheet(["Date","Category","Amount"],[date(2026,3,24),"Xerox",45])
        self.assertIn("ready for comparison",self.ok(send("expense.xlsx",raw))["result"])
        self.assertEqual(send("expense.xlsx",raw).status_code,400)
        wages=sheet(["Worker","ULB","Work period","Date","H","S","L","D","M"],
            ["Employee","Sample Nagar Panchayat","23/03/2026 to 29/03/2026",date(2026,3,24),5,2,0,0,0])
        self.assertIn("Wage sheet", self.ok(send("wages.xlsx",wages))["result"])
        self.assertEqual(send("wages.xlsx",wages,"Wages 01/03/2026 to 07/03/2026").status_code,400)
        self.assertEqual(len(self.ok(phone.get(path+"home"))["forms"]),2)

    def test_interakt_photo_comparison(self):
        from unittest.mock import patch
        sid, phone, path = self.make("Photo Sheet QA")
        with patch("supervisor_bills.read_text",return_value="Expense sheet\n24/03/2026 Xerox 45\n25/03/2026 Auto 40"):
            self.ok(self.acct.post(f"/api/supervisor-links/import/{sid}",
                    data=dict(caption="Expenses 21/03/2026 to 31/03/2026"),files={"file":("photo.png",self.picture(87))}))
        with connect() as db:
            b=db.execute("select id,guess from fs_bill where supervisor=?",(sid,)).fetchone()
        entries=json.loads(b["guess"])["rows"]
        self.assertEqual([x["amount"] for x in entries],["45","40"])
        url=f"/api/supervisor-submissions/photo-sheet/{b['id']}"
        self.assertEqual(self.field.post(url,json={"entries":entries}).status_code,400)
        # The supervisor chose the wrong dates: Accounts correct them, and only the photo is read again.
        april=dict(period_start="2026-04-01",period_end="2026-04-10")
        self.assertEqual(self.field.post(url+"/dates",json=april).status_code,400)
        self.assertEqual(self.acct.post(url+"/dates",json=dict(april,period_end="2026-03-01")).status_code,400)
        self.assertEqual(self.acct.post(url+"/dates",json=dict(period_start="2026-03-21",period_end="2026-03-31")).status_code,400)
        self.ok(self.acct.post(url+"/dates",json=april))
        with patch("sheet_reader.read",return_value=dict(rows=[dict(date="2026-04-02",category="Auto",amount="40",agrees=True)],notes=[])) as reader:
            seen=self.ok(self.acct.get(url))
        self.assertEqual(reader.call_args.args[1:],("2026-04-01","2026-04-10"))
        self.assertEqual((seen["start"],seen["end"],[x["date"] for x in seen["rows"]]),("2026-04-01","2026-04-10",["2026-04-02"]))
        self.ok(self.acct.post(url+"/dates",json=dict(period_start="2026-03-21",period_end="2026-03-31")))
        self.ok(self.acct.post(url,json={"entries":entries}))
        self.assertEqual(self.acct.post(url,json={"entries":entries}).status_code,400)
        self.assertEqual(self.acct.post(url+"/dates",json=april).status_code,400,"Already compared")
        with connect() as db:
            self.assertEqual(db.execute("select status from fs_upload where supervisor=?",(sid,)).fetchone()[0],"Open")

    def test_wage_sheet_from_phone(self):
        sid, phone, api = self.make("Wage Phone")
        start = dict(kind="wage", period_start="2026-03-23", period_end="2026-03-28", ulb="Sample Nagar Panchayat")
        fid = self.ok(phone.post(api + "forms", json=start))["id"]
        teams = [dict(id="a", names=["Worker K", "Worker L"], days={"2026-03-23": dict(t="30"), "2026-03-24": dict(t="2")}),
                 dict(id="b", names=["=HYPERLINK(1)"], days={"2026-03-23": dict(t="12")})]
        f = self.fill(phone, api, fid, dict(split=False, rate="16", teams=teams))
        self.assertEqual((f["state"]["key"], f["total"], f["count"]), ("received", "44", 2))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == fid)
        self.assertEqual((item["state"], item["rate"], item["total"]), ("New", "16", "44"))
        src = self.ok(self.acct.get("/api/wages/field-source", params=dict(doc=item["doc"])))
        self.assertEqual([(r["identity"], r["persons"], r["total_plates"], r["counts"]["h"]) for r in src["records"]],
                         [("Worker K & Worker L", "2", "32", None), ("=HYPERLINK(1)", "1", "12", None)])
        self.assertEqual(src["records"][0]["daily"][0]["h"], "", "Types not given stay blank, not zero")
        # Sent back, split by type, sent again.
        self.ok(self.acct.post(f"/api/supervisor-submissions/wages/{fid}/return", json=dict(reason="Give house and street plates")))
        self.ok(phone.post(f"{api}forms/{fid}/reopen"))
        teams[0]["days"] = {"2026-03-23": dict(h="20", s="10"), "2026-03-24": dict(h="2")}
        self.fill(phone, api, fid, dict(split=True, rate="16", teams=teams[:1]))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == fid)
        rec = self.ok(self.acct.get("/api/wages/field-source", params=dict(doc=item["doc"])))["records"][0]
        self.assertEqual(rec["counts"], dict(h="22", s="10", l="0", d="0", m="0"))
        self.assertNotIn("total_plates", rec)
        # The next week starts with the same teams.
        copy = self.ok(phone.post(api + "forms", json=dict(start, period_start="2026-03-30", period_end="2026-04-04", copy=True)))["id"]
        self.assertEqual(self.ok(phone.get(f"{api}forms/{copy}"))["data"]["teams"], [dict(id="a", names=["Worker K", "Worker L"], days={}, note="")])
        self.ok(phone.post(f"{api}forms/{copy}/delete"))
        # Without an earlier sheet, the names come from what the ledger has for that town.
        import field_links as fl
        from database import connect, transaction
        with transaction() as db:
            db.execute("INSERT INTO scanify_ulb(app_id,name,local_ulb,first_seen,last_seen,created,modified) VALUES('990001','Scan Town','Names Town','x','x','x','x')")
            for n, (who, gone) in enumerate([("Asha B", None), ("Balu C", None), ("Left Long Ago", "2026-01-01")]):
                db.execute("INSERT INTO scanify_employee(app_id,qr_emp_id,name,first_seen,last_seen,missing_since,created,modified) VALUES('990001',?,?,'x','x',?,'x','x')", (n, who, gone))
            db.execute("INSERT INTO beneficiary(name,employee_name,ulb,account_no) VALUES('Holder','Chitra D','Bank Town','123')")
        with connect() as db:
            self.assertEqual([t["names"] for t in fl.ledger_teams(db, " names  TOWN ")], [["Asha B"], ["Balu C"]])
            self.assertEqual(fl.ledger_teams(db, "Bank Town"), [dict(id="led-1", names=["Chitra D"])])
            self.assertEqual((fl.ledger_teams(db, "Nowhere"), fl.ledger_teams(db, "")), ([], []))
        named = dict(start, ulb="Names Town", period_start="2026-03-30", period_end="2026-04-04")
        blank = self.ok(phone.post(api + "forms", json=named))["id"]
        self.assertEqual(self.ok(phone.get(f"{api}forms/{blank}"))["data"]["teams"], [])
        self.assertEqual(self.ok(phone.post(api + "forms", json=dict(named, copy=True)))["id"], blank)  # Still blank, so the names are added.
        teams2 = self.ok(phone.get(f"{api}forms/{blank}"))["data"]["teams"]
        self.assertEqual([t["names"] for t in teams2], [["Asha B"], ["Balu C"]])
        # A name can be changed or left out; a team without plates is not sent.
        teams2 = [dict(teams2[0], names=["Asha Changed"], days={"2026-03-30": dict(t="9")}), teams2[1], dict(id="n", names=[""], days={"2026-03-31": dict(t="7")})]
        self.fill(phone, api, blank, dict(split=False, rate="", teams=teams2))
        other = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["id"] == blank)
        sent = self.ok(self.acct.get("/api/wages/field-source", params=dict(doc=other["doc"])))["records"]
        self.assertEqual([(r["identity"], r["persons"], r["total_plates"]) for r in sent], [("Asha Changed", "1", "9"), ("Team 3 (name not given)", "1", "7")])
        again = self.ok(phone.post(api + "forms", json=dict(named, period_start="2026-04-06", period_end="2026-04-11", copy=True)))["id"]
        self.assertEqual([t["names"] for t in self.ok(phone.get(f"{api}forms/{again}"))["data"]["teams"]], [["Asha Changed"], ["Balu C"]])
        self.ok(phone.post(f"{api}forms/{again}/delete"))
        # Accounts use it on a wage sheet: the supervisor can no longer change it.
        counts = dict(h=22, s=10, l=0, d=0, m=0)
        self.ok(self.acct.post("/api/wage-comparisons", json=dict(ulb="Sample Nagar Panchayat", period_from="2026-03-23", period_to="2026-03-28", wage_type="Regular wages",
            accounts_doc=self.doc, field_doc=item["doc"], lines=[dict(label="Worker K", role="Worker", basis="Per plate", field=counts, accounts=counts, rate_source="Card",
                                                                      payees=[dict(name="Worker A", rate="8", person=self.w1)])])))
        f = self.ok(phone.get(f"{api}forms/{fid}"))
        self.assertEqual((f["state"]["key"], f["can_change"]), ("checking", False))
        self.assertEqual(self.acct.post(f"/api/supervisor-submissions/wages/{fid}/return", json=dict(reason="Too late")).status_code, 400)

    def test_photos_qr_and_paper(self):
        sid, phone, api = self.make("Snap Sup")
        send = lambda: phone.post(api + "bills", files={"file": ("b.png", self.picture(33), "image/png")})
        self.assertFalse(self.ok(send())["duplicate"])
        self.assertTrue(self.ok(send())["duplicate"])
        self.assertEqual(phone.post(api + "bills", files={"file": ("b.png", b"<script>", "image/png")}).status_code, 400)
        qr = dict(date="2026-03-12", amount="250", note="Xerox shop", key="a" * 20)
        self.ok(phone.post(api + "qr", data=qr, files={"file": ("q.png", self.picture(44), "image/png")}))
        rows = [x for x in self.ok(self.acct.get("/api/qr-inbox"))["items"] if x["supervisor"] == sid]
        self.assertEqual(rows[0]["note"], "Supervisor asks for ₹250 · Xerox shop")
        paper = dict(kind="wage", period_start="2026-03-23", period_end="2026-03-28", ulb="Sample Nagar Panchayat")
        self.ok(phone.post(api + "paper", data=paper, files={"file": ("sheet.png", self.picture(55), "image/png")}))
        item = next(x for x in self.ok(self.acct.get("/api/supervisor-submissions/wages"))["items"] if x["name"] == "Snap Sup")
        self.assertEqual((item["source"], item["state"]), ("photo", "New"))
        self.ok(self.acct.post(f"/api/supervisor-submissions/wages/{item['id']}/return", json=dict(not_needed=True)))
        self.ok(phone.post(api + "paper", data=dict(paper, kind="expense"), files={"file": ("exp.png", self.picture(66), "image/png")}))
        self.assertEqual(len([f for f in self.ok(phone.get(api + "home"))["forms"]]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
