import {test,expect,type BrowserContext,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const origin='http://localhost:3192',secret='offline-fixture-only-never-a-real-secret-123456789';
async function signIn(context:BrowserContext,other=false){const name='authjs.session-token',token=await encode({secret,salt:name,token:{sub:other?'google-other':'google-fixture',email:other?'other@example.test':'invited@example.test',name:other?'Morgan':'Alex'}});await context.addCookies([{name,value:token,url:origin,httpOnly:true,sameSite:'Lax'}]);}
const reveal=(page:Page)=>page.getByRole('main',{name:/Your (print starts here|taste just moved)\./});
async function remove(page:Page,id:string){expect((await page.request.delete('/api/tastings',{headers:{origin},data:{expressionId:id}})).ok()).toBe(true);}
async function save(page:Page,id:string,family:string){
 await page.goto(`/whisky/${id}`);await page.getByRole('button',{name:/^(Write a tasting|Edit your tasting)$/}).click();
 const editor=page.getByRole('dialog',{name:/^(Write a tasting|Edit your tasting)$/});await editor.getByRole('radio',{name:'8',exact:true}).click();
 for(const phase of ['Nose','Palate','Finish']){await editor.getByRole('tab',{name:new RegExp(`^${phase}`)}).click();await editor.getByLabel('Find a flavour').fill(family);await editor.getByRole('button',{name:new RegExp(`^${family} group ·`,'i')}).click();}
 await editor.getByRole('button',{name:/^Save (tasting|changes)$/}).click();await expect(reveal(page)).toBeVisible();
}
test('first, second and edited own tasting Reveal; no other member/catalog data, no replay on reload/back',async({page,context,browser})=>{
 await signIn(context);const a='fixture-catalog-035',b='fixture-catalog-036';
 await remove(page,a);await remove(page,b);
 const other=await browser.newContext();try{
  await signIn(other,true);const c=(await(await other.request.get(origin+`/api/tastings?expression=${a}`)).json()).value;
  expect((await other.request.post(origin+'/api/tastings',{headers:{origin},data:{expressionId:a,releaseId:null,rating:10,picks:{nose:['peaty'],palate:['peaty'],finish:['peaty']},notes:'',words:{nose:'Synthetic other member words',palate:'',finish:''},ontologyVersion:c.ontologyVersion}})).ok()).toBe(true);
  await save(page,a,'Fruity');await expect(reveal(page).getByRole('heading',{level:1})).toHaveText('Your print starts here.');await expect(reveal(page)).toContainText('Early read · 1 tasting');await expect(reveal(page).getByRole('heading',{name:'What changed'})).toHaveCount(0);
  const print=reveal(page).getByRole('img');await expect(print.locator('[data-cell-family="fruity"][data-cell-phase="nose"]')).toHaveAttribute('data-count','1');await expect(print.locator('[data-cell-family="peaty"][data-cell-phase="nose"]')).toHaveAttribute('data-count','0');await expect(reveal(page)).not.toContainText('Synthetic other member words');
  await reveal(page).getByRole('button',{name:'Back to the whisky'}).click();await expect(page).toHaveURL(new RegExp(`/whisky/${a}$`));await expect(page.getByRole('region',{name:'Your tasting'})).toContainText('8.0 / 10');
  await save(page,b,'Woody');await expect(reveal(page)).toContainText('Fruity 100% → 50% of your tastings (−50 points)');await expect(reveal(page)).toContainText('Woody 0% → 50% of your tastings (+50 points)');
  await page.reload();await expect(reveal(page)).toHaveCount(0);expect((await(await page.request.get(`/api/tastings?expression=${b}`)).json()).value.own).not.toBeNull();
  await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();const edit=page.getByRole('dialog',{name:'Edit your tasting',exact:true});
  for(const phase of ['Nose','Palate','Finish']){await edit.getByRole('tab',{name:new RegExp(`^${phase}`)}).click();await edit.getByRole('button',{name:`Remove woody group from ${phase}`,exact:true}).click();await edit.getByLabel('Find a flavour').fill('Spicy');await edit.getByRole('button',{name:/^spicy group ·/}).click();}
  await edit.getByRole('button',{name:'Save changes',exact:true}).click();await expect(reveal(page)).toContainText('Woody 50% → 0% of your tastings (−50 points)');await expect(reveal(page)).toContainText('Spicy 0% → 50% of your tastings (+50 points)');await expect(reveal(page)).toContainText('Early read · 2 tastings');
  await page.keyboard.press('Escape');await expect(page).toHaveURL(new RegExp(`/whisky/${b}$`));await expect(reveal(page)).toHaveCount(0);
  await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();await page.getByRole('dialog',{name:'Edit your tasting',exact:true}).getByRole('button',{name:'Save changes',exact:true}).click();await expect(reveal(page)).toContainText('Your shape held steady.');await expect(reveal(page).locator('[data-change-family]')).toHaveCount(0);await page.keyboard.press('Escape');await expect(page.getByRole('region',{name:'Your tasting'})).toBeVisible();
  const own=(await(await page.request.get(`/api/tastings?expression=${b}`)).json()).value.own;await page.reload();expect((await(await page.request.get(`/api/tastings?expression=${b}`)).json()).value.own).toEqual(own);
  await page.goto('/search?q=Synthetic');await page.goBack();await expect(reveal(page)).toHaveCount(0);expect((await(await page.request.get(`/api/tastings?expression=${b}`)).json()).value.own).toEqual(own);
 }finally{await other.request.delete(origin+'/api/tastings',{headers:{origin},data:{expressionId:a}});await other.close();await remove(page,a);await remove(page,b);}
 const anonymous=await browser.newContext();try{const r=await anonymous.request.post(origin+'/api/tastings',{headers:{origin},data:{}});expect(r.status()).toBe(401);expect(JSON.stringify(await r.json())).not.toContain('counts');expect((await anonymous.request.get(origin+'/api/tastings?expression='+a)).status()).toBe(401);}finally{await anonymous.close();}
});
for(const [width,height] of [[360,740],[390,844],[412,844],[1280,900]])for(const theme of ['light','dark'] as const){
 test(`Reveal keyboard, counts and axe ${width} ${theme}`,async({page,context})=>{
  await signIn(context,theme==='dark');await page.setViewportSize({width,height});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});const id='fixture-catalog-034';await remove(page,id);
  await save(page,id,'Fruity');const dialog=reveal(page);await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();await expect(page.getByRole('navigation',{name:'Main navigation'}).locator('[aria-current]')).toHaveCount(0);await expect(dialog.getByRole('heading',{level:1})).toBeFocused();expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  const action=dialog.getByRole('button',{name:'Back to the whisky'}),primary=dialog.getByRole('link',{name:'Show me what’s new',exact:true}),box=await action.boundingBox(),first=await primary.boundingBox(),area=await dialog.locator('.reveal-actions').boundingBox();expect(first!.height).toBeGreaterThanOrEqual(44);expect(Math.abs(first!.width-area!.width)).toBeLessThan(1);expect(Math.abs(box!.width-area!.width)).toBeLessThan(1);expect(first!.y+first!.height).toBeLessThanOrEqual(box!.y);expect(box!.height).toBeGreaterThanOrEqual(44);expect(box!.width).toBeGreaterThanOrEqual(44);expect(await dialog.locator('.reveal-print').evaluate(el=>getComputedStyle(el).animationName)).toBe('none');
  await page.keyboard.press('Tab');await expect(primary).toBeFocused();await page.keyboard.press('Tab');await expect(action).toBeFocused();await page.keyboard.press('Enter');await expect(page.getByRole('region',{name:'Your tasting'})).toBeVisible();
  const second='fixture-catalog-033';await remove(page,second);await save(page,second,'Woody');await expect(dialog.getByRole('heading',{name:'What changed'})).toBeVisible();expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await dialog.getByRole('button',{name:'Back to the whisky'}).click();await remove(page,id);await remove(page,second);
 });
}
