import {validateMemberName,type NameError} from './member-name.ts';
export type ProfileError=NameError|'PICK_LIMIT'|'PICK_REQUIRED'|'PICK_INELIGIBLE'|'UNAVAILABLE';
export type FirstOpenInput={skip:boolean;picks:string[];displayName:string|null};
export function validateFirstOpen(input:unknown):{ok:true;value:FirstOpenInput}|{ok:false;error:ProfileError}{
 if(!input||typeof input!=='object'||Array.isArray(input))return {ok:false,error:'INVALID_INPUT'};
 const x=input as Record<string,unknown>;
 if(Object.keys(x).some(k=>!['skip','picks','displayName'].includes(k))||typeof x.skip!=='boolean'||!Array.isArray(x.picks)||x.picks.some(id=>typeof id!=='string'||!id||id.length>256))return {ok:false,error:'INVALID_INPUT'};
 if(x.picks.length>3)return {ok:false,error:'PICK_LIMIT'};
 if(new Set(x.picks).size!==x.picks.length||x.skip&&x.picks.length)return {ok:false,error:'INVALID_INPUT'};
 if(x.skip)return {ok:true,value:{skip:true,picks:[],displayName:null}};
 if(!x.picks.length)return {ok:false,error:'PICK_REQUIRED'};
 const name=validateMemberName({displayName:x.displayName});if(!name.ok)return name;
 return {ok:true,value:{skip:false,picks:x.picks as string[],displayName:name.value}};
}

export function personalBasis(tastings:number,picks:number):string{
 if(tastings>=3)return `Based on your ${tastings} rated tastings. A little more your kind of whisky.`;
 const parts=[picks?`${picks} ${picks===1?'pick':'picks'}`:'',tastings?`${tastings} ${tastings===1?'tasting':'tastings'}`:''].filter(Boolean);
 return parts.length?`Based on your ${parts.join(' and ')} so far. It sharpens as you taste.`:'Your next glass starts with a little about you.';
}
