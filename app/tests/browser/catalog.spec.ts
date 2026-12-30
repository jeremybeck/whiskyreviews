import {test,expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789';
for(const width of [390,1280])for(const theme of ['light','dark'] as const){
 test.describe(`catalog ${width} ${theme}`,()=>{
  test.beforeEach(async({page,context})=>{
   await page.setViewportSize({width,height:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
   const cookie='authjs.session-token';await context.addCookies([{name:cookie,value:await encode({secret,salt:cookie,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}}),url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);
  });
  for(const [path,heading] of [['/','Most tasted'],['/?sort=a-z','A–Z'],['/?family=fruity','Fruity, most tasted'],['/?family=woody','Woody, most tasted'],['/?q=fixture-not-loaded','Most tasted'],['/?q=fixture-error','Most tasted'],['/search?q=Synthetic%20Oak','Results'],['/search?q=Reserve','Results'],['/search?q=synthetc%20oak%2016','Results'],['/search?q=qwertynomatch','Results']]){
   test(`${path} layout and accessibility`,async({page},info)=>{
    const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(path);await expect(page.getByRole('heading',{name:heading,exact:true})).toBeVisible();
    if(path==='/')await expect(page.locator('.catalog-row')).toHaveCount(20);
    if(path.includes('family=woody'))await expect(page.getByRole('link',{name:'Clear filter',exact:true})).toBeVisible();
    if(path.includes('Reserve')){await expect(page.locator('.catalog-row')).toHaveCount(25);await expect(page.getByText('Showing the top 25. Add a word to narrow it.',{exact:true})).toBeVisible();}
    if(path.includes('synthetc'))await expect(page.getByText(/Showing close names/)).toBeVisible();
    if(path.includes('qwerty'))await expect(page.getByText(/No whisky called/)).toBeVisible();
    if(path.includes('not-loaded')){await expect(page.getByRole('searchbox',{name:'Search whisky or distillery'})).toBeDisabled();await expect(page.getByRole('group',{name:'Browse flavour families'})).toHaveCount(0);}
    if(path.includes('fixture-error'))await expect(page.getByRole('alert').filter({hasText:'Couldn’t load whiskies.'})).toContainText('Couldn’t load whiskies.');
    await expect(page.locator('.catalog-mini .print-label')).toHaveCount(0);await expect(page.getByRole('button',{name:/Write a tasting|Wishlist/})).toHaveCount(0);
    for(const el of await page.locator('.catalog-family,.catalog-sort a,.catalog-quiet-button').all()){const box=await el.boundingBox();expect(box?.height).toBeGreaterThanOrEqual(44);}
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(errors).toEqual([]);
    await page.screenshot({path:info.outputPath('catalog.png'),fullPage:true});
   });
  }
  test('search submission announces loading before the native response',async({page})=>{
   await page.goto('/');await page.keyboard.press('Tab');await expect(page.getByRole('link',{name:'Skip to results',exact:true})).toBeFocused();await page.keyboard.press('Enter');await expect(page.locator('#catalog-results')).toBeFocused();const input=page.getByRole('searchbox',{name:'Search whisky or distillery'});await input.fill('fixture-loading');await expect(page.getByRole('link',{name:'Clear search',exact:true})).toBeVisible();
   const announced=await page.evaluate(()=>{
    (document.querySelector('.catalog-search') as HTMLFormElement).requestSubmit();
    return document.querySelector('[role=status]')?.textContent;
   });
   expect(announced).toBe('Reading the catalog.');await expect(page).toHaveURL(/\/search\?q=fixture-loading/);await expect(page.getByRole('status')).toHaveCount(0);
  });
  test('GET search, keyboard, exact view and scroll round trip from page two',async({page})=>{
   await page.goto('/?sort=a-z');await page.getByRole('link',{name:'Show more',exact:true}).click();await expect(page).toHaveURL(/after=/);
   const origin=page.url();const row=page.locator('.catalog-row').last();await row.scrollIntoViewIfNeeded();const y=await page.evaluate(()=>Math.round(scrollY));const rowName=await row.locator('.catalog-row-name').innerText();
   await row.click();await expect(page.getByRole('heading',{name:rowName,exact:true})).toBeVisible();await expect(page.getByRole('heading',{name:'At the table',exact:true})).toHaveCount(0);await page.getByRole('link',{name:'← Discover',exact:true}).click();
   await expect(page).toHaveURL(url=>url.pathname+url.search===new URL(origin).pathname+new URL(origin).search);await expect.poll(()=>page.evaluate(()=>Math.round(scrollY))).toBe(y);
   await page.goto('/?family=fruity');await expect(page.locator('.catalog-row').first()).toHaveAttribute('href',/family%3Dfruity/);await page.locator('.catalog-row').first().click();await expect(page).toHaveURL(/\/whisky\/fixture-catalog-000\?from=/);await expect(page.getByRole('link',{name:'← Discover',exact:true})).toHaveAttribute('href',/family=fruity/);await page.getByRole('link',{name:'← Discover',exact:true}).click();await expect(page).toHaveURL(/family=fruity/);
   await page.goto('/');await page.keyboard.press('Tab');await expect(page.getByRole('link',{name:'Skip to results',exact:true})).toBeFocused();await page.keyboard.press('Enter');await expect(page.locator('#catalog-results')).toBeFocused();const input=page.getByRole('searchbox',{name:'Search whisky or distillery'});await input.fill('Synthetic Oak');await input.press('Enter');await expect(page).toHaveURL(/\/search\?q=/);await expect(page.locator('.catalog-row')).toHaveCount(3);
   await page.locator('.catalog-row').first().click();await expect(page.getByRole('link',{name:'← Back to results',exact:true})).toBeVisible();await page.getByRole('link',{name:'← Back to results',exact:true}).click();await expect(page.getByRole('searchbox',{name:'Search whisky or distillery'})).toHaveValue('Synthetic Oak');
   await page.getByRole('link',{name:'Clear search',exact:true}).click();await expect(page.getByRole('heading',{name:"What's your kind of whisky?",exact:true})).toBeVisible();await page.getByRole('searchbox',{name:'Search whisky or distillery'}).press('Enter');await expect(page).toHaveURL(/\/$/);await expect(page.locator('.catalog-row')).toHaveCount(20);
  });
 });
}
test('catalog/search signed-out redirects before protected content',async({page})=>{
 for(const path of ['/','/search?q=Oak']){await page.goto(path);await expect(page).toHaveURL(/\/sign-in$/);await expect(page.getByRole('heading',{name:"What's your kind of whisky?",exact:true})).toHaveCount(0);}
});

test('native GET search and family browse work without JavaScript',async({browser})=>{
 const context=await browser.newContext({javaScriptEnabled:false,baseURL:'http://localhost:3192'});const cookie='authjs.session-token';
 await context.addCookies([{name:cookie,value:await encode({secret,salt:cookie,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}}),url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);
 const page=await context.newPage();await page.goto('/');await expect(page.locator('.catalog-row')).toHaveCount(20);
 await page.getByRole('searchbox',{name:'Search whisky or distillery'}).fill('Synthetic Oak');await page.getByRole('searchbox',{name:'Search whisky or distillery'}).press('Enter');await expect(page).toHaveURL(/\/search\?q=/);await expect(page.locator('.catalog-row')).toHaveCount(3);
 await expect(page.locator('.catalog-row').first()).toHaveAttribute('href',/from=%2Fsearch/);await page.getByRole('link',{name:'Clear search',exact:true}).click();await expect(page).toHaveURL(/\/$/);await page.getByRole('link',{name:'Fruity',exact:true}).click();await expect(page).toHaveURL(/family=fruity/);await expect(page.locator('.catalog-row')).toHaveCount(15);await context.close();
});
