import {validateTasting,type TastingInput,type TastingContext} from './tasting-contract.ts';
export const TASTING_DRAFT_PREFIX='drammerly:tasting:v1:';
export const tastingDraftKey=(member:string,id:string)=>TASTING_DRAFT_PREFIX+encodeURIComponent(member)+':'+encodeURIComponent(id);
export function encodeTastingDraft(input:TastingInput,reason:'edit'|'failed-save',recordedAt=Date.now()):string {
 return JSON.stringify({version:2,reason,recordedAt,input});
}
export function restoreTastingDraft(raw:string,context:TastingContext):TastingInput|null {
 try{
  const record=JSON.parse(raw);
  // Legacy un-timed records may have been produced by an unchanged open. Never restore them.
  if(record?.version!==2||!['edit','failed-save'].includes(record.reason)||!Number.isFinite(record.recordedAt)||record.recordedAt<=0||!record.input)return null;
  const input={...record.input,...(!Object.hasOwn(record.input,'notes')?{notes:''}:{})},parsed=validateTasting({...input,rating:input.rating===0?1:input.rating});
  if(!parsed.ok||input.expressionId!==context.expressionId)return null;
  if(context.own){const serverTime=Date.parse(context.own.updatedAt);if(!Number.isFinite(serverTime)||serverTime>record.recordedAt)return null;}
  return {...input,ontologyVersion:context.ontologyVersion};
 }catch{return null;}
}
export function clearTastingDrafts(storage:Pick<Storage,'length'|'key'|'removeItem'>){
 for(let i=storage.length-1;i>=0;i--){const key=storage.key(i);if(key?.startsWith(TASTING_DRAFT_PREFIX))storage.removeItem(key);}
}
