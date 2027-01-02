import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789';
for(const width of [360,390,412,1280])for(const theme of ['light','dark'] as const)test(`clean Reddit excerpts ${width} ${theme}`,async({page,context})=>{
 const name='authjs.session-token';await context.addCookies([{name,value:await encode({secret,salt:name,token:{sub:'google-fixture',email:'invited@example.test',name:'Synthetic'}}),url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);
 await page.setViewportSize({width,height:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
 for(const suffix of ['','/tastings']){
  await page.goto(`/whisky/fixture-excerpts${suffix}`);const rows=page.locator('.tasting-row');await expect(rows).toHaveCount(10);
  await expect(rows.nth(0).locator('blockquote')).toHaveText('“Nose: pear & oak. Palate: gentle spice. Finish: soft smoke.”');
  await expect(rows.nth(1).locator('blockquote')).toHaveText('“A sample dram Soft fruit and oak. Very rounded, with toast. Finish: cocoa.”');
  await expect(rows.nth(2).locator('blockquote')).toHaveText('“Nose: pear and oak.”');
  await expect(rows.nth(3).locator('blockquote')).toHaveText('“Palate: sweet oak and gentle spice.”');
  await expect(rows.nth(4).locator('blockquote')).toHaveText('“<b>Nose:</b> pear & oak. <script>alert("sample")</script>”');
  await expect(rows.nth(5).locator('blockquote')).toHaveText('“Nose: peat and lemon. The palate opens with soft oak and warm honey”');
  await expect(rows.nth(6).locator('blockquote')).toHaveText(/…”$/u);
  await expect(rows.nth(7).locator('blockquote')).toHaveCount(0);
  await expect(rows.nth(8).locator('blockquote')).toHaveText('“A little pear, soft smoke and a dry finish.”');
  for(const row of await rows.all()){
   await expect(row.getByRole('link')).toHaveCount(1);await expect(row.getByRole('link',{name:/Open original post/})).toHaveAttribute('target','_blank');
   await expect(row.locator('blockquote').locator('a,script,img,iframe,b,strong,button')).toHaveCount(0);
  }
  const quote=rows.first().locator('blockquote');
  expect(await quote.evaluate(el=>getComputedStyle(el).color)).toBe(await quote.evaluate(()=>{const e=document.createElement('span');e.style.color='var(--muted-foreground)';document.body.append(e);const color=getComputedStyle(e).color;e.remove();return color;}));
  for(const label of await rows.first().locator('[data-excerpt-label]').all()){
   expect(await label.evaluate(el=>getComputedStyle(el).fontWeight)).toBe('500');expect(await label.evaluate(el=>getComputedStyle(el).fontSize)).toBe(await quote.evaluate(el=>getComputedStyle(el).fontSize));
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
 }
});
