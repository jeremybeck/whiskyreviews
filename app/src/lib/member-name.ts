export const NAME_LIMIT=40;
export type NameError='NAME_EMPTY'|'NAME_TOO_LONG'|'NAME_CHARACTERS'|'INVALID_INPUT';
export type NameResult={ok:true;value:string}|{ok:false;error:NameError};
export const nameLength=(value:string)=>Array.from(value).length;
export function validateMemberName(input:unknown):NameResult{
 if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).length!==1||!Object.hasOwn(input,'displayName')||typeof (input as {displayName:unknown}).displayName!=='string')return {ok:false,error:'INVALID_INPUT'};
 const raw=(input as {displayName:string}).displayName;
 // Inspect before trimming: tabs/newlines and invisible format characters are not spaces.
 if(!/^[\p{L}\p{M}\p{N} .'’\-]*$/u.test(raw))return {ok:false,error:'NAME_CHARACTERS'};
 const value=raw.trim();if(!value)return {ok:false,error:'NAME_EMPTY'};
 if(nameLength(value)>NAME_LIMIT)return {ok:false,error:'NAME_TOO_LONG'};
 return {ok:true,value};
}
// Google may omit a name or supply an email. Never derive a public identity from email.
export function googleDisplayName(name:unknown):string{
 if(typeof name!=='string'||name.includes('@'))return 'Whisky friend';
 const parsed=validateMemberName({displayName:name});return parsed.ok?parsed.value:'Whisky friend';
}
export const NAME_MESSAGES:Record<NameError,string>={NAME_EMPTY:'Add a name friends will recognise.',NAME_TOO_LONG:'Use 40 characters or fewer.',NAME_CHARACTERS:'Use letters, numbers, spaces, apostrophes, hyphens or periods.',INVALID_INPUT:'Couldn’t save your name. Please try again.'};
