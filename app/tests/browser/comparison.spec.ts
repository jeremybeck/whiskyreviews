import {test,expect,type BrowserContext,type Page} from '@playwright/test';
import {COMPARISON_PHASE,comparisonPhaseLabel} from '../../src/lib/bottle-comparison';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const origin='http://localhost:3192',secret='offline-fixture-only-never-a-real-secret-123456789',bottle='fixture-catalog-032';
const rated=Array.from({length:5},(_,i)=>`fixture-catalog-${String(33+i).padStart(3,'0')}`);
async function signIn(context:BrowserContext,key='viewer'){
 const name='authjs.session-token';await context.addCookies([{name,value:await encode({secret,salt:name,token:{sub:`google-compare-${key}`,email:`compare-${key}@example.test`,name:'Synthetic'}}),url:origin,httpOnly:true,sameSite:'Lax'}]);
}
async function clear(context:BrowserContext){for(const id of [...rated,bottle])expect((await context.request.delete(origin+'/api/tastings',{headers:{origin},data:{expressionId:id}})).ok()).toBe(true);}
async function write(context:BrowserContext,id:string,described=true){
 const c=(await(await context.request.get(origin+`/api/tastings?expression=${id}`)).json()).value;
 expect((await context.request.post(origin+'/api/tastings',{headers:{origin},data:{expressionId:id,releaseId:null,rating:8.5,picks:{nose:['fruity.group.note0'],palate:[],finish:[],[COMPARISON_PHASE]:described?['peaty.smoky_burnt.smoke','woody.group.note0']:[]},notes:'',words:{nose:'',palate:'Synthetic private comparison fixture',finish:''},ontologyVersion:c.ontologyVersion}})).ok()).toBe(true);
}
const section=(page:Page)=>page.getByRole('region',{name:'You and Synthetic Reserve 32',exact:true});
async function accessible(page:Page){
 for(const scale of [1,1.5,2]){
  await page.evaluate(n=>{document.documentElement.style.fontSize=`${16*n}px`;},scale);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect((await new AxeBuilder({page}).include('.match-compare').analyze()).violations).toEqual([]);
 }
 await page.evaluate(()=>{document.documentElement.style.fontSize='';});
}
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const)test(`comparison cold/early/full ${width} ${theme}`,async({page,context})=>{
 await signIn(context,`${width}-${theme}`);await clear(context);await page.setViewportSize({width,height:width===360?740:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
 try{
  await page.goto(`/whisky/${bottle}`);const card=section(page);
  await expect(card.getByRole('heading',{name:'You and this bottle'})).toBeVisible();await expect(card.getByRole('listitem')).toHaveCount(0);
  await expect(card.getByText('Rate a few tastings to see how this bottle compares with your taste.',{exact:true})).toBeVisible();
  const action=card.getByRole('button',{name:'Write a tasting to compare with this bottle',exact:true});await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toHaveCount(1);
  expect((await action.boundingBox())!.height).toBeGreaterThanOrEqual(44);await accessible(page);
  await action.click();await expect(page.getByRole('dialog')).toBeVisible();await expect(page.getByRole('dialog').getByText('Synthetic Reserve 32',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Close write a tasting',exact:true}).click();
  // A nose-only tasting changes neither the cold-start state nor the denominator.
  await write(context,rated[4],false);await page.reload();await expect(card.getByRole('listitem')).toHaveCount(0);
  for(let i=0;i<5;i++){
   await write(context,rated[i]);await page.reload();await expect(card.getByRole('listitem')).toHaveCount(8);
   if(i<4)await expect(card.getByText(new RegExp(`Early read: ${i+1} tasting${i?'s':''} · ${comparisonPhaseLabel()}`))).toBeVisible();else await expect(card.getByText(/Early read:/)).toHaveCount(0);
   await expect(card.locator('.compare-verdict')).toHaveText('You lean Peaty and Woody; this bottle leans Peaty.');
   await expect(card.getByRole('listitem').filter({hasText:'Peaty'})).toContainText(`You ${i+1}/${i+1} · bottle 13/13`);
   if(i===0||i===4)await accessible(page);
  }
  const before=await card.innerText();await page.getByRole('button',{name:'Nose',exact:true}).click();expect(await card.innerText()).toBe(before);
 }finally{await clear(context);}
});
test('another member cannot change this comparison; redirects preserve comparison',async({page,context,browser})=>{
 await signIn(context);await clear(context);const other=await browser.newContext();await signIn(other,'other');await clear(other);
 try{
  await write(context,rated[0]);await page.goto(`/whisky/${bottle}`);const before=await section(page).innerText();
  for(const id of [...rated,bottle])await write(other,id);await page.reload();expect(await section(page).innerText()).toBe(before);
  await page.goto('/whisky/fixture-old-a');await expect(page).toHaveURL(/\/whisky\/fixture-expression-a$/);await expect(page.getByRole('heading',{name:'You and this bottle'})).toBeVisible();
 }finally{await clear(context);await clear(other);await other.close();}
});
test('bottle without comparison-phase mentions keeps the approved empty line',async({page,context})=>{
 await signIn(context);await clear(context);
 try{await write(context,rated[0]);await page.goto('/whisky/fixture-zero');const card=page.locator('.match-compare');await expect(card.getByRole('listitem')).toHaveCount(0);await expect(card.getByText('Rate a few tastings to see how this bottle compares with your taste.',{exact:true})).toBeVisible();await accessible(page);}finally{await clear(context);}
});
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const)test(`comparison error is local ${width} ${theme}`,async({page,context})=>{
 await page.setViewportSize({width,height:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
 await signIn(context,'error');await page.goto(`/whisky/${bottle}`);await expect(section(page).getByRole('alert')).toHaveText('Couldn’t load taste comparison.Try again');await expect(page.getByRole('heading',{name:'Synthetic Reserve 32',exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toBeEnabled();expect((await section(page).getByRole('button',{name:'Try again'}).boundingBox())!.height).toBeGreaterThanOrEqual(44);await accessible(page);
});
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const)test(`comparison loading ${width} ${theme}`,async({page,context})=>{
 await page.setViewportSize({width,height:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});await page.addInitScript(()=>{document.addEventListener('DOMContentLoaded',()=>{document.documentElement.style.fontSize='32px';});});
 await signIn(context,'loading');await page.goto(`/whisky/${bottle}`,{waitUntil:'commit'});await expect(section(page).getByRole('status',{name:'Loading taste comparison'})).toBeVisible();expect((await new AxeBuilder({page}).include('.match-compare').analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await expect(section(page).getByRole('button',{name:'Write a tasting to compare with this bottle'})).toBeVisible();
});
test('signed-out requests reveal no member comparison',async({page})=>{
 await page.goto(`/whisky/${bottle}`);await expect(page).toHaveURL(/\/sign-in$/);await expect(page.getByRole('heading',{name:'You and this bottle'})).toHaveCount(0);
});
