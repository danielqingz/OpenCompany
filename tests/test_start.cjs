// Exercise the real launch form with a tiny DOM and no outbound requests.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Field {
  constructor(tag){this.tag=tag;this.value='';this.children=[]}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  setAttribute(k,v){this[k]=v}
  focus(){}
}
const nodes={};
for(const m of fs.readFileSync('opencompany/web/index.html','utf8').matchAll(/id="([^"]+)"/g))
  nodes[m[1]]=new Field();
const catalog={
  first:{name:'First',models:[{model:'small',input:1,output:2},{model:'large',input:3,output:4}]},
  second:{name:'Second',models:[{model:'writer',input:2,output:4}]},
  ollama:{name:'Ollama',models:[],needs_model:true,free:true}
};
catalog.openai=catalog.first;
delete catalog.first;
const calls=[];
const ctx=vm.createContext({
  document:{getElementById:id=>nodes[id],createElement:tag=>new Field(tag)},
  setInterval(){},confirm:()=>true,
  fetch:async(url,opt)=>{
    if(opt.body)calls.push([url,JSON.parse(opt.body)]);
    return {ok:true,json:async()=>url==='/api/platforms'?catalog:url.endsWith('/local-models')?['local-small']:{run:null}};
  }
});
for(const f of ['flow','office','app'])vm.runInContext(fs.readFileSync('opencompany/web/'+f+'.js','utf8'),ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  await flush();
  assert.equal(nodes.templates.children.length,6);
  nodes.templates.children[0].onclick();
  assert.match(nodes.goal.value,/手帐/);
  assert.equal(calls.length,0);
  nodes['local-model'].onclick();
  assert.equal(nodes.api.children[0].children[2].value,'local-small');
  assert.equal(nodes.api.children[0].children[3].hidden,true);
  const first=nodes.api.children[0].children[0];
  first.value='openai';
  first.onchange();
  nodes['company-name'].value=' 云笺 ';
  nodes.goal.value='小说工作室';
  nodes.staffing.value='7';
  nodes.staffing.onchange();
  nodes.budget.value='1';
  assert.match(nodes['team-hint'].textContent,/负责人.*确认/);
  assert.equal(nodes['studio'].innerHTML.match(/<title>/g).length,7);
  const submit=()=>nodes.start.onsubmit({preventDefault(){}});
  submit();
  const [platform,pick,,key,tools,,,,info]=nodes.api.children[0].children;
  assert.equal(info.hidden,true);
  pick.value='large';
  pick.onchange();
  tools.children[0].onclick();
  assert.equal(info.hidden,false);
  assert.match(info.children[0].textContent,/\$3/);
  tools.children[0].onclick();
  key.value='deleted-key';
  platform.onchange();
  assert.equal(key.value,'');
  pick.value='large';
  key.value='fake-key-one';
  nodes['add-api'].onclick();
  const row=nodes.api.children[1].children;
  assert.equal(row[0].value,'openai');
  assert.equal(row[1].value,'small');
  assert.match(row[3].placeholder,/复用/);
  row[0].value='second';
  row[0].onchange();
  submit();
  assert.equal(calls.length,0);
  row[3].value='fake-key-two';
  nodes['add-api'].onclick();
  nodes.api.children[2].children[4].children[1].onclick();
  assert.equal(nodes.api.children.length,2);
  submit();
  await flush();
  assert.deepEqual(calls,[['/api/company/start',{company_name:'云笺',mission:'小说工作室',budget:'1',team_size:7,office:true,
    confirm_team:true,connections:[{platform:'openai',model:'large',key:'fake-key-one'},
      {platform:'second',model:'writer',key:'fake-key-two'}],effort:'auto'}]]);
  assert.equal(key.value+row[3].value,'');
  nodes.staffing.value='';
  key.value='fake-key-one';
  row[3].value='fake-key-two';
  await submit();
  await flush();
  assert.equal(calls[1][1].effort,'auto');
  assert.equal('team_size' in calls[1][1],false);
  console.log('Launch: size, model prices, info, row validation, multi-key submission and clearing passed');
})().catch(e=>{console.error(e);process.exitCode=1});
