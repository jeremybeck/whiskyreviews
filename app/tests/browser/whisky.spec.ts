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
     await expect(page.getByTestId("phase-base")).toHaveText("Nose · 12 tastings described this phase.");
     await page.getByRole("button",{name:"Palate",exact:true}).click();await expect(page.getByTestId("phase-base")).toHaveText("Palate · 11 tastings described this phase.");
     await page.getByRole("button",{name:"Floral",exact:true}).click();await expect(page.locator('[data-concept="floral"]')).toContainText("0 of 11");
     await page.getByRole("button",{name:"Nose",exact:true}).click();await page.getByRole("button",{name:"Peaty",exact:true}).click();
     await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toContainText("8 of 12");
     await expect(page.getByRole("link",{name:/Open original post/}).first()).toHaveAttribute('href',/https:\/\/www.reddit.com/);
    }
    if(id==="fixture-early")await expect(page.getByRole("status")).toContainText("Early read: 3 tastings");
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
