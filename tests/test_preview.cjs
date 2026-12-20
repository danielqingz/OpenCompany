const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = require('node:fs').readFileSync('docs/index.html','utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
assert.doesNotMatch(html,/<script src|<link |<iframe|fetch\(|localStorage|XMLHttpRequest/);
class Element {
  constructor(){this.children=[];this._text=''}
  set textContent(value){this._text=value;this.children=[]}
  get textContent(){return this._text+this.children.map(n=>n.textContent).join('')}
  setAttribute(k,v){this[k]=v}
  append(x){this.children.push(x)}
  replaceChildren(){this.textContent=''}
  focus(){}
  click(){this.onclick?.()}
}
async function run(path,language){
  const nodes = Object.fromEntries([...html.matchAll(/ id="([^"]+)"/g)].map(m=>[m[1],new Element()]));
  const document = {documentElement:{},createElement:()=>new Element(),
      getElementById:id=>nodes[id],querySelector:()=>new Element()};
  let saved;
  vm.runInNewContext(script,{document,Blob,navigator:{language},location:{origin:'null'},
    URL:{createObjectURL:b=>{saved=b;return 'blob:test'}},setTimeout(){}});
  const choose=yes=>nodes[yes?'yes':'no'].click();
  const people=()=>nodes.studio.innerHTML.match(/<title>/g).length;
  assert.equal(document.documentElement.lang,language);
  assert.match(nodes.credit.textContent,/Jiaqing Zhang.*@danielqingz/);
  assert.match(nodes.credit.textContent,language==='zh-CN'?/独立发起/:/independent project/);
  assert.equal(nodes.team['aria-current'],'step');
  assert.equal(nodes.no.hidden,true);
  assert.equal(people(),7);
  choose(true);
  nodes.back.click();
  assert.equal(nodes.team.className,'current');
  choose(true);
  choose(path[0]==='1');
  nodes.language.click();
  assert.notEqual(document.documentElement.lang,language);
  assert.match(nodes.evidence.innerHTML,/notebook/);
  nodes.language.click();
  choose(path[1]==='1');
  assert.match(nodes.evidence.textContent,/23:59/);
  choose(path[2]!=='1');
  nodes.back.click();
  choose(path[2]==='1');
  assert.equal(people(),path[2]==='1'?8:7);
  assert.match(nodes.evidence.textContent,/自动备份|backup/);
  choose(path[3]==='1');
  assert.equal(nodes.signoff['aria-current'],'step');
  assert.ok(nodes.draft.children.length>=5);
  choose(true);
  assert.equal(saved,undefined);
  choose(true);
  const file=await saved.text();
  for(const [i,rx] of [/月历|calendar/,/一张方照片|optional photo/,/iPad/,/\$10/].entries())
    assert.equal(rx.test(file),path[i]==='1',path+' '+rx);
  choose(false);
  assert.equal(nodes.team.className,'current');
  choose(true);choose(false);nodes.reset.click();
  assert.equal(nodes.team.className,'current');
  return file;
}
(async()=>{
  for(const lang of ['zh-CN','en']){
    const docs=new Set();
    for(let i=0;i<16;i++)docs.add(await run(i.toString(2).padStart(4,'0'),lang));
    assert.equal(docs.size,16);
  }
  console.log('Dayleaf: 16 outcomes × 2 languages, back, reset, approve and export passed');
})().catch(e=>{console.error(e);process.exitCode=1});
