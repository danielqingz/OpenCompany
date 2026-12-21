// Exercise the office rail, version-specific annotations and sandbox pick mode without a provider.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.value=''}
  append(...nodes){this.children.push(...nodes)}
  replaceChildren(...nodes){this.children=nodes}
  setAttribute(k,v){this[k]=v}
  contains(node){return this===node}
  focus(){}
  showModal(){this.open=true}
  close(){this.open=false}
}
const nodes={},el=id=>nodes[id]??=new Element('div');
const state={run:{id:'r',status:'waiting',mode:'live',budget:500000,spent:100,held:0,goal:'日程'},
  agents:[{id:'coo',name:'负责人',status:'idle',department:'ops'}],
  tasks:[{id:'a',agent:'coo',title:'初稿',status:'done',deps:[]}],
  artifacts:[{task:'a',title:'日程',version:2,text:'周六下午'}],ledger:[],events:[],
  inbox:[{id:'b',kind:'design',title:'双栏',source:'a',status:'pending',affected:[]},
         {id:'a',kind:'direction',title:'提前',source:'a',status:'pending',affected:['coo'],reserve:1000}]};
let selection,posts=[];
const ctx=vm.createContext({document:{getElementById:el,createElement:t=>new Element(t)},
  window:{getSelection:()=>selection},setInterval(){},setTimeout:f=>f(),
  fetch:async(url,opt)=>{
    if(opt.body){
      const body=JSON.parse(opt.body);
      posts.push(body);
      state.inbox.find(i=>i.id===body.id).status='rejected';
    }
    return {ok:true,json:async()=>url==='/api/platforms'?{}:structuredClone(state)};
  }});
for(const f of ['flow','office','app'])vm.runInContext(fs.readFileSync('opencompany/web/'+f+'.js','utf8'),ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  await flush();
  assert.equal(el('queue').hidden,false);
  const first=el('requests').children[0];
  assert.equal(first.children[1].textContent,'提前');
  first.onclick();
  el('inbox').children[0].children.at(-1).children[1].onclick();
  await flush();
  assert.equal(posts[0].id,'a');
  assert.equal(el('sheet-title').textContent,'设计');
  assert.equal(el('requests').children.length,1);
  state.inbox=[{id:'v2',kind:'acceptance',status:'pending',source:'a',title:'验收'}];
  await ctx.refresh();
  el('requests').children[0].onclick();
  const card=el('inbox').children[0],draft=card.children[2],comment=card.children.at(-2);
  const [,text,quote]=draft.children;
  selection={anchorNode:text,focusNode:text,toString:()=>'周六下午'};
  text.onmouseup();
  quote.onclick();
  assert.equal(comment.value,'〔v2 原文〕周六下午\n');
  const send=card.children.at(-1).children[1];
  send.onclick();
  assert.equal(posts.length,1);
  comment.value+='改到上午';
  send.onclick();
  await flush();
  assert.deepEqual(posts[1],{id:'v2',approve:false,comment:'〔v2 原文〕周六下午\n改到上午'});
  assert.equal(el('queue').hidden,true);

  // Compare the rejected revision before the previous milestone. Keep all submitted text inert.
  const old={version:2,task:'old',text:'☕ 今天见。\n保留原文。'};
  const latest={version:3,task:'new',supersedes:'old',text:'☕ <img>？\n保留原文。',review_status:'needs_ceo'};
  const pair={...state,run:{...state.run,baseline:{version:1,text:'更早的文稿'}},artifacts:[old,latest]};
  assert.equal(ctx.previousDraft(pair,latest),old);
  assert.equal(ctx.previousDraft(pair,old),pair.run.baseline);
  const comparison=ctx.draftComparison(old,latest);
  assert.match(comparison.children[0].textContent,/v2 与 v3/);
  const [before,after]=comparison.children[1].children.map(column=>column.children[1].children);
  assert.equal(before[1].textContent,'今天见。');
  assert.equal(after[1].tag,'ins');
  assert.equal(after[1].textContent,'<img>？');
  assert.equal(after[2],'\n保留原文。');
  assert.deepEqual([...ctx.changedRange('🌱abc','🌳abc')],['','🌱','🌳','abc']);
  assert.deepEqual([...ctx.changedRange('abc','ab!c')],['ab','','!','c']);
  const approval=ctx.decision({id:'rev',kind:'acceptance',source:'new',detail:'仍需核对'},pair);
  assert.equal(approval.children[2].open,true);
  let copied,done;
  ctx.setTimeout=f=>{done=f;};
  ctx.navigator={clipboard:{writeText:async text=>{copied=text}}};
  const copy=ctx.copyDraft(latest.text,text);
  const pending=copy.onclick();
  assert.equal(copy.textContent,'复制文稿');
  await pending;
  assert.equal(copied,latest.text);
  assert.equal(copy.textContent,'已复制');
  done();
  ctx.navigator.clipboard.writeText=async()=>{throw Error('denied')};
  let selected;
  selection={selectAllChildren:node=>{selected=node}};
  await copy.onclick();
  assert.equal(selected,text);
  assert.match(copy.textContent,/手动复制/);

  const html=ctx.previewHTML({'index.html':'<html><body>test</body></html>'},'secret');
  const listeners={},messages=[],target={id:'reset',localName:'button',textContent:'清零',
    closest(){return this},getAttribute(){return null}};
  const parent={postMessage:m=>messages.push(m)};
  vm.runInNewContext(html.match(/<script>([\s\S]+?)<\/script>/)[1],{parent,
    addEventListener:(k,f)=>(listeners[k]??=[]).push(f),requestAnimationFrame:f=>f(),
    document:{currentScript:{remove(){}},body:{innerText:'test'}}});
  listeners.load[0]();
  listeners.message[0]({source:parent,data:{pick:true}});
  listeners.pointerup[0]({isTrusted:true});
  const click={isTrusted:true,target,preventDefault(){this.prevented=true},stopImmediatePropagation(){this.stopped=true}};
  listeners.click[0](click);
  assert.ok(click.prevented&&click.stopped);
  assert.deepEqual(messages.map(m=>m.status),['ready','selection']);
  assert.equal(messages[1].selection,'#reset 清零');
  listeners.pointerup[0]({isTrusted:true});
  assert.equal(messages[2].status,'tried');
  console.log('CEO queue, follow-on decision, quoted feedback and sandbox element selection passed');
})().catch(e=>{console.error(e);process.exitCode=1});
