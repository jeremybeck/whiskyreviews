import {googleDisplayName} from './member-name.ts';
import type {TastingReveal} from './member-print.ts';
import { PHASES, type Phase, type Concept } from './whisky-data.ts';
export const TASTING_COPY = {
  privacy:(name?:string)=>`Friends can see your rating, flavours and words, as ${googleDisplayName(name)}.`,
  deletion:'Your fingerprint will update.',
  failed:'Couldn’t save your tasting. Your draft is kept on this device. Try again when you’re connected.',
};
export const MAX_NOTES_CHARS=2000;
export const MAX_WORDS_PER_PHASE=1000, MAX_PICKS_PER_PHASE=6, MAX_TASTING_BYTES=32768;
export interface TastingInput {expressionId:string;releaseId:string|null;rating:number;picks:Record<Phase,string[]>;words:Record<Phase,string>;notes:string;ontologyVersion:string}
export interface OwnTasting extends TastingInput {id:string;createdAt:string;updatedAt:string}
export interface SavedTasting extends OwnTasting {reveal:TastingReveal}
export interface ReleaseChoice {id:string;label:string}
export interface TastingContext {displayName?:string;expressionId:string;name:string;memberKey:string;ontologyVersion:string;concepts:Concept[];releases:ReleaseChoice[];own:OwnTasting|null}
export type TastingErrorCode='INVALID_INPUT'|'INVALID_RATING'|'INVALID_PICKS'|'NOTE_TOO_LONG'|'UNKNOWN_CONCEPT'|'CATALOG_CHANGED'|'EXPRESSION_NOT_FOUND'|'RELEASE_MISMATCH'|'CATALOG_CONFLICT'|'UNAVAILABLE'|'UNAUTHENTICATED'|'FORBIDDEN'|'TOO_LARGE'|'RATE_LIMITED';
export type TastingResult<T>={ok:true;value:T}|{ok:false;error:TastingErrorCode};
const keys=(x:unknown,wanted:string[]):x is Record<string,unknown>=>!!x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===wanted.length&&wanted.every(k=>Object.hasOwn(x,k));
export function validateTasting(input:unknown):TastingResult<TastingInput> {
 if(!keys(input,['expressionId','releaseId','rating','picks','words','notes','ontologyVersion']) || typeof input.expressionId!=='string'||!input.expressionId||input.expressionId.length>256 || (input.releaseId!==null&&(typeof input.releaseId!=='string'||!input.releaseId||input.releaseId.length>256)) || typeof input.ontologyVersion!=='string'||!input.ontologyVersion||input.ontologyVersion.length>256)return {ok:false,error:'INVALID_INPUT'};
 if(typeof input.notes!=='string')return {ok:false,error:'INVALID_INPUT'};
 if(Array.from(input.notes).length>MAX_NOTES_CHARS)return {ok:false,error:'NOTE_TOO_LONG'};
 if(typeof input.rating!=='number'||!Number.isFinite(input.rating)||input.rating<1||input.rating>10||!Number.isInteger(input.rating*2))return {ok:false,error:'INVALID_RATING'};
 if(!keys(input.picks,[...PHASES])||!keys(input.words,[...PHASES]))return {ok:false,error:'INVALID_INPUT'};
 for(const phase of PHASES){const ids=input.picks[phase];if(!Array.isArray(ids)||ids.length>MAX_PICKS_PER_PHASE||ids.some(id=>typeof id!=='string'||!id||id.length>256)||new Set(ids).size!==ids.length)return {ok:false,error:'INVALID_PICKS'};
  const words=input.words[phase];if(typeof words!=='string')return {ok:false,error:'INVALID_INPUT'};if(words.length>MAX_WORDS_PER_PHASE)return {ok:false,error:'NOTE_TOO_LONG'};
 }
 return {ok:true,value:input as unknown as TastingInput};
}
export const blankPicks=():Record<Phase,string[]>=>({nose:[],palate:[],finish:[]});
export const blankNotes=()=>'';
export const blankWords=():Record<Phase,string>=>({nose:'',palate:'',finish:''});
export function choiceLabel(c:Concept){return c.level==='other' ? c.family?`Other ${c.family}`:'Something else, not sure what':c.label;}
// Project storage metadata out before serializing a draft back to the strict write API.
export function draftFromContext(context:TastingContext):TastingInput {
 const own=context.own;
 return {expressionId:context.expressionId,releaseId:own?.releaseId??null,rating:own?.rating??0,
  picks:own?.picks??blankPicks(),words:own?.words??blankWords(),notes:own?.notes??blankNotes(),ontologyVersion:context.ontologyVersion};
}
