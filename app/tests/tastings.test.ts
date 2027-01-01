import {test} from 'node:test';
import assert from 'node:assert/strict';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import {tastingsView,allTastingsUrl,tastingsWhiskyUrl} from '../src/lib/tastings-navigation.ts';
import {TastingRows} from '../src/components/tasting-rows.tsx';
import {fixtureWhisky} from './support/fixture-whisky.ts';
test('tasting navigation retains validated catalog and whisky page context',()=>{
 const view=tastingsView({source:'reddit',after:'fixture-review-009',backAfter:'fixture-review-009',from:'/search?q=oak#catalog-row-fixture-expression-a'});
 const more=allTastingsUrl('old/id',view),u=new URL(more,'https://fixture.invalid');
 assert.equal(u.pathname,'/whisky/old%2Fid/tastings');assert.equal(u.searchParams.get('source'),'reddit');assert.equal(u.searchParams.get('after'),'fixture-review-009');assert.equal(u.searchParams.get('from'),view.from);
 assert.equal(new URL(allTastingsUrl('id',view,{source:'all',after:''}),'https://fixture.invalid').searchParams.has('after'),false);
 const back=new URL(tastingsWhiskyUrl('id',view),'https://fixture.invalid');assert.equal(back.searchParams.get('after'),view.backAfter);assert.equal(back.searchParams.get('from'),view.from);assert.equal(back.hash,'#tastings');
});
test('untrusted navigation cannot escape the app; malformed cursors reach reader bounds',()=>{
 for(const from of ['https://evil.invalid','//evil.invalid','/whisky/id','/\\evil.invalid'])assert.equal(tastingsView({from}).from,'/');
 assert.deepEqual(tastingsView({source:['reddit','all'],after:['a','b'],backAfter:'x'.repeat(257)}),{source:'all',after:'',backAfter:'',friendsAfter:'',from:'/'});
 assert.equal(tastingsView({after:'x'.repeat(257)}).after.length,257);
});
test('shared rows preserve original scales, source evidence, omission and safe links across bounded pages',async()=>{
 const first=await fixtureWhisky('fixture-expression-a','');assert.equal(first.state,'ready');if(first.state!=='ready')return;
 assert.equal(first.whisky.reviews.length,10);assert.equal(first.whisky.hasMore,true);
 const markup=renderToStaticMarkup(createElement(TastingRows,{data:first.whisky}));
 assert.match(markup,/8 on 0–10/);assert.match(markup,/80 on 0–100/);assert.match(markup,/noopener noreferrer/);assert.match(markup,/Reddit/);assert.doesNotMatch(markup,/<time|Friends|Write a tasting/);
 const next=await fixtureWhisky('fixture-expression-a',first.whisky.nextCursor!);assert.equal(next.state,'ready');if(next.state!=='ready')return;
 assert.equal(next.whisky.reviews.length,4);assert.equal(next.whisky.hasMore,false);assert.equal(new Set([...first.whisky.reviews,...next.whisky.reviews].map(r=>r.doc.review_id)).size,14);
 const empty=await fixtureWhisky('fixture-empty','');assert.equal(empty.state,'ready');if(empty.state==='ready')assert.equal(empty.whisky.reviews.length,0);
 const noRelease=await fixtureWhisky('fixture-unknown-release','');if(noRelease.state==='ready')assert.doesNotMatch(renderToStaticMarkup(createElement(TastingRows,{data:noRelease.whisky})),/Batch Fixture/);
 first.whisky.reviews[0].doc.permalink='https://evil.invalid/';assert.doesNotMatch(renderToStaticMarkup(createElement(TastingRows,{data:first.whisky})),/evil.invalid/);
});
