import {test,expect,type BrowserContext,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789',origin='http://localhost:3192';
async function signIn(context:BrowserContext,other=false){const name='authjs.session-token';await context.addCookies([{name,value:await encode({secret,salt:name,token:{sub:other?'google-other':'google-fixture',email:other?'other@example.test':'invited@example.test',name:'Stale'}}),url:origin,httpOnly:true,sameSite:'Lax'}]);}
async function axe(page:Page){expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);}
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const){
 test(`Me names, states, navigation and large text ${width} ${theme}`,async({page,context})=>{
  test.setTimeout(30000);
  await signIn(context);expect((await page.request.post('/api/me',{headers:{origin},data:{displayName:'Alex'}})).ok()).toBe(true);await page.setViewportSize({width,height:width===360?740:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  await page.goto('/me');const field=page.getByLabel('Display name'),save=page.getByRole('button',{name:'Save name',exact:true});
  await expect(field).toBeEnabled();await expect(page.getByRole('heading',{name:'Good taste, Alex.'})).toBeVisible();await expect(page.getByText('invited@example.test',{exact:true})).toBeVisible();await expect(page.locator('.me-print .print-display-label')).toHaveCount(8);
  await expect(page.getByRole('link',{name:'Me',exact:true})).toHaveAttribute('aria-current','page');await expect(page.getByRole('link',{name:'For you',exact:true})).toHaveCount(0);await axe(page);
  {
   await field.fill('');await save.click();await expect(page.locator('.me-name-form').getByRole('alert')).toHaveText('Add a name friends will recognise.');await axe(page);
   await field.fill('A'.repeat(41));await save.click();await expect(page.locator('.me-name-form').getByRole('alert')).toHaveText('Use 40 characters or fewer.');await expect(page.getByText('41 / 40',{exact:true})).toBeVisible();
   for(const scale of [1.5,2]){
    await page.evaluate(scale=>{document.documentElement.style.fontSize=`${16*scale}px`;},scale);
    if(width<1024){await expect.poll(async()=>{const b=await save.boundingBox(),nav=await page.getByRole('navigation',{name:'Main navigation'}).boundingBox();return b&&nav?b.y+b.height-nav.y:Infinity;}).toBeLessThanOrEqual(-11);const b=await save.boundingBox(),nav=await page.getByRole('navigation',{name:'Main navigation'}).boundingBox();expect(b!.x).toBeGreaterThanOrEqual(0);expect(b!.x+b!.width).toBeLessThanOrEqual(width);expect(b!.height).toBeGreaterThanOrEqual(44);expect(b!.y+b!.height).toBeLessThanOrEqual(nav!.y-11);}
    await save.click();await expect(page.locator('.me-name-form').getByRole('alert')).toHaveText('Use 40 characters or fewer.');await axe(page);
   }
   await page.evaluate(()=>{document.documentElement.style.fontSize='';});await field.fill('Alex Example '.repeat(3).trim());await expect(page.getByText('38 / 40',{exact:true})).toBeVisible();
   await field.fill('Alex Notebook');let release:()=>void=()=>{};const pending=new Promise<void>(resolve=>release=resolve);
   await page.route('**/api/me',async route=>{await pending;await route.fulfill({status:503,json:{ok:false,error:'UNAVAILABLE'}});});
   await save.click();await expect(page.getByRole('button',{name:'Saving…',exact:true})).toBeDisabled();await expect(field).toBeDisabled();release();
   await expect(page.locator('.me-name-form').getByRole('alert')).toContainText('Couldn’t save your name');await expect(field).toHaveValue('Alex Notebook');await axe(page);await page.unroute('**/api/me');
   await save.click();await expect(page.getByRole('status').filter({hasText:'Name saved.'})).toBeVisible();await expect(page.getByRole('heading',{name:'Good taste, Alex Notebook.'})).toBeVisible();
   await test.step('reload persisted name',async()=>{await page.reload({waitUntil:'domcontentloaded',timeout:10000});await expect(field).toHaveValue('Alex Notebook');});await page.getByRole('link',{name:'Discover',exact:true}).focus();await page.keyboard.press('Enter');await expect(page.locator('.eyebrow')).toHaveText('Your tasting notebook · Alex Notebook');await expect(page.getByRole('button',{name:'Sign out',exact:true})).toHaveCount(0);await expect(page.getByText('invited@example.test',{exact:true})).toHaveCount(0);await page.request.post('/api/me',{headers:{origin},data:{displayName:'Alex'},timeout:10000});
  }
 });
}
test('device theme overrides system before paint, persists and follows System changes',async({page,context})=>{
 await signIn(context);await page.emulateMedia({colorScheme:'dark'});await page.goto('/me');await expect(page.getByRole('tab',{name:'System',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.locator('html')).toHaveClass(/dark/);
 await page.getByRole('tab',{name:'Light',exact:true}).click();await expect(page.locator('html')).toHaveClass(/light/);await page.reload();await expect(page.getByRole('tab',{name:'Light',exact:true})).toHaveAttribute('aria-selected','true');await expect(page.locator('html')).toHaveClass(/light/);
 const light=await page.locator('body').evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--background'));
 await page.emulateMedia({colorScheme:'light'});await page.getByRole('tab',{name:'Dark',exact:true}).click();await page.reload();await expect(page.locator('html')).toHaveClass(/dark/);expect(await page.locator('body').evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--background'))).not.toBe(light);
 // Delay all external hydration scripts. The head theme script must work before any can run.
 await page.route('**/_next/**/*.js*',async route=>{await new Promise(resolve=>setTimeout(resolve,1000));await route.continue();});
 await page.goto('/me',{waitUntil:'commit'});await expect(page.locator('body')).toBeAttached();expect(await page.locator('html').getAttribute('class')).toMatch(/dark/);await expect(page.getByRole('tab',{name:'Dark',exact:true})).toHaveAttribute('aria-selected','true');await page.waitForLoadState('load');await page.unroute('**/_next/**/*.js*');
 await page.getByRole('tab',{name:'System',exact:true}).click();await expect(page.locator('html')).toHaveClass(/light/);await page.emulateMedia({colorScheme:'dark'});await expect(page.locator('html')).toHaveClass(/dark/);await page.emulateMedia({colorScheme:'light'});await expect(page.locator('html')).toHaveClass(/light/);
 await page.reload();await expect(page.getByRole('tab',{name:'System',exact:true})).toHaveAttribute('aria-selected','true');await page.getByRole('tab',{name:'System',exact:true}).focus();await page.keyboard.press('ArrowRight');await expect(page.getByRole('tab',{name:'Light',exact:true})).toBeFocused();await axe(page);
});
test('Me write rejects unauthenticated, foreign origin, malformed, oversized and forged identities; own name is isolated',async({page,context,browser})=>{
 expect((await page.request.post('/api/me',{headers:{origin},data:{displayName:'No session'}})).status()).toBe(401);await page.goto('/me');await expect(page).toHaveURL(/\/sign-in$/);await signIn(context);
 expect((await page.request.post('/api/me',{headers:{origin:'https://other.invalid'},data:{displayName:'No CSRF'}})).status()).toBe(403);
 expect((await page.request.post('/api/me',{headers:{origin},data:{displayName:'x'.repeat(40000)}})).status()).toBe(413);
 expect((await page.request.post('/api/me',{headers:{origin,'Content-Type':'application/json'},data:'{broken'})).status()).toBe(400);
 for(const data of [{displayName:''},{displayName:'x'.repeat(41)},{displayName:'a@example.test'},{displayName:'Alex\u202e'},{displayName:'Forged',googleId:'google-other'}])expect((await page.request.post('/api/me',{headers:{origin},data})).status()).toBe(400);
 const other=await browser.newContext();try{await signIn(other,true);const p=await other.newPage();await p.goto(origin+'/me');await expect(p.getByLabel('Display name')).toHaveValue('Morgan');await expect(p.getByText('invited@example.test',{exact:true})).toHaveCount(0);await expect(p.getByText('other@example.test',{exact:true})).toBeVisible();}finally{await other.close();}
});
test('Me sign out clears the session and all tasting drafts but keeps device theme',async({page,context})=>{
 await signIn(context);await page.goto('/me');await expect(page.getByLabel('Display name')).toBeEnabled();
 await page.getByRole('tab',{name:'Dark',exact:true}).click();await page.evaluate(()=>{localStorage.setItem('drammerly:tasting:v1:synthetic','synthetic draft');localStorage.setItem('unrelated','keep');});
 await page.getByRole('button',{name:'Sign out',exact:true}).click();await expect(page).toHaveURL(/\/sign-in$/);expect(await(await page.request.get('/api/auth/session')).json()).toBeNull();
 expect(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('drammerly:tasting:')))).toEqual([]);expect(await page.evaluate(()=>localStorage.getItem('drammerly:device-theme'))).toBe('dark');expect(await page.evaluate(()=>localStorage.getItem('unrelated'))).toBe('keep');
});
