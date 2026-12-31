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
  for (const [id,heading] of [["fixture-expression-a","Synthetic Oak"],["fixture-early","Synthetic Oak"],["fixture-no-ratings","Synthetic Oak"],["fixture-one-rating","Synthetic Oak"],["fixture-unknown-release","Synthetic Oak"],["fixture-not-loaded","Catalog not loaded yet."],["unknown","Whisky not found."],["fixture-error","Couldn’t load this whisky."]]) {
   test(`${id} layout and accessibility`,async({page},info)=>{
    await page.goto(`/whisky/${id}`);await expect(page.getByRole("heading",{name:heading,exact:true})).toBeVisible();
    if(id==="fixture-expression-a"){
     await expect(page.getByText("14 tastings form this fingerprint. Each phase has its own reading.")).toBeVisible();
     await expect(page.getByRole('group',{name:'Whisky rating'})).toHaveText('4.0 / 5based on 2 ratings');
     await expect(page.locator('.tasting-row').filter({hasText:'80 on 0–100'})).toHaveCount(1);
     await expect(page.locator('.tasting-row').filter({hasText:'8 on 0–10'})).toHaveCount(1);await expect(page.locator('.tasting-row')).toHaveCount(10);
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
     await expect(page.getByRole("status").filter({hasText:"Early read: 3 tastings"})).toContainText("Early read: 3 tastings");await expect(page.getByTestId("phase-base")).toHaveText("Early read: 3 tastings");
     await page.locator('[data-family-row="peaty"] button').click();await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toContainText("2 of 3");
     await expect(page.locator('[data-mention-bar]')).toHaveCount(0);
    }
    if(id==="fixture-no-ratings")await expect(page.getByText("No ratings yet",{exact:true})).toBeVisible();
    if(id==="fixture-one-rating")await expect(page.getByText("based on 1 rating",{exact:true})).toBeVisible();
    if(id==="fixture-unknown-release")await expect(page.locator('.tasting-row').filter({hasText:'Batch Fixture'})).toHaveCount(0);
    if(!['fixture-not-loaded','unknown','fixture-error'].includes(id)){
      await expect(page.getByRole('heading',{name:'What people think',exact:true})).toHaveCount(0);
      await expect(page.locator('.whisky-hero .print-caption')).toHaveCount(0);
      await expect(page.locator('.whisky-hero')).not.toContainText(/Median|on 0–100|Each original rating scale stays separate/);
      await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toHaveCount(1);
      const saved=page.locator('.shelf-controls').getByRole('button',{name:/Favorite|Saved/}),wishlist=page.locator('.shelf-controls').getByRole('button',{name:/Wishlist|wishlist/});
      await expect(saved).toBeEnabled();await expect(saved).toHaveAttribute('aria-pressed',/^(true|false)$/);await expect(wishlist).toBeEnabled();await expect(wishlist).toHaveAttribute('aria-pressed',/^(true|false)$/);
      expect(await page.locator('.whisky-hero').evaluate(e=>{const selectors=['h1','.hero-print','.top-descriptors','.hero-evidence','.pooled-rating'];const nodes=selectors.map(s=>e.querySelector(s)).filter(Boolean) as Element[];return nodes.every((n,i)=>!i || !!(nodes[i-1].compareDocumentPosition(n)&Node.DOCUMENT_POSITION_FOLLOWING));})).toBe(true);
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
    await page.screenshot({path:info.outputPath(`${id}.png`),fullPage:true});
    if(id==="fixture-expression-a"){
     await page.getByRole("link",{name:"More tastings →"}).click();await expect(page.locator('.tasting-row')).toHaveCount(4);await expect(page.getByRole("link",{name:"More tastings →"})).toHaveCount(0);
     await page.getByRole("link",{name:"First tastings"}).click();await expect(page.locator('.tasting-row')).toHaveCount(10);
    }
   });
  }
  test("ranked families, ties, one disclosure, keyboard and print phase selection",async({page})=>{
   await page.goto("/whisky/fixture-ranking");await expect(page.getByTestId("phase-base")).toHaveText("12 tastings describe the nose.");
   expect(await page.locator('[data-family-row]').evaluateAll(rows=>rows.map(r=>r.getAttribute('data-family-row')))).toEqual(["peaty","fruity","floral","spicy","woody","cereal"]);
   await expect(page.locator('.family-trigger[aria-expanded="true"]')).toHaveCount(0);
   // Verify interactive hydration through an observable phase change before focusing SSR buttons.
   await page.getByRole('button',{name:'Palate',exact:true}).click();await expect(page.getByTestId('phase-base')).toHaveText('11 tastings describe the palate.');
   await page.getByRole('button',{name:'Nose',exact:true}).click();await expect(page.getByTestId('phase-base')).toHaveText('12 tastings describe the nose.');
   const peat=page.locator('[data-family-row="peaty"] button');await peat.focus();await page.keyboard.press('Enter');await expect(peat).toHaveAttribute('aria-expanded','true');
   await expect(page.locator('[data-concept="peaty.smoky_burnt.smoke"]')).toBeVisible();
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   const fruity=page.locator('[data-family-row="fruity"] button');await fruity.focus();await page.keyboard.press('Space');await expect(fruity).toHaveAttribute('aria-expanded','true');await expect(peat).toHaveAttribute('aria-expanded','false');
   await page.keyboard.press('Space');await expect(fruity).toHaveAttribute('aria-expanded','false');
   await page.locator('.hero-print [data-cell-family="peaty"][data-cell-phase="palate"]').click();
   await expect(page.getByTestId('phase-base')).toHaveText('11 tastings describe the palate.');
   await expect(peat).toHaveAttribute('aria-expanded','true');await expect(peat).toBeFocused();
   await expect(page.locator('.print-selection')).toContainText('Peaty · Palate:');
   await expect(page.locator('.print-selection')).toBeInViewport();
   const back=page.getByRole('link',{name:'Back to fingerprint',exact:true});await expect(back).toBeInViewport();
   await expect(page.locator('.zero-families')).toHaveText('Not mentioned on the palate: Feinty, Sulphury.');
   await expect(page.locator('.hero-print [data-cell-phase="nose"][data-called-out="true"]')).toHaveCount(3);
   for(const b of await page.locator('.print-label').all()){const box=await b.boundingBox();expect(box!.height).toBeGreaterThanOrEqual(44);}
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
   await back.click();await expect(page.locator('#whisky-fingerprint')).toBeFocused();await expect(page.locator('#whisky-fingerprint')).toBeInViewport();
  });
  test("all-zero families remain neutral and name selection announces no row",async({page})=>{
   await page.goto('/whisky/fixture-zero');await expect(page.locator('[data-family-row]')).toHaveCount(0);await expect(page.locator('.hero-evidence')).toHaveCount(0);await expect(page.locator('.whisky-shell')).toHaveCSS('--whisky-family','transparent');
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
