// Exercise our checked-in example only. Model-generated scripts are never run by Node.
const assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs');
const field=()=>({classList:{remove(){},add(){},toggle(){}},querySelector:()=>({})});
const buttons=[field(),field(),field()], fields={};
const document={
  getElementById:id=>fields[id]??=field(),
  querySelectorAll:()=>buttons,
  addEventListener(name,fn){this[name]=fn}
};
let opponent=0;
const ctx=vm.createContext({document,Math:{...Math,floor:Math.floor,max:Math.max,random:()=>opponent/3+.05}});
vm.runInContext(fs.readFileSync('examples/rock-paper-scissors/app.js','utf8'),ctx);
const expected=[['draw','you','cpu'],['cpu','draw','you'],['you','cpu','draw']];
for(let player=0;player<3;player++)for(opponent=0;opponent<3;opponent++){
  assert.equal(ctx.judge(player,opponent),expected[player][opponent]);
  buttons[player].onclick();
}
assert.equal(fields.round.textContent,'第 09 局');
assert.equal(fields.cpu.textContent,'03');
assert.equal(fields.you.textContent,'03');
assert.equal(fields.draw.textContent,'平局 3');
fields.clear.onclick();
assert.equal(fields.you.textContent,'00');
assert.equal(fields.cpu.textContent,'00');
assert.equal(fields.draw.textContent,'平局 0');
opponent=0;
document.keydown({key:'3'});
assert.match(fields.message.textContent,/你赢了/);
console.log('Rock paper scissors: all nine matchups, scores, reset and keyboard passed');
