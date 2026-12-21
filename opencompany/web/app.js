'use strict';
const $ = id => document.getElementById(id);
const labels = {
  running:'运行中', paused:'已暂停', waiting:'等待决策', needs_key:'需要 API Key',
  completed:'已完成', failed:'失败', queued:'待执行', done:'已完成', cancelled:'已取消',
  skipped:'已跳过', stopped:'已结束', pending:'待批', approved:'已批准', rejected:'已拒绝',
  accepted:'已验收', needs_ceo:'待 CEO 判断', superseded:'已替换', draft:'工作稿', acceptance:'验收',
  team:'分工',intake:'资料',brief:'简报',direction:'方向', design:'设计', hire:'招聘', budget:'薪资预算', publish:'发布',
  external_spend:'外部支出', standard:'常规', senior:'资深', idle:'待命', working:'工作中',
  review:'审核中', approval:'等你决定', reserved:'已预留', uncertain:'薪资待确认', settled:'已结算',
  product:'产品', engineering:'工程', qa:'测试', data:'数据', legal:'法务', finance:'财务',
  marketing:'市场', hr:'人事', ops:'运营'
};
const label = x => labels[x] || x || '—';
const usd = x => Number.isFinite(x) ? '$'+(x/1e6).toFixed(6).replace(/(\.[0-9]{2}.*?)0+$/,'$1') : '—';
const closed = run => ['completed','failed','stopped'].includes(run.status);
let busy=false, version=0, snapshot='', archive='', creating=false, platforms={};
const notes = new Map();
const companyName = run => run.company_name || (run.sample_version===2?'小满手帐':'OpenCompany');

function elem(tag, text='', cls='') {
  const n=document.createElement(tag);
  n.textContent=text;
  n.className=cls;
  return n;
}
function button(caption, click, cls='') {
  const b=elem('button',caption,cls);
  b.type='button';
  b.onclick=click;
  return b;
}
function row(title, body) {
  const n=elem('div','','lineitem');
  n.append(elem('strong',title),elem('p',body));
  return n;
}
function list(id,items,project,empty) {
  $(id).replaceChildren(...(items.length ? items.map(project) : [elem('p',empty,'muted')]));
}
function downloadFile(text, name, type='text/markdown;charset=utf-8') {
  const href=URL.createObjectURL(new Blob([text],{type}));
  const link=elem('a');
  link.href=href;
  link.download=name;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(href),2000);
}
function withMeta(title,meta){
  const heading=elem('span','','with-meta');
  heading.append(elem('span',title),elem('small',meta));
  return heading;
}
function sectionTitle(id,title,count){
  $(id).replaceChildren(withMeta(title,String(count)));
}
function statusRow(title,state,body){
  const line=row('',body);
  line.children[0].append(withMeta(title,state));
  return line;
}
// App code is data until the CEO explicitly starts an opaque-origin sandbox.
function previewHTML(files, token){
  const policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; worker-src 'none'";
  const probe=`<script>(()=>{
    const send=(status,selection)=>parent.postMessage({preview:'${token}',status,selection},'*');
    let picking=false;
    addEventListener('message',e=>{
      if(e.source===parent && typeof e.data?.pick==='boolean')picking=e.data.pick;
    });
    addEventListener('click',e=>{
      if(!picking||!e.isTrusted)return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const el=e.target.closest('button,a,label,[role="button"]')||e.target;
      const tag=el.localName;
      const where=el.id?'#'+el.id:tag+'['+(Array.from(document.getElementsByTagName(tag)).indexOf(el)+1)+']';
      const text=el.getAttribute('aria-label')||el.getAttribute('alt')||el.textContent||'';
      picking=false;
      send('selection',[where.slice(0,64),text.trim().slice(0,64)].join(' '));
    },true);
    let failed=false;
    function fail(){failed=true;send('error')}
    addEventListener('error',fail,true);
    addEventListener('unhandledrejection',fail);
    addEventListener('securitypolicyviolation',fail);
    addEventListener('load',()=>requestAnimationFrame(()=>{
      if(failed)return;
      if(!document.body || !(document.body.innerText.trim() || document.querySelector('canvas,svg,img,input,button')))return fail();
      send('ready');
      const test=e=>{if(e.isTrusted&&!failed&&!picking)send('tried')};
      for(const type of ['click','keydown','pointerup'])addEventListener(type,test,true);
    }));
    document.currentScript.remove();
  })()</script>`;
  let html=files['index.html'].replace(/^<!doctype\s+html>/i,'');
  if(files['style.css'])html=html.replace('<link rel="stylesheet" href="style.css">',()=>'<style>'+files['style.css']+'</style>');
  if(files['app.js'])html=html.replace('<script src="app.js"></script>',()=>'<script>'+files['app.js']+'</script>');
  return '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+policy+'">'+probe+html;
}
function appView(a,runId,onReady,annotate){
  const box=elem('section','','app-delivery'), bar=elem('div','','app-controls');
  const stage=elem('div'), status=elem('small'), code=elem('details');
  status.setAttribute('role','status');
  code.append(elem('summary','查看源码'));
  for(const [name,text] of Object.entries(a.files)){
    code.append(elem('strong',name),elem('pre',text));
  }
  const zip=elem('a','下载项目 ZIP');
  zip.href='/api/project/'+encodeURIComponent(runId)+'/'+encodeURIComponent(a.task)+'.zip';
  zip.download='OpenCompany-v'+a.version+'.zip';
  const pick=button('批注元素',null,'annotate');
  pick.hidden=true;
  const play=button('运行应用',()=>{
    const frame=elem('iframe'), token=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
    frame.title='应用预览 v'+a.version;
    frame.setAttribute('sandbox','allow-scripts');
    frame.setAttribute('referrerpolicy','no-referrer');
    frame.setAttribute('allow',"camera 'none'; microphone 'none'; geolocation 'none'; clipboard-read 'none'; clipboard-write 'none'");
    let failed=false, picking=false;
    pick.hidden=true;
    pick.textContent='批注元素';
    pick.setAttribute('aria-pressed','false');
    function setPicking(value){
      picking=value;
      pick.textContent=value?'取消选取':'批注元素';
      pick.setAttribute('aria-pressed',String(value));
      frame.className=value?'picking':'';
      frame.contentWindow.postMessage({pick:value},'*');
    }
    pick.onclick=()=>setPicking(!picking);
    const receive=e=>{
      if(e.source!==frame.contentWindow||e.origin!=='null'||e.data?.preview!==token||failed)return;
      const state=e.data.status;
      if(state==='selection'&&picking&&annotate&&typeof e.data.selection==='string'){
        setPicking(false);
        annotate('元素',e.data.selection.slice(0,132));
      }else if(state==='error'){
        pick.hidden=true;
        failed=true;
        status.textContent='运行出错，请退回修改';
        onReady?.(false);
      }else if(state==='ready'||state==='tried'){
        pick.hidden=!annotate;
        const ok=!a.interactive||state==='tried';
        status.textContent=ok?'':(onReady?'请试用后验收':'');
        onReady?.(ok);
      }
    };
    const observer=new MutationObserver(()=>{
      if(!frame.isConnected){
        window.removeEventListener('message',receive);
        observer.disconnect();
      }
    });
    onReady?.(false);
    status.textContent='正在加载…';
    window.addEventListener('message',receive);
    frame.srcdoc=previewHTML(a.files,token);
    stage.replaceChildren(frame);
    observer.observe(document.body,{childList:true,subtree:true});
    play.textContent='重新运行';
  },'primary');
  bar.append(play,pick,zip,status);
  box.append(bar,stage,code);
  return box;
}
function deliveryBill(bill){
  const box=elem('details','','delivery-bill');
  box.append(elem('summary','本版 '+usd(bill.settled)+(bill.uncertain?'　待确认 '+usd(bill.uncertain):'')));
  for(const [field,name] of Object.entries({preparation:'前期工作',writing:'交付',review:'审核',legal:'法务',reserved:'预留'})){
    if(bill[field])box.append(withMeta(name,usd(bill[field])));
  }
  box.append(withMeta('调用次数',String(bill.calls)));
  return box;
}
function copyDraft(text, preview, comparison){
  let timer;
  const copy=button('复制文稿',async()=>{
    if(copy.disabled)return;
    if(timer)clearTimeout(timer);
    copy.disabled=true;
    try{
      await navigator.clipboard.writeText(text);
      copy.textContent='已复制';
      copy.className='copy-draft copied';
    }catch{
      // Native webviews may deny clipboard access. Leave the real text selected for Cmd/Ctrl+C.
      const selection=window.getSelection();
      if(selection?.selectAllChildren){
        selection.selectAllChildren(comparison?.open && comparison.currentText || preview);
        copy.textContent='已选中，请手动复制';
      }else copy.textContent='请手动复制';
      copy.className='copy-draft manual';
    }finally{
      copy.disabled=false;
      timer=setTimeout(()=>{copy.textContent='复制文稿';copy.className='copy-draft';},2200);
    }
  },'copy-draft');
  copy.setAttribute('aria-live','polite');
  return copy;
}

function previousDraft(s,a){
  if(!a||a.files)return;
  const prior=a.supersedes && s.artifacts.find(old=>old.task===a.supersedes);
  return prior || s.run.baseline;
}

// Linear, bounded even for long manuscripts. Mark the range from first to last change.
function changedRange(before,after){
  const a=Array.from(before), b=Array.from(after), limit=Math.min(a.length,b.length);
  let left=0,right=0;
  while(left<limit && a[left]===b[left])left++;
  while(right<limit-left && a[a.length-1-right]===b[b.length-1-right])right++;
  return [a.slice(0,left).join(''),a.slice(left,a.length-right).join(''),
          b.slice(left,b.length-right).join(''),a.slice(a.length-right).join('')];
}
function draftComparison(old,current){
  const details=elem('details','','draft-comparison');
  details.append(elem('summary','对比 v'+old.version+' 与 v'+current.version));
  if(old.text===current.text){
    details.append(elem('p','正文未变'));
    return details;
  }
  const [start,removed,added,end]=changedRange(old.text,current.text);
  const pair=elem('div','','draft-pair');
  for(const [version,change,kind] of [[old.version,removed,'del'],[current.version,added,'ins']]){
    const column=elem('div'), body=elem('pre');
    body.append(start,elem(kind,change),end);
    column.append(elem('small','v'+version),body);
    pair.append(column);
    if(kind==='ins')details.currentText=body;
  }
  details.append(pair);
  details.ontoggle=()=>{
    if(!details.open)return;
    for(const column of pair.children){
      const pre=column.children[1], mark=pre.querySelector('del,ins');
      pre.scrollTop=Math.max(0,mark.offsetTop-pre.clientHeight/3);
    }
  };
  return details;
}
function documentView(a, expanded=false, runId, onReady, annotate, previous) {
  const d=elem(expanded?'div':'details','','lineitem');
  const heading=elem(expanded?'strong':'summary');
  heading.append(withMeta(a.title,'v'+(a.version||1)+'  '+label(a.review_status)));
  d.append(heading);
  if(a.costs)d.append(deliveryBill(a.costs));
  if(a.files){
    d.append(appView(a,runId,onReady,annotate),elem('p',a.text,'muted'));
    return d;
  }
  const comparison=previous && draftComparison(previous,a);
  if(comparison)d.append(comparison);
  const text=elem('pre',a.text);
  d.append(text);
  if(annotate){
    let selection='';
    const quote=button('批注选区',()=>annotate('原文',selection),'annotate');
    quote.disabled=true;
    for(const area of [text,comparison?.currentText].filter(Boolean)){
      area.onmouseup=area.onkeyup=area.ontouchend=()=>{
        const range=window.getSelection();
        selection=range&&area.contains(range.anchorNode)&&area.contains(range.focusNode)?range.toString().trim():'';
        quote.disabled=!selection;
      };
    }
    d.append(quote);
  }
  d.append(copyDraft(a.text,text,comparison),button('下载文稿',()=>downloadFile(a.text,'OpenCompany-'+a.task+'-v'+(a.version||1)+'.md')));
  return d;
}
// Only counts and amounts. Never interpolate project text, prompts, names or IDs.
function projectSummary(s) {
  const sample=s.run.mode==='sample';
  const decisions=s.inbox.filter(i=>!i.by&&['approved','rejected'].includes(i.status));
  const counts=[
    ['Team size',s.agents.filter(a=>a.status!=='removed').length],
    ['Completed tasks',s.tasks.filter(t=>t.status==='done').length],
    ['CEO decisions (including sign-off)',decisions.length],
    ['Revision requests',s.events.filter(e=>e.kind==='rework').length],
    ['Estimated model spend',usd(s.run.spent)],
    ['Unconfirmed charges reserved',usd(s.run.held)]
  ];
  return ['# OpenCompany', sample?'Offline sample with prewritten copy and no model calls.':'Local project accepted by the CEO.',
          ...counts.map(([k,v])=>'- '+k+' — '+v),
          'No external publishing or payments were executed.'].join('\n');
}
function summaryView(s) {
  const d=elem('details','','lineitem');
  const text=projectSummary(s);
  d.append(elem('summary','英文摘要'),elem('small','仅含统计和薪资'),
           elem('pre',text),button('下载摘要',()=>downloadFile(text,'OpenCompany-summary.md')));
  return d;
}
function iteratePanel(r,result){
  const box=elem('details','','iterate'), goal=elem('textarea'), budget=elem('input');
  goal.rows=2;
  goal.maxLength=4000;
  goal.placeholder=result.files?'下一版想改什么？':'这版文稿还想怎么改？';
  goal.setAttribute('aria-label','下一版要求');
  budget.inputMode='decimal';
  budget.value=String(r.budget/1e6);
  budget.setAttribute('aria-label','下一版预算（美元）');
  const line=elem('div','','iteration-actions');
  line.append(elem('span','预算 $'),budget,button('查看分工',()=>{
    if(!goal.value.trim()){goal.focus();return;}
    action('/next',{goal:goal.value.trim(),budget:budget.value.trim(),based_on:r.id});
  },'primary'));
  box.append(elem('summary','基于这版继续'),goal,line);
  return box;
}
function compareRelease(r, current){
  const base=r.baseline, box=elem('details','','compare-release');
  box.append(elem('summary','对比 v'+base.version+'　'+current.changes.join('、')+' 已更改'));
  for(const [name,part] of Object.entries(current.excerpts||{})){
    const diff=elem('div','','release-diff');
    diff.append(elem('small',name+'　首处变化'));
    if(part.before)diff.append(elem('pre','− '+part.before,'removed'));
    if(part.after)diff.append(elem('pre','+ '+part.after,'added'));
    box.append(diff);
  }
  if(base.files){
    box.append(appView({task:base.task,files:base.files,version:base.version,
                       interactive:base.interactive},base.run));
  }else {
    const old=elem('details');
    old.append(elem('summary','上一版全文'),elem('pre',base.text));
    box.append(old);
  }
  return box;
}
function impact(i,s){
  const names=(i.affected||[]).map(id=>s.agents.find(a=>a.id===id)?.name).filter(Boolean);
  return [
    names.length&&i.kind!=='team'?'影响 '+names.join('、'):'',
    !i.candidate&&Number.isFinite(i.reserve)?'执行预留 '+usd(i.reserve):''
  ].filter(Boolean).join('　');
}
function queueCard(i,s){
  const entry=button('',()=>openSheet('request',i.id),'queue-item');
  const amount=i.amount??i.reserve??i.estimate;
  const meta=elem('small',sender(s,i));
  if(Number.isFinite(amount)&&s.run.mode==='live'){
    const prefix=i.kind==='team'?'预计 ':i.amount!=null?'':'预留 ';
    meta.append(elem('span',prefix+usd(amount)));
  }
  entry.append(meta,elem('strong',i.title));
  if(i.affected?.length && i.kind!=='team')entry.append(elem('small','影响 '+i.affected.length+' 个岗位'));
  return entry;
}
function renderQueue(s,pending){
  const queue=$('queue'),list=$('requests');
  queue.hidden=!pending.length;
  const key=JSON.stringify(pending);
  if(list.token===key)return;
  list.token=key;
  const arrivals=new Set(pending.map(i=>i.id));
  list.replaceChildren(...pending.map(i=>{
    const card=queueCard(i,s);
    if(list.seen && !list.seen.has(i.id))card.className+=' arriving';
    return card;
  }));
  list.seen=arrivals;
}
function decision(i,s) {
  const sample=s.run.mode==='sample';
  const team=i.kind==='team', journal=sample&&s.run.sample_version===2;
  const final=i.kind==='acceptance';
  const source=s.artifacts.find(a=>a.task===i.source);
  const web=final&&source?.files;
  let ready=false;
  const detail=[
    i.detail, !sample&&impact(i,s), !sample && i.instruction && i.instruction!==i.detail && '拟执行　'+i.instruction,
    !sample && i.candidate && i.candidate.name+'（'+label(i.candidate.tier)+'）首项任务预留薪资 '+usd(i.reserve),
    Number.isFinite(i.amount) && '金额 '+usd(i.amount),
    i.legal && '法务　'+i.legal,
    i.concerns && '保留意见　'+i.concerns,
    ['publish','external_spend'].includes(i.kind) && '仅记录决定，不会发帖、发布或付款。'
  ].filter(Boolean).join('\n');
  const actor=requester(s,i), from=sender(s,i);
  const n=row(i.title,detail);
  if(from){
    const avatar=elem('span','','avatar'), title=elem('span');
    const roster=s.agents.filter(a=>a.status!=='removed');
    avatar.innerHTML=PixelOffice.avatar(from==='财务'?'finance':actor?.department,Math.max(0,roster.indexOf(actor)));
    title.append(elem('small',from),elem('span',i.title));
    n.children[0].replaceChildren(avatar,title);
  }
  n.setAttribute?.('aria-label',label(i.kind)+'  '+i.title);
  const actions=elem('div','','actions');
  if((team||final)&&s.run.template)n.append(row(s.run.template.title+' 的验收标准',s.run.template.criteria));
  if(team){
    const duties=elem('div','','duties');
    n.children[1].hidden=true;
    if(s.run.baseline){
      n.append(elem('strong','基于 v'+s.run.baseline.version+' 修改'),elem('p',s.run.goal));
      const choices=s.run.baseline.choices;
      if(choices.length){
        const history=elem('details');
        history.append(elem('summary','沿用的产品决定'),...choices.map(c=>row(c.title,[c.choice,c.note].filter(Boolean).join('　'))));
        n.append(history);
      }
    }
    for(const a of s.agents){
      const job=s.tasks.filter(t=>t.agent===a.id&&t.id!=='plan').map(t=>t.title).join('、');
      const line=elem('div'), icon=elem('span','','avatar');
      icon.innerHTML=PixelOffice.avatar(a.department,s.agents.indexOf(a));
      const text=elem('div',a.name);
      const legal=a.office&&s.run.effort!=='instant';
      const description=job&&a.template_duty?a.template_duty:job;
      text.append(elem('small',description||(legal?'终审与隐私检查':a.id==='coo'&&!s.run.baseline?'组队与协调':'待命')));
      line.append(icon,text);
      if(!sample){
        // What hiring this member costs: the model's rate for reading and for writing.
        const pay=s.run.connections?.find(c=>c.id===a.provider)?.tiers?.[a.tier];
        if((job||legal)&&s.run.connections?.length>1){
          const picker=elem('select');
          picker.setAttribute('aria-label',a.name+' 的开工模型');
          for(const c of s.run.connections){
            const m=c.tiers[a.tier];
            const option=elem('option',m.model+' ('+c.id+')');
            option.title='每百万 tokens　读 $'+m.input_rate/100+' / 写 $'+m.output_rate/100;
            option.value=c.id;
            picker.append(option);
          }
          picker.value=a.provider;
          picker.onchange=()=>action('/assign',{id:i.id,member:a.id,provider:picker.value});
          line.append(picker);
        }else line.append(elem('small',a.model+(pay?'　薪资 $'+pay.input_rate/100+' / $'+pay.output_rate/100:'')));
      }
      duties.append(line);
    }
    if(i.estimate!=null) duties.append(elem('small','预计后续薪资 '+usd(i.estimate)+'　预算余额 '+usd(i.remaining)));
    if(s.run.delivery==='web')n.append(elem('strong','交付离线 Web 应用和源码'));
    n.append(duties);
  }else if(source){
    if(web&&source.changes&&s.run.baseline)n.append(compareRelease(s.run,source));
    if(web || (final&&!sample&&detail)){
      const review=elem('details','','review-notes');
      const needsAttention=source.review_status==='needs_ceo'||!!i.concerns;
      review.open=needsAttention;
      if(needsAttention)review.className+=' attention';
      review.append(elem('summary',needsAttention?'待核对':'审核意见'),elem('pre',detail));
      n.children[1].hidden=true;
      n.append(review);
    }
    n.append(documentView(source,final,s.run.id,ok=>{
      ready=ok;
      actions.children[0].disabled=!ok;
    },final&&!sample?annotate:null,final&&!sample?previousDraft(s,source):null));
  }
  if(journal&&i.kind==='design'){
    const compare=elem('div','','notebooks');
    compare.innerHTML=PixelOffice.notebook(true)+PixelOffice.notebook(false);
    n.append(compare);
  }

  function annotate(kind,value){
    const quote=value.replace(/[\s\u0000-\u001f]+/g,' ').trim();
    if(!quote)return;
    const ref='〔v'+source.version+' '+kind+'〕'+quote.slice(0,160)+(quote.length>160?'…':'')+'\n';
    const next=(comment.value?comment.value+'\n':'')+ref;
    if(next.length>=comment.maxLength){
      $('sheet-feedback').textContent='批注过长，请缩短选区或已有意见。';
      return;
    }
    $('sheet-feedback').textContent='';
    comment.value=next;
    comment.oninput();
    comment.focus();
  }
  const comment=elem('textarea');
  comment.maxLength=800;
  comment.rows=2;
  comment.placeholder=team?'想调整哪些岗位？':(final?'修改意见':'补充意见')+(sample?'（仅记录）':'');
  comment.setAttribute('aria-label',comment.placeholder);
  comment.value=notes.get(i.id)||'';
  if(i.kind==='brief'){  // The brief itself is what the CEO edits.
    n.children[1].hidden=true;
    comment.maxLength=2000;
    comment.rows=12;
    comment.value=notes.get(i.id)??i.detail;
    comment.setAttribute('aria-label','入职简报');
  }
  comment.oninput=()=>notes.set(i.id,comment.value);
  const captions=(journal && i.captions)||{
    team:sample?['确认开工']:['确认开工','重新分工'],
    intake:['开始阅读','先不读'], brief:['采用简报','不用简报'],
    direction:['采用新方向','沿用原案'], design:['采用新方案','保留原设计'],
    hire:['批准增员','原团队继续'], budget:['批准增加 '+usd(i.amount),'不增加'],
    legal:i.blocking_task?['继续','停止项目']:['接受风险并继续','退回修改'],
    acceptance:['验收并完成','退回修改']
  }[i.kind] || ['批准','拒绝'];
  captions.forEach((caption,index)=>actions.append(button(caption,event=>{
    if(event?.detail>1)return;
    const body={id:i.id,approve:!index};
    if(web&&!index){
      if(!ready)return;
      body.preview=source.task;
    }
    const note=(comment.value||'').trim();
    if(note) body.comment=note;
    const onlyQuotes=note&&note.split('\n').every(line=>!line.trim()||/^〔v\d+ (原文|元素)〕/.test(line));
    if((final||team) && index && (!note||onlyQuotes)) {
      $('sheet-feedback').textContent='请先填写修改意见。';
      comment.focus();
      return;
    }
    action('/decision',body);
  },index?'':'primary')));
  if(web)actions.children[0].disabled=true;
  if(!sample && ['direction','design'].includes(i.kind)){
    comment.placeholder='我的方案或补充意见';
    comment.setAttribute('aria-label',comment.placeholder);
    actions.append(button('按我的方案',()=>{
      const note=comment.value.trim();
      if(!note){comment.focus();return;}
      action('/decision',{id:i.id,approve:true,custom:true,comment:note});
    }));
  }
  if(journal&&!final){
    if(i.kind==='design')actions.className+=' layouts';
    n.append(actions);
  }
  else n.append(comment,actions);
  return n;
}
// A row owns exactly one account. No key is copied between rows or included in its label.
function apiFields(initial='openai',remove=null) {
  const node=elem('div','','api'), platform=elem('select'), key=elem('input'), url=elem('input'),
        model=elem('input'), pick=elem('select'), input=elem('input'), output=elem('input'),
        info=elem('div','','api-info'), link=elem('a','官方定价'), tools=elem('div','','api-tools');
  key.type='password';
  // Keep password managers out: a saved login for this address is not an API key.
  key.autocomplete='new-password';
  key.setAttribute('data-1p-ignore','');
  key.setAttribute('data-lpignore','true');
  key.placeholder='API Key';
  url.placeholder='接口地址 https://…/v1';
  model.placeholder='模型 ID';
  input.placeholder='薪资：读 $ / 百万 tokens';
  output.placeholder='薪资：写 $ / 百万 tokens';
  platform.setAttribute('aria-label','模型平台');
  pick.setAttribute('aria-label','选择模型');
  for(const field of [key,url,model,input,output])field.setAttribute('aria-label',field.placeholder);
  link.target='_blank';
  link.rel='noreferrer';
  const toggle=button('i',()=>{
    info.hidden=!info.hidden;
    toggle.setAttribute('aria-expanded',String(!info.hidden));
  },'info-button');
  toggle.title='薪资与隐私';
  toggle.setAttribute('aria-label',toggle.title);
  toggle.setAttribute('aria-expanded','false');
  info.hidden=true;
  tools.append(toggle);
  if(remove){
    const close=button('×',()=>{key.value='';remove();},'remove-api');
    close.setAttribute('aria-label','移除此模型');
    tools.append(close);
  }
  node.append(platform,pick,model,key,tools,url,input,output,info);
  const current=()=>platforms[platform.value]||{models:[]};
  function pricing(){
    const p=current(), m=p.models.find(x=>x.model===pick.value);
    info.replaceChildren();
    if(m)info.append(elem('span','薪资　读 $'+m.input+' / 写 $'+m.output+'　每百万 tokens'));
    if(p.pricing){link.href=p.pricing;info.append(link);}
    info.append(elem('p',p.free?'本机运行，无需密钥。':'密钥不落盘，材料发给所选平台。'));
  }
  function show() {
    const p=current();
    pick.replaceChildren(...p.models.map(m=>{
      const o=elem('option',m.model);
      o.value=m.model;
      return o;
    }));
    pick.value=p.models[0]?.model||'';
    pick.hidden=!!p.needs_model;
    key.hidden=!!p.free;
    updateKeyHints();
    url.hidden=!p.needs_url;
    model.hidden=!p.needs_model;
    model.setAttribute('list',platform.value==='ollama'?'local-list':'');
    if(platform.value==='ollama'&&!model.value)model.value=localModels[0]||'';
    input.hidden=output.hidden=!p.needs_model||!!p.free;
    pricing();
  }
  pick.onchange=pricing;
  platform.onchange=()=>{
    key.value=url.value=model.value=input.value=output.value='';
    show();
  };
  return {
    node,platform,key,pick,
    fill() {
      const chosen=platform.value||initial;
      platform.replaceChildren(...Object.entries(platforms).map(([id,p])=>{
        const o=elem('option',p.name);
        o.value=id;
        return o;
      }));
      platform.value=chosen;
      show();
    },
    read() {
      const p=current(), body={platform:platform.value,key:p.free?'':key.value.trim(),
        model:p.needs_model?model.value.trim():pick.value};
      if(p.needs_url)body.base_url=url.value.trim();
      if(p.needs_model&&!p.free)Object.assign(body,{input_price:input.value.trim(),output_price:output.value.trim()});
      return body;
    },
    name:()=>current().name||'所选平台',
    clear(){key.value='';}
  };
}
let localModels=[];
const accounts=[], linkApi=apiFields();
function updateKeyHints(){
  for(const [i,a] of accounts.entries()){
    a.key.placeholder=i&&a.platform.value==='openai'&&accounts[0].platform.value==='openai'?'留空复用首行密钥':'API Key';
  }
}
function addAccount(){
  if(accounts.length>=8)return;
  const unused=Object.keys(platforms).find(id=>!accounts.some(a=>a.platform.value===id));
  const sibling=accounts[0]?.read().platform;
  const same=sibling==='openai'&&platforms.openai?.models.find(m=>!accounts.some(a=>a.read().model===m.model));
  const account=apiFields(same?sibling:(unused||'openai'),accounts.length?()=>{
    accounts.splice(accounts.indexOf(account),1);
    $('api').replaceChildren(...accounts.map(a=>a.node));
    $('add-api').hidden=false;
  }:null);
  accounts.push(account);
  $('api').append(account.node);
  if(Object.keys(platforms).length)account.fill();
  if(same){
    const pick=account.pick;
    pick.value=same.model;
    pick.onchange();
  }
  $('add-api').hidden=accounts.length>=8;
  if(accounts.length>1)account.platform.focus();
}
function clearKeys(){for(const a of accounts)a.clear();linkApi.clear();}
$('add-api').onclick=addAccount;
addAccount();
$('link-api').append(linkApi.node);
let selectedTemplate=null;
function showStaffing(){
  const size=Number($('staffing').value)||($('effort').value==='instant'?4:6);
  $('team-hint').textContent=selectedTemplate?'可在公司模板里调整岗位。':'负责人拟定分工，你确认后开工。';
  const departments=['ops','legal','product','design','engineering','qa','marketing','data','hr'];
  const seats=selectedTemplate
    ? [{department:'ops',name:'运营负责人'},{department:'legal',name:'法务'},...selectedTemplate.roles]
    : departments.slice(0,size).map(department=>({department,name:label(department)}));
  $('studio').innerHTML=PixelOffice.svg(seats.map((seat,i)=>({...seat,activity:i===0?'working':'idle'})),430);
}
$('staffing').onchange=showStaffing;
showStaffing();
// A member's model is one of the project's API accounts at one of two levels.
function modelOptions(s,chosen) {
  const levels=s.run.staffing==='lean'?['standard']:['standard','senior'];
  return (s.run.connections||[]).flatMap(c=>levels.map(tier=>{
    const o=elem('option',c.tiers[tier].model+' ('+c.id+')'+(c.tiers.standard.model===c.tiers.senior.model?'  '+label(tier):''));
    o.value=c.id+'|'+tier;
    o.selected=o.value===chosen;
    return o;
  }));
}
// Server state decides everything. This only projects what each agent is doing.
function liveOffice(s) {
  const active=new Map(s.tasks.filter(t=>t.status==='running').map(t=>[t.agent,t]));
  const waiting=new Set(s.inbox.filter(i=>i.status==='pending'&&!i.superseded)
    .map(i=>deskOwner(s,i)));
  const failed=new Set(s.tasks.filter(t=>t.status==='failed').map(t=>t.agent));
  return s.agents.filter(a=>a.status!=='removed').map(a=>{
    const t=active.get(a.id);
    const activity=s.run.status==='completed'?'done':t?(t.review?'review':'working'):
      failed.has(a.id)?'failed':waiting.has(a.id)?'approval':'idle';
    return {...a,activity,assignment:t?.title};
  });
}

// An approval is addressed by id, never by its position in the queue.
function requester(s,i){
  const owner=i.kind==='legal'?'legal':s.tasks.find(t=>t.id===i.source)?.agent;
  return s.agents.find(a=>a.id===owner);
}
function sender(s,i){
  const a=requester(s,i);
  if(i.plan||i.kind==='budget'&&i.blocking_task)return '财务';
  if(i.kind==='legal')return '法务';
  return a?.name||label(i.kind);
}
let floorState, sheet;
const narrow=globalThis.matchMedia?.('(max-width: 42rem)');
narrow?.addEventListener('change',()=>{if(floorState)drawRoom();});
function closeSheet(){
  sheet=null;
  $('decision-panel').close();
  $('inbox').replaceChildren();
  $('sheet-feedback').textContent='';
}
$('dismiss').onclick=closeSheet;
$('decision-panel').oncancel=closeSheet;
$('decision-panel').onclick=e=>{
  if(e.target!==$('decision-panel'))return;
  const b=e.target.getBoundingClientRect();
  if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)closeSheet();
};
function openSheet(type,id){
  sheet={type,id};
  updateSheet();
  if(sheet&&!$('decision-panel').open)$('decision-panel').showModal();
}
$('company-title').onclick=()=>openSheet('brief');
function companyBrief(run){
  const goal=row('项目目标',run.goal);
  if(archive)return [goal];
  const form=elem('form','','rename'), name=elem('input'), save=elem('button','保存','primary');
  name.setAttribute('aria-label','公司名称');
  name.value=companyName(run);
  name.maxLength=48;
  name.required=true;
  save.type='submit';
  save.disabled=true;
  name.oninput=()=>{save.disabled=!name.value.trim()||name.value.trim()===companyName(run);};
  form.append(name,save);
  form.onsubmit=e=>{
    e.preventDefault();
    if(save.disabled)return;
    const editing=sheet;
    action('/rename',{run_id:run.id,company_name:name.value.trim()},()=>{
      if(sheet===editing)closeSheet();
    });
  };
  return [form,goal];
}
function updateSheet(){
  if(!sheet)return;
  const {s,pending,office}=floorState;
  const {type,id}=sheet;
  if(type==='brief'){
    if(sheet.key===s.run.id && sheet.key!==undefined)return;
    sheet.key=s.run.id;
    $('sheet-title').textContent=archive?companyName(s.run):'公司名称';
    $('inbox').replaceChildren(...companyBrief(s.run));
    $('decision-panel').scrollTop=0;
    return;
  }
  const person=office.find(a=>a.id===id);
  const item=pending.find(i=>i.id===id);
  const requests=id?pending.filter(i=>ownerOf(i)===id):pending;
  if(type==='request'&&!item||type==='person'&&!person||type==='list'&&!requests.length)return closeSheet();
  // New arrivals never steal focus or replace the active form.
  const key=JSON.stringify(type==='request'?item:type==='list'?requests:[person,s.tasks,s.artifacts]);
  if(sheet.key===key)return;
  sheet.key=key;
  $('sheet-feedback').textContent='';
  const box=$('inbox');
  if(type==='request'){
    $('sheet-title').textContent=label(item.kind);
    box.replaceChildren(decision(item,s));
  }else if(type==='list'){
    $('sheet-title').textContent='待批事项';
    box.replaceChildren(...requests.map(i=>queueCard(i,s)));
  }else{
    $('sheet-title').textContent=person.name;
    const tasks=s.tasks.filter(t=>t.agent===id);
    const docs=s.artifacts.filter(a=>tasks.some(t=>t.id===a.task));
    box.replaceChildren(elem('small',[label(person.department),person.model].filter(Boolean).join('  ')),
      ...tasks.filter(t=>t.status!=='done').map(t=>statusRow(t.title,label(t.status),t.instruction)),
      ...docs.reverse().map(a=>documentView(a,false,s.run.id)));
    if(!tasks.length)box.append(elem('p',person.office?(s.run.effort==='instant'?'待命':'终审与隐私检查'):label(person.activity)));
  }
  $('decision-panel').scrollTop=0;
}
function ownerOf(i){return deskOwner(floorState.s,i);}
function deskOwner(s,i){
  const a=requester(s,i);
  // Rule-based finance requests and former employees use the lead's desk.
  if(a&&a.status!=='removed'&&!(i.kind==='budget'&&i.blocking_task))return a.id;
  return s.agents.find(x=>x.id==='coo')?.id||s.agents.find(x=>x.status!=='removed')?.id;
}
function visitDesk(id){
  const requests=floorState.pending.filter(i=>ownerOf(i)===id);
  if(requests.length===1)openSheet('request',requests[0].id);
  else openSheet(requests.length?'list':'person',id);
}
// Only animate fresh events, never historical activity on load or resize.
function showTransfers(events){
  const floor=$('seats');
  if(!floor.animate||globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches)return;
  const desks=Array.from(floor.children);
  for(const e of events.filter(e=>['handoff','question','reply'].includes(e.kind)).slice(-3)){
    const from=desks.find(b=>b.owner===(e.from_agent||e.agent));
    const to=desks.find(b=>b.owner===(e.to_agent||e.agent));
    if(!from||!to||from===to)continue;
    const letter=elem('span','','mail');
    letter.setAttribute('aria-hidden','true');
    floor.parentElement.append(letter);
    const point=b=>({left:(b.offsetLeft+b.offsetWidth/2)+'px',top:(b.offsetTop+b.offsetHeight*.58)+'px'});
    const path=letter.animate([{...point(from),opacity:0},{opacity:1,offset:.16},
      {transform:'translate(-50%, -2rem)'},{opacity:1,offset:.84},{...point(to),opacity:0}],
      {duration:1050,easing:'ease-in-out'});
    path.onfinish=()=>letter.remove();
  }
}
function drawRoom(){
  const {office,pending}=floorState;
  const seats=office.map(a=>{
    const items=pending.filter(i=>ownerOf(i)===a.id);
    const first=items[0];
    const request=first?((first.plan||first.kind==='budget'&&first.blocking_task?'财务　':'')+first.title):'';
    return {...a,request,count:items.length};
  });
  if(seats.length>9){
    const priority=a=>a.count?2:a.activity!=='idle'?1:0;
    seats.sort((a,b)=>priority(b)-priority(a)).splice(9);
  }
  const compact=!!narrow?.matches;
  const scene=JSON.stringify([compact,seats.map(a=>[a.id,a.name,a.department,a.activity,a.assignment,a.request,a.count])]);
  if($('office').token===scene)return;
  const {w,h,dx,spots,markup}=PixelOffice.floor(seats,compact);
  $('room').innerHTML=markup;
  const focused=document.activeElement?.owner;
  const buttons=seats.map((a,i)=>{
    const {x,y}=spots[i], width=dx-5;
    const seat=button('',()=>visitDesk(a.id),a.count?'asking':'');
    seat.owner=a.id;
    seat.title=[a.name,a.assignment||label(a.activity),a.request,a.count>1?a.count+' 项待批':''].filter(Boolean).join('  ');
    seat.setAttribute('aria-label',seat.title);
    seat.setAttribute('aria-haspopup','dialog');
    seat.setAttribute('style','left:'+(x-width/2)*100/w+'%;width:'+width*100/w+'%;top:'+y*100/h+'%;height:'+96*100/h+'%');
    if(a.count){
      const bubble=elem('span','','bubble');
      bubble.append(elem('span',a.request));
      if(a.count>1)bubble.append(elem('b',String(a.count)));
      seat.append(bubble);
    }
    seat.append(elem('span',a.name,'nameplate'));
    return seat;
  });
  $('seats').replaceChildren(...buttons);
  if(focused)buttons.find(b=>b.owner===focused)?.focus({preventScroll:true});
  $('office').token=scene;
}
function overview(s,office,pending,result){
  if(sheet&&floorState?.s.run.id!==s.run.id)closeSheet();
  const last=floorState?.s;
  floorState={s,office,pending};
  drawRoom();
  if(!archive&&last&&last.run.id===s.run.id&&last.events.length<s.events.length)
    showTransfers(s.events.slice(last.events.length));
  updateSheet();
  const transfer=s.events.filter(e=>e.kind==='handoff').at(-1);
  const who=id=>s.agents.find(a=>a.id===id)?.name;
  $('handoff').textContent=transfer?who(transfer.from_agent)+' → '+who(transfer.agent):'';
  $('handoff').title=transfer?.detail||'';
  const link=$('attention');
  link.hidden=!result&&!pending.length;
  link.textContent=result?'查看成果':pending.length?pending.length+' 项待批':'';
  link.onclick=()=>result?$('result-panel').focus():pending.length===1?openSheet('request',pending[0].id):openSheet('list');
  const drawing=Flow.svg(s,label);
  if($('flow').drawing!==drawing){
    $('flow').drawing=$('flow').innerHTML=drawing;
    $('task-panel').ontoggle=()=>{if($('task-panel').open)$('flow').scrollLeft=Flow.focus(s)-$('flow').clientWidth/2;};
  }
}
function render(s) {
  const r=s.run, key=JSON.stringify([s,archive,creating]);
  if(key===snapshot)return;
  snapshot=key;
  if(r && !closed(r)) creating=false;
  $('history-label').textContent=archive?'返回工作台':'项目记录';
  $('launch').hidden=!!r&&!creating;
  $('run').hidden=!r||creating;
  if(!r||creating){
    if(sheet)closeSheet();
    floorState=null;
    document.title='OpenCompany';
    return;
  }
  const sample=r.mode==='sample', active=!archive&&!closed(r)&&!r.stopping;
  $('share-team').hidden=sample||s.agents.filter(a=>!['coo','legal'].includes(a.id)&&a.status!=='removed').length<2;
  const failures=s.tasks.filter(t=>t.status==='failed'&&t.retryable&&!t.replaced_by);
  const retry=!archive && r.status==='failed' && !r.halted && failures.length>0;
  const select=$('retry-task');
  select.hidden=!retry||failures.length<2;
  const taskToken=JSON.stringify([r.id,failures.map(t=>[t.id,t.attempt_id])]);
  if(select.token!==taskToken){
    select.token=taskToken;
    select.replaceChildren(...failures.map(t=>{
      const option=elem('option',t.title);
      option.value=t.id;
      return option;
    }));
    select.value=failures[0]?.id||'';
  }
  if(retry){
    select.onchange=()=>{
      const task=failures.find(t=>t.id===select.value);
      $('retry').textContent=task?.review?(task.agent==='legal'?'重试法务审核':'重试审核'):'重试任务';
      $('retry').title=task?.title||'';
      $('retry').targetTask=task;
    };
    select.onchange();
  }
  $('mode').className=r.stopping?'paused':r.status;
  $('mode').textContent=[archive&&'只读',sample&&'离线示例',r.stopping?'等待结算':label(r.status)].filter(Boolean).join('  ');
  $('run-name').textContent=companyName(r);
  document.title=companyName(r);
  $('totals').textContent=sample?'':usd(r.spent)+' / '+usd(r.budget)+(r.held?'　预留 '+usd(r.held):'');
  $('totals').title='可用 '+usd(r.budget-r.spent-r.held);
  const used=r.budget?(r.spent+r.held)/r.budget:0;
  $('meter').hidden=sample;
  $('meter').value=Math.min(used,1);
  $('meter').className=used>=.8?'warn':'';
  $('pause').hidden=!active||r.status!=='running';
  $('resume').hidden=!active||!['paused','needs_key'].includes(r.status);
  const inUse=new Set(s.agents.filter(a=>a.status!=='removed').map(a=>a.provider));
  const planning=r.confirm_team&&!r.team_confirmed;
  const missing=sample?[]:r.connections?r.connections.filter(c=>(planning||inUse.has(c.id))&&!c.ready):[{id:'',name:'API'}];
  const prompts=new Map(missing.map(c=>{
    const root=r.connections?.find(x=>x.id===c.shared_with)||c;
    return [root.id,root];
  }));
  const asking=!archive&&(retry||!$('resume').hidden)?[...prompts.values()]:[];
  // Rebuild only when the set of missing keys changes, so a half-typed key survives polling.
  if($('resume-keys').token!==JSON.stringify(asking)){
    $('resume-keys').token=JSON.stringify(asking);
    $('resume-keys').replaceChildren(...asking.map(c=>{
      const field=elem('label',c.name+(c.id?'  '+c.id+'  '+c.tiers.standard.model:'')+' Key'), box=elem('input');
      box.type='password';
      box.autocomplete='off';
      box.connection=c.id;
      field.append(box);
      return field;
    }));
  }
  $('retry').hidden=!retry;
  $('stop').hidden=!active;
  $('new').hidden=!!archive||!closed(r);
  goalsView(s);
  const staff=new Map(s.agents.map(a=>[a.id,a.name]));
  const title=id=>s.tasks.find(x=>x.id===id)?.title||id;
  // Stable order within each priority. Keep the active form open as other teams report in.
  const blocking=i=>Number(!!(i.blocking_task||i.kind==='team'));
  const pending=s.inbox.filter(i=>i.status==='pending'&&!i.superseded&&active)
    .sort((a,b)=>blocking(b)-blocking(a)||(b.affected?.length||0)-(a.affected?.length||0));
  renderQueue(s,pending);
  const result=s.artifacts.find(a=>a.task===r.accepted);
  $('result-panel').hidden=!result;
  $('result').replaceChildren(...(result?[documentView(result,true,r.id,null,null,sample?null:previousDraft(s,result)),summaryView(s)]:[]));
  if(result?.files&&!sample&&result.changes&&r.baseline)$('result').append(compareRelease(r,result));
  if(result&&!sample&&!archive)$('result').append(iteratePanel(r,result));
  if(result&&!result.files&&!archive&&!sample&&!r.delivery&&/app|网站|网页|应用|游戏/i.test(r.goal)){
    $('result').append(button('继续开发 Web 应用',()=>{
      if(confirm('按原目标开始新里程碑？保留原文档，重新生成分工。预算 '+usd(r.budget)))
        action('/next',{goal:r.goal,delivery:'web'});
    },'primary'));
  }
  $('failure').textContent=r.status==='failed'?s.events.filter(e=>['failed','review_failed','refused','budget_conflict','interrupted'].includes(e.kind)).at(-1)?.detail||'请查看任务记录':'';
  $('cost-panel').hidden=sample;
  $('notes-panel').hidden=sample||!s.memory?.length;
  const office=liveOffice(s), editable=active&&!sample&&!planning;
  overview(s,office,pending,result);
  $('team-tools').hidden=!editable;
  sectionTitle('staff-title','团队',office.length);
  const messages=s.events.filter(e=>['question','reply','apply','report','rework','progress'].includes(e.kind));
  $('chat-panel').hidden=!messages.length;
  sectionTitle('chat-title','动态',messages.length);
  list('chat',messages.reverse(),e=>{
    const sender=staff.get(e.agent)||'团队';
    const to=e.to_agent?' → '+staff.get(e.to_agent):'';
    return row(sender+to,e.detail);
  },'');
  const roster=JSON.stringify([office,r.connections,editable,s.ledger.length]);
  if($('agents').token===roster)return rest();
  $('agents').token=roster;
  $('hire-model').replaceChildren(...modelOptions(s));
  list('agents',office,a=>{
    const person=elem('div','','person');
    person.owner=a.id;
    const details=elem('div',a.name);
    const spent=s.ledger.filter(l=>l.status==='settled'&&s.tasks.find(t=>t.id===l.task)?.agent===a.id)
      .reduce((total,l)=>total+l.cost,0);
    const icon=elem('span','','avatar');
    icon.innerHTML=PixelOffice.avatar(a.department,office.indexOf(a));
    person.append(icon,details,elem('small',a.assignment||label(a.activity),a.activity==='idle'?'':a.activity==='failed'?'alert':'active'));
    const choosing=editable&&a.activity!=='working'&&a.activity!=='review';
    if(!sample)details.append(elem('small',(choosing?'':(a.model||label(a.tier))+'  ')+'已付 '+usd(spent)));
    if(choosing){
      const pick=elem('select');
      pick.append(...modelOptions(s,a.provider+'|'+a.tier));
      pick.setAttribute?.('aria-label',a.name+' 的模型');
      pick.onchange=()=>{
        const [provider,tier]=pick.value.split('|');
        action('/staff',{action:'update',id:a.id,provider,tier});
      };
      details.append(pick);
      if(a.id!=='coo'&&!a.office)person.append(button('移除',()=>{
        if(confirm('移除 '+a.name+'？未完成的任务会改派给其他成员。'))action('/staff',{action:'remove',id:a.id});
      },'quiet'));
    }
    return person;
  },'正在组队');
  rest();
  function rest() {
  const drafts=s.artifacts.filter(a=>a!==result), decided=s.inbox.filter(i=>i.status!=='pending'||!active);
  sectionTitle('tasks-title','任务',s.tasks.filter(t=>t.status==='done').length+'/'+s.tasks.length);
  sectionTitle('artifacts-title','底稿',drafts.length);
  sectionTitle('decisions-title','决策',decided.length);
  sectionTitle('ledger-title','薪资',usd(r.spent));
  list('tasks',s.tasks,t=>statusRow(t.title,label(t.status),staff.get(t.agent)||t.agent),'暂无任务');
  list('artifacts',drafts.reverse(),a=>documentView(a,false,r.id),'尚无文稿');
  list('decisions',decided.reverse(),
    i=>statusRow(i.title,(i.superseded?'该版本已替换':i.custom?'采用 CEO 方案':i.by?label(i.by)+'决定':label(i.status)),[i.detail,i.proposed||i.instruction,Number.isFinite(i.amount)&&usd(i.amount),i.comment&&'CEO  '+i.comment].filter(Boolean).join('\n')),'尚无决定');
  list('memory',s.memory||[],m=>row(title(m.task),m.text),'暂无笔记');
  list('events',s.events.slice().reverse(),e=>row(e.at?.slice(11,19)+' UTC',e.detail),'暂无记录');
  list('ledger',s.ledger.slice().reverse(),l=>statusRow(title(l.task),label(l.status),
    (l.model?l.model+'  ':'')+'输入 '+(l.input??'—')+' / 输出 '+(l.output??'—')+' tokens  '+(l.tools?'工具 '+usd(l.tools)+'  ':'')+usd(l.cost)),'还没有发过薪资');
  }
}
async function request(path,body) {
  const url=/^\/(history|platforms|rules)/.test(path)?'/api'+path:'/api/company'+path;
  const res=await fetch(url,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'请求失败');
  return data;
}
async function refresh(){
  const v=++version;
  try{
    const s=await request(archive?'/history/'+archive:'');
    if(v===version)render(s);
  }catch(e){if(v===version)$('feedback').textContent='读取项目失败：'+e.message;}
}
async function action(path,body,done){
  if(busy||archive)return;
  busy=true; ++version;
  let next;
  $('feedback').textContent='正在提交…';
  try {
    await request(path,body);
    if(path==='/decision'&&sheet?.id===body.id){
      next=floorState.pending.find(i=>i.id!==body.id)?.id;
      closeSheet();
    }
    if(path==='/start'||path==='/next'){creating=false;notes.clear();}
    if(body.id&&path!=='/assign')notes.delete(body.id);
    done?.();
    $('feedback').textContent='';
  }catch(e){
    $('feedback').textContent=sheet?'':e.message;
    if(sheet)$('sheet-feedback').textContent=e.message;
  }
  finally{
    busy=false;
    await refresh();
    if(next&&!sheet&&!archive&&floorState?.pending.some(i=>i.id===next)){
      openSheet('request',next);
      // A fast second tap on the old button must never submit the next decision.
      const panel=$('inbox');
      panel.inert=true;
      setTimeout(()=>{panel.inert=false;},450);
    }
  }
}
// Work effort: how much process the company puts around the work.
const EFFORTS={
  auto:'简单短文只起草和核对，法务待命。',
  instant:'不自动返工，跳过法务终审。',
  medium:'最多返工 1 轮，法务终审。',
  high:'最多返工 2 轮，法务终审。'
};
const effort=()=>$('effort').value||'auto';
$('effort').oninput=()=>{
  showStaffing();
  $('effort-hint').textContent=EFFORTS[selectedTemplate&&effort()==='auto'?'medium':effort()];
};
$('effort').oninput();
const templates=[
  ['产品发布','为手帐 App「日笺」写一条招募首批 30 位体验用户的小红书帖子，突出每天用一张照片记录心情。只写草稿。'],
  ['写小说','写一篇 800 字的悬疑短篇。主人公每天都会收到一张来自明天的车票，结尾要回收第一段的线索。'],
  ['做推广','为一家社区咖啡店策划周末旧书交换会，交付活动流程和一封给老顾客的邀请邮件。'],
  ['做应用','开发一个离线可玩的石头剪刀布 App，能连续出招、计分和清零。'],
  ['搭网站','为独立摄影师写一个响应式作品集首页，交付可保存为 index.html 的完整代码，包含作品展示和联系方式。'],
  ['市场调研','比较纸质手帐与数字手帐的使用场景，列出三条待验证的用户需求和五个访谈问题。明确标注假设。']
];
for(const [name,goal] of templates){
  $('templates').append(button(name,()=>{
    const old=$('goal').value.trim();
    if(old&&!templates.some(([,text])=>text===old)&&!confirm('替换已填写的目标？'))return;
    $('goal').value=goal;
    $('goal').focus();
  }));
}
function showBudget(){
  $('budget-summary').textContent='薪资预算 $'+($('budget').value?.trim()||'—');
}
$('budget').oninput=showBudget;
showBudget();
$('local-model').onclick=()=>{
  const first=accounts[0];
  if(first.platform.value!=='ollama'&&first.read().key&&!confirm('切换到本机模型并清空第一行密钥？'))return;
  first.platform.value='ollama';
  first.platform.onchange();
};
$('dropzone').ondragover=e=>{e.preventDefault();$('dropzone').className='pick over';};
$('dropzone').ondragleave=()=>{$('dropzone').className='pick';};
$('dropzone').ondrop=e=>{
  e.preventDefault();
  $('dropzone').className='pick';
  pick([...e.dataTransfer.files]);
};
$('start').onsubmit=async e=>{
  e.preventDefault();
  if(busy)return;
  const connections=accounts.map(a=>a.read());
  const first=$('milestone').value.trim();
  const fields={company_name:$('company-name').value.trim(),mission:$('goal').value.trim(),...(first?{goal:first}:{}),
    budget:$('budget').value.trim(),office:true,confirm_team:true,connections};
  if($('staffing').value)fields.team_size=Number($('staffing').value);
  else if(effort()!=='auto')fields.team_size=effort()==='instant'?4:6;
  if(selectedTemplate)fields.template=selectedTemplate;
  if(!fields.mission){$('goal').focus();return;}
  for(const [i,c] of connections.entries()){
    const p=platforms[c.platform];
    const error=!p?'请等待模型加载':!c.model?'请选择模型':p.needs_url&&!c.base_url?'请填写接口地址':
      !p.free&&!c.base_url?.startsWith('http://')&&!c.key&&!connections.slice(0,i).some(x=>x.platform===c.platform&&x.base_url===c.base_url&&x.key)?'请填写 API Key':'';
    if(error){$('feedback').textContent='第 '+(i+1)+' 个模型，'+error;accounts[i].node.scrollIntoView?.({block:'center'});return;}
  }
  const names=accounts.map((a,i)=>a.name()+'  '+connections[i].model);
  const question=selectedTemplate?'用「'+selectedTemplate.title+'」查看分工？\n模型：'+names[0]:'用 '+names[0]+' 生成分工？';
  if(!confirm(question+'\n薪资预算 $'+fields.budget+
    (names.length>1?'\n其他模型：'+names.slice(1).join('、'):'')))return;
  const materials=await handoverUploads();
  if(materials.length)fields.materials=materials;
  if($('tools').checked)fields.tools=true;
  if($('delivery').value&&$('delivery').value!=='auto')fields.delivery=$('delivery').value;
  fields.effort=effort();
  action('/start',fields,()=>{clearKeys();handover=choose([]);$('picked').replaceChildren(IDLE);$('notes').value=$('repo').value='';});
};
$('hire').onsubmit=e=>{
  e.preventDefault();
  const [provider,tier]=$('hire-model').value.split('|');
  action('/staff',{action:'add',name:$('hire-name').value.trim(),department:$('hire-department').value,
    provider,tier,instruction:$('hire-task').value.trim()},()=>{$('hire-name').value=$('hire-task').value='';});
};
$('link').onsubmit=e=>{
  e.preventDefault();
  action('/connect',linkApi.read(),linkApi.clear);
};
$('pause').onclick=()=>action('/control',{action:'pause'});
$('stop').onclick=()=>{
  if(confirm('结束后将停止派发，保留已有成果。在途调用仍会结算。'))action('/control',{action:'stop'});
};
for(const name of ['retry','resume'])$(name).onclick=()=>{
  const body={action:name}, keys={};
  if(name==='retry'){
    const task=$('retry').targetTask, state=floorState?.s;
    if(!task||!state||busy)return;
    const held=state.ledger.some(e=>e.task===task.id&&e.status==='uncertain');
    const warning=held?'旧请求可能已计费，预留金额仍会保留。':'';
    if(!confirm('重试「'+task.title+'」？'+(task.review?'保留原稿。':'')+warning+'新请求可能产生费用。'))return;
    Object.assign(body,{run_id:state.run.id,task_id:task.id,attempt_id:task.attempt_id});
  }
  for(const field of $('resume-keys').children){
    const box=field.children[0], value=box.value.trim();
    box.value='';
    if(value&&box.connection)keys[box.connection]=value;
    else if(value)body.key=value;
  }
  if(Object.keys(keys).length)body.keys=keys;
  action('/control',body);
};
function navigate(id='',start=false){
  if(busy)return;
  if(sheet)closeSheet();
  archive=id;creating=start;
  $('history').hidden=true;
  $('history-toggle').setAttribute('aria-expanded','false');
  $('feedback').textContent='';
  clearKeys();
  snapshot='';
  refresh();
}
$('new').onclick=()=>{
  if(selectedTemplate)$('clear-team').onclick();
  $('company-name').value=$('goal').value=$('milestone').value='';
  navigate('',true);
};
$('back').onclick=()=>navigate();
$('history-toggle').onclick=async()=>{
  if(archive){navigate();return;}
  const panel=$('history');
  panel.hidden=!panel.hidden;
  $('history-toggle').setAttribute('aria-expanded',String(!panel.hidden));
  if(!panel.hidden){
    try{
      const runs=await request('/history');
      list('runs',runs,r=>{
        const link=button('',()=>navigate(r.id));
        link.append(withMeta(companyName(r),r.opened.slice(0,10)+'  '+label(r.status)),elem('small',r.goal));
        return link;
      },'暂无项目');
    }catch(e){$('feedback').textContent=e.message;}
  }
};
// Material handed over with an existing product. Obvious junk is left out before anything is read.
const SKIPPED=/(^|\/)(\.git|node_modules|__pycache__|\.venv|venv|dist|build|\.next|vendor|target)\//;
function choose(files) {
  const kept=[];
  let skipped=0, bytes=0;
  for(const file of files){
    const name=file.webkitRelativePath||file.name, zip=/\.zip$/i.test(name);
    if(SKIPPED.test(name)||file.size>(zip?8e6:2e5)||bytes+file.size>8e6){skipped++;continue;}
    bytes+=file.size;
    kept.push({name,file});
  }
  return {kept,skipped,bytes};
}
async function encode({name,file}) {
  const bytes=new Uint8Array(await file.arrayBuffer());
  let binary='';
  for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
  return {name,data:btoa(binary)};
}
const describe=p=>p.kept.length+' 个文件  '+Math.ceil(p.bytes/1024)+' KB'+(p.skipped?'  跳过 '+p.skipped+' 个':'');
let handover={kept:[],skipped:0,bytes:0};
const IDLE='也可以把文件拖到这里';
function pick(files) {
  handover=choose([...handover.kept.map(k=>k.file),...files]);
  $('picked').replaceChildren(describe(handover)+'　',button('清空',()=>{handover=choose([]);$('picked').replaceChildren(IDLE);},'quiet'));
}
for(const id of ['files','folder'])$(id).onchange=e=>{
  pick([...e.target.files]);
  e.target.value='';
};
async function handoverUploads() {
  const text=$('notes').value.trim();
  const repo=$('repo').value.trim();
  return [...(text?[{name:'补充说明',text}]:[]),...(repo?[{name:repo,url:repo}]:[]),...await Promise.all(handover.kept.map(encode))];
}
// Goals: the long-term goal, the milestone in progress and the ones still to come.
function goalsView(s) {
  const r=s.run, firm=s.firm||{mission:r.mission||'',backlog:[]}, live=!archive&&r.mode!=='sample', ended=closed(r);
  $('goals-panel').hidden=!live&&!r.mission;
  $('goals-title').textContent='目标'+(firm.backlog.length?' · 待办 '+firm.backlog.length:'');
  // Rebuild only when the goals themselves change, so typing survives polling.
  const token=JSON.stringify([r.id,r.goal,firm,live,ended]);
  if($('goals').token===token)return;
  $('goals').token=token;
  const area=(text,title,rows)=>{
    const field=elem('label',title), box=elem('textarea');
    box.value=text;
    box.rows=rows;
    box.maxLength=4000;
    box.disabled=!live;
    field.append(box);
    return [field,box];
  };
  const [missionField,mission]=area(firm.mission||r.goal,'长期目标',3);
  const [currentField,current]=area(r.goal,ended?'刚结束的里程碑':'当前里程碑',2);
  current.disabled=!live||ended;
  const queue=elem('ol'), boxes=[];
  const add=text=>{
    const row=elem('li'), box=elem('textarea');
    box.value=text;
    box.rows=1;
    box.maxLength=4000;
    box.disabled=!live;
    box.setAttribute?.('aria-label','之后的里程碑');
    row.append(box);
    if(live)row.append(button('删除',()=>{boxes.splice(boxes.indexOf(box),1);queue.replaceChildren(...boxes.map(b=>b.row));},'quiet'));
    box.row=row;
    boxes.push(box);
    queue.replaceChildren(...boxes.map(b=>b.row));
    return box;
  };
  firm.backlog.forEach(add);
  const read=()=>({mission:mission.value.trim(),backlog:boxes.map(b=>b.value.trim()).filter(Boolean)});
  const parts=[missionField,...(r.earlier||[]).map(m=>elem('p','✓ '+m.goal,'muted')),currentField,queue];
  if(firm.brief){
    const brief=elem('details');
    brief.append(elem('summary','入职简报'),elem('p',firm.brief,'muted'));
    parts.push(brief);
  }
  if(live){
    const actions=elem('div','','actions');
    const more=elem('label','＋ 资料','file'), input=elem('input');
    input.type='file';
    input.multiple=true;
    input.hidden=true;
    input.onchange=async()=>{
      const chosen=choose([...input.files]);
      if(chosen.kept.length)action('/materials',{uploads:await Promise.all(chosen.kept.map(encode))});
    };
    more.append(input);
    actions.append(button('＋ 里程碑',()=>add('').focus?.()),more,
      button('保存',()=>action('/goals',ended?read():{...read(),goal:current.value.trim()}),ended?'':'primary'));
    if(ended){
      const budget=elem('input');
      budget.value=String(r.budget/1e6);
      budget.inputMode='decimal';
      budget.setAttribute?.('aria-label','下一个里程碑的薪资预算（美元）');
      actions.append(budget,button('开始下一个里程碑',async()=>{
        const next=read();
        if(!next.backlog.length){add('').focus?.();return;}
        await action('/goals',next);
        if(!$('feedback').textContent)action('/next',{budget:budget.value.trim()});
      },'primary'));
    }
    parts.push(actions);
  }
  $('goals').replaceChildren(...parts);
}
// Advanced: the charter every member follows and the procedure for each kind of task.
const ruleBoxes=new Map();
function showRules(view) {
  ruleBoxes.clear();
  $('rule-fields').replaceChildren(...Object.entries(view.names).map(([name,title])=>{
    const field=elem('details'), box=elem('textarea'), head=elem('summary',title+(view.edited.includes(name)?' · 已修改':''));
    box.value=view.rules[name];
    box.maxLength=view.limits[name];
    box.rows=name==='charter'?8:5;
    box.setAttribute?.('aria-label',title);
    field.open=name==='charter';
    field.append(head,box);
    if(view.edited.includes(name))field.append(button('恢复默认',()=>saveRules({reset:[name]}),'quiet'));
    ruleBoxes.set(name,box);
    return field;
  }));
}
async function saveRules(body) {
  $('rules-status').textContent='正在保存…';
  try{
    await request('/rules',body);
    showRules(await request('/rules'));
    $('rules-status').textContent='已保存';
  }catch(e){$('rules-status').textContent=e.message;}
}
$('rules').onsubmit=e=>{
  e.preventDefault();
  saveRules({rules:Object.fromEntries([...ruleBoxes].map(([name,box])=>[name,box.value]))});
};
$('advanced-toggle').onclick=async()=>{
  const panel=$('advanced');
  panel.hidden=!panel.hidden;
  $('advanced-toggle').setAttribute('aria-expanded',String(!panel.hidden));
  $('rules-status').textContent='';
  if(!panel.hidden){
    try{showRules(await request('/rules'));}
    catch(e){$('rules-status').textContent=e.message;}
  }
};
$('hire-department').replaceChildren(...['product','engineering','design','qa','data','legal','finance','marketing','hr','ops'].map(d=>{
  const o=elem('option',label(d));
  o.value=d;
  return o;
}));
request('/platforms').then(all=>{
  platforms=Object.fromEntries(Object.entries(all).filter(([,p])=>p&&typeof p.name==='string'&&Array.isArray(p.models)));
  for(const account of accounts)account.fill();
  linkApi.fill();
  request('/local-models').then(models=>{
    if(!Array.isArray(models)||!models.length)return;
    localModels=models;
    $('local-list').replaceChildren(...models.map(name=>{
      const option=elem('option',name);option.value=name;return option;
    }));
    $('local-model').hidden=false;
    $('local-model').textContent='使用本机 Ollama';
  }).catch(()=>{});
}).catch(e=>{$('feedback').textContent='读取平台列表失败：'+e.message;});
refresh();
setInterval(()=>{if(!busy&&!archive)refresh();},1200);
