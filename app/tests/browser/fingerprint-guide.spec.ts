import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { encode } from "next-auth/jwt";

for(const width of [390,1280])for(const theme of ["light","dark"] as const){
 test.describe(`guide ${width} ${theme}`,()=>{
  test.use({hasTouch:true});
  test.beforeEach(async({page,context})=>{
   await page.setViewportSize({width,height:900});await page.emulateMedia({colorScheme:theme,reducedMotion:"reduce"});
   const cookie="authjs.session-token",token=await encode({secret:"offline-fixture-only-never-a-real-secret-123456789",salt:cookie,token:{sub:"google-fixture",email:"invited@example.test",name:"Alex"}});
   await context.addCookies([{name:cookie,value:token,url:"http://localhost:3192",httpOnly:true,sameSite:"Lax"}]);
  });
  test("whisky entry, all teaching states, family touch/keyboard and return",async({page},info)=>{
   const errors:string[]=[];page.on("pageerror",e=>errors.push(e.message));
   const check=async(name:string)=>{
    expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:info.outputPath(name+".png"),fullPage:true});
   };
   await page.goto('/whisky/fixture-expression-a?after=fixture-review-009#tastings');
   await page.getByRole('button',{name:'Palate',exact:true}).click();await expect(page.getByTestId('phase-base')).toHaveText('11 tastings describe the palate.');
   await page.evaluate(()=>{window.location.hash='ratings-title';});
   await expect(page).toHaveURL(/#ratings-title$/);
   await page.getByRole('link',{name:'How to read a fingerprint',exact:true}).click();
   await expect(page.getByRole('heading',{name:'How to read a fingerprint',exact:true})).toBeVisible();
   await expect(page.getByText('SAMPLE DATA · ILLUSTRATIVE NUMBERS',{exact:true})).toBeVisible();
   await expect(page.getByRole('link',{name:'Got it',exact:true})).toHaveAttribute('href','/whisky/fixture-expression-a?after=fixture-review-009#ratings-title');
   // Wait for hydration by observing a teaching-state change, not a timer.
   await page.getByRole('button',{name:/Three rings/}).click();await expect(page.locator('[data-teaching]')).toHaveAttribute('data-teaching','1');
   expect(await page.locator('[data-cell-phase=palate]').first().evaluate(e=>getComputedStyle(e).opacity)).toBe('0.3');await check('three-rings');
   await page.getByRole('button',{name:/Coloured means called out/}).click();await expect(page.locator('[data-teaching]')).toHaveAttribute('data-teaching','2');
   expect(await page.locator('[data-cell-phase=palate]').first().evaluate(e=>getComputedStyle(e).opacity)).toBe('1');await check('coloured-cells');
   await page.getByRole('button',{name:/Eight families/}).click();await expect(page.locator('[data-teaching]')).toHaveAttribute('data-teaching','0');await check('normal');
   for(const family of ['Fruity','Floral','Peaty','Cereal','Woody','Feinty','Spicy','Sulphury']){
    const trigger=page.getByRole('button',{name:`Learn about ${family}`,exact:true});
    await trigger.tap();const dialog=page.getByRole('dialog',{name:family,exact:true});await expect(dialog).toBeVisible();await expect(trigger).toHaveAttribute('aria-expanded','true');
    await expect(dialog).toContainText('Includes:');await expect(dialog).toContainText('For example:');await expect(dialog).toContainText('Comes from:');await expect(dialog).toContainText('Can show up on the nose, palate or finish.');
    await expect(page.locator('.guide-print-column')).toContainText(`${family} highlighted across all three rings.`);
    await expect.poll(()=>page.evaluate(()=>{
      const graph=document.querySelector('.print-frame')!.getBoundingClientRect(),panel=document.querySelector('[role=dialog]')!.getBoundingClientRect(),lessons=document.querySelector('.guide-lessons')!.getBoundingClientRect();
      return {below:panel.top>graph.bottom,visible:innerWidth!==390 || (graph.top>=0 && graph.bottom<=innerHeight),separate:panel.right<=lessons.left || panel.bottom<=lessons.top};
    })).toEqual({below:true,visible:true,separate:true});
    expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
    if(family==='Peaty')await check('family-open');
    await trigger.tap();await expect(dialog).toHaveCount(0);
   }
   const peat=page.getByRole('button',{name:'Learn about Peaty',exact:true});
   await peat.focus();await page.keyboard.press('Enter');await expect(page.getByRole('dialog',{name:'Peaty',exact:true})).toBeFocused();
   await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).toHaveCount(0);await expect(peat).toBeFocused();
   await page.keyboard.press('Space');await expect(page.getByRole('dialog',{name:'Peaty',exact:true})).toBeVisible();
   await page.getByRole('heading',{name:'How to read a fingerprint',exact:true}).tap();await expect(page.getByRole('dialog')).toHaveCount(0);
   await page.locator('[data-cell-family=woody][data-cell-phase=finish]').tap();await expect(page.getByRole('dialog',{name:'Woody',exact:true})).toBeVisible();
   await page.getByRole('button',{name:'Close Woody family',exact:true}).tap();await expect(page.getByRole('dialog')).toHaveCount(0);
   for(const b of await page.locator('.guide-lesson-print .print-label').all()){const box=await b.boundingBox();expect(box!.height).toBeGreaterThanOrEqual(44);}
   await page.getByRole('link',{name:'Got it',exact:true}).click();await expect(page).toHaveURL(/\/whisky\/fixture-expression-a\?after=fixture-review-009#ratings-title$/);await expect(page.locator('.tasting-row')).toHaveCount(4);
   expect(errors).toEqual([]);
  });
 });
}
for(const height of [720,900])for(const theme of ["light","dark"] as const){
 test(`fine-pointer pin and desktop reveal ${height} ${theme}`,async({page,context},info)=>{
  const cookie='authjs.session-token';await context.addCookies([{name:cookie,value:await encode({secret:'offline-fixture-only-never-a-real-secret-123456789',salt:cookie,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}}),url:'http://localhost:3192'}]);
  await page.setViewportSize({width:1280,height});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});await page.goto('/fingerprint-guide');
  await page.getByRole('button',{name:/Three rings/}).click();await expect(page.locator('[data-teaching]')).toHaveAttribute('data-teaching','1');
  const peat=page.getByRole('button',{name:'Learn about Peaty',exact:true});
  await peat.hover();const dialog=page.getByRole('dialog',{name:'Peaty',exact:true});await expect(dialog).toBeVisible();
  await dialog.hover();await expect(dialog).toBeVisible();
  await peat.click();await expect(dialog).toBeVisible();
  await page.mouse.move(1200,20);await expect(dialog).toBeVisible();
  await expect.poll(()=>dialog.evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;})).toBe(true);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);await page.screenshot({path:info.outputPath('pinned-revealed.png'),fullPage:true});
  await peat.click();await expect(dialog).toHaveCount(0);
  await peat.hover();await expect(dialog).toBeVisible();
  await page.mouse.move(1200,20);await expect(dialog).toHaveCount(0);
  // A keyboard opening gets the same reveal without losing dialog focus.
  await peat.focus();await page.keyboard.press('Enter');await expect(dialog).toBeFocused();
  await expect.poll(()=>dialog.evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;})).toBe(true);
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);await expect(peat).toBeFocused();
  // Ordinary mouse click-open also remains pinned after leaving.
  await page.locator('[data-cell-family=woody][data-cell-phase=nose]').click();const woody=page.getByRole('dialog',{name:'Woody',exact:true});await expect(woody).toBeVisible();
  await page.mouse.move(1200,20);await expect(woody).toBeVisible();
  await expect.poll(()=>woody.evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;})).toBe(true);
  await page.getByRole('heading',{name:'How to read a fingerprint',exact:true}).click();await expect(woody).toHaveCount(0);
 });
}
test('guide requires sign-in and does not reveal its sample to signed-out requests',async({page})=>{
 await page.goto('/fingerprint-guide?from=%2Fwhisky%2Ffixture-expression-a');await expect(page).toHaveURL(/\/sign-in$/);await expect(page.getByRole('heading',{name:'How to read a fingerprint',exact:true})).toHaveCount(0);
});
