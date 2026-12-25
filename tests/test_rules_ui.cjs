// The advanced panel loads the rules on demand, saves every box, can reset one, and edits token limits.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const e=()=>({children:[],value:'',append(...n){this.children.push(...n)},replaceChildren(...n){this.children=n},setAttribute(k,v){this[k]=v}});
const els={}, el=id=>els[id]??=e(), calls=[];
let view={names:{charter:'公司章程',review:'审核'},rules:{charter:'默认章程',review:'只看错别字'},edited:['review'],limits:{charter:800,review:1200},
  token_limits:{total:null,output:32000},token_defaults:{standard:{total:48000,output:16000},senior:{total:96000,output:32000}}};
const ctx=vm.createContext({document:{getElementById:el,createElement:e},setInterval(){},
  fetch:async(url,opt)=>{const body=opt.body&&JSON.parse(opt.body);calls.push([url,body]);if(url==='/api/rules'&&body?.token_limits)view.token_limits=body.token_limits;return {ok:true,json:async()=>url==='/api/rules'&&!opt.body?view:{run:null,agents:[],tasks:[],inbox:[],artifacts:[],events:[],ledger:[]}}}});
for(const f of ['flow.js','office.js','app.js'])vm.runInContext(fs.readFileSync('opencompany/web/'+f,'utf8'),ctx);
const settle=()=>new Promise(r=>setTimeout(r,20));
(async()=>{
  await settle();
  assert.ok(!calls.some(([url])=>url==='/api/rules'),'rules load only when the panel opens');
  el('advanced').hidden=true;
  await el('advanced-toggle').onclick();
  assert.equal(el('advanced').hidden,false);
  const [charter,review]=el('rule-fields').children;
  assert.equal(charter.children[0].textContent,'公司章程');
  assert.equal(charter.children[1].value,'默认章程');
  assert.equal(charter.children.length,2);
  assert.equal(review.children[0].textContent,'审核 · 已修改');
  charter.children[1].value='少说废话。';
  el('rules').onsubmit({preventDefault(){}});
  await settle();
  assert.deepEqual(calls.find(([url,body])=>url==='/api/rules'&&body)[1],{rules:{charter:'少说废话。',review:'只看错别字'}});
  assert.equal(el('rules-status').textContent,'已保存');
  el('rule-fields').children[1].children[2].onclick();
  await settle();
  assert.deepEqual(calls.filter(([url,body])=>url==='/api/rules'&&body).at(-1)[1],{reset:['review']});
  assert.equal(el('limit-total').placeholder,'默认 常规 48000 / 资深 96000');
  assert.equal(el('limit-output').value,'32000');
  el('limit-total').value='60000';
  el('token-limits').onsubmit({preventDefault(){}});
  await settle();
  assert.deepEqual(calls.filter(([url,body])=>url==='/api/rules'&&body).at(-1)[1],{token_limits:{total:60000,output:32000}});
  assert.equal(el('limits-status').textContent,'已保存');
  el('limit-output-unlimited').checked=true;
  el('limit-output-unlimited').onchange();
  assert.equal(el('limit-output').disabled,true);
  assert.equal(el('limit-output').value,'');
  el('token-limits').onsubmit({preventDefault(){}});
  await settle();
  assert.deepEqual(calls.filter(([url,body])=>url==='/api/rules'&&body).at(-1)[1],{token_limits:{total:60000,output:'unlimited'}});
  console.log('Advanced rules: lazy load, save, reset and token limits passed');
})().catch(e=>{console.error(e);process.exitCode=1});
