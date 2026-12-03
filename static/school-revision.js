"use strict";

// Bind the editor to one immutable paper. A new route gets its own DOM and session draft.
function bindSchoolRevision(panel,paper,route,{request,safe,stimulus,go,url}) {
  const tray=panel.querySelector(".revision-tray");
  if(!tray) return;
  const body=tray.querySelector(".revision-body");
  const storageKey="school-revision-draft:"+paper.id;
  const groups=new Map();
  for(const section of paper.sections) for(const item of section.items) groups.set(item.number,{item,section});
  const fresh=()=>({title:paper.title,note:"",edits:{},token:crypto.randomUUID()});
  let draft=fresh(), history, loading=false, storageOK=true;
  try {
    const stored=JSON.parse(sessionStorage.getItem(storageKey));
    if(stored && typeof stored.title==="string" && typeof stored.note==="string" &&
      stored.edits && typeof stored.edits==="object" && typeof stored.token==="string") draft=stored;
  } catch { storageOK=false; }
  const status=()=>body.querySelector(".revision-status");
  function stash() {
    draft.token=crypto.randomUUID();
    try {sessionStorage.setItem(storageKey,JSON.stringify(draft));storageOK=true;} catch {storageOK=false;}
    const count=Object.keys(draft.edits).length;
    status().textContent=(storageOK?"本标签页保留草稿":"临时草稿仅在当前页面保留")+" · 已改 "+count+" 题";
    body.querySelector("[type=submit]").disabled=!(count || draft.title.trim()!==paper.title);
  }
  function row(n,patch) {
    const {item,section}=groups.get(n);
    const source=section.stimulus || section.teacher_script || item.stimulus;
    const fields=patch || item;
    const area=(key,label,value,limit,rows=2)=>'<label>'+label+'<textarea required rows="'+rows+'" data-edit-field="'+key+'" maxlength="'+limit+'">'+safe(value)+'</textarea></label>';
    const options=fields.options?.map((o,i)=>area("option","选项 "+String.fromCharCode(65+i),o,1000,1)).join("") || "";
    const answer=item.kind==="choice"?'<label>正确选项<select data-edit-field="answer">'+fields.options.map((_,i)=>{
      const ch=String.fromCharCode(65+i);return '<option'+(ch===fields.answer?' selected':'')+'>'+ch+'</option>';
    }).join("")+'</select></label>':area("answer","参考答案",fields.answer,3000);
    return (source?'<details class="revision-source"><summary>本题材料与题图</summary>'+stimulus(section.stimulus)+
      (section.teacher_script?'<p><b>教师朗读稿</b>　'+safe(section.teacher_script)+'</p>':'')+stimulus(item.stimulus)+'</details>':'')+
      area("stem","题干",fields.stem,3000)+'<div class="revision-options">'+options+'</div>'+answer+area("rubric","评阅要点",fields.rubric,3000);
  }
  function form() {
    const entries=[...groups.entries()];
    const initial=Number(Object.keys(draft.edits)[0]) || entries[0][0];
    return '<form class="revision-form"><label>卷名<input maxlength="100" required name="title" value="'+safe(draft.title)+'"></label>'+
      '<label>选择题目<select name="number">'+entries.map(([n,{item,section}])=>'<option value="'+n+'"'+(initial===n?' selected':'')+'>第 '+n+' 题 · '+safe(section.title)+' · '+safe(item.stem.slice(0,32))+'</option>').join("")+'</select></label>'+
      '<div class="revision-fields">'+row(initial,draft.edits[initial])+'</div>'+
      '<label>校订备注（仅教师可见）<input name="note" maxlength="300" value="'+safe(draft.note)+'" placeholder="可选，如：明确第 2 题的单位"></label>'+
      '<label class="revision-confirm"><input type="checkbox" name="checked" required>我已核对改动题目的材料、答案和评阅要点</label>'+
      '<p class="revision-status" role="status">'+(storageOK?'本标签页保留草稿':'临时草稿仅在当前页面保留')+' · 已改 '+Object.keys(draft.edits).length+' 题</p>'+
      '<div class="revision-save"><button class="button primary" type="submit"'+(!(Object.keys(draft.edits).length || draft.title.trim()!==paper.title)?' disabled':'')+'>保存为 V'+((paper.edition_number||1)+1)+'</button>'+
      '<span>原卷和已下载的试卷保留原版。</span></div><p role="alert" class="revision-error"></p></form>';
  }
  function staleDraft(latest) {
    const edits=Object.values(draft.edits);
    if(!edits.length && draft.title.trim()===paper.title && !draft.note.trim()) return "";
    const text=["卷名　"+draft.title, draft.note && "校订备注　"+draft.note];
    for(const q of edits) {
      text.push("第 "+q.number+" 题　"+q.stem);
      if(q.options) text.push(...q.options.map((o,i)=>String.fromCharCode(65+i)+". "+o));
      text.push("参考答案　"+q.answer,"评阅要点　"+q.rubric,"");
    }
    return '<details class="stale-revision"><summary>查看本标签页未保存的校订</summary>'+
      '<p>以下内容来自你在旧版的草稿，可对照最新版核查。</p>'+
      '<label>待核对的草稿<textarea readonly rows="8">'+safe(text.filter(Boolean).join("\n"))+'</textarea></label>'+
      '<a target="_blank" rel="noopener" href="'+url({...route,paper:latest.id,revise:"1",edition:"teacher"})+'">在新标签页对照 V'+latest.version+'</a></details>';
  }
  async function open() {
    if(history || loading || !tray.open) return;
    loading=true;
    body.innerHTML='<p role="status">正在读取卷本记录…</p>';
    try {
      const result=await request("/api/school-papers/"+encodeURIComponent(paper.id)+"/revisions");
      if(!tray.isConnected) return;
      history=result.items;
      const current=history[0].id===paper.id;
      const links=history.map(x=>x.id===paper.id?'<span aria-current="page">V'+x.version+' 本页</span>':
        '<a href="'+url({...route,paper:x.id,revise:"1",edition:"teacher"})+'" title="'+safe(x.title)+'">查看 V'+x.version+'</a>').join("");
      body.innerHTML='<nav class="revision-history" aria-label="卷本记录">'+links+'</nav>'+
        (paper.correction?'<p class="revision-receipt">本版校订　'+(paper.correction.numbers.length?'第 '+safe(paper.correction.numbers.join("、"))+' 题':'卷名')+
          (paper.correction.note?'　·　'+safe(paper.correction.note):'')+'</p>':'')+
        (current?form():'<p>此页为历史卷。从卷本记录打开最新版本可继续校订。</p>'+staleDraft(history[0]));
    } catch(error) {body.innerHTML='<p role="alert">'+safe(error.message)+'　<button type="button" data-revision-retry>重试</button></p>';}
    finally {loading=false;}
  }
  tray.addEventListener("toggle",open);
  body.addEventListener("click",event=>{if(event.target.closest("[data-revision-retry]")) open();});
  body.addEventListener("change",event=>{
    if(event.target.name!=="number") return;
    const n=Number(event.target.value);
    body.querySelector(".revision-fields").innerHTML=row(n,draft.edits[n]);
  });
  body.addEventListener("input",event=>{
    const input=event.target, f=body.querySelector("form");
    if(input.name==="title" || input.name==="note") draft[input.name]=input.value;
    else if(input.hasAttribute("data-edit-field")) {
      const number=Number(f.elements.number.value);
      const original=groups.get(number).item;
      const patch={number};
      for(const field of f.querySelectorAll("[data-edit-field]")) {
        const k=field.dataset.editField;
        if(k==="option") (patch.options ||= []).push(field.value.trim());
        else patch[k]=field.value.trim();
      }
      if(Object.entries(patch).every(([k,v])=>JSON.stringify(v)===JSON.stringify(original[k]))) delete draft.edits[number];
      else draft.edits[number]=patch;
    } else return;
    f.elements.checked.checked=false;
    f.querySelector("[role=alert]").textContent="";
    stash();
  });
  body.addEventListener("submit",async event=>{
    event.preventDefault();
    const f=event.target, button=f.querySelector("[type=submit]"), error=f.querySelector("[role=alert]");
    if(f.inert || !f.reportValidity()) return;
    const invalid=Object.values(draft.edits).find(q=>!q.stem || !q.answer || !q.rubric ||
      (q.options && (q.options.some(o=>!o) || new Set(q.options).size!==q.options.length)));
    if(invalid) {
      f.elements.number.value=invalid.number;
      f.elements.number.dispatchEvent(new Event("change",{bubbles:true}));
      error.textContent="请完整填写第 "+invalid.number+" 题，并确认选项互不重复。";
      f.querySelector(".revision-fields textarea").focus();
      return;
    }
    f.inert=true;button.disabled=true;button.textContent="正在保存…";error.textContent="";
    try {
      const saved=await request("/api/school-papers/"+encodeURIComponent(paper.id)+"/revisions",{method:"POST",
        data:{title:draft.title,note:draft.note,edits:Object.values(draft.edits),request_id:draft.token}});
      try {sessionStorage.removeItem(storageKey);} catch {}
      if(tray.isConnected && !panel.closest("[hidden]")) go({...route,paper:saved.id,edition:"teacher",revise:null});
    } catch(err) {
      error.textContent=err.message;
      if(err.status===409) {
        const latest=await request("/api/school-papers/"+encodeURIComponent(paper.id)+"/revisions").catch(()=>null);
        if(latest?.items[0]?.id!==paper.id && latest?.items[0]) error.insertAdjacentHTML("beforeend",
          ' <a target="_blank" rel="noopener" href="'+url({...route,paper:latest.items[0].id,edition:"teacher",revise:"1"})+'">在新标签页打开最新卷</a>');
      }
    } finally {f.inert=false;button.disabled=false;button.textContent="保存为 V"+((paper.edition_number||1)+1);}
  });
  if(route.revise==="1") {tray.open=true;open();}
}
