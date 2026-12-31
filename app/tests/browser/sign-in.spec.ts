import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { encode } from "next-auth/jwt";

const fixtureSecret = "offline-fixture-only-never-a-real-secret-123456789";

test("signed out and health; phone layout and axe", async ({ page, request }, testInfo) => {
  const health = await request.get("/api/health");
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: "ok", catalog: "not_loaded" });
  await page.goto("/");
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading", { name: "Good taste. Better company." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("sign-in.png"), fullPage: true });
});

for (const [state, text] of [["not-invited", "invite-only"], ["cancelled", "Sign-in didn’t finish"], ["network-error", "Couldn’t connect to Google"]]) {
  test(`${state} phone state and axe`, async ({ page }, testInfo) => {
    await page.goto(`/sign-in?state=${state}`);
    await expect(page.getByRole("alert").filter({ hasText: text })).toBeVisible();
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`${state}.png`), fullPage: true });
  });
}

test("signing in feedback without contacting Google", async ({ page }, testInfo) => {
  await page.goto("/sign-in");
  let finish: () => void = () => {};
  const pending = new Promise<void>((resolve) => { finish = resolve; });
  await page.route("**/api/auth/csrf", async (route) => { await pending; await route.abort(); });
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("status")).toContainText("Signing in");
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("signing-in.png"), fullPage: true });
  finish();
});

test("network failure during sign-in recovers with retry", async ({ page }) => {
  await page.goto("/sign-in");
  await page.route("**/api/auth/signin/google*", (route) => route.abort());
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Couldn’t connect to Google" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeEnabled();
});

test("fixture session home, sign out, axe, and revoked-session denial", async ({ page, context }, testInfo) => {
  const cookie = "authjs.session-token";
  const token = await encode({ secret: fixtureSecret, salt: cookie,
    token: { sub: "google-fixture", email: "invited@example.test", name: "Stale name" } });
  await context.addCookies([{ name: cookie, value: token, url: "http://localhost:3192", httpOnly: true, sameSite: "Lax" }]);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "What's your kind of whisky?" })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("signed-in.png"), fullPage: true });
  await page.getByRole("link", {name:"Me",exact:true}).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  expect((await context.cookies()).find((c) => c.name === cookie)).toBeUndefined();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  const revoked = await encode({ secret: fixtureSecret, salt: cookie,
    token: { sub: "google-fixture", email: "removed@example.test", name: "Alex" } });
  await context.addCookies([{ name: cookie, value: revoked, url: "http://localhost:3192", httpOnly: true, sameSite: "Lax" }]);
  await page.goto("/");
  await expect(page).toHaveURL(/\/sign-in$/);
  const response = await page.request.get("/api/auth/session");
  expect(await response.json()).toBeNull();
});

test("CSRF refusal, external callback refusal and provider rejection routing", async ({ request }) => {
  const response = await request.post("/api/auth/signout", { form: { callbackUrl: "https://example.invalid" }, maxRedirects: 0 });
  expect(response.status()).toBe(302);
  expect(response.headers().location).not.toContain("https://example.invalid");
  const denied = await request.get("/auth-error?error=AccessDenied", { maxRedirects: 0 });
  expect(denied.headers().location).toMatch(/\/sign-in\?state=not-invited$/);
  const cancel = await request.get("/auth-error?error=OAuthCallbackError", { maxRedirects: 0 });
  expect(cancel.headers().location).toMatch(/\/sign-in\?state=cancelled$/);
});

for(const height of [640,700])for(const theme of ['light','dark'] as const){
 test(`named option A sign-in keeps Google position ${height} ${theme}`,async({page})=>{
  await page.setViewportSize({width:390,height});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  for(const state of ['', '?state=network-error']){
   await page.goto('/sign-in'+state);await page.evaluate(()=>document.fonts.ready);
   const names=page.locator('.sign-in-print .print-display-label');await expect(names).toHaveCount(8);for(const n of await names.all())await expect(n).toBeVisible();
   expect(await page.locator('.sign-in-print [data-called-out=true]').count()).toBeGreaterThan(0);
   const positions=await page.evaluate(()=>{
    const current=document.querySelector('.sign-in-print')!,parent=current.parentNode!;
    const now=document.querySelector('.google-button')!.getBoundingClientRect().top;
    const old=document.createElement('figure');old.className='fingerprint-sample';old.innerHTML='<svg width="160" height="160" aria-hidden="true"></svg><figcaption>Lagavulin 16 · fingerprint from 104 sample tastings</figcaption>';
    parent.replaceChild(old,current);const before=document.querySelector('.google-button')!.getBoundingClientRect().top;parent.replaceChild(current,old);
    return {now,before};
   });
   expect(positions.now).toBeLessThanOrEqual(positions.before+.5);
   expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
   expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  }
 });
}
