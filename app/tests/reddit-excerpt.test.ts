import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {cleanRedditExcerpt} from '../src/lib/clean-reddit-excerpt.ts';
import {excerptCases} from './support/reddit-excerpt-cases.ts';
const text=(input:string)=>cleanRedditExcerpt(input).map(p=>p.text).join('');
const expected={
 labels:'Nose: pear & oak. Palate: gentle spice. Finish: soft smoke.',
 mixed:'A sample dram Soft fruit and oak. Very rounded, with toast. Finish: cocoa.',
 links:'Nose: pear and oak.',javascript:'Palate: sweet oak and gentle spice.',
 html:'<b>Nose:</b> pear & oak. <script>alert("sample")</script>',
 cutBold:'Nose: peat and lemon. The palate opens with soft oak and warm honey',
 whitespace:'',oneLiner:excerptCases.oneLiner,
};
for(const [key,value] of Object.entries(expected))test(`approved excerpt: ${key}`,()=>{assert.equal(text(excerptCases[key as keyof typeof excerptCases]),value);});
test('only complete bold label spans keep medium emphasis; other formatting is text',()=>{
 assert.deepEqual(cleanRedditExcerpt('**Nose:** pear. **soft oak** and _smoke_.'),[{text:'Nose:',label:true},{text:' pear. soft oak and smoke.',label:false}]);
 assert.equal(text('**Nose: **pear'),'Nose: pear');assert.equal(text('**Nose**: pear __Palate:__ oak'),'Nose: pear Palate: oak');
 assert.deepEqual(cleanRedditExcerpt('**Nose: unclosed'),[{text:'Nose: unclosed',label:false}]);
 assert.equal(text('### Sample\n+ **bright** fruit\n1) _soft_ **oak**\n2. ~~smoke~~'),'Sample bright fruit soft oak smoke');
 assert.equal(text('A ***nested*** note and `code`.'),'A nested note and code.');
});
test('links retain words, discard any destination, and remove bare URL/autolink text',()=>{
 for(const url of ['https://notes.example.test/a(b)','javascript:alert("sample")','data:text/html,sample','custom:sample'])assert.equal(text(`[word](${url}) and [cut](https://notes.example.test/`),'word and cut');
 assert.equal(text('Pear https://notes.example.test, then oak.'),'Pear, then oak.');
 assert.equal(text('A <https://notes.example.test/a> www.example.test ftp://example.test mailto:sample@example.test note'),'A note');
 assert.equal(text('![label](javascript:alert(1))'),'label');
});
test('escapes/entities decode exactly once; unknown names and literal HTML remain text',()=>{
 assert.equal(text('\\*literal\\* and \\_marks\\_ &amp; **Nose:** oak'),'*literal* and _marks_ & Nose: oak');
 assert.equal(text('&amp;lt;b&amp;gt; &lt;b&gt; &#x1F943; &NotEqualTilde;'),'&lt;b&gt; <b> 🥃 &NotEqualTilde;');
 assert.equal(text('&#42;oak&#42; &#91;word&#93;(javascript:sample)'),' *oak* [word](javascript:sample)'.trim());
 assert.equal(text('&constructor; &toString; &MadeUp;'),'&constructor; &toString; &MadeUp;');
 assert.equal(text('&#0; &#xD800; &#1114112;'),'� � �');
 for(const [name,value] of Object.entries({amp:'&',lt:'<',gt:'>',quot:'"',apos:"'",nbsp:' ',hellip:'…',mdash:'—',ndash:'–',lsquo:'‘',rsquo:'’',ldquo:'“',rdquo:'”'}))assert.equal(text(`A &${name}; Z`),value===' '?'A Z':`A ${value} Z`);
 assert.equal(text('<b data-note="**literal**">&amp;</b>'),'<b data-note="**literal**">&</b>');
 assert.equal(text('\\&amp;'),'&amp;');
});
test('160-code-point cut drops a trailing partial word, short text and punctuation are unchanged',()=>{
 assert.equal(Array.from(excerptCases.cutWord).length,160);assert.match(text(excerptCases.cutWord),/…$/);
 const cut='Complete words '+ 'x'.repeat(145);assert.equal(cut.length,160);assert.equal(text(cut),'Complete words…');assert.equal(text('Complete words '+'9'.repeat(145)),'Complete words…');
 assert.equal(text('x'.repeat(159)),'x'.repeat(159));assert.equal(text('x'.repeat(160)),'…');
 assert.equal(text('x'.repeat(159)+'.'),'x'.repeat(159)+'.');assert.equal(text('🧪'.repeat(159)+'x'),'…');
 assert.deepEqual(cleanRedditExcerpt(excerptCases.whitespace),[]);assert.equal(text('  A\r\n\tB  '),'A B');
});
test('pathological 10k inputs and very long input are bounded before parsing',()=>{
 const inputs=['[','\\','**','_','&','<','(',']('].map(s=>s.repeat(10000)),veryLong='word '.repeat(200000);
 const start=performance.now();for(const input of [...inputs,veryLong])assert.ok(cleanRedditExcerpt(input).every(p=>typeof p.text==='string'&&typeof p.label==='boolean'));
 const elapsed=performance.now()-start;assert.ok(elapsed<100,`bounded excerpt parsing took ${elapsed}ms`);
 console.log(`pathological excerpt parsing: ${elapsed.toFixed(2)}ms for ${inputs.length} 10k+ strings and a 1M-character input`);
});
test('deterministic hostile-input fuzz produces only text/span data, never active markup',()=>{
 const tokens=['<script>alert(1)</script>','<img src=x onerror=sample>','[sample](javascript:alert(1))','**Nose:**','&#60;iframe&#62;','&amp;lt;','\\*','[','**','_','](','\\'];let state=12345;
 for(let n=0;n<500;n++){
  let input='';for(let i=0;i<30;i++){state=(Math.imul(state,1664525)+1013904223)>>>0;input+=tokens[state%tokens.length];}
  const parts=cleanRedditExcerpt(input);assert.deepEqual(cleanRedditExcerpt(input),parts);
  for(const p of parts){assert.deepEqual(Object.keys(p).sort(),['label','text']);assert.equal(typeof p.text,'string');assert.equal(typeof p.label,'boolean');}
  const html=renderToStaticMarkup(createElement('blockquote',null,parts.map((p,i)=>createElement('span',{key:i},p.text))));
  assert.doesNotMatch(html,/<(?:script|img|iframe|a|b|strong|button)(?:\s|>)/i);
 }
});
