import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { encode } from "next-auth/jwt";
const browserErrors=new WeakMap<Page,string[]>();
const secret="offline-fixture-only-never-a-real-secret-123456789";
for (const width of [390,1280]) for (const theme of ["light","dark"] as const) {
 test.describe(`${width}px ${theme} whisky page`,()=>{
  test.beforeEach(async({page,context})=>{
   browserErrors.set(page,[]);page.on("pageerror",e=>browserErrors.get(page)!.push(e.message));
   await page.setViewportSize({width,height:900});await page.emulateMedia({colorScheme:theme,reducedMotion:"reduce"});
   const cookie="authjs.session-token";const token=await encode({secret,salt:cookie,token:{sub:"google-fixture",email:"invited@example.test",name:"Alex"}});
   await context.addCookies([{name:cookie,value:token,url:"http://localhost:3192",httpOnly:true,sameSite:"Lax"}]);
  });
  test.afterEach(async({page})=>{expect(browserErrors.get(page)).toEqual([]);});
  for (const [id,heading] of [["fixture-expression-a","Synthetic Oak"],["fixture-early","Synthetic Oak"],["fixture-no-ratings","Synthetic Oak"],["fixture-not-loaded","Catalog not loaded yet."],["unknown","Whisky not found."],["fixture-error","Couldn’t load this whisky."]]) {
   test(`${id} layout and accessibility`,async({page},info)=>{
    await page.goto(`/whisky/${id}`);await expect(page.getByRole("heading",{name:heading,exact:true})).toBeVisible();
    if(id==="fixture-expression-a"){
     await expect(page.getByText("14 Reddit tastings form this profile.")).toBeVisible();
     await expect(page.locator('.rating-summary')).toHaveCount(2);await expect(page.locator('.tasting-row')).toHaveCount(10);
     await expect(page.getByTestId("phase-base")).toHaveText("12 tastings describe the nose.");
     await page.getByRole("button",{name:"Palate",exact:true}).click();await expect(page.getByTestId("phase-base")).toHaveText("11 tastings describe the palate.");
     await page.getByRole("button",{name:"Floral fingerprint, Palate",exact:true}).click();
     await expect(page.locator('.print-selection')).toContainText("Not mentioned on the palate.");
     await expect(page.locator('.family-trigger[aria-expanded="true"]')).toHaveCount(0);
     await page.getByRole("button",{name:"Nose",exact:true}).click();await page.getByRole("button",{name:"Peaty fingerprint, Nose",exact:true}).click();
     await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toContainText("8 of 12");
     await expect(page.locator('[data-concept="other.peaty"]')).toHaveText('Other peaty · 1 of 12');
     await page.locator('.other-observations summary').click();await expect(page.locator('.other-observations')).toContainText('Unknown 1 of 12');
     await expect(page.getByRole("link",{name:/Open original post/}).first()).toHaveAttribute('href',/https:\/\/www.reddit.com/);
    }
    if(id==="fixture-early"){
     await expect(page.getByRole("status")).toContainText("Early read: 3 tastings");await expect(page.getByTestId("phase-base")).toHaveText("Early read: 3 tastings");
     await page.locator('[data-family-row="peaty"] button').click();await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toContainText("2 of 3");
     await expect(page.locator('[data-mention-bar]')).toHaveCount(0);
    }
    if(id==="fixture-no-ratings")await expect(page.getByText("No accepted ratings yet.")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
    await page.screenshot({path:info.outputPath(`${id}.png`),fullPage:true});
    if(id==="fixture-expression-a"){
     await page.getByRole("link",{name:"More tastings →"}).click();await expect(page.locator('.tasting-row')).toHaveCount(4);await expect(page.getByRole("link",{name:"More tastings →"})).toHaveCount(0);
     await page.getByRole("link",{name:"First tastings"}).click();await expect(page.locator('.tasting-row')).toHaveCount(10);
    }
   });
  }
  test("ranked families, ties, one disclosure, keyboard and print phase selection",async({page},info)=>{
   await page.goto("/whisky/fixture-ranking");await expect(page.getByTestId("phase-base")).toHaveText("12 tastings describe the nose.");
   expect(await page.locator('[data-family-row]').evaluateAll(rows=>rows.map(r=>r.getAttribute('data-family-row')))).toEqual(["peaty","fruity","floral","spicy","woody","cereal"]);
   await expect(page.locator('.family-trigger[aria-expanded="true"]')).toHaveCount(0);
   await page.screenshot({path:info.outputPath("closed-families.png"),fullPage:true});
   // Verify interactive hydration through an observable phase change before focusing SSR buttons.
   await page.getByRole('button',{name:'Palate',exact:true}).click();await expect(page.getByTestId('phase-base')).toHaveText('11 tastings describe the palate.');
   await page.getByRole('button',{name:'Nose',exact:true}).click();await expect(page.getByTestId('phase-base')).toHaveText('12 tastings describe the nose.');
   const peat=page.locator('[data-family-row="peaty"] button');await peat.focus();await page.keyboard.press('Enter');await expect(peat).toHaveAttribute('aria-expanded','true');
   await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toBeVisible();
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   const fruity=page.locator('[data-family-row="fruity"] button');await fruity.focus();await page.keyboard.press('Space');await expect(fruity).toHaveAttribute('aria-expanded','true');await expect(peat).toHaveAttribute('aria-expanded','false');
   await page.keyboard.press('Space');await expect(fruity).toHaveAttribute('aria-expanded','false');
   await page.locator('[data-cell-family="peaty"][data-cell-phase="palate"]').click();
   await expect(page.getByTestId('phase-base')).toHaveText('11 tastings describe the palate.');
   await expect(peat).toHaveAttribute('aria-expanded','true');await expect(peat).toBeFocused();
   await expect(page.locator('.print-selection')).toContainText('Peaty · Palate:');
   await expect(page.locator('.zero-families')).toHaveText('Not mentioned on the palate: Feinty, Sulphury.');
   await expect(page.locator('[data-cell-phase="nose"][data-called-out="true"]')).toHaveCount(3);
   for(const b of await page.locator('.print-label').all()){const box=await b.boundingBox();expect(box!.height).toBeGreaterThanOrEqual(44);}
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   await page.screenshot({path:info.outputPath('expanded-family.png'),fullPage:true});
  });
  test("all-zero families remain neutral and name selection announces no row",async({page})=>{
   await page.goto('/whisky/fixture-zero');await expect(page.locator('[data-family-row]')).toHaveCount(0);
   await expect(page.locator('[data-called-out="true"]')).toHaveCount(0);
   await page.getByRole('button',{name:'Peaty fingerprint, Nose',exact:true}).click();await expect(page.locator('.print-selection')).toContainText('0 of 12');
   await expect(page.locator('.print-selection')).toContainText('Not mentioned on the nose.');await expect(page.locator('.zero-families')).toContainText('Fruity, Floral, Peaty, Cereal, Woody, Feinty, Spicy, Sulphury');
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  });
  test("loading is calm, accessible and resolves",async({page},info)=>{
   const navigation=page.goto("/whisky/fixture-loading");
   await expect(page.getByRole("heading",{name:"Loading this whisky…"})).toBeVisible();
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   await page.screenshot({path:info.outputPath("loading.png"),fullPage:true});
   await navigation;await expect(page.getByRole("heading",{name:"Synthetic Oak",exact:true})).toBeVisible();
  });
  test("old id redirects to the live page",async({page})=>{
   await page.goto("/whisky/fixture-old-a");await expect(page).toHaveURL(/\/whisky\/fixture-expression-a$/);
   await expect(page.getByRole("heading",{name:"Synthetic Oak",exact:true})).toBeVisible();
  });
 });
}
test("whisky URL requires sign-in before reading data",async({page})=>{
 await page.goto("/whisky/fixture-expression-a");await expect(page).toHaveURL(/\/sign-in$/);await expect(page.getByRole("heading",{name:"Synthetic Oak",exact:true})).toHaveCount(0);
});
