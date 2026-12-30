import {test,expect,type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789';
for(const width of [360,390,1280])for(const theme of ['light','dark'] as const){
 test.describe(`all tastings ${width} ${theme}`,()=>{
  test.beforeEach(async({page,context})=>{
   await page.setViewportSize({width,height:900});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
   const name='authjs.session-token',value=await encode({secret,salt:name,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}});
   await context.addCookies([{name,value,url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);
  });
  async function accessible(page:Page){expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);}
  test('entry, original rows, source filter, complete paging and contextual return',async({page},info)=>{
   const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
   await page.goto('/whisky/fixture-expression-a?after=fixture-review-009&from=%2Fsearch%3Fq%3Doak');
   await expect(page.locator('.tasting-row')).toHaveCount(4);
   await page.getByRole('link',{name:'All tastings →',exact:true}).click();
   await expect(page.getByRole('heading',{name:'Every glass tells a story.'})).toBeVisible();await expect(page.getByText('14 tastings · Reddit archive',{exact:true})).toBeVisible();
   await expect(page.locator('.tasting-row')).toHaveCount(10);await expect(page.getByText('80 on 0–100',{exact:true})).toBeVisible();await expect(page.getByText('8 on 0–10',{exact:true})).toBeVisible();
   await expect(page.getByRole('link',{name:'All',exact:true})).toHaveAttribute('aria-current','page');
   await expect(page.locator('time')).toHaveCount(0);await expect(page.getByText(/Friends|Write a tasting|samples/)).toHaveCount(0);await expect(page.locator('.bottom-bar')).toHaveCount(0);
   const first=await page.locator('.tasting-row h3').allTextContents();await accessible(page);await page.screenshot({path:info.outputPath('normal.png'),fullPage:true});
   await page.getByRole('link',{name:'Reddit',exact:true}).click();await expect(page).toHaveURL(/source=reddit/);await expect(page.getByRole('link',{name:'Reddit',exact:true})).toHaveAttribute('aria-current','page');expect(await page.locator('.tasting-row h3').allTextContents()).toEqual(first);
   await page.getByRole('link',{name:'More tastings →',exact:true}).click();await expect(page.locator('.tasting-row')).toHaveCount(4);await expect(page).toHaveURL(/source=reddit.*after=fixture-review-009/);
   expect(new Set([...first,...await page.locator('.tasting-row h3').allTextContents()]).size).toBe(14);await accessible(page);
   await page.getByRole('link',{name:'First tastings',exact:true}).click();await expect(page.locator('.tasting-row')).toHaveCount(10);
   await page.getByRole('link',{name:'All',exact:true}).click();await expect(page.getByRole('link',{name:'All',exact:true})).toHaveAttribute('aria-current','page');
   await page.getByRole('link',{name:'← Synthetic Oak',exact:true}).click();await expect(page).toHaveURL(/\/whisky\/fixture-expression-a\?after=fixture-review-009&from=%2Fsearch%3Fq%3Doak#tastings$/);await expect(page.locator('.tasting-row')).toHaveCount(4);
   await page.getByRole('link',{name:'← Back to results',exact:true}).click();await expect(page).toHaveURL(/\/search\?q=oak$/);expect(errors).toEqual([]);
  });
  for(const [id,text] of [['fixture-empty','No tastings yet.'],['fixture-not-loaded','Catalog not loaded yet.'],['fixture-error','Couldn’t load tastings.'],['unknown','Whisky not found.']])test(`${id} state`,async({page},info)=>{
   await page.goto(`/whisky/${id}/tastings`);await expect(page.getByText(text,{exact:true})).toBeVisible();await accessible(page);await page.screenshot({path:info.outputPath(`${id}.png`),fullPage:true});
   if(id==='fixture-error'){await expect(page.getByRole('link',{name:'Try again',exact:true})).toHaveAttribute('href',`/whisky/${id}/tastings`);}
  });
  test('loading state and historical redirect',async({page},info)=>{
   const navigation=page.goto('/whisky/fixture-loading/tastings',{waitUntil:'commit'});await navigation;
   await expect(page.getByRole('status').filter({hasText:'Loading tastings…'})).toBeVisible();await accessible(page);await page.screenshot({path:info.outputPath('loading.png'),fullPage:true});
   await expect(page.getByRole('heading',{name:'Every glass tells a story.'})).toBeVisible();await expect(page.locator('.tasting-row')).toHaveCount(10);
   await page.goto('/whisky/fixture-old-a/tastings?source=reddit&after=fixture-review-009&backAfter=fixture-review-009&from=%2Fsearch%3Fq%3Doak');await expect(page).toHaveURL(/\/fixture-expression-a\/tastings\?source=reddit&after=fixture-review-009&from=%2Fsearch%3Fq%3Doak&backAfter=fixture-review-009$/);await expect(page.locator('.tasting-row')).toHaveCount(4);
  });
 });
}
