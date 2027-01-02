import {test,expect,type BrowserContext} from '@playwright/test';
import {encode} from 'next-auth/jwt';
const origin='http://localhost:3192',secret='offline-fixture-only-never-a-real-secret-123456789',id='fixture-catalog-041';
async function signIn(context:BrowserContext,member:string){const name='authjs.session-token';await context.addCookies([{name,value:await encode({secret,salt:name,token:{sub:`google-notes-${member}`,email:`notes-${member}@example.test`,name:'Synthetic'}}),url:origin,httpOnly:true,sameSite:'Lax'}]);}
test('unchanged sheet preserves hidden private Notes; stale posts fail without data loss; friends never receive Notes',async({page,context,browser})=>{
 await signIn(context,'owner');const reader=await browser.newContext();await signIn(reader,'reader');
 const remove=()=>context.request.delete(origin+'/api/tastings',{headers:{origin},data:{expressionId:id}});await remove();
 try{
  const c=(await(await context.request.get(origin+`/api/tastings?expression=${id}`)).json()).value,notes='  PRIVATE_BROWSER_NOTES_SENTINEL\nkeep unchanged.\t';
  const payload={expressionId:id,releaseId:null,rating:7,picks:{nose:['peaty'],palate:[],finish:[]},words:{nose:'Synthetic shared phase text',palate:'',finish:''},notes,ontologyVersion:c.ontologyVersion};
  expect((await context.request.post(origin+'/api/tastings',{headers:{origin},data:payload})).ok()).toBe(true);
  await page.goto(`/whisky/${id}`);await page.getByRole('button',{name:'Edit your tasting',exact:true}).click();const dialog=page.getByRole('dialog',{name:'Edit your tasting',exact:true});await expect(dialog).toBeVisible();await expect(dialog.getByLabel('Notes',{exact:true})).toHaveCount(0);
  await dialog.getByRole('radio',{name:'8',exact:true}).click();const sent=page.waitForRequest(r=>r.url().endsWith('/api/tastings')&&r.method()==='POST');await dialog.getByRole('button',{name:'Save changes',exact:true}).click();expect((await sent).postDataJSON().notes).toBe(notes);
  await expect(page.getByRole('button',{name:'Back to the whisky',exact:true})).toBeVisible();await page.getByRole('button',{name:'Back to the whisky',exact:true}).click();
  const current=(await(await context.request.get(origin+`/api/tastings?expression=${id}`)).json()).value;expect(current.own.notes).toBe(notes);expect(current.own.rating).toBe(8);
  const {notes:omitted,...stale}=payload;const rejected=await context.request.post(origin+'/api/tastings',{headers:{origin},data:stale});expect(await rejected.json()).toEqual({ok:false,error:'INVALID_INPUT'});
  expect((await(await context.request.get(origin+`/api/tastings?expression=${id}`)).json()).value.own.notes).toBe(notes);
  expect((await(await reader.request.get(origin+`/api/tastings?expression=${id}`)).json()).value.own).toBeNull();
  const shared=await reader.newPage();await shared.goto(origin+`/whisky/${id}/tastings?source=friends`);await expect(shared.locator('.friend-tasting')).toHaveCount(1);await expect(shared.getByText('Synthetic shared phase text',{exact:true})).toBeVisible();expect(await shared.content()).not.toContain('PRIVATE_BROWSER_NOTES_SENTINEL');
 }finally{await remove();await reader.close();}
});
