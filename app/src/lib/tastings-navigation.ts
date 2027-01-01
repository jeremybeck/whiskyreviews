import {catalogFrom,type CatalogParams} from './catalog-navigation.ts';
export type TastingSource='all'|'reddit'|'friends';
export interface TastingsView {source:TastingSource;after:string;from:string;backAfter:string;friendsAfter?:string}
export function tastingsView(params:CatalogParams):TastingsView {
 const cursor=typeof params.after==='string'?params.after:'';
 const backAfter=typeof params.backAfter==='string'&&params.backAfter.length<=256?params.backAfter:'';
 return {source:params.source==='friends'?'friends':params.source==='reddit'?'reddit':'all',after:cursor,from:catalogFrom(params.from),backAfter,friendsAfter:typeof params.friendsAfter==='string'?params.friendsAfter:''};
}
export function allTastingsUrl(id:string,view:TastingsView,changes:Partial<TastingsView>={}):string {
 const v={...view,...changes},q=new URLSearchParams();
 if(v.source!=='all')q.set('source',v.source);if(v.friendsAfter)q.set('friendsAfter',v.friendsAfter);if(v.after)q.set('after',v.after);if(v.from!=='/')q.set('from',catalogFrom(v.from));if(v.backAfter)q.set('backAfter',v.backAfter);
 return `/whisky/${encodeURIComponent(id)}/tastings${q.size?'?'+q:''}`;
}
export function tastingsWhiskyUrl(id:string,view:TastingsView):string {
 const q=new URLSearchParams();if(view.backAfter)q.set('after',view.backAfter);if(view.from!=='/')q.set('from',catalogFrom(view.from));
 return `/whisky/${encodeURIComponent(id)}${q.size?'?'+q:''}#tastings`;
}
