'use strict';
const names=['石头','剪刀','布'];
const byId=id=>document.getElementById(id);
const buttons=[...document.querySelectorAll('[data-move]')];
const digits=n=>String(n).padStart(2,'0');
const hands=[
  'M4 16V10H6V8H10V7H14V8H18V10H21V17H19V19H17V22H8V20H6V16Z',
  'M4 16V12H7V11H9L5 4V2H8L12 9L16 2H19V5L16 11H19V13H21V17H19V19H17V22H8V20H6V16Z',
  'M4 16L1 11V9H3L7 13V5H10V10H11V2H14V10H15V4H18V11H19V7H22V16H20V18H18V20H17V22H8V20Z'
];
function sprite(n){
  const lines=['M7 9V13H10V9M10 13H14V9M14 13H18V10M4 14H12V16H10V18',
    'M5 13H12V16H10V18M12 16H16V12M16 16H19V14',
    'M7 13H11V15H13V18M15 13H18'][n];
  return '<svg viewBox="0 0 24 24" shape-rendering="crispEdges" role="img" aria-label="'+names[n]+'">'+
    '<path d="'+hands[n]+'" fill="currentColor" stroke="#141226" stroke-width="1.6"/>'+
    '<path d="'+lines+'" fill="none" stroke="#191731" stroke-width="1.2"/>'+
    '<path d="M8 18H17V20H8Z" fill="#191731" opacity=".25"/><path d="M9 20H16" stroke="#fff9de"/></svg>';
}
function judge(player,computer){
  return player===computer?'draw':(player+1)%3===computer?'you':'cpu';
}
let count;
function score(){
  byId('you').textContent=digits(count.you);
  byId('cpu').textContent=digits(count.cpu);
  byId('draw').textContent='平局 '+count.draw;
  byId('round').textContent='第 '+digits(Math.max(1,count.you+count.cpu+count.draw))+' 局';
}
function reset(){
  count={you:0,cpu:0,draw:0};
  score();
  for(const id of ['left','right'])byId(id).innerHTML=sprite(0);
  for(const button of buttons)button.classList.remove('picked');
  byId('message').textContent='选一招，开局！';
}
function play(move){
  const computer=Math.floor(Math.random()*3);
  const winner=judge(move,computer);
  count[winner]++;
  score();
  [move,computer].forEach((n,i)=>{
    const hand=byId(i?'right':'left');
    hand.innerHTML=sprite(n);
    hand.classList.remove('hit');
    void hand.offsetWidth;
    hand.classList.add('hit');
  });
  buttons.forEach((b,i)=>b.classList.toggle('picked',i===move));
  byId('message').textContent=({you:'你赢了！',cpu:'电脑赢了',draw:'平局！'})[winner]+
    '  你出'+names[move]+'，电脑出'+names[computer]+'。';
}
buttons.forEach((b,i)=>{
  b.querySelector('span').innerHTML=sprite(i);
  b.onclick=()=>play(i);
});
byId('clear').onclick=reset;
document.addEventListener('keydown',e=>{
  if(!e.repeat&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&/^[123]$/.test(e.key))play(Number(e.key)-1);
});
reset();
