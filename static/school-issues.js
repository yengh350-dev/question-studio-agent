"use strict";

function issueReceipt(item,safe) {
  const files="/api/school-papers/issued/"+encodeURIComponent(item.code)+"/";
  const printedAt = new Date(item.created).toLocaleString("zh-CN",{year:"numeric",month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"});
  return '<article class="issue-receipt"><header><div><h3>'+safe(item.class_label)+'</h3>'+
    '<p>'+safe(item.title)+' · V'+safe(item.version)+'</p></div><div class="issue-imprint"><strong>'+safe(item.code)+'</strong>'+
    '<small>'+safe(printedAt)+'</small></div></header>'+
    '<div class="issue-files"><a class="issue-student" download href="'+files+'student">下载学生用卷 Word</a>'+
    '<details><summary>教师留存文件</summary><a download href="'+files+'teacher">下载配套答案与评分 Word</a></details></div></article>';
}

function bindSchoolIssues(tray,paper,route,{request,safe,url}) {
  const workspace=tray.querySelector(".issue-body");
  const endpoint="/api/school-papers/"+encodeURIComponent(paper.id)+"/issues";
  let desk, loading=false, className="";
  function render(highlight) {
    const old=desk.latest.id!==paper.id;
    const latest=url({...route,paper:desk.latest.id,edition:"teacher",issue:"1",revise:null});
    workspace.innerHTML='<p class="issue-caption"><a href="'+url({...route,proof:"1",code:null,issue:"1",revise:null})+'">进入印后勘误</a>　登记后留存本班的师生 Word。两份文件每页都带相同印发号，可凭号补印。</p>'+
      '<form class="issue-registration"><label>印发班级<input name="classLabel" maxlength="50" required placeholder="如：'+safe(paper.grade_title)+'二班" value="'+safe(className)+'"></label>'+
      (old?'<div class="issue-older"><a href="'+latest+'">查看最新版 V'+safe(desk.latest.version)+'</a>'+
        '<label><input type="checkbox" name="old" required>本班继续使用历史卷 V'+safe(paper.edition_number || 1)+'</label></div>':'')+
      '<button class="button primary" type="submit">登记本班用卷</button></form><p class="issue-status" role="status"></p>'+
      '<div class="issue-list">'+(desk.items.length?'<h3>本卷登记</h3>':'')+
      desk.items.slice(0,4).map(item=>issueReceipt(item,safe)).join("")+
      (desk.items.length>4?'<details><summary>查看更早的 '+(desk.items.length-4)+' 次登记</summary>'+
        desk.items.slice(4).map(item=>issueReceipt(item,safe)).join("")+'</details>':'')+'</div>';
    if(highlight) workspace.querySelector(".issue-status").textContent=highlight;
  }
  async function load(force=false) {
    if(!tray.open || loading || (desk && !force)) return;
    loading=true;
    try {
      desk=await request(endpoint);
      render("");
    } catch(error) {
      desk=null;
      workspace.innerHTML='<p role="alert">'+safe(error.message)+' <button type="button" data-issue-refresh>重读印发登记</button></p>';
    } finally {loading=false;}
  }
  tray.addEventListener("toggle",()=>load());
  workspace.addEventListener("click",event=>{
    if(event.target.closest("[data-issue-refresh]")) load(true);
  });
  workspace.addEventListener("submit",async event=>{
    event.preventDefault();
    const form=event.target;
    if(loading || form.inert || !form.reportValidity()) return;
    const status=workspace.querySelector(".issue-status");
    className=form.elements.classLabel.value.trim();
    form.inert=true;status.textContent="正在留存本班用卷…";
    try {
      const receipt=await request(endpoint,{method:"POST",data:{class_label:className,
        latest_id:desk.latest.id,allow_historical:Boolean(form.elements.old?.checked)}});
      desk.items=[receipt,...desk.items.filter(item=>item.code!==receipt.code)];
      className="";
      render("已找到本班的印发文件，印发号 "+receipt.code+"。");
      workspace.querySelector(".issue-student")?.focus();
    } catch(error) {
      status.textContent=error.message;
      if(error.status===409) {
        form.querySelector("button").disabled=true;
        status.insertAdjacentHTML("beforeend",' <button type="button" data-issue-refresh>刷新卷本</button>');
      }
    } finally {form.inert=false;}
  });
  if(route.issue==="1") {tray.open=true;load();}
}

function bindIssueLookup(form,{request,safe,url}) {
  let revision=0;
  const button=form.querySelector("button"), result=form.nextElementSibling;
  form.elements.code.addEventListener("input",()=>{
    revision++;
    result.replaceChildren();
    button.disabled=false;
  });
  form.addEventListener("submit",async event=>{
    event.preventDefault();
    if(button.disabled || !form.reportValidity()) return;
    const requestRevision=++revision;
    button.disabled=true;result.textContent="正在查找印发文件…";
    const code=form.elements.code.value.normalize("NFKC").trim().toUpperCase();
    try {
      const item=await request("/api/school-papers/issued/"+encodeURIComponent(code));
      if(requestRevision!==revision) return;
      const paper=url({paper:item.paper_id,stage:item.stage,grade:item.grade,subject:item.subject,edition:"teacher",issue:"1"});
      const proof=url({paper:item.paper_id,stage:item.stage,grade:item.grade,subject:item.subject,edition:"teacher",proof:"1",code:item.code});
      result.innerHTML=issueReceipt(item,safe)+'<a class="issue-backref" href="'+proof+'">核对本班印后勘误</a>　'+'<a class="issue-backref" href="'+paper+'">打开登记时的 V'+safe(item.version)+' 卷面</a>';
    } catch(error) {if(requestRevision===revision) result.textContent=error.message;}
    finally {if(requestRevision===revision) button.disabled=false;}
  });
}
