# FieldLedger user guide (Accounts workbench)

Dates show as DD/MM/YYYY and amounts in ₹.

## Who opens what

| Login | Works on | Does not see |
|---|---|---|
| Junior accounts | Bills, QR payments, wage sheets, fooding list, **first check**, bank details, payments, reports | The second check and the final approval |
| Accountant | **Second check**, with full access: every draft, bill, QR payment, bank account, payment and report. Can correct a sheet already during the first check | The final approval button |
| Coordinator (PC) | **Third**, for expense sheets that have a coordinator. Own team: expense sheets, wage sheets, fooding, advances | Other teams, bank details, payments |
| Project manager | **Final approval**: **To approve** and **Approved**, and the lists **Expenses**, **Wages**, **Fooding** and **Advances** with filters, the full sheet, Excel and print (without bank accounts) | Drafts, sheets being checked, bills, QR, bank details, payments, reports |

The project manager gives out logins under their own name at the bottom of the menu, **Logins and settings**.

## 1. Set up Scanify (project manager)

1. **More → Scanify connection.** Paste the bearer token and select **Save token** (or have IT set `SCANIFY_TOKEN`).
2. Check the endpoints. Leave **house url** empty until the provider confirms it.
3. Select **Test connection**. The status becomes *Connected* only if the test succeeds.
4. Select **Synchronize ULB list**. In the ULB master, tick the ULBs you work with and enter your local ULB name.
5. Select **Synchronize employees (relevant ULBs)**.

## 2. Map categories and identities

- **Scanify plate totals.** H combines house and house master plates, S combines street and street master plates, L combines liquid and liquid master plates, and D uses dump plates. The separate payable M count is zero because the master plates are included in H/S/L. Raw counts remain available in the Excel export.
- **Scanify counts → Employees & identities.** Link each Scanify ID to the FieldLedger person who actually did the work (Self, Works under this ID, or Shared team). Duplicate names are flagged; check the ID, not the name. Confirming a new mapping closes the previous one from the effective date.

## 3. Fetch counts

**Scanify counts → Fetch.** Choose the ULB, period and employee (or all), then **Fetch**. The job runs in the background; you can leave the page. If the API is unavailable, use **Excel import** with the Scanify export instead. Each result is a snapshot under **Snapshots**. Use **Use selected snapshot for wage comparison** to start a comparison from it.

## 4. Wage comparison

1. **Wages → Wage sheets → New comparison.** Pick the ULB, exact period, wage type and the Scanify snapshot (or Accounts workbook).
2. Enter each worker or shared team, the supervisor counts per category, the Accounts rate and payees. For a shared team, every payee is shown separately; each is rounded half-up to the rupee.
3. The table shows Field, Accounts and Accepted (lower) counts per category, differences highlighted, and unique plates counted once.
4. Clear all **blocking issues**, choose the **bank account** of every worker, then **Send for checking**. **Use last time’s accounts** fills the account each worker had on their last sheet; check the names. If a worker has none, press **Send without it** and write why. The snapshot is locked.
5. Junior accounts marks the first check, the accountant marks the second check, then the project manager **Approves**. Wage sheets do not wait for the coordinator; ask them a question on the sheet when something is unclear. Return, Reject and Revise need a note.
6. Download **Excel** or **PDF**. Optionally **Create wage claims** for linked payees. Approval is not payment: record the transfer under **Payments**.

## 5. Expenses

- **More → Expense limits.** Select **Load reference policies** to load the SOP rates as *Pending*. The project manager confirms each with an effective date. Only confirmed policies are used.
- On an expense claim, **Verify against expense policies** shows eligible amounts per line, manual-review flags (car without authorization, auto over 23.50 km, native-place water/fooding) and duplicate bills. **Propose deductions** creates *Proposed* deductions only; the project manager decides them.
- **Uploaded files → open a file.** Correct extracted fields, then **Verify**. Every correction is kept with its before and after values. Verified records are locked unless reopened.

## 6. Weekly fooding

**Fooding → Weekly list** keeps the whole team's fooding advance for one week, Monday to Sunday.

1. **Fooding staff** holds the list of people: name, ULB, coordinator, breakfast, lunch and dinner rates, and bank account. A person is entered once.
2. Press **Prepare this week** to put everyone on the week, or **Upload fooding list (Excel)** to use the office's present format. The upload shows every row first and saves nothing until you press **Save … people as draft**. It works out days × rate itself, skips people with no days, keeps the hold, and warns when the rates and the remark do not match.
3. Tick people and press **Send to coordinator**. The coordinator signs in, sees only their own people, and approves or holds each one. A hold needs a reason. Accounts get a notice.
4. The project manager ticks the people the coordinator approved and presses **Approve for payment**. Holding or cancelling one person never stops the others.
5. **Excel list to sign** prints the list for signature. **Bank payment sheet** gives the bank file with one narration for each person.
6. After paying at the bank, tick the people, press **Record payment**. No UTR is needed. FieldLedger never sends money. A payment written by mistake can be cancelled with a reason and stays in the history.
7. If someone was on leave in a week already approved, press **Leave** on that week. The amount comes off that person's next list by itself.

**One-person roster** is the older way, one roster for each person.

## 7. Advances

**Advance requests** is the office's Bank Advance Request Form. Press **New advance form**: supervisor, date, location, period, and the items with their approximate value. The total and the last advance are filled in for you. A form sent on WhatsApp or the supervisor link, as a photo or a PDF, sideways or not, waits at the top of this page. Open it: the date, period, items and values that could be read are filled in beside the photo. Check every box; what was not clear is left empty to type. An amount is filled only when the rows add up to the total on the form. First check, second check, final approval and payment are meant to finish on the same day; a form that is not finished shows **Late by 1 day** in red. A checker or the final approver can lower the amount with a reason.

**QR advances** is for a shop's QR that must be paid at once. It needs no checks.

1. The supervisor sends the QR and calls.
2. Press **Give a QR advance** and choose the supervisor. Their unpaid QRs are listed, with the ones sent that day first.
3. Agree the amount with the coordinator on the call and tick the box.
4. If you give a different amount than they asked for (asked ₹50, giving ₹30), a small window shows the difference and asks why.
5. Pay in your payment app, then press **Record ₹30 given**.

The amount is taken off the supervisor's expense sheet once, as an advance. The same QR cannot also be used as a company payment. Cancelling the advance puts the QR back in the list.

**Advances.** Expenses are due 7 days after the actual issue date. Overdue advances are listed for follow-up. Salary is never deducted automatically.

## 8. Payments and reconciliation

**Payments** records actual transfers. **Match payments** shows unallocated, partially and fully allocated payments and outstanding payables. A payment cannot be allocated beyond its amount or the claim balance. Employee-paid QR evidence never counts as a company payment.

## 9. Reports and audit

**Reports → Reports to download** has 15 reports with ULB, employee, coordinator, date and status filters, exported as Excel or PDF. **Who did what** lists every important action. The **Auditor** role can read registers, reports and the audit log and can record allocations, attach evidence and review individual expense lines under **Expenses → Expense audit**. The project manager decides proposed deductions.

## Supervisor sheets at the end of the cycle

Both ways end in the same comparison. Nothing changes in your record until you press **Save final sheet**.

- **Dates of a sheet photo.** When a supervisor sends a photo of a sheet on the link, the dates written on it are read and chosen, and they check them. If the dates are not clear, nothing is chosen and they press the right dates, or **Other dates** for an older sheet. Accounts can still correct the dates under **Check this sheet**.
- **On the link.** When the supervisor opens their expense sheet, the expenses Accounts already have for those dates are filled in. They correct them, add what is missing and send it. **Expenses → Supervisors → Supervisor links → Copy expense sheet** copies a link that opens that sheet directly.
- **On paper.** Press **Upload hand-filled sheet** (or the supervisor sends **Paper sheet** from the link), then **Check this sheet**. The photo and the lines read from it are shown side by side with your record. Handwriting is often misread, so check every line with the photo and type the ones that could not be read. Then press **Compare with our record**.

When a sheet has lines to check, they are listed in the yellow box at the top of the sheet with the reason, for example petrol claimed for more km than Tracko shows. Nothing is cut by itself.

## Demo with made-up names

Double-click **Start demo.cmd** and open http://localhost:8785. Logins are in `outputs\Demo files\Demo logins.txt`. **Reset demo.cmd** makes the demo data again with dates around today. The demo never opens your real data, and every page shows a yellow **Demo data** label.

To show FieldLedger to others, double-click **Start presentation demo.cmd**. It makes fresh made-up data each time, opens http://localhost:8788 and the logins, and leaves the other demo alone. Files to upload are in `outputs\Presentation demo files`. To start over, close the black window and double-click again.

## Supervisor links (sheets, bills and QRs from the phone)

1. **Expenses → Supervisors → Supervisor links → Make link**, then **Copy link** and send it to that supervisor only. No login is needed: the link is the key. **Make new link** stops the old one at once.
2. The first opening asks **हिंदी** or **English**. Then there are four picture buttons: **Bill**, **Shop QR**, **Wage sheet** and **Expense sheet**. Pressing one opens the camera; they check the photo and press **Send**. A speaker button reads each choice aloud on phones that have a voice. If the internet drops, the photo stays on the screen to send again.
   Under **Or fill it here**, **Wage sheet** and **Expense sheet** open a simple list. **By day**: choose the day and type the amount or plates beside each expense or team. **By expense** or **By team**: choose one and type beside each day. The camera beside an amount adds its bill. It saves while typing; **Check and send** sends it. A new wage sheet comes with worker names filled in: from the supervisor's last sheet for that town, or else from the town's last five wage sheets, its Scanify workers, or bank details. The supervisor can change any name or leave it blank; Accounts then see **Team 3 (name not given)**. Teams without plates are not sent.
   **All options** opens the full pages, where the supervisor can fill an **Expense sheet** or **Wage sheet**, send **bill photos**, a **payment QR**, or a photo/Excel of a **paper sheet**. Typing is saved as they go. They see whether each sheet is with Accounts, approved or paid.
3. An expense sheet arrives under **Expenses → Uploaded supervisor sheets**. Compare and decide as usual; its bill photos go onto the saved lines. A wage sheet arrives under **Wages → Wage sheets from supervisors**: press **Start wage sheet**. QRs arrive in **QR payments**.
4. **Send back to supervisor** returns a sheet with your reason. The supervisor can change a sheet only until Accounts start on it.
5. The links open only on this computer until **Start supervisor links.cmd** is run. That window gives phones outside an address for the supervisor pages only; Accounts pages stay private. This computer must stay on.
