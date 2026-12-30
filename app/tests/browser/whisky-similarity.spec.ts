import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
for(const width of [360,390,1280])for(const theme of ['light','dark'] as const){
 test(`similar whiskies ${width} ${theme}: links, compact prints, omission, axe and overflow`,async({page,context})=>{
  await page.setViewportSize({width,height:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  const cookie='authjs.session-token',secret='offline-fixture-only-never-a-real-secret-123456789';
  const token=await encode({secret,salt:cookie,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}});
  await context.addCookies([{name:cookie,value:token,url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);
  await page.goto('/whisky/fixture-expression-a');
  const section=page.getByRole('region',{name:'Whiskeys like this one'});
  await expect(section.getByRole('heading')).toHaveCSS('font-size','20px');
  await expect(section.getByRole('link')).toHaveCount(5);
  await expect(section.locator('.print-label')).toHaveCount(0);
  await expect(section.locator('.similar-whisky-reason').first()).toHaveText('Heavy on peat smoke, like this one.');
  await expect(section.locator('svg').first()).toHaveAttribute('width','48');
  expect(await section.getByRole('link').first().getAttribute('href')).not.toContain('fixture-expression-a');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await section.getByRole('link').first().click();await expect(page).toHaveURL(/\/whisky\/fixture-catalog-/);
  await expect(page.getByRole('heading',{level:1})).toContainText('Synthetic');
  for(const id of ['fixture-one-related','fixture-zero','fixture-empty']){
   await page.goto(`/whisky/${id}`);await expect(page.getByRole('heading',{level:1})).toBeVisible();
   await expect(page.getByRole('heading',{name:'Whiskeys like this one'})).toHaveCount(0);
  }
 });
}
