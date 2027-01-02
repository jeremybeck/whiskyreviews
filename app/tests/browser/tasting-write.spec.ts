import {test,expect,type Page,type BrowserContext} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789';
test('header Edit remains on screen and clickable with large text at 360',async({page,context})=>{
 await signIn(context);await page.setViewportSize({width:360,height:740});const id='fixture-catalog-044',origin='http://localhost:3192';
 const c=(await(await page.request.get(`/api/tastings?expression=${id}`)).json()).value;
 expect((await page.request.post('/api/tastings',{headers:{origin},data:{expressionId:id,releaseId:null,rating:10,picks:{nose:[],palate:[],finish:[]},notes:'',words:{nose:'',palate:'',finish:''},ontologyVersion:c.ontologyVersion}})).ok()).toBe(true);
 try{await page.goto(`/whisky/${id}`);const row=page.locator('[data-whisky-tasting-action]'),edit=row.getByRole('button',{name:'Edit your tasting',exact:true});
  await expect(page.locator('.shelf-controls').getByRole('button',{name:/Favorite|Saved/})).toBeEnabled();
  const base=await row.evaluate(el=>parseFloat(getComputedStyle(el).fontSize));
  for(const scale of [1.5,2]){
   // Scale the actual row font: its px-based default is unaffected by root-font changes.
   await row.evaluate((el,size)=>{el.style.fontSize=`${size}px`;},base*scale);
   const box=await edit.boundingBox();expect(box!.x).toBeGreaterThanOrEqual(0);expect(box!.x+box!.width).toBeLessThanOrEqual(360);expect(box!.height).toBeGreaterThanOrEqual(44);
   await axe(page);await edit.click();const dialog=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await expect(dialog).toBeVisible();await expect(dialog.getByText('Synthetic Reserve 44',{exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close edit your tasting',exact:true}).click();
  }
 }finally{await page.request.delete('/api/tastings',{headers:{origin},data:{expressionId:id}});}
});
async function signIn(context:BrowserContext,other=false){const name='authjs.session-token',token=await encode({secret,salt:name,token:{sub:other?'google-other':'google-fixture',email:other?'other@example.test':'invited@example.test',name:other?'Morgan':'Alex'}});await context.addCookies([{name,value:token,url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);}
async function dismissReveal(page:Page){const reveal=page.getByRole('main',{name:/Your (print starts here|taste just moved)\./});await expect(reveal).toBeVisible();await reveal.getByRole('button',{name:'Back to the whisky',exact:true}).click();}
async function axe(page:Page){expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);}
async function headerLink(page:Page,width:number,rating?:string){
 const header=page.locator('.whisky-hero'),row=header.locator('[data-whisky-tasting-action]'),button=row.getByRole('button',{name:rating?'Edit your tasting':'Write a tasting',exact:true});
 await expect(row).toHaveText(rating?`Your rating: ${rating} / 10 ·Edit your tasting`:'Write a tasting');await expect(button).toBeEnabled();
 await expect(header.locator('.action-button')).toHaveCount(0);await expect(page.locator('[data-page-action-anchor],[data-page-action-pinned],.tasting-action-pinned')).toHaveCount(0);
 expect(await row.evaluate(el=>el.previousElementSibling?.tagName==='H1'&&el.nextElementSibling?.id==='whisky-fingerprint')).toBe(true);
 expect(await row.evaluate(el=>getComputedStyle(el).position)).toBe('static');expect(await button.evaluate(el=>getComputedStyle(el).position)).toBe('static');
 const box=await button.boundingBox(),title=await header.getByRole('heading',{level:1}).boundingBox(),print=await header.locator('.hero-print').boundingBox();expect(box!.height).toBeGreaterThanOrEqual(44);expect(box!.width).toBeGreaterThanOrEqual(44);expect(title!.y+title!.height).toBeLessThanOrEqual(box!.y);expect(box!.y+box!.height).toBeLessThanOrEqual(print!.y);
 const line=await row.boundingBox(),hero=await header.boundingBox();expect(Math.abs(line!.x+line!.width/2-hero!.x-hero!.width/2)).toBeLessThan(1);
 if(rating){const prefix=await row.locator('span').boundingBox();expect(Math.abs(prefix!.y+prefix!.height/2-box!.y-box!.height/2)).toBeLessThan(1);await expect(row.locator('span')).not.toHaveAttribute('role','link');}
 if(width<1024){expect(box!.y).toBeGreaterThanOrEqual(0);expect(box!.y+box!.height).toBeLessThanOrEqual((await page.getByRole('navigation',{name:'Main navigation'}).boundingBox())!.y);}
 for(const y of [100,400,10000,0]){await page.evaluate(y=>window.scrollTo(0,y),y);expect(await row.evaluate(el=>getComputedStyle(el).position)).toBe('static');const link=await button.boundingBox(),nav=await page.getByRole('navigation',{name:'Main navigation'}).boundingBox();if(link!.y+link!.height>0&&link!.y<page.viewportSize()!.height&&nav!.y+nav!.height>0)expect(link!.y+link!.height<=nav!.y||link!.y>=nav!.y+nav!.height).toBe(true);}
 for(const control of await header.locator('.shelf-controls>div>button').all()){await expect(control).toBeEnabled();await control.evaluate(el=>el.scrollIntoView({block:'center'}));expect(await control.evaluate(el=>{const b=el.getBoundingClientRect();return el.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));})).toBe(true);}
 await page.evaluate(()=>window.scrollTo(0,0));return button;
}
for(const [width,height] of [[360,740],[390,844],[412,844],[1280,900]])for(const theme of ['light','dark'] as const){
 test(`write tasting ${width} ${theme}: header, save, edit and confirmed delete`,async({page,context})=>{
  await signIn(context);await page.setViewportSize({width,height});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  await page.goto('/whisky/fixture-expression-a');
  const action=await headerLink(page,width);
  const reddit=await page.getByRole('group',{name:'Whisky rating'}).textContent();
  await action.focus();await page.keyboard.press('Enter');const editor=page.getByRole('dialog',{name:'Write a tasting',exact:true});await expect(editor).toBeVisible();
  await editor.getByLabel('Which release?').selectOption('fixture-release-a');
  await editor.getByRole('radio',{name:'8',exact:true}).click();await editor.getByRole('button',{name:'+ half a point',exact:true}).click();
  await editor.getByLabel('Find a flavour').fill('Smoke');await editor.getByRole('button',{name:/^Smoke ·/}).click();
  await editor.getByLabel('Nose, in your words').fill('Synthetic nose words');
  await editor.getByRole('tab',{name:/Palate/}).click();await editor.getByLabel('Find a flavour').fill('Smoky');await editor.getByRole('button',{name:/^Smoky and burnt ·/}).click();await editor.getByLabel('Palate, in your words').fill('Synthetic palate words');
  await editor.getByRole('tab',{name:/Finish/}).click();await editor.getByLabel('Finish, in your words').fill('Synthetic finish words');
  await expect(editor.getByText('Friends can see your rating, flavours and words, as Alex.')).toBeVisible();await axe(page);
  await editor.getByRole('button',{name:'Save tasting',exact:true}).click();await expect(editor).toHaveCount(0);await dismissReveal(page);
  const edit=await headerLink(page,width,'8.5');
  await expect(page.getByRole('region',{name:'Your tasting'})).toContainText('8.5 / 10');await expect(page.getByRole('region',{name:'Your tasting'})).toContainText('Synthetic palate words');
  await expect(page.getByRole('group',{name:'Whisky rating'})).toHaveText(reddit!);await axe(page);
  await edit.click();const editing=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await expect(editing).toBeVisible();
  await editing.getByRole('radio',{name:'9',exact:true}).click();await expect(editing.locator('.tasting-rating-value')).toHaveText('9.5 /10');await editing.getByRole('button',{name:'Save changes',exact:true}).click();await dismissReveal(page);
  await expect(page.locator('[data-whisky-tasting-action]')).toHaveText('Your rating: 9.5 / 10 ·Edit your tasting');await expect(page.getByRole('region',{name:'Your tasting'})).toContainText('9.5 / 10');expect((await(await page.request.get('/api/tastings?expression=fixture-expression-a')).json()).value.own.rating).toBe(9.5);
  await edit.click();await editing.getByRole('button',{name:'Delete this tasting',exact:true}).click();
  const confirm=page.getByRole('dialog',{name:'Delete your tasting of Synthetic Oak?',exact:true});await expect(confirm).toBeVisible();await expect(confirm.getByRole('button',{name:'Keep it',exact:true})).toBeFocused();
  await expect(confirm).toContainText('Your fingerprint will update.');expect(await confirm.evaluate(el=>getComputedStyle(el,'::backdrop').backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');await axe(page);
  await confirm.getByRole('button',{name:'Keep it',exact:true}).click();await expect(confirm).not.toBeVisible();await editing.getByRole('button',{name:'Delete this tasting',exact:true}).click();
  const deleted=page.waitForResponse(r=>r.url().endsWith('/api/tastings')&&r.request().method()==='DELETE');await confirm.getByRole('button',{name:'Delete',exact:true}).click();expect((await deleted).ok()).toBe(true);expect((await(await page.request.get('/api/tastings?expression=fixture-expression-a')).json()).value.own).toBeNull();await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toBeVisible();await expect(page.getByRole('region',{name:'Your tasting'})).toHaveCount(0);await axe(page);
 });
}
for(const [width,height] of [[360,740],[390,844],[412,844],[1280,900]])for(const theme of ['light','dark'] as const){
test(`bar chooser ${width} ${theme}, no-match, keyboard picker, six-pick cap and failed-save draft survives reload`,async({page,context})=>{
 await signIn(context);await page.setViewportSize({width,height});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});const cleared=await page.request.delete('/api/tastings',{headers:{origin:'http://localhost:3192'},data:{expressionId:'fixture-catalog-000'}});expect(cleared.ok()).toBe(true);await page.goto('/');await page.getByRole('button',{name:'Taste',exact:true}).click();
 const chooser=page.getByRole('dialog',{name:'Which whisky?',exact:true});await expect(chooser).toBeVisible();
 await chooser.getByLabel('Search whisky or distillery').fill('qqqqqqnomatch');await expect(chooser.getByRole('status')).toContainText('No whisky called');await axe(page);
 await chooser.getByLabel('Search whisky or distillery').fill('Synthetic Oak');await chooser.getByRole('button',{name:/Synthetic Oak 16/}).click();
 const editor=page.getByRole('dialog',{name:'Write a tasting',exact:true});await expect(editor).toBeVisible();
 await editor.getByRole('radio',{name:'1',exact:true}).focus();await page.keyboard.press('End');await expect(editor.getByRole('radio',{name:'10',exact:true})).toHaveAttribute('aria-checked','true');await expect(editor.getByRole('button',{name:'+ half a point',exact:true})).toBeDisabled();
 const nose=editor.getByRole('tab',{name:'Nose 0',exact:true});await nose.focus();await page.keyboard.press('ArrowRight');await expect(editor.getByRole('tab',{name:'Palate 0',exact:true})).toHaveAttribute('aria-selected','true');
 await editor.getByRole('tab',{name:'Nose 0',exact:true}).click();await editor.getByLabel('Find a flavour').fill('Synthetic fruity');
 const results=editor.getByRole('button',{name:/^Synthetic fruity/});for(let i=0;i<6;i++)await results.nth(i).click();
 await expect(editor.getByRole('status')).toContainText('6 of 6 picked');await expect(results.nth(6)).toBeDisabled();
 await editor.getByLabel('Nose, in your words').fill('Synthetic draft kept across reload');await editor.getByRole('tab',{name:/Finish/}).click();await editor.getByLabel('Find a flavour').fill('Something else');await editor.getByRole('button',{name:/^Something else, not sure what/}).click();
 await page.route('**/api/tastings',route=>route.request().method()==='POST'?route.abort():route.continue());await editor.getByRole('button',{name:'Save tasting',exact:true}).click();await expect(editor.getByRole('alert')).toContainText('Your draft is kept on this device.');await axe(page);
 await page.reload();await page.getByRole('button',{name:'Taste',exact:true}).click();await chooser.getByLabel('Search whisky or distillery').fill('Synthetic Oak');await page.getByRole('button',{name:/Synthetic Oak 16/}).click();
 await expect(editor.getByLabel('Nose, in your words')).toHaveValue('Synthetic draft kept across reload');await expect(editor.getByRole('radio',{name:'10',exact:true})).toHaveAttribute('aria-checked','true');
 await page.unroute('**/api/tastings');await editor.getByRole('button',{name:'Save tasting',exact:true}).click();await dismissReveal(page);await expect(page.getByRole('button',{name:'Edit your tasting',exact:true})).toBeVisible();const saved=page.getByRole('region',{name:'Your tasting'});await expect(saved).toContainText('Synthetic fruity 0');await expect(saved).toContainText('Something else, not sure what');await expect(saved).not.toContainText('Unavailable flavour');
 await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();const editing=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await editing.getByRole('button',{name:'Delete this tasting',exact:true}).click();await page.getByRole('button',{name:'Delete',exact:true}).click();await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toBeVisible();
});
}
test('HTTP writes require auth/origin and never expose another member tasting; duplicate save updates',async({page,context,browser})=>{
 await signIn(context);await page.goto('/');const own=await page.request.get('/api/tastings?expression=fixture-expression-a');expect(own.ok()).toBe(true);const c=(await own.json()).value;
 const payload={expressionId:c.expressionId,releaseId:null,rating:7.5,picks:{nose:[],palate:[],finish:[]},notes:'',words:{nose:'Synthetic isolated note',palate:'',finish:''},ontologyVersion:c.ontologyVersion};
 const post=()=>page.request.post('/api/tastings',{headers:{origin:'http://localhost:3192'},data:payload});
 const a=await(await post()).json(),b=await(await post()).json();expect(a.value.id).toBe(b.value.id);
 const cross=await page.request.post('/api/tastings',{headers:{origin:'https://external.invalid'},data:payload});expect(cross.status()).toBe(403);
 const anonymous=await browser.newContext();try{const response=await anonymous.request.post('http://localhost:3192/api/tastings',{headers:{origin:'http://localhost:3192'},data:payload});expect(response.status()).toBe(401);}finally{await anonymous.close();}
 const other=await browser.newContext();try{await signIn(other,true);const response=await other.request.get('http://localhost:3192/api/tastings?expression=fixture-expression-a');expect((await response.json()).value.own).toBeNull();const forged=await other.request.post('http://localhost:3192/api/tastings',{headers:{origin:'http://localhost:3192'},data:{...payload,member_google_id:'google-fixture'}});expect(forged.status()).toBe(400);
 await other.request.delete('http://localhost:3192/api/tastings',{headers:{origin:'http://localhost:3192'},data:{expressionId:c.expressionId}});expect((await(await page.request.get('/api/tastings?expression=fixture-expression-a')).json()).value.own.rating).toBe(7.5);
 }finally{await other.close();}
 await page.request.delete('/api/tastings',{headers:{origin:'http://localhost:3192'},data:{expressionId:c.expressionId}});
});
