import {test} from 'node:test';
import assert from 'node:assert/strict';
import {buildLexicon} from '../src/lib/tasting-lexicon.ts';
import {normalise,matchWords,type MatchContext} from '../src/lib/tasting-match.ts';
import {concepts} from './support/tasting-match-cases.ts';
const lexicon=buildLexicon(concepts,[{term:'sweet',conceptIds:['honey','vanilla'],kind:'ask',line:2}]);
const context=(extra:Partial<MatchContext>={}):MatchContext=>({lexicon,selectedIds:[],mentions:{},phaseTastings:0,removed:[],...extra});
const ids=(text:string)=>matchWords(text,context()).selected.map(s=>s.conceptId);
for(const [raw,expected] of [['berries',['berry']],['glasses',['glass']],['apples',['apple']],['Fumé',['smoke']],['FUMÉ',['smoke']],['green apple apple',['green_apple','apple']],['repeat soaked maltese',[]],['fruity',['fruity']],['other smoke',['smoke']]] as [string,string[]][])test(`whole/plural/phrase matching: ${raw}`,()=>assert.deepEqual(ids(raw),expected));
test('normalisation and original UTF-16 spans preserve accents, case and apostrophes',()=>{
 assert.equal(normalise("FUMÉ, smoke’s"),'fume smokes');const r=matchWords('A Fumé and GREEN APPLE.',context());assert.equal(r.selected[0].term,'fume');assert.deepEqual(r.selected[0].span,{start:2,end:6});assert.equal(r.selected[1].text,'GREEN APPLE');
});
for(const negator of ['no','not','without','lacks'])for(const [middle,negated] of [['',true],['very',true],['one two',true],['one two three',false]] as const)test(`negation ${negator} / ${middle}`,()=>{
 const r=matchWords(`${negator} ${middle} smoke`,context());assert.equal(r.skipped.length,Number(negated));assert.equal(r.selected.length,Number(!negated));if(negated)assert.equal(r.skipped[0].text,`${negator} ${middle} smoke`);
});
for(const boundary of [',','.',';',':','!','?','(',')','\n','but','however'])test(`negation resets at ${JSON.stringify(boundary)}`,()=>assert.deepEqual(ids(`no${boundary==='but'||boundary==='however'?' ':''}${boundary} smoke`),['smoke']));
test('asks are never selected and candidates use count then UTF-8 byte order',()=>{
 assert.deepEqual(matchWords('sweet sweet',context({mentions:{vanilla:3,honey:3}})).asks[0].conceptIds,['honey','vanilla']);
 assert.deepEqual(matchWords('sweet',context({mentions:{vanilla:4,honey:3}})).asks[0].conceptIds,['vanilla','honey']);assert.deepEqual(ids('sweet'),[]);
 const cs=[...concepts,{concept_id:'\uE000',label:'Shared',level:'descriptor',family:'fruity'},{concept_id:'𐀀',label:'Shared',level:'descriptor',family:'fruity'}];assert.deepEqual(matchWords('shared',context({lexicon:buildLexicon(cs,[])})).asks[0].conceptIds,['\uE000','𐀀']);
});
test('removed pairs suppress only that term/concept; manual picks hold cap slots, overflow follows text',()=>{
 const r=matchWords('apple berry glass smoke salt',context({selectedIds:['oak','oak'],cap:3,removed:[{term:'apple',conceptId:'apple'}]}));assert.deepEqual(r.selected.map(s=>s.conceptId),['oak','berry','glass']);assert.deepEqual(r.overflow.map(s=>s.conceptId),['smoke','salt']);assert.equal(r.unmatched.length,0);assert.equal(r.selected[0].span,null);
 assert.deepEqual(matchWords('apple',context({selectedIds:['apple']})).selected.map(s=>s.conceptId),['apple']);assert.equal(matchWords('apple',context({cap:0})).overflow.length,1);
});
test('unmatched phrases preserve original source; stop words only disappear from reporting',()=>{
 const r=matchWords('A very velvet cloud and some quite odd stone, with a bit like oak',context());assert.deepEqual(r.unmatched.map(s=>s.text),['velvet cloud','odd stone']);assert.deepEqual(r.selected.map(s=>s.conceptId),['oak']);assert.equal(ids('no').length,0);
});
test('others are positive descriptor/subfamily counts only, thin phases hide them, selected/asked leave',()=>{
 const mentions={apple:4,berry:4,glass:3,unknown:10,fruity:20,honey:20,vanilla:20,smoke:0};
 assert.deepEqual(matchWords('',context({mentions,phaseTastings:4})).others,[]);
 assert.deepEqual(matchWords('apple sweet',context({mentions,phaseTastings:5})).others.map(s=>[s.conceptId,s.count,s.span]),[['berry',4,null],['glass',3,null]]);
});
test('determinism, no input mutation, empty input and long separator/text inputs remain bounded',()=>{
 const c=context({selectedIds:['oak'],mentions:{honey:1,vanilla:1},removed:[{term:'apple',conceptId:'apple'}]}),before=JSON.stringify(c),raw='Berries and sweet but no smoke, green apples';
 assert.equal(JSON.stringify(matchWords(raw,c)),JSON.stringify(matchWords(raw,c)));assert.equal(JSON.stringify(c),before);
 assert.deepEqual(matchWords(' \t\n',context()),{selected:[],asks:[],skipped:[],unmatched:[],overflow:[],others:[]});
 const long='apple and '.repeat(100),hostile='; , ( ) ! ? \n'.repeat(10000),start=performance.now();assert.deepEqual(ids(long),['apple']);assert.equal(matchWords(hostile,context()).selected.length,0);assert.ok(performance.now()-start<100);
});

test('plural-equivalent overlapping terms ask instead of silently preferring one',()=>{
 const cs=[...concepts,{concept_id:'different',label:'Berries',level:'descriptor',family:'fruity'}];const r=matchWords('berries',context({lexicon:buildLexicon(cs,[])}));assert.equal(r.selected.length,0);assert.deepEqual(r.asks[0].conceptIds,['berry','different']);
});

const negationContext=()=>context({lexicon:buildLexicon([...concepts,{concept_id:'peaty',label:'Peaty',family:'peaty',level:'family'}],[{term:'smoky',conceptIds:['smoke','peat'],kind:'ask',line:2}])});
import {negationCases} from './support/tasting-match-cases.ts';
for(const [text,selected,asks,skipped] of negationCases)test(`widened negation: ${text}`,()=>{
 const c=negationContext(),before=JSON.stringify(c),r=matchWords(text,c);
 assert.deepEqual(r.selected.map(x=>x.conceptId),selected);
 assert.deepEqual(r.asks.flatMap(x=>x.conceptIds),asks);
 assert.deepEqual(r.skipped.flatMap(x=>x.conceptIds),skipped);
 for(const item of [...r.skipped,...r.asks])assert.equal(text.slice(item.span!.start,item.span!.end),item.text);
 assert.equal(JSON.stringify(matchWords(text,c)),JSON.stringify(r));assert.equal(JSON.stringify(c),before);
 if(!selected.length&&!asks.length&&skipped.length)assert.deepEqual(r.unmatched,[]);
});
for(const n of ['no','not','without','lacks','lack','lacking','never','none','nor','neither','zero','minimal','hardly','barely','scarcely','absence','absent','missing','devoid','free of','isnt','arent','wasnt','werent','doesnt','dont','didnt','wont','cant','cannot','couldnt','wouldnt','shouldnt','hasnt','havent','hadnt','aint'])test(`all pre-negators: ${n}`,()=>{
 const r=matchWords(`${n} peat`,negationContext());assert.equal(r.selected.length,0);assert.equal(r.asks.length,0);assert.equal(r.skipped[0].text,`${n} peat`);assert.deepEqual(r.unmatched,[]);
});
for(const word of ['only','just','merely','simply'])test(`not ${word} asks`,()=>{
 const r=matchWords(`not ${word} peat`,negationContext());assert.equal(r.selected.length,0);assert.equal(r.skipped.length,0);assert.deepEqual(r.asks[0].conceptIds,['peat']);
});
test('post-free covers source span; punctuation separates it; hostile negation is bounded',()=>{
 const r=matchWords('PEAT-free',negationContext());assert.equal(r.skipped[0].text,'PEAT-free');assert.deepEqual(r.skipped[0].span,{start:0,end:9});assert.deepEqual(r.unmatched,[]);
 assert.deepEqual(ids('peat, free'),['peat']);assert.deepEqual(ids('peat however free'),['peat']);
 const start=performance.now();matchWords('no smoke or peat and '.repeat(50),negationContext());assert.ok(performance.now()-start<100);
});
