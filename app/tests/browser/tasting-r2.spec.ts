import {test,expect,type BrowserContext} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {encode} from 'next-auth/jwt';
const secret='offline-fixture-only-never-a-real-secret-123456789';
async function signIn(context:BrowserContext){const name='authjs.session-token',token=await encode({secret,salt:name,token:{sub:'google-fixture',email:'invited@example.test',name:'Alex'}});await context.addCookies([{name,value:token,url:'http://localhost:3192',httpOnly:true,sameSite:'Lax'}]);}
const origin='http://localhost:3192';
test('R2 no-op open cannot restore v1 over a newer server tasting from another device',async({page,context,browser})=>{
 await signIn(context);const id='fixture-catalog-039';
 const c=(await(await page.request.get(`/api/tastings?expression=${id}`)).json()).value;
 const payload={expressionId:id,releaseId:null,rating:6,picks:{nose:[],palate:[],finish:[]},notes:'',words:{nose:'Synthetic v1',palate:'',finish:''},ontologyVersion:c.ontologyVersion};
 expect((await page.request.post('/api/tastings',{headers:{origin},data:payload})).ok()).toBe(true);
 await page.goto(`/whisky/${id}`);await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();
 const editor=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await expect(editor.getByRole('radio',{name:'6',exact:true})).toHaveAttribute('aria-checked','true');
 await editor.getByRole('button',{name:'Close edit your tasting',exact:true}).click();
 const other=await browser.newContext();try{await signIn(other);expect((await other.request.post(origin+'/api/tastings',{headers:{origin},data:{...payload,rating:9.5,words:{nose:'Synthetic v2 from another device',palate:'',finish:''}}})).ok()).toBe(true);}finally{await other.close();}
 await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();
 await expect(editor.locator('.tasting-rating-value')).toHaveText('9.5 /10');await expect(editor.getByLabel('Nose, in your words')).toHaveValue('Synthetic v2 from another device');
 await expect(editor.getByText('Restored a draft kept on this device.',{exact:true})).toHaveCount(0);
 expect(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('drammerly:tasting:')))).toEqual([]);
 await editor.getByLabel('Nose, in your words').fill('Synthetic unsaved edit before sign-out');
 await editor.getByRole('button',{name:'Close edit your tasting',exact:true}).click();
 await page.request.delete('/api/tastings',{headers:{origin},data:{expressionId:id}});
 expect(await page.evaluate(()=>Object.keys(localStorage).some(k=>k.startsWith('drammerly:tasting:')))).toBe(true);
 await page.goto('/me');await page.getByRole('button',{name:'Sign out',exact:true}).click();await expect(page).toHaveURL(/\/sign-in$/);expect(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('drammerly:tasting:')))).toEqual([]);
});
for(const width of [360,390])for(const theme of ['light','dark'] as const){
 test(`R2 disabled Save and delete layout ${width} ${theme}`,async({page,context})=>{
  await signIn(context);await page.setViewportSize({width,height:width===360?740:844});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  const id='fixture-catalog-038';await page.request.delete('/api/tastings',{headers:{origin},data:{expressionId:id}});
  await page.goto(`/whisky/${id}`);await page.getByRole('button',{name:'Write a tasting',exact:true}).click();
  const editor=page.getByRole('dialog',{name:'Write a tasting',exact:true}),save=editor.getByRole('button',{name:'Save tasting',exact:true});await expect(save).toBeDisabled();
  const pale=await save.evaluate(el=>getComputedStyle(el).backgroundColor);await editor.getByRole('radio',{name:'8',exact:true}).click();await expect(save).toBeEnabled();expect(pale).not.toBe(await save.evaluate(el=>getComputedStyle(el).backgroundColor));
  await editor.getByRole('button',{name:'Clear rating',exact:true}).click();await expect(save).toBeDisabled();expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);
  await editor.getByRole('radio',{name:'8',exact:true}).click();await save.click();await page.getByRole('button',{name:'Back to the whisky',exact:true}).click();await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();
  const edit=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await edit.getByRole('button',{name:'Delete this tasting',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:/^Delete your tasting of/}),keep=dialog.getByRole('button',{name:'Keep it',exact:true}),del=dialog.getByRole('button',{name:'Delete',exact:true});
  await expect(keep).toBeFocused();const a=await del.boundingBox(),b=await keep.boundingBox(),row=await dialog.locator(':scope > div').boundingBox();expect(a!.y+a!.height).toBeLessThanOrEqual(b!.y);expect(Math.abs(a!.width-row!.width)).toBeLessThan(1);
  expect(await keep.evaluate(el=>{const s=getComputedStyle(el);return s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0;})).toBe(true);
  expect((await new AxeBuilder({page}).analyze()).violations).toEqual([]);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await del.click();await expect(page.getByRole('button',{name:'Write a tasting',exact:true})).toBeVisible();
 });
}
