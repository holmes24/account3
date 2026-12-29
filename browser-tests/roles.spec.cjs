const {test,expect}=require('./fixture.cjs');

test('each login has its own home, menu and steps',async({page,browser})=>{
  const owner={login:'browser-qa',password:'local-browser-fixture'};
  const session=await (await page.request.get('/api/session')).json();
  expect((await page.request.post(session.setup?'/api/setup':'/api/login',{data:{...owner,name:'Test accounts'}})).ok()).toBe(true);
  const add=(name,role)=>page.request.post('/api/records/people',{data:{name,role,ulb:'',login:'roles-'+role.toLowerCase(),password:'local-browser-fixture'}});
  for(const [name,role] of [['Role Accounts','Accounts'],['Role Verifier','Verifier'],['Role Coordinator','PCS']])expect((await add(name,role)).ok()).toBe(true);
  const as=async role=>{const p=await (await browser.newContext({baseURL:new URL(page.url()==='about:blank'?(await page.request.get('/')).url():page.url()).origin})).newPage();
    expect((await p.request.post('/api/login',{data:{login:'roles-'+role,password:'local-browser-fixture'}})).ok()).toBe(true);await p.goto('/');return p};
  const sheet=await page.request.post('/api/supervisor-expenses',{data:{new_supervisor:{name:'Role Supervisor',pc_name:'Role Coordinator',ulb:'East'},period_start:'2026-12-01',period_end:'2026-12-10',lines:[{date:'2026-12-04',description:'Copies',amounts:{Xerox:'20'}}]}});
  expect(sheet.ok()).toBe(true);
  // The coordinator asks for an advance for their own supervisor.
  const pc=await as('pcs'),menu=p=>p.getByRole('complementary',{name:'Main navigation'});
  await expect(menu(pc).getByRole('button',{name:'Payments'})).toHaveCount(0);
  // The coordinator opens a sheet of their own supervisor while Accounts is still entering it, and can change nothing.
  await menu(pc).getByRole('button',{name:'Expenses'}).click();
  await pc.getByRole('row',{name:/Role Supervisor/}).click();
  const seen=pc.getByRole('dialog',{name:/Role Supervisor/});
  await expect(seen.getByRole('table',{name:'Expense lines'}).getByText('Copies')).toBeVisible();
  await expect(seen.getByRole('list',{name:'Steps of this sheet'}).getByText('Role Verifier')).toBeVisible();
  await expect(seen.getByText('Accounts is still entering the bills.')).toBeVisible();
  for(const name of ['Send for checking','Add another bill','Save expense lines','Delete this sheet'])await expect(seen.getByRole('button',{name})).toHaveCount(0);
  await pc.keyboard.press('Escape');
  await menu(pc).getByRole('button',{name:'Advances'}).click();
  await pc.getByRole('button',{name:'Ask for an advance'}).click();
  const ask=pc.getByRole('dialog');
  await ask.getByLabel('Field supervisor').selectOption({index:1});
  await ask.getByLabel('Amount (₹)').fill('900');
  await ask.getByLabel('What it is for').fill('Travel to site');
  await ask.getByRole('button',{name:'Send for checking'}).click();
  await expect(pc.getByRole('dialog',{name:'Advance for Role Supervisor'})).toBeVisible();
  // First check by Accounts, second check by the Verifier, who sees no payment page.
  const acct=await as('accounts');
  await acct.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await acct.getByRole('button',{name:'Mark first check done'}).click();
  await expect(acct.getByText('First check done.')).toBeVisible();
  await expect(acct.getByText('Now with Role Verifier: second check')).toBeVisible();
  // The Signatory sees who has it, with no checking buttons until the final approval.
  await page.goto('/');
  await page.evaluate(()=>{location.hash='#Advances'});
  await page.getByRole('row',{name:/Role Supervisor/}).first().click();
  const early=page.getByRole('region',{name:'What to do now'});
  await expect(early.getByText('Nothing for you to do now.')).toBeVisible();
  for(const name of [/^Mark second check done/,/^Send back/,/^Ask /])await expect(early.getByRole('button',{name})).toHaveCount(0);
  await expect(page.getByLabel('Change the amount (₹)')).toHaveCount(0);
  await early.getByLabel('More actions for this sheet').click();
  await expect(early.getByRole('button',{name:/Do the second check yourself/})).toBeVisible();
  await page.keyboard.press('Escape');
  const ver=await as('verifier');
  await expect(menu(ver).getByRole('button',{name:'Payments'})).toHaveCount(0);
  await ver.goto('/#Payments');
  await expect(ver.getByRole('heading',{name:'Your turn'})).toBeVisible();
  await ver.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await ver.getByRole('button',{name:'Mark second check done'}).click();
  // The Signatory sends it back with a reason, and the Verifier sees that reason on the home page.
  await page.goto('/');
  await page.getByRole('row',{name:/Advance · Role Supervisor/}).click();
  await page.getByRole('button',{name:'Send back to second check'}).click();
  await page.getByLabel('Reason for sending back').fill('Give 500 only');
  await page.getByRole('button',{name:'Send back',exact:true}).click();
  await ver.goto('/#Overview');await ver.reload();
  await expect(ver.getByRole('row',{name:/Advance · Role Supervisor/}).getByText(/Give 500 only/)).toBeVisible();
});
