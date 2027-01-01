const {test,expect}=require('./fixture.cjs');

test('each login has its own home, menu and steps',async({page,browser})=>{
  const owner={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...owner,name:'Test accounts'}})).ok()).toBe(true);
  const add=(name,role)=>page.request.post('/api/records/people',{data:{name,role,ulb:'',login:'roles-'+role.toLowerCase(),password:'local-browser-fixture'}});
  for(const [name,role] of [['Role Accounts','Accounts'],['Role Verifier','Verifier'],['Role Coordinator','PCS']])expect((await add(name,role)).ok()).toBe(true);
  const as=async role=>{const p=await (await browser.newContext({baseURL:new URL(page.url()==='about:blank'?(await page.request.get('/')).url():page.url()).origin})).newPage();
    expect((await p.request.post('/api/login',{data:{login:'roles-'+role,password:'local-browser-fixture'}})).ok()).toBe(true);await p.goto('/');return p};
  const maker=await as('accounts');
  const sheet=await maker.request.post('/api/supervisor-expenses',{data:{new_supervisor:{name:'Role Supervisor',pc_name:'Role Coordinator',ulb:'East'},period_start:'2026-12-01',period_end:'2026-12-10',lines:[{date:'2026-12-04',description:'Copies',amounts:{Xerox:'20'}}]}});
  expect(sheet.ok()).toBe(true);
  // The coordinator asks for an advance for their own supervisor.
  const pc=await as('pcs'),menu=p=>p.getByRole('complementary',{name:'Main navigation'});
  await expect(menu(pc).getByRole('button',{name:'Payments'})).toHaveCount(0);
  // The coordinator opens a sheet of their own supervisor while Accounts is still entering it, and can change nothing.
  await menu(pc).getByRole('button',{name:'Expenses'}).click();
  await pc.getByRole('row',{name:/Role Supervisor/}).click();
  const seen=pc.getByRole('dialog',{name:/Role Supervisor/});
  await expect(seen.getByRole('table',{name:'Expense lines'}).getByText('Copies')).toBeVisible();
  await expect(seen.getByRole('list',{name:'Steps of this sheet'}).getByText('Role Verifier',{exact:true})).toBeVisible();
  await expect(seen.getByText('Accounts is still entering the bills.')).toBeVisible();
  for(const name of ['Send for checking','Add another bill','Save expense lines','Delete this sheet'])await expect(seen.getByRole('button',{name})).toHaveCount(0);
  await pc.keyboard.press('Escape');
  await menu(pc).getByRole('button',{name:'Advances'}).click();
  await pc.getByRole('button',{name:'New advance form'}).click();
  const ask=pc.getByRole('dialog');
  await ask.getByLabel('Name of field supervisor').selectOption({index:1});
  await ask.getByLabel('Period to').fill(await ask.getByLabel('Period from').inputValue());
  await ask.getByLabel('Item 1').fill('Local travel');
  await ask.getByLabel('Value 1').fill('900');
  await ask.getByRole('button',{name:'Send ₹900 for checking'}).click();
  await expect(pc.getByRole('dialog',{name:'Advance for Role Supervisor'})).toBeVisible();
  // First check by Accounts, second check by the accountant (Verifier), who has every page the junior team has.
  const acct=await as('accounts');
  await acct.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await acct.getByRole('button',{name:'Mark first check done'}).click();
  await expect(acct.getByText('First check done.')).toBeVisible();
  await expect(acct.getByText('Now with Role Verifier: second check')).toBeVisible();
  // The final approver has only two lists: nothing that is still being checked, and no bill, bank or payment page.
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'To approve'})).toBeVisible();
  expect((await menu(page).getByRole('navigation').getByRole('button').allInnerTexts()).map(t=>t.split('\n')[0])).toEqual(['To approve','Approved','Expenses','Wages','Fooding','Advances','Help']);
  await expect(page.getByText('Role Supervisor')).toHaveCount(0);
  for(const list of ['Expenses','Wages','Fooding','Advances']){await menu(page).getByRole('button',{name:list}).click();await expect(page.getByRole('heading',{name:list})).toBeVisible();await expect(page.getByText('No sheets here yet.')).toBeVisible();await expect(page.getByRole('button',{name:'Download Excel'})).toBeDisabled()}
  await page.evaluate(()=>{location.hash='#Payments'});await expect(page.getByRole('heading',{name:'To approve'})).toBeVisible();
  const ver=await as('verifier');
  for(const name of ['Expenses','Wages','Fooding','Advances','Approvals','Payments','Reports'])await expect(menu(ver).getByRole('button',{name})).toBeVisible();
  await ver.goto('/#Expenses');
  for(const name of ['Bill photos','QR payments','Pay supervisors'])await expect(ver.getByRole('button',{name:new RegExp('^'+name)}).first()).toBeVisible();
  await expect(ver.getByRole('button',{name:'Enter bill'})).toBeVisible();
  await ver.goto('/#Overview');
  await expect(ver.getByRole('heading',{name:'Your turn'})).toBeVisible();
  await ver.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await ver.getByRole('button',{name:'Mark second check done'}).click();
  // The project manager sends it back with a reason, and the accountant sees that reason on the home page.
  await page.goto('/');
  await page.getByRole('row',{name:/Role Supervisor/}).click();
  await expect(page.getByRole('heading',{name:'Role Supervisor'})).toBeVisible();
  await page.getByRole('button',{name:'Send back',exact:true}).click();
  await page.getByLabel('What must be corrected?').fill('Give 500 only');
  await page.getByRole('button',{name:'Send back',exact:true}).click();
  await ver.goto('/#Overview');await ver.reload();
  await expect(ver.getByRole('row',{name:/Advance · Role Supervisor/}).getByText(/Give 500 only/)).toBeVisible();
  // After the correction it comes back, is approved in one press, and is kept under Approved.
  await ver.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await ver.getByRole('button',{name:'Mark second check done'}).click();
  await expect(ver.getByText('Second check done.')).toBeVisible();
  await page.goto('/');
  await page.getByRole('row',{name:/Role Supervisor/}).click();
  await page.getByRole('button',{name:'Approve ₹900'}).click();
  await expect(page.getByText('Approved: ₹900. Accounts has it now.')).toBeVisible();
  await menu(page).getByRole('button',{name:'Approved'}).click();
  await expect(page.getByRole('row',{name:/Role Supervisor/}).getByText('Not paid yet')).toBeVisible();
});
