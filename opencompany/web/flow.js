'use strict';
// The decision flow: who hands what to whom, where a review sits, and where the CEO decides.
const Flow=(()=>{
  const W=150, H=46, GAP_X=30, GAP_Y=14, PAD=6;
  const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  function fit(text,width,size){
    let used=0,out='';
    for(const c of String(text).replace(/\s+/g,' ')){
      used+=c.charCodeAt(0)>255?size:size*.56;
      if(used>width)return out+'…';
      out+=c;
    }
    return out;
  }
  function layout(s){
    const names=new Map(s.agents.map(a=>[a.id,a.name])), nodes=new Map();
    for(const t of s.tasks)nodes.set(t.id,{id:t.id,kind:t.review?'review':'task',title:t.title,
      who:names.get(t.agent)||t.agent,status:t.replaced_by?'superseded':t.status,
      deps:[...t.deps,...(t.gate?['d:'+t.gate]:[])]});
    // Legal reads the same draft as QA, but runs only once QA passes.
    const legalChecks=new Map();
    for(const t of s.tasks.filter(t=>t.review&&t.agent==='legal')){
      const source=t.deps[0];
      const qa=s.tasks.find(other=>other.review&&other.agent!=='legal'&&other.deps[0]===source);
      if(qa)nodes.get(t.id).deps.push(qa.id);
      legalChecks.set(source,t.id);
    }
    for(const i of s.inbox){
      // The task this decision holds back or released. A blocking decision sits beside its task.
      const next=s.tasks.find(t=>t.id===(i.blocking_task||i.task));
      const last=legalChecks.get(i.source);
      const deps=i.blocking_task&&next?next.deps:[last||i.check||i.source];
      nodes.set('d:'+i.id,{id:'d:'+i.id,kind:'ceo',title:i.title,who:i.by||'ceo',kindName:i.kind,
        status:i.superseded?'superseded':i.status,deps});
      if(next)nodes.get(next.id).deps.push('d:'+i.id);
      if(i.kind==='team' && i.status!=='rejected'){
        for(const job of s.tasks)if(job.deps.includes('plan'))nodes.get(job.id).deps.push('d:'+i.id);
      }
    }
    const all=[...nodes.values()];
    for(const n of all)n.deps=[...new Set(n.deps)].filter(d=>nodes.has(d)&&d!==n.id);
    const depth=new Map(), above=new Map(), open=new Set();
    function visit(n){
      if(depth.has(n.id))return;
      if(open.has(n.id)){depth.set(n.id,0);above.set(n.id,new Set());return;}
      open.add(n.id);
      let d=0;
      const up=new Set();
      for(const id of n.deps){
        visit(nodes.get(id));
        d=Math.max(d,depth.get(id)+1);
        up.add(id);
        for(const x of above.get(id))up.add(x);
      }
      depth.set(n.id,d);above.set(n.id,up);
    }
    all.forEach(visit);
    // Draw only the direct handoff. A dependency already reached through another is implied.
    for(const n of all)n.links=n.deps.filter(d=>!n.deps.some(e=>e!==d&&above.get(e).has(d)));
    const columns=[];
    for(const n of all)(columns[depth.get(n.id)]??=[]).push(n);
    const tallest=Math.max(1,...columns.map(c=>c.length));
    columns.forEach((column,x)=>column.forEach((n,y)=>{
      n.x=PAD+x*(W+GAP_X);
      n.y=PAD+(y+(tallest-column.length)/2)*(H+GAP_Y);
    }));
    // Where attention belongs: work in progress, else a decision waiting, else the latest step.
    const focus=all.find(n=>n.status==='running')||all.find(n=>n.kind==='ceo'&&n.status==='pending')||
      all.reduce((a,b)=>b.x>a.x?b:a,all[0]);
    return {nodes:all,focus:focus?focus.x+W/2:0,width:PAD*2+columns.length*(W+GAP_X)-GAP_X,height:PAD*2+tallest*(H+GAP_Y)-GAP_Y};
  }
  function svg(s,label){
    const {nodes,width,height}=layout(s), at=new Map(nodes.map(n=>[n.id,n]));
    const edges=nodes.flatMap(n=>n.links.map(id=>{
      const a=at.get(id), x1=a.x+W, y1=a.y+H/2, x2=n.x, y2=n.y+H/2, bend=(x2-x1)/2;
      return `<path class="edge ${n.status}" d="M${x1} ${y1}C${x1+bend} ${y1} ${x2-bend} ${y2} ${x2} ${y2}"/>`;
    }));
    const boxes=nodes.map(n=>{
      const shape=n.kind==='ceo'
        ? `<path d="M12 0H${W-12}L${W} ${H/2}L${W-12} ${H}H12L0 ${H/2}Z"/>`
        : `<rect width="${W}" height="${H}" rx="${n.kind==='review'?H/2:8}"/>`;
      const inset=n.kind==='task'?12:20;
      return `<g class="node ${n.kind} ${esc(n.status)}" transform="translate(${n.x} ${n.y})">`+
        `<title>${esc(n.title)}  ${esc(label(n.status))}</title>${shape}`+
        `<text x="${inset}" y="19">${esc(fit(n.title,W-inset*2,13))}</text>`+
        `<text class="who" x="${inset}" y="35">${esc(fit(n.kind==='ceo'?(n.who==='ceo'?'CEO':label(n.who))+'  '+label(n.kindName):n.who,W-inset*2,11))}</text></g>`;
    });
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${globalThis.I18N?.tr('决策流程')||'决策流程'}">`+
      edges.join('')+boxes.join('')+'</svg>';
  }
  return {layout,svg,focus:s=>layout(s).focus};
})();
if(typeof module==='object')module.exports=Flow;
