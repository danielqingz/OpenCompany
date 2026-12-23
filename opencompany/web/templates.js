'use strict';

// A template is a public draft. Keep the user's working goal and private inputs in the launch form.
{
  const panel=$('template-panel'), body=$('template-body'), actions=$('template-actions');
  const file=$('import-team'), error=$('template-error');
  const departments=['product','engineering','design','qa','data','legal','finance','marketing','hr','ops'];
  const jobs={support:tr('协作'),author:tr('交付'),reviewer:tr('审核')};
  const delivery=t=>t.delivery==='web'?tr('Web 应用'):tr('文稿');
  let previousSettings, requestId=0;

  function view(title){
    requestId++;
    $('template-title').textContent=title;
    body.replaceChildren();
    actions.replaceChildren();
    error.textContent='';
    if(!panel.open)panel.showModal();
    panel.scrollTop=0;
  }
  function report(e){
    error.textContent=e.message;
    error.scrollIntoView?.({block:'nearest'});
  }
  function close(){
    requestId++;
    panel.close();
  }
  $('close-template').onclick=close;
  panel.oncancel=close;

  function teamLine(t){
    return (t.roles.length+2)+tr(' 人 / ')+delivery(t);
  }
  function useTeam(t){
    const goal=$('goal');
    if(!goal.value.trim()||goal.value===selectedTemplate?.example)goal.value=t.example;
    if(!selectedTemplate){
      previousSettings={size:$('staffing').value,type:$('delivery').value};
    }
    selectedTemplate=t;
    $('staffing').value=String(t.roles.length+2);
    $('delivery').value=t.delivery;
    $('staffing').disabled=$('delivery').disabled=true;
    $('tools').checked=false;
    $('templates').hidden=true;
    $('selected-team').hidden=false;
    $('edit-team').textContent=t.title+'　'+teamLine(t)+' ›';
    $('start-button').textContent=tr('查看分工');
    $('effort').oninput();
    close();
    if($('milestone').value.trim()){
      $('setup').open=true;
      $('milestone').focus();
    }else goal.focus();
  }
  $('clear-team').onclick=()=>{
    if(!selectedTemplate)return;
    if($('goal').value===selectedTemplate.example)$('goal').value='';
    selectedTemplate=null;
    $('staffing').value=previousSettings.size;
    $('delivery').value=previousSettings.type;
    $('staffing').disabled=$('delivery').disabled=false;
    $('selected-team').hidden=true;
    $('templates').hidden=false;
    $('start-button').textContent=tr('生成分工');
    $('effort').oninput();
  };
  $('edit-team').onclick=()=>preview(selectedTemplate);

  async function gallery(){
    view(tr('公司模板'));
    const id=requestId;
    actions.append(button(tr('导入 JSON 文件'),()=>file.click()));
    try{
      const list=await request('/templates'+english);
      if(id!==requestId)return;
      for(const t of list){
        const card=button('',()=>preview(t),'template-card');
        const faces=elem('span','','team-faces');
        faces.innerHTML=t.roles.map((r,i)=>PixelOffice.avatar(r.department,i+2)).join('');
        card.append(faces,withMeta(t.title,teamLine(t)),elem('span',t.example));
        body.append(card);
      }
    }catch(e){if(id===requestId)report(e);}
  }
  $('browse-teams').onclick=gallery;

  const validateTemplate=template=>request('/templates/validate',{template});
  file.onchange=async()=>{
    const picked=file.files[0], id=++requestId;
    file.value='';
    if(!picked)return;
    try{
      if(picked.size>24000)throw Error(tr('模板最大 24 KB，请选择单个公司模板文件。'));
      const t=await validateTemplate(JSON.parse(await picked.text()));
      if(id===requestId)preview(t);
    }catch(e){
      if(id===requestId)report(e instanceof SyntaxError?Error(tr('无法读取 JSON，请选择导出的公司模板。')):e);
    }
  };

  function preview(t,sharing=false){
    view(sharing?tr('确认公开内容'):tr('公司模板'));
    const header=elem('div','','template-heading');
    header.append(withMeta(t.title,teamLine(t)));
    if(!sharing)header.append(button(tr('导出模板'),()=>preview(t,true),'quiet'));
    body.append(header);
    if(t.example)body.append(row(tr('示例目标'),t.example));
    if(!sharing&&$('goal').value.trim()&&$('goal').value!==selectedTemplate?.example)
      body.append(elem('small',tr('将保留你已经填写的目标。')));
    body.append(elem('small',tr('运营负责人和法务随团队加入')));
    for(const [i,r] of t.roles.entries()){
      const seat=row(r.name+' / '+label(r.department)+' / '+jobs[r.job],r.duty);
      const icon=elem('span','','avatar');
      icon.innerHTML=PixelOffice.avatar(r.department,i+2);
      const line=elem('div','','template-seat');
      line.append(icon,seat);
      body.append(line);
    }
    body.append(row(tr('验收标准'),t.criteria));
    if(sharing){
      body.append(elem('p',tr('只导出上方内容。请确认已去掉客户名称和私人信息。'),'hint'));
      actions.append(button(tr('返回修改'),()=>edit(t,true)),button(tr('下载模板'),()=>{
        const name=t.title.replace(/[^a-zA-Z0-9_\u4e00-\u9fff-]+/g,'-');
        downloadFile(JSON.stringify(t,null,2)+'\n','OpenCompany-'+name+'.json','application/json');
        close();
      },'primary'));
    }else{
      actions.append(button(tr('模板库'),gallery),button(tr('调整模板'),()=>edit(t,false)),button(tr('使用团队'),()=>useTeam(t),'primary'));
    }
  }

  function field(title,box){
    const wrapper=elem('label',title,'field');
    wrapper.append(box);
    return wrapper;
  }
  function input(value,limit,rows=0){
    const box=elem(rows?'textarea':'input');
    if(rows)box.rows=rows;
    box.maxLength=limit;
    box.value=value;
    return box;
  }
  function select(options,value){
    const box=elem('select');
    for(const [key,name] of Object.entries(options)){
      const option=elem('option',name);
      option.value=key;
      box.append(option);
    }
    box.value=value;
    return box;
  }
  function edit(t,sharing){
    view(sharing?tr('导出公司模板'):tr('调整公司模板'));
    const title=input(t.title,48), example=input(t.example,600,3), criteria=input(t.criteria,500,3);
    const type=select({document:tr('文稿'),web:tr('Web 应用')},t.delivery);
    example.placeholder=tr('写一个别人可以试用的公开例子');
    if(sharing)body.append(elem('p',tr('保留岗位和交接方式。请检查岗位名称，补充可公开的职责与验收标准。'),'hint'));
    if(t.roles.length>7)body.append(elem('p',tr('模板最多保留 7 个业务岗位，请移除多余岗位。'),'hint'));
    const heading=elem('div','','template-fields');
    heading.append(field(tr('模板名称'),title),field(tr('交付类型'),type));
    const roles=elem('div','','template-roles');
    body.append(heading,field(tr('示例目标（可选）'),example),roles);
    const readers=new Map();
    const add=button(tr('＋ 添加岗位'),()=>addSeat({name:'',department:'product',job:'support',duty:''}));
    function sync(){
      add.hidden=readers.size>=7;
      for(const [remove] of readers)remove.disabled=readers.size<=2;
    }
    function addSeat(r){
      const card=elem('div','','card card-body');
      const name=input(r.name,48), duty=input(r.duty,240,2);
      const department=select(Object.fromEntries(departments.map(d=>[d,label(d)])),r.department);
      const job=select(jobs,r.job);
      const remove=button(tr('移除'),()=>{
        readers.delete(remove);
        card.remove();
        sync();
      },'quiet');
      const line=elem('div','','template-fields');
      line.append(field(tr('岗位'),name),field(tr('部门'),department),field(tr('分工'),job),remove);
      card.append(line,field(tr('职责'),duty));
      roles.append(card);
      readers.set(remove,()=>({name:name.value,department:department.value,job:job.value,duty:duty.value}));
      sync();
    }
    t.roles.forEach(addSeat);
    body.append(add,field(tr('验收标准'),criteria));
    const next=button(sharing?tr('预览公开内容'):tr('预览团队'),async()=>{
      const id=++requestId;
      const draft={format:t.format,title:title.value,example:example.value,delivery:type.value,
        criteria:criteria.value,roles:[...readers.values()].map(read=>read())};
      try{
        const clean=await validateTemplate(draft);
        if(id===requestId)preview(clean,sharing);
      }catch(e){if(id===requestId)report(e);}
    },'primary');
    actions.append(button(tr('取消'),sharing?close:()=>preview(t)),next);
  }
  $('share-team').onclick=async()=>{
    const run=floorState.s.run;
    view(tr('导出公司模板'));
    const id=requestId;
    try{
      const draft=await request('/templates/'+run.id);
      if(id===requestId)edit(draft,true);
    }catch(e){if(id===requestId)report(e);}
  };
}
