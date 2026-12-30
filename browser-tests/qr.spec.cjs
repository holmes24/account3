const {test,expect}=require('./fixture.cjs');

test('QR register links a payment to an existing Xerox line',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  const sheet=await page.request.post('/api/supervisor-expenses',{data:{
    new_supervisor:{name:'QR Supervisor',pc_name:'Fixture PC',ulb:'East'},
    period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-04',description:'Copies',amounts:{Xerox:'20'}}]
  }});
  expect(sheet.ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByRole('button',{name:'Company QR',exact:true}).click();
  await page.getByLabel('Payment date').fill('2026-12-04');
  await page.getByRole('combobox',{name:'Field supervisor'}).selectOption({label:await page.locator('option').filter({hasText:'QR Supervisor'}).first().innerText()});
  await page.getByLabel('Expense head').selectOption('Xerox');
  await page.getByLabel('Amount (₹)').fill('10');
  await page.getByLabel('Expense line').selectOption({index:1});
  await page.getByRole('button',{name:'Link payment to expense'}).click();
  await expect(page.getByText('Payment recorded.',{exact:false})).toBeVisible();
  await expect(page.getByRole('cell',{name:'Copies'})).toBeVisible();
  await page.getByRole('button',{name:'Against QR advance'}).click();
  await page.getByRole('combobox',{name:'Field supervisor'}).selectOption({label:await page.locator('option').filter({hasText:'QR Supervisor'}).first().innerText()});
  await expect(page.getByRole('button',{name:'Record advance given'})).toBeEnabled();
  const {id}=await sheet.json();
  const submitted=await page.request.post('/api/supervisor-expenses/'+id+'/action',{data:{action:'Submit',bank_note:'Paid in cash'}});
  expect(submitted.ok()).toBe(true);
  await page.reload();
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByRole('button',{name:'Company QR',exact:true}).click();
  await page.getByRole('button',{name:'#'+id+' · Submitted',exact:true}).click();
  const dialog=page.getByRole('dialog');
  // A sheet under checking has one table: each expense once, with its QR.
  await expect(dialog.getByRole('table',{name:'Expense sheet by date',exact:true})).toHaveCount(0);
  const list=dialog.getByRole('table',{name:'Expense lines',exact:true});
  await expect(list.locator('tbody tr').filter({hasText:'Xerox'}).getByRole('cell',{name:/^− ₹10/})).toBeVisible();
  await expect(list.getByRole('textbox')).toHaveCount(0);
  await list.getByRole('button',{name:/^Change bill of Xerox/}).first().click();
  await expect(list.getByRole('button',{name:'Mark bill faulty'})).toBeVisible();
  // Bills are corrected in this table, and the check waits until the change is saved.
  const done=dialog.getByRole('button',{name:'Mark first check done'});
  const claimed=list.getByRole('textbox',{name:/^Xerox claimed/}).first();
  const was=await claimed.inputValue();
  await claimed.fill('1');
  await dialog.getByRole('button',{name:'Save changes'}).click();
  await expect(dialog.getByText('1 bill changed')).toBeVisible();
  await claimed.fill(was);
  await expect(dialog.getByRole('button',{name:'Save changes'})).toHaveCount(0);
  await claimed.fill(String(Number(was)+5));
  await list.getByRole('textbox',{name:/^Description, Xerox/}).first().fill('Corrected while checking');
  await expect(done).toHaveCount(0);
  await dialog.getByRole('button',{name:'Save changes'}).click();
  await expect(done).toBeEnabled();
  await expect(list.getByRole('textbox')).toHaveCount(0);
  await expect(list.getByRole('button',{name:new RegExp('^Change amount ₹'+(Number(was)+5))}).first()).toBeVisible();
  await done.click();
  await expect(list.getByText('Corrected while checking')).toBeVisible();
  // The bar says the check is saved and that someone else must do the second one.
  await expect(dialog.getByRole('textbox',{name:/^Xerox claimed/})).toHaveCount(0);
  await expect(dialog.getByText('First check done.')).toBeVisible();
  await expect(dialog.getByText(/No other login can do the second check/)).toBeVisible();
});

test('merchant inbox confirms an external payment and allocates a partial amount across weeks',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  const login=await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}});
  expect(login.ok()).toBe(true);
  const url='/api/supervisor-expenses';
  const {id}=await (await page.request.post(url,{data:{
    new_supervisor:{name:'Inbox example',pc_name:'Finance PC',ulb:'South'},
    period_start:'2026-12-01',period_end:'2026-12-10',
    lines:[{date:'2026-12-02',description:'Print shop',amounts:{Xerox:'50'}}]
  }})).json();
  const sheet=async()=> (await page.request.get(url+'/'+id)).json();
  // Other tests leave QRs of their own supervisors in this shared workspace. This test counts QRs, so clear those first.
  for(const old of (await (await page.request.get('/api/qr-inbox')).json()).items)
    expect((await page.request.post('/api/qr-inbox/'+old.id+'/dismiss',{data:{reason:'Left by another test'}})).ok()).toBe(true);
  await page.goto('/#Expenses');
  await page.getByRole('button',{name:'QR payments',exact:true}).click();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByLabel('QR to').fill('2026-02-20');
  await page.getByRole('button',{name:'Next period'}).click();
  await expect(page.getByLabel('QR from')).toHaveValue('2026-02-21');
  await expect(page.getByLabel('QR to')).toHaveValue('2026-02-28');
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('button',{name:'+ Upload QR'}).click();
  const form=page.locator('.qri-upload');
  await form.getByText('+ New supervisor').click();
  const dialog=page.getByRole('dialog');
  await dialog.locator('input').first().fill('Inline QR supervisor');
  await dialog.getByPlaceholder('Select or type a new PC').fill('Fixture PC');
  await dialog.getByRole('button',{name:'Save',exact:true}).click();
  await expect(form.locator('[name=supervisor] option:checked')).toContainText('Inline QR supervisor');
  await form.locator('[name=supervisor]').selectOption(String((await sheet()).supervisor));
  await form.locator('[name=date]').fill('2026-12-10');
  await expect(form.locator('[name=category]')).toHaveCount(0);
  const img=await page.evaluate(()=>{
    const c=document.createElement('canvas');c.width=100;c.height=100;
    c.getContext('2d').fillRect(20,20,50,50);
    return c.toDataURL().split(',')[1];
  });
  await form.locator('input[type=file]').setInputFiles({name:'example.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')});
  await form.getByRole('button',{name:'Send QR'}).click();
  await expect(page.getByText(/pending confirmation/)).toBeVisible();
  expect(Number((await sheet()).settlement.payable)).toBe(50);
  await page.getByRole('button',{name:/View QR #/}).click();
  await expect(page.getByRole('dialog').locator('img')).toBeVisible();
  await page.getByRole('dialog').getByRole('button',{name:'Close'}).click();
  await page.getByLabel(/^Paid for QR/).fill('30');
  page.once('dialog',d=>d.accept());
  await page.getByRole('button',{name:'Confirm selected (1)'}).click();
  await expect(page.getByText(/1 awaiting allocation/)).toContainText('₹30 confirmed');
  await page.getByRole('button',{name:'Confirmed 1',exact:true}).click();
  await expect(page.getByText('UTR')).toHaveCount(0);
  await expect(page.getByRole('button',{name:/Confirm selected/})).toHaveCount(0);
  await expect(page.getByText('All supervisors · 1 confirmed · ₹30')).toBeVisible();
  async function pending(date){
    const r=await page.request.post('/api/qr-inbox',{multipart:{
      date,token:'test-inline-'+date,supervisor:String((await sheet()).supervisor),
      file:{name:'blank.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')}
    }});
    expect(r.ok()).toBe(true);
    return (await r.json()).id;
  }
  const direct=await pending('2026-12-08');
  await page.getByRole('button',{name:'Supervisor expenses',exact:true}).click();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await page.getByRole('row').filter({hasText:'Inbox example'}).getByRole('button',{name:'Open sheet',exact:true}).click();
  await page.getByRole('button',{name:'Add QR',exact:true}).click();
  const pick=page.getByRole('dialog',{name:'Company QR for Xerox'});
  // Choose the QR, type the amount and press Enter. A confirmed QR can be used in part.
  await pick.locator('.qp-card',{hasText:'left of'}).click();
  await page.getByLabel(/^Amount to use from QR/).fill('20');
  await page.keyboard.press('Enter');
  await expect(pick.locator('.qp-added')).toHaveCount(1);
  await pick.getByRole('radio',{name:'Choose QR '+direct}).check();
  await page.getByLabel('Amount paid for QR '+direct).fill('abc');
  await expect(page.getByRole('button',{name:'Add QR '+direct})).toBeDisabled();
  await page.getByLabel('Amount paid for QR '+direct).fill('5');
  await page.getByRole('button',{name:'Split QR '+direct}).click();
  await page.getByLabel('UPI ID or bank for QR '+direct).fill('Test Bank');
  await page.keyboard.press('Enter');
  await expect(pick.locator('.qp-added')).toHaveCount(2);
  // Escape closes only the QR window, not the sheet behind it.
  await page.keyboard.press('Escape');
  await expect(pick).toHaveCount(0);
  await expect(page.getByLabel('Xerox company QR, line 1')).toHaveValue('25');
  expect((await sheet()).qr_inbox.pending).toBe(1);
  const saved=page.waitForResponse(r=>r.url().endsWith(url+'/'+id)&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Save expense lines'}).click();
  expect((await saved).ok()).toBe(true);
  expect(Number((await sheet()).settlement.payable)).toBe(25);
  expect((await sheet()).qr_inbox.pending).toBe(0);
  const bank=await (await page.request.get('/api/qr-inbox?search=Test%20Bank')).json();
  expect(bank.items[0].id).toBe(direct);
  const atComparison=await pending('2026-12-09');
  const result=await (await page.request.get('/api/qr-inbox?status=unlinked')).json();
  expect(result.items[0].available).toBe(1000);
  // The same supervisor's final Excel can use the remaining balance from another week.
  const xlsx=await (await page.request.get(url+'/'+id+'/xlsx')).body();
  await page.getByRole('button',{name:"Compare with supervisor's sheet"}).click();
  await page.getByLabel('Photo, PDF or Excel of the sheet').setInputFiles({name:'report.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:xlsx});
  await page.getByRole('button',{name:'Upload and compare'}).click();
  const picker=page.getByLabel('Expense for QR '+result.items[0].id);
  await expect(picker).toBeVisible();
  await picker.selectOption({index:1});
  await expect(page.getByText('Company QR selected ₹10')).toBeVisible();
  await page.getByLabel('Actual paid for QR '+atComparison).fill('7');
  await page.getByLabel('Expense for QR '+atComparison).selectOption({index:1});
  await expect(page.getByText('Company QR selected ₹17')).toBeVisible();
  await page.getByRole('button',{name:'Save final sheet'}).click();
  await expect(page.getByText('Comparison done.',{exact:false})).toBeVisible();
  expect(Number((await sheet()).settlement.payable)).toBe(8);
  expect((await sheet()).qr_inbox.pending).toBe(0);
  expect((await sheet()).qr_inbox.unallocated).toBe(0);
});

test('linking a pending QR reuses the manual company amount exactly once',async({page})=>{
  const credentials={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...credentials,name:'Test accounts'}})).ok()).toBe(true);
  const url='/api/supervisor-expenses';
  const {id}=await (await page.request.post(url,{data:{
    new_supervisor:{name:'Match existing Xerox',pc_name:'Finance PC',ulb:'North'},
    period_start:'2026-12-11',period_end:'2026-12-20',
    lines:[{date:'2026-12-16',amounts:{Xerox:'50'},details:{category_qr:{Xerox:'40'}}}]
  }})).json();
  const sheet=async()=> (await page.request.get(url+'/'+id)).json();
  const before=await sheet();
  expect(Number(before.settlement.payable)).toBe(10);
  await page.goto('/#Expenses');
  const img=await page.evaluate(()=>document.createElement('canvas').toDataURL().split(',')[1]);
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  const open=()=>page.getByRole('row').filter({hasText:'Match existing Xerox'}).getByRole('button',{name:'Open sheet',exact:true}).click();
  await open();
  const amount=page.getByLabel('Xerox company QR, line 1');
  await amount.fill('50');
  await page.getByRole('dialog').getByRole('button',{name:'Upload bill',exact:true}).click();
  await expect(page.getByText('Save expense lines before uploading a bill.')).toBeVisible();
  const {id:qr}=await (await page.request.post('/api/qr-inbox',{multipart:{
    date:'2026-12-16',token:'pending-for-existing',supervisor:String(before.supervisor),
    file:{name:'example.png',mimeType:'image/png',buffer:Buffer.from(img,'base64')}
  }})).json();
  await expect(amount).toHaveValue('50');
  await page.getByRole('button',{name:'Change QR for Xerox: ₹50, No photo'}).click();
  const pick=page.getByRole('dialog',{name:'Company QR for Xerox'});
  // No printed amount to compare, so nothing is chosen until the accountant chooses.
  await expect(pick.getByText('Choose a QR above, or upload its photo.')).toBeVisible();
  await pick.getByRole('button',{name:'Close'}).click();
  await amount.fill('40');
  await page.getByRole('button',{name:'Change QR for Xerox: ₹40, No photo'}).click();
  await pick.getByRole('radio',{name:'Choose QR '+qr}).check();
  const paid=page.getByLabel('Amount paid for QR '+qr);
  await expect(paid).toHaveValue('40');
  await paid.press('Enter');
  await expect(pick).toHaveCount(0);
  await expect(amount).toHaveValue('40');
  await expect(page.getByRole('button',{name:'Change QR for Xerox: ₹40, QR #'+qr})).toBeVisible();
  // The bar at the bottom offers the save, and Enter presses it.
  await expect(page.getByRole('button',{name:'Save now'})).toBeFocused();
  // Taking it off and adding it again never counts the typed amount twice. Full sheet has the same button and window.
  await page.getByRole('button',{name:'Full sheet'}).click();
  await page.getByRole('button',{name:'Change QR for Xerox: ₹40, QR #'+qr}).click();
  await pick.getByRole('button',{name:'Remove QR '+qr}).click();
  await expect(page.locator('.qr-chip')).toContainText('₹40 No photo');
  await pick.getByRole('radio',{name:'Choose QR '+qr}).check();
  await pick.getByRole('button',{name:'Add QR '+qr}).click();
  await expect(page.getByRole('button',{name:'Change QR for Xerox: ₹40, QR #'+qr})).toBeVisible();
  const saved=page.waitForResponse(r=>r.url().endsWith(url+'/'+id)&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Save now'}).click();
  expect((await saved).ok()).toBe(true);
  const after=await sheet();
  expect(Number(after.settlement.payable)).toBe(10);
  expect(after.lines[0].qr_recorded).toEqual({Xerox:'40'});
  expect(after.lines[0].qr_links.Xerox).toEqual([{id:qr,amount:'40'}]);
  expect(after.qr_inbox).toEqual({pending:0,unallocated:0});
  await page.reload();
  await page.getByRole('button',{name:'All dates',exact:true}).click();
  await open();
  await expect(amount).toHaveValue('40');
  // Upload a QR for an expense without leaving it: the photo is chosen and only the amount is left.
  await page.getByRole('button',{name:'Change QR for Xerox: ₹40, QR #'+qr}).click();
  await expect(pick.getByRole('radio')).toHaveCount(0);
  const other=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=40;c.height=40;c.getContext('2d').fillRect(5,5,9,9);return c.toDataURL().split(',')[1]});
  await pick.getByLabel('Upload QR photo').setInputFiles({name:'second.png',mimeType:'image/png',buffer:Buffer.from(other,'base64')});
  await expect(pick.getByRole('radio')).toBeChecked();
  await expect(pick.getByLabel(/^Amount paid for QR/)).toHaveValue('10');
  await pick.getByLabel(/^Amount paid for QR/).press('Enter');
  await expect(amount).toHaveValue('50');
});
