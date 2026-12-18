// Drive the actual UI against snapshots produced by the offline Python scheduler.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const states = JSON.parse(execFileSync('python3',['-B','-c',`
from opencompany.runtime import Company
from tempfile import TemporaryDirectory
import json
with TemporaryDirectory() as root:
    company = Company(root+'/test.db', background=False)
    states = [company.snapshot()]
    company.sample()
    for choice in [True, True, True, True, True, False, True, None]:
        while company.tick():
            pass
        states.append(company.snapshot())
        if choice is not None:
            company.decide(states[-1]['inbox'][-1]['id'], choice, '改标题' if not choice else '')
    print(json.dumps(states,ensure_ascii=False))
`],{encoding:'utf8'}));
const html=fs.readFileSync('opencompany/web/index.html','utf8');
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.value=''}
  append(...n){this.children.push(...n)}
  replaceChildren(...n){this.children=n}
  setAttribute(k,v){this[k]=v}
  showModal(){this.open=true}
  close(){this.open=false}
  focus(){this.focused=true}
  scrollIntoView(){this.scrolled=true}
}
const nodes={};
for(const m of html.matchAll(/id="([^"]+)"/g))nodes[m[1]]=new Element();
function el(id){assert.ok(nodes[id],id);return nodes[id]}
let step=0;
const ctx=vm.createContext({
  document:{getElementById:el,createElement:tag=>new Element(tag)},
  setInterval(){},
  fetch:async(url,opt)=>{
    if(opt.body){
      const body=JSON.parse(opt.body);
      assert.equal(url,'/api/company/decision');
      assert.equal(body.id,states[step].inbox.at(-1).id);
      assert.equal(body.approve,step!==6);
      if(step===6)assert.equal(body.comment,'改标题');
      step++;
    }
    return {ok:true,json:async()=>states[step]};
  }
});
for(const f of ['flow.js','office.js','app.js'])vm.runInContext(fs.readFileSync('opencompany/web/'+f,'utf8'),ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  await flush();
  assert.equal(el('launch').hidden,false);
  assert.match(el('studio').innerHTML,/<svg/);
  el('start').onsubmit({preventDefault(){}});
  assert.ok(!el('setup').open);
  assert.equal(step,0,'an empty goal cannot submit a paid run');
  assert.equal(nodes.sample,undefined);
  step=1; // An existing project can still be loaded.
  await ctx.refresh();
  await flush();
  for(const caption of ['确认开工','允许补写','照片页','加一位测试员','同意 $10 计划','退回修改','验收并完成']){
    assert.ok(!el('decision-panel').open);
    const seat=el('seats').children.find(n=>n.className==='asking');
    assert.equal(seat.children[0].children[0].textContent,states[step].inbox.at(-1).title);
    seat.onclick();
    assert.equal(el('decision-panel').open,true);
    const card=el('inbox').children[0];
    assert.match(card.children[0].children[0].innerHTML,/<svg/);
    assert.equal(el('seats').children.length,step<5?7:8);
    assert.match(el('room').innerHTML,/oc-signal/);
    if(step>1)assert.match(el('handoff').textContent,/^.+ → .+$/);
    assert.equal(el('attention').textContent,'1 项待批');
    assert.equal(el('cost-panel').hidden,true);
    assert.equal(el('notes-panel').hidden,true);
    const pos=[null,0,2,3,2,5,2,2][step];
    if(step===1)assert.equal(el('team-tools').hidden,true);
    if(step===5){
      assert.equal(el('chat-panel').hidden,false);
      assert.ok(el('chat').children.some(n=>n.children[1].textContent.includes('换机')));
    }
    assert.equal(seat,el('seats').children[pos]);
    assert.match(seat.title,/等你决定/);
    const button=card.children.find(n=>n.className?.startsWith('actions')).children.find(n=>n.textContent===caption);
    assert.ok(button,caption);
    if(step===6){
      button.onclick();
      assert.equal(step,6);
      card.children.find(n=>n.tag==='textarea').value='改标题';
    }
    button.onclick();
    await flush();
  }
  assert.equal(el('result-panel').hidden,false);
  el('attention').onclick();
  assert.ok(el('result-panel').focused);
  assert.ok(el('seats').children.every(n=>n.title.includes('已完成')));
  assert.match(el('result').children[0].children[1].textContent,/平板分屏/);
  const report=el('result').children[1].children[2].textContent;
  assert.match(report,/Offline sample/);
  assert.match(report,/Team size — 8/);
  assert.match(report,/sign-off\) — 7/);
  assert.match(report,/Revision requests — 2/);
  assert.doesNotMatch(report,/改标题|小满|平板分屏|读书会/);
  const live=structuredClone(states.at(-1));
  Object.assign(live.run,{mode:'live',spent:12345,held:21750,goal:'private goal'});
  const receipt=ctx.projectSummary(live);
  assert.match(receipt,/\$0\.012345/);
  assert.match(receipt,/\$0\.02175/);
  assert.doesNotMatch(receipt,/private goal|改标题|小满|平板分屏|Offline sample/);
  assert.equal(el('decision-panel').open,false);
  assert.equal(el('new').hidden,false);
  console.log('CEO workspace: restore old run, choice, hire, revise, accept and document preview passed');
})().catch(e=>{console.error(e);process.exitCode=1});
