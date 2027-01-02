import {test,expect,type BrowserContext} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const origin='http://localhost:3192',secret='offline-fixture-only-never-a-real-secret-123456789',id='fixture-catalog-028';
async function signIn(context:BrowserContext,key:string){const name='authjs.session-token';await context.addCookies([{name,value:await encode({secret,salt:name,token:{sub:`google-friends-${key}`,email:`friends-${key}@example.test`,name:'Synthetic'}}),url:origin,httpOnly:true,sameSite:'Lax'}]);}
async function write(context:BrowserContext,rating:number){const c=(await(await context.request.get(origin+`/api/tastings?expression=${id}`)).json()).value;expect((await context.request.post(origin+'/api/tastings',{headers:{origin},data:{expressionId:id,releaseId:null,rating,picks:{nose:[],palate:['fruity.group.note0'],finish:[]},notes:'',words:{nose:'',palate:'Synthetic shared tasting',finish:''},ontologyVersion:c.ontologyVersion}})).ok()).toBe(true);}
async function remove(context:BrowserContext){await context.request.delete(origin+'/api/tastings',{headers:{origin},data:{expressionId:id}});}
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const){
 test(`friends no/one/two, filters, privacy and print source ${width} ${theme}`,async({page,context,browser})=>{
  await signIn(context,'viewer');await page.setViewportSize({width,height:width===360?740:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  const sam=await browser.newContext(),lena=await browser.newContext();await signIn(sam,'sam');await signIn(lena,'lena');await remove(sam);await remove(lena);await remove(context);
  try{
   await page.goto(`/whisky/${id}`);await expect(page.getByRole('heading',{name:'At the table',exact:true})).toHaveCount(0);await expect(page.locator('[data-friend-rating]')).toHaveCount(0);await expect(page.getByRole('note',{name:'Where friends disagree with Reddit'})).toHaveCount(0);
   const before=await page.locator('.hero-print svg').getAttribute('aria-label'),pooled=await page.getByRole('group',{name:'Whisky rating'}).innerText();
   await write(sam,8.5);await page.reload();await expect(page.locator('[data-friend-rating]')).toHaveText('Sam Example: 8.5 / 10');await expect(page.locator('.friend-tasting')).toHaveCount(1);await expect(page.locator('.friend-initials')).toHaveText('SE');await expect(page.getByRole('note',{name:'Where friends disagree with Reddit'})).toHaveCount(0);
   await write(lena,7.5);await page.reload();await expect(page.locator('[data-friend-rating]')).toHaveText('Friends: 8.0 / 10 · 2 tastings');await expect(page.locator('.friend-tasting')).toHaveCount(2);await expect(page.getByRole('note',{name:'Where friends disagree with Reddit'})).toBeVisible();expect(await page.locator('.hero-print svg').getAttribute('aria-label')).toBe(before);expect(await page.getByRole('group',{name:'Whisky rating'}).innerText()).toBe(pooled);
   expect(await page.content()).not.toContain('sam@example.test');expect(await page.content()).not.toContain('friends-sam@example.test');expect(await page.content()).not.toContain('friends-lena@example.test');
   for(const scale of [1,1.5,2]){await page.evaluate(n=>{document.documentElement.style.fontSize=`${16*n}px`;},scale);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);}
   await page.evaluate(()=>{document.documentElement.style.fontSize='';});await page.getByRole('link',{name:'All tastings →',exact:true}).click();await expect(page.locator('.friend-tasting')).toHaveCount(2);await expect(page.getByRole('article',{name:'Reddit archive'})).toBeVisible();
   await page.getByRole('navigation',{name:'Tasting source'}).getByRole('link',{name:'Friends',exact:true}).click();await expect(page.locator('.friend-tasting')).toHaveCount(2);await expect(page.getByRole('article',{name:'Reddit archive'})).toHaveCount(0);await expect(page.locator('.source-badge').filter({hasText:'Reddit'})).toHaveCount(0);
   await page.evaluate(()=>{document.documentElement.style.fontSize='32px';});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);await page.evaluate(()=>{document.documentElement.style.fontSize='';});
   await page.getByRole('navigation',{name:'Tasting source'}).getByRole('link',{name:'Reddit',exact:true}).click();await expect(page.locator('.friend-tasting')).toHaveCount(0);await expect(page.getByRole('article',{name:'Reddit archive'})).toBeVisible();
   await remove(lena);await page.goto(`/whisky/${id}`);await expect(page.locator('[data-friend-rating]')).toHaveText('Sam Example: 8.5 / 10');await remove(sam);await page.reload();await expect(page.locator('[data-friend-rating]')).toHaveCount(0);await expect(page.getByRole('heading',{name:'At the table',exact:true})).toHaveCount(0);
   await page.getByRole('button',{name:'Write a tasting',exact:true}).click();await expect(page.getByRole('dialog').getByText('Friends can see your rating, flavours and words, as Alex.',{exact:true})).toBeVisible();await expect(page.getByText('Only you can see this tasting for now.',{exact:true})).toHaveCount(0);
  }finally{await remove(sam);await remove(lena);await remove(context);await sam.close();await lena.close();}
 });
}
test('signed out cannot read shared tastings',async({page})=>{await page.goto(`/whisky/${id}`);await expect(page).toHaveURL(/sign-in$/);await page.goto(`/whisky/${id}/tastings?source=friends`);await expect(page).toHaveURL(/sign-in$/);expect(await page.content()).not.toContain('Synthetic shared tasting');});

for(const kind of ['nothing','friends only','Reddit only'] as const)test(`At the table: ${kind}`,async({page,context,browser})=>{
 await signIn(context,'viewer');const sam=await browser.newContext();await signIn(sam,'sam');
 const expression=kind==='Reddit only'?'fixture-one-related':'fixture-catalog-029';
 const removeBottle=()=>sam.request.delete(origin+'/api/tastings',{headers:{origin},data:{expressionId:expression}});
 await removeBottle();
 try{
  if(kind==='friends only'){
   const c=(await(await sam.request.get(origin+`/api/tastings?expression=${expression}`)).json()).value;
   expect((await sam.request.post(origin+'/api/tastings',{headers:{origin},data:{expressionId:expression,releaseId:null,rating:8,picks:{nose:['fruity.group.note0'],palate:[],finish:[]},notes:'',words:{nose:'Synthetic friends-only tasting',palate:'',finish:''},ontologyVersion:c.ontologyVersion}})).ok()).toBe(true);
  }
  await page.goto(`/whisky/${expression}`);await expect(page.getByRole('heading',{name:'At the table',exact:true})).toHaveCount(kind==='nothing'?0:1);
  await expect(page.locator('.friend-tasting')).toHaveCount(kind==='friends only'?1:0);
  await expect(page.getByText('Reddit archive · up to 10 tastings per page',{exact:true})).toHaveCount(kind==='Reddit only'?1:0);
  await expect(page.getByText('No tastings on this page.',{exact:true})).toHaveCount(0);
  if(kind==='friends only')await expect(page.getByText('Synthetic friends-only tasting',{exact:true})).toBeVisible();
 }finally{await removeBottle();await sam.close();}
});
