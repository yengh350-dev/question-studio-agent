"use strict";

function createSchoolWorkspace({request, escape, routeHash, go, setMode}) {
  const panel = document.getElementById("school-workspace");
  const stageNames = {primary:"小学",middle:"初中",high:"高中"};
  const chineseNumbers = ["一","二","三","四","五","六","七","八","九","十"];
  let catalogRequest, catalog, selected;
  let pendingKey = "", busy = false;

  const safe = escape;
  const url = route => safe(routeHash("school",route));
  const link = (route,content,css="",attrs="") => '<a class="'+css+'" href="'+url(route)+'" '+attrs+'>'+content+'</a>';
  bindIssueLookup(document.getElementById("home-issue-lookup"),{request,safe,url});
  const keyOf = r => [r.stage,r.grade,r.subject].join("/");
  const scope = r => ({stage:r.stage,grade:r.grade,subject:r.subject});
  const titleOf = (raw,fallback) => raw?.title || fallback;
  function resolve(r) {
    const stage = catalog?.stages.find(s=>s.id===r.stage);
    const grade = stage?.grades.find(g=>String(g.grade)===String(r.grade));
    return {stage,grade,subject:grade?.subjects.find(s=>s.id===r.subject)};
  }
  function trail(r) {
    const {stage,grade,subject}=resolve(r);
    const result=[];
    const add=(label,route)=>result.push({label,route});
    const globalArchive=r.archive==="all" || r.archive==="1" && !r.subject;
    add("分科命题",{});
    if(!globalArchive && r.stage) add(titleOf(stage,stageNames[r.stage] || "学段"),{stage:r.stage});
    if(!globalArchive && r.grade) add(titleOf(grade,"年级"),{stage:r.stage,grade:r.grade});
    if(!globalArchive && r.subject) add(titleOf(subject,"学科"),{...scope(r),mode:r.mode});
    if(r.archive) add("学科卷档案",{...(globalArchive?{}:scope(r)),archive:r.archive,page:r.page});
    if(r.paper) add(r.edition==="teacher"?"教师卷":"学生卷",{...r,proof:null,code:null});
    if(r.paper && r.proof==="1") add("印后勘误",r);
    return result;
  }
  async function loadCatalog() {
    if(!catalogRequest) catalogRequest=request("/api/school-catalog").catch(error=>{catalogRequest=null;throw error;});
    catalog=await catalogRequest;
  }
  function heading(label,title) {
    return '<header class="school-heading">'+(label?'<p>'+safe(label)+'</p>':"")+'<h1>'+safe(title)+'</h1></header>';
  }
  function stageDirectory() {
    return heading("","选择学段")+'<div class="school-bands stage-directory">'+catalog.stages.map(s=>
      link({stage:s.id},'<strong>'+safe(s.title)+'</strong><span>'+safe(s.grades[0]?.title)+'至'+safe(s.grades.at(-1)?.title)+'</span>',"",'data-stage="'+safe(s.id)+'"')).join("")+'</div>';
  }
  function gradeDirectory(stage) {
    return '<div class="syllabus-index">'+heading(stage.title,"选择年级")+'<nav class="school-grades" aria-label="年级">'+stage.grades.map(g=>
      link({stage:stage.id,grade:g.grade},'<strong>'+safe(g.title)+'</strong><small>'+g.subjects.length+' 门学科</small><span aria-hidden="true">↗</span>')).join("")+'</nav></div>';
  }
  function subjectDirectory(stage,grade) {
    const groups=new Map();
    for(const subject of grade.subjects) {
      const name=subject.group || "学科";
      if(!groups.has(name)) groups.set(name,[]);
      groups.get(name).push(subject);
    }
    return '<div class="syllabus-index">'+heading(stage.title+" · "+grade.title,"选择学科")+[...groups.entries()].map(([name,subjects],i)=>
      '<section class="school-subjects tone-'+i%4+'"><h2>'+safe(name)+'</h2><div>'+subjects.map(s=>
        link({stage:stage.id,grade:grade.grade,subject:s.id},'<strong>'+safe(s.title)+'</strong><span aria-hidden="true">→</span>')).join("")+'</div></section>').join("")+'</div>';
  }
  function blueprint(profile,activity,caption) {
    if(!profile?.sections?.length) return "";
    const points=!activity && profile.total_points>0;
    const rows=profile.sections.map((section,index)=>
      '<li><span class="bp-num">'+safe(chineseNumbers[index] || index+1)+'</span><strong>'+safe(section.title)+'</strong><span>'+safe(section.item_count)+' 题'+(points?' · '+safe(section.points)+' 分':'')+'</span></li>').join("");
    return '<article class="school-blueprint layout-proof"><header><div class="proof-imprint"><span>命题底稿</span><span>卷面结构</span></div><h2>'+safe(caption)+'</h2>'+
      '<p>共 '+safe(profile.item_count)+' 题'+(points?'　／　满分 '+safe(profile.total_points)+' 分':'')+(profile.duration?'　／　建议 '+safe(profile.duration)+' 分钟':'')+'</p></header>'+
      '<ol>'+rows+'</ol><details class="first-proof"><summary>试排第一题</summary><div class="first-proof-body" role="status"></div></details></article>';
  }
  function paperCaption(grade,subject,mode) {
    const activity=subject.assessment_type==="activity";
    const title=activity ? (mode==="mock" ? "综合活动单" : "随堂活动单") : (catalog.modes.find(x=>x.id===mode)?.title || "练习卷");
    return grade.title+subject.title+" · "+title;
  }
  function generationTicket(route,mode) {
    const prefix=keyOf(route)+"/"+mode+":";
    if(!pendingKey.startsWith(prefix)) {
      const bytes=crypto.getRandomValues(new Uint8Array(16));
      pendingKey=prefix+Array.from(bytes,n=>n.toString(16).padStart(2,"0")).join("");
    }
    const id=pendingKey.slice(prefix.length);
    return {request_id:id,seed:parseInt(id.slice(0,8),16) & 0x7fffffff};
  }
  function modeOptions(subject) {
    const options=catalog.modes.filter(m=>subject.profiles?.[m.id]);
    return options.length?options:catalog.modes;
  }
  function configuration(r,{stage,grade,subject}) {
    const choices=modeOptions(subject);
    const mode=choices.find(m=>m.id===r.mode) || choices.find(m=>m.id==="mock") || choices[0];
    if(!mode) throw new Error("当前学科暂无出卷方案。");
    const plan=subject.profiles?.[mode.id];
    const contextualMode = m => subject.profiles?.[m.id]?.title || m.title;
    const activity=subject.assessment_type==="activity" || Number(r.grade)<=2;
    return '<div class="setting-mast">'+heading(stage.title+" · "+grade.title,subject.title+'命题')+'</div>'+
      '<div class="school-compose"><div><form id="school-build"><fieldset class="school-modes"><legend>选择卷型</legend><div>'+choices.map(m=>
        '<label><input name="schoolMode" type="radio" value="'+safe(m.id)+'" '+(m.id===mode.id?'checked':'')+'><span>'+safe(activity && m.id==="mock"?"综合活动":activity && m.id==="practice"?"随堂活动":contextualMode(m))+'</span></label>').join("")+'</div></fieldset>'+
      (subject.topics?.length?'<fieldset class="school-topics"><legend>参考学习主题</legend><ul>'+subject.topics.map(t=>'<li>'+safe(t)+'</li>').join("")+'</ul></fieldset>':"")+
      '<button class="button primary school-generate" type="submit">'+(activity?'生成活动单':'生成并预览试卷')+' <span aria-hidden="true">→</span></button>'+
      '<p class="school-error" role="alert" hidden></p></form></div>'+
      '<div class="school-structure">'+blueprint(plan,activity,paperCaption(grade,subject,mode.id))+'</div></div>'+
      '<div class="school-archive-entry">'+link({...scope(r),archive:"subject"},'查看本学科已生成的试卷 <span aria-hidden="true">→</span>')+'</div>';
  }
  function paperRoute(x,archive,page) {
    return {stage:x.stage,grade:x.grade,subject:x.subject,paper:x.id,mode:x.mode,archive:archive || null,page};
  }
  function archiveDirectory(result,r) {
    const items=result.items;
    const totalPages=Math.ceil(result.total/result.limit);
    const page=Math.floor(result.offset/result.limit)+1;
    const pagination=totalPages>1?'<nav class="sheet-pages" aria-label="档案翻页">'+
      (page>1?link({...r,page:page-1},'上一页'):"")+'<span>第 '+page+' / '+totalPages+' 页</span>'+
      (page<totalPages?link({...r,page:page+1},'下一页'):"")+'</nav>':"";
    const lookup='<form class="issue-lookup"><label>按纸面印发号找卷<input name="code" maxlength="40" required placeholder="JF-…" autocomplete="off" spellcheck="false"></label><button class="button quiet">找回印发文件</button></form><div class="issue-result" role="status"></div>';
    return heading(r.subject?resolve(r).subject?.title:"","学科卷档案")+lookup+(items.length?
      '<div class="school-archives">'+items.map(x=>
        link(paperRoute(x,r.archive,page),'<span><strong>'+safe(x.title)+'</strong><small>'+safe(x.grade_title)+' · '+safe(x.subject_title)+' · '+safe(x.item_count)+' 题 · V'+safe(x.edition_number || 1)+(x.created?' · '+safe(x.created.slice(0,16).replace("T"," "))+' UTC':'')+'</small></span><span aria-hidden="true">→</span>')).join("")+'</div>'+pagination:
      '<div class="school-empty"><p>这里还没有已生成的试卷。</p>'+link(scope(r),r.subject?'返回本学科命题':'选择学段开始命题','button quiet')+'</div>');
  }
  function catalogNotes() {
    if(!catalog.notes?.length) return "";
    const sources=(catalog.sources || []).filter(s=>/^https:\/\//.test(s.url));
    return '<details class="school-notes"><summary>课程范围与适用说明</summary><ul>'+catalog.notes.map(n=>'<li>'+safe(n)+'</li>').join("")+
      '</ul>'+sources.map(s=>'<a href="'+safe(s.url)+'" target="_blank" rel="noopener noreferrer">'+safe(s.title)+'</a>').join("")+'</details>';
  }
  function scoreTable(p) {
    return '<table class="exam-marking"><caption class="mark-caption">阅卷记分栏</caption><thead><tr><th scope="col">题组</th>'+
      p.sections.map((_,i)=>'<th scope="col">'+safe(chineseNumbers[i] || i+1)+'</th>').join("")+'<th scope="col">总分</th></tr></thead><tbody><tr><th scope="row">分值</th>'+
      p.sections.map(s=>'<td>'+safe(s.points)+'</td>').join("")+'<td>'+safe(p.total_points)+'</td></tr><tr><th scope="row">得分</th>'+
      p.sections.map(()=>'<td></td>').join("")+'<td></td></tr></tbody></table>';
  }
  function stimulus(s) {
    if(!s) return "";
    if(s.type==="diagram" && ["rectangle","right_triangle"].includes(s.shape)) {
      const triangle=s.shape==="right_triangle";
      const name=triangle?"直角三角形":"长方形";
      const desc=name+"，底边 "+s.width_label+"，"+(triangle?"左侧直角边 ":"高 ")+s.height_label+"。";
      return '<figure class="exam-diagram"><svg viewBox="0 0 320 150" role="img" aria-label="'+safe(desc)+'"><path d="'+
        (triangle?'M88 20V112H258Z M88 101H99V112':'M88 20H258V112H88Z')+'"/>'+
        '<text x="173" y="133" text-anchor="middle">'+safe(s.width_label)+'</text><text x="82" y="70" text-anchor="end">'+safe(s.height_label)+'</text></svg>'+
        '<figcaption>'+safe(s.title || "示意图（不按比例）")+'</figcaption></figure>';
    }
    if(s.type==="table") return '<div class="exam-data"><table><caption>'+safe(s.title || "材料数据")+'</caption><thead><tr>'+
      (s.headers||[]).map(x=>'<th scope="col">'+safe(x)+'</th>').join("")+'</tr></thead><tbody>'+
      (s.rows||[]).map(row=>'<tr>'+row.map(cell=>'<td>'+safe(cell)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
    return '<div class="exam-passage">'+(s.title?'<strong>'+safe(s.title)+'</strong>':"")+'<p>'+safe(s.text)+'</p></div>';
  }
  function responseArea(q,p) {
    const lines=Math.min(12,Math.max(1,Number(q.lines) || 1));
    if(q.kind==="choice") return '<p class="response-choice">作答 <span>（　　　）</span></p>';
    if(q.kind==="draw") return '<div class="response-draw" aria-label="作图区域">'+'<i></i>'.repeat(24*5)+'</div>';
    const writing=q.kind==="writing" && p.subject==="chinese";
    const caption=q.kind==="oral"?"口头表达记录":q.kind==="practical"?"活动记录":writing?"写作区 · 可另附稿纸":"作答区";
    if(writing) {
      const rows=Math.max(lines,p.grade<=4?12:p.grade<=6?16:p.grade<=9?24:34);
      const row='<div class="composition-row">'+'<i></i>'.repeat(24)+'</div>';
      return '<div class="response-block composition-block"><small>'+caption+'</small><div class="response-composition" aria-hidden="true">'+row.repeat(rows)+'</div></div>';
    }
    return '<div class="response-block"><small>'+caption+'</small><div class="response-lines" aria-hidden="true">'+'<i></i>'.repeat(lines)+'</div></div>';
  }
  function question(q,teacher,scored,p,sectionTitle) {
    const n=safe(q.number);
    return '<li class="exam-question'+(q.kind==="choice"?" question-choice":"")+(q.kind==="writing" && !teacher && p.subject==="chinese"?" composition-question":"")+'"><div class="exam-stem"><b>'+n+'.</b><div>'+(q.type_label && q.type_label!==sectionTitle?'<small class="exam-kind">'+safe(q.type_label)+'</small> ':"")+safe(q.stem)+'</div>'+(scored?'<small>'+safe(q.points)+' 分</small>':"")+'</div>'+
      stimulus(q.stimulus)+(q.options?.length?'<ol class="exam-options">'+q.options.map((o,i)=>'<li><span>'+String.fromCharCode(65+i)+'.</span> '+safe(o)+'</li>').join("")+'</ol>':"")+
      (teacher?'<aside class="exam-key"><strong>参考答案</strong><p>'+safe(q.answer)+'</p>'+(q.rubric?'<strong>评阅要点</strong><p>'+safe(q.rubric)+'</p>':"")+(q.source?'<strong>教材出处</strong><p>'+safe(q.source)+'</p>':"")+(q.quote?'<blockquote>'+safe(q.quote)+'</blockquote>':"")+'</aside>':responseArea(q,p))+'</li>';
  }
  function paperSection(s,index,p,teacher,scored) {
    const activity=p.assessment_type==="activity";
    const points=scored?s.points+" 分":teacher && activity?"观察量规 "+s.points+" 分":"";
    const intro='<header class="exam-section-title"><h2>'+safe(chineseNumbers[index] || index+1)+'、'+safe(s.title)+'</h2>'+
      (points?'<span>'+safe(points)+'</span>':"")+'</header><p class="exam-instruction">'+safe(s.instruction)+'</p>'+
      stimulus(s.stimulus)+(teacher && s.teacher_script?'<aside class="exam-script"><h3>教师朗读稿</h3><p lang="'+(p.subject==="english"?"en":"zh-CN")+'">'+safe(s.teacher_script)+'</p></aside>':"");
    const list=items=>items.length?'<ol class="exam-items">'+items.map(q=>question(q,teacher,scored,p,s.title)).join("")+'</ol>':"";
    const first=s.items[0];
    // Keep short source tables with the first question. Long writing areas span sheets.
    const joined=first && s.stimulus?.type==="table" && s.stimulus.rows.length<=6 && first.kind!=="writing";
    return '<section class="exam-section">'+(joined?'<div class="exam-start-group">'+intro+list([first])+'</div>'+list(s.items.slice(1)):intro+list(s.items))+'</section>';
  }
  function paperView(p,r) {
    const teacher=p.edition==="teacher";
    const editions='<div class="edition-switch" aria-label="试卷版本">'+[["student","学生卷"],["teacher","教师卷"]].map(([id,label])=>
      link({...r,edition:id==="teacher"?id:null,revise:null,issue:null},label,"",teacher===(id==="teacher")?'aria-current="page"':"")).join("")+'</div>';
    return '<div class="school-paper-top"><div>'+editions+'</div><div class="school-paper-actions"><button type="button" data-school-print>打印此卷</button>'+
      (!teacher?link({...r,edition:"teacher",revise:"1"},"校订此卷"):"")+
      '<a download href="/api/school-papers/'+encodeURIComponent(p.id)+'/export?edition='+(teacher?'teacher':'student')+'">下载 Word</a></div></div>'+
      (teacher?'<details class="issue-tray"><summary>班级印发与补印</summary><div class="issue-body"></div></details>':
        '<div class="issue-entry">'+link({...r,edition:"teacher",issue:"1",revise:null},"班级印发与补印")+'</div>')+
      (teacher?'<details class="revision-tray"><summary>校订此卷与版本记录　V'+safe(p.edition_number||1)+'</summary><div class="revision-body"></div></details>':'')+paperArticle(p);
  }
  function paperArticle(p) {
    const teacher=p.edition==="teacher", activity=p.assessment_type==="activity", scored=p.total_points>0 && !activity;
    const shortClass=p.assessment_type==="unscored" && p.item_count<=4?" short-assignment ":" ";
    return '<article class="school-paper'+shortClass+(teacher?'edition-teacher':'')+'"><header><div class="exam-edition"><span>'+safe(p.stage_title)+' · '+safe(p.grade_title)+(p.edition_number?' · V'+safe(p.edition_number):'')+'</span><span>'+(teacher?'教师卷 · 参考答案':activity?'学生活动单':'学生卷')+'</span></div>'+
      '<h1>'+safe(p.title)+'</h1><p class="exam-facts">'+safe(p.subject_title)+'<i>／</i>'+safe(p.item_count)+' 题'+(scored?'<i>／</i>满分 '+safe(p.total_points)+' 分':'')+(p.duration?'<i>／</i>'+(activity?'建议 ':'')+safe(p.duration)+' 分钟':'')+(teacher && activity && p.total_points>0?'<i>／</i>观察量规 '+safe(p.total_points)+' 分':'')+'</p>'+
      (!teacher?'<div class="exam-identity"><span>班级 <i></i></span><span>姓名 <i></i></span><span>日期 <i></i></span></div>':"")+'</header>'+
      (p.notes?.length?'<ul class="exam-notes">'+p.notes.map(note=>'<li>'+safe(note)+'</li>').join("")+'</ul>':"")+
      (scored && !teacher?scoreTable(p):"")+
      p.sections.map((s,i)=>paperSection(s,i,p,teacher,scored)).join("")+'</article>';
  }
  async function enter(r,current) {
    selected=r;

    panel.innerHTML='<p role="status" class="school-loading">正在读取…</p>';
    try {
      await loadCatalog();
      if(!current()) return;
      const context=resolve(r);
      if((r.stage && !context.stage) || (r.grade && !context.grade) || (r.subject && !context.subject)) throw new Error("课程目录中找不到这个年级或学科。");
      panel.dataset.stage=r.stage || "";
      if(r.paper) {
        const edition=r.edition==="teacher"?"teacher":"student";
        const paper=await request("/api/school-papers/"+encodeURIComponent(r.paper)+"?edition="+edition);
        if(!current()) return;
        if((r.subject && paper.subject!==r.subject) || (r.grade && String(paper.grade)!==String(r.grade)) || (r.stage && paper.stage!==r.stage)) throw new Error("这份试卷与所选年级或学科不符。");
        if(r.proof==="1" && edition==="teacher") {
          await showSchoolProofs(panel,paper,r,{request,safe,url,go,current});
          return;
        }
        panel.innerHTML=paperView(paper,r);
        if(edition==="teacher") {
          bindSchoolRevision(panel,paper,r,{request,safe,stimulus,go,url});
          bindSchoolIssues(panel.querySelector(".issue-tray"),paper,r,{request,safe,url});
        }
        document.body.classList.add("printing-school-paper");
      } else if(r.archive) {
        const filters=new URLSearchParams({latest:"1"});
        if(r.grade) filters.set("grade",r.grade);
        if(r.subject) filters.set("subject",r.subject);
        if(r.stage) filters.set("stage",r.stage);
        const page=Math.min(1000000, Math.max(1,parseInt(r.page,10)||1));
        filters.set("offset",(page-1)*24);filters.set("limit",24);
        const archived=await request("/api/school-papers?"+filters);
        if(current()) {
          panel.innerHTML=archiveDirectory(archived,r);
          bindIssueLookup(panel.querySelector(".issue-lookup"),{request,safe,url});
        }
      } else if(context.subject) panel.innerHTML=configuration(r,context);
      else if(context.grade) panel.innerHTML=subjectDirectory(context.stage,context.grade)+catalogNotes();
      else if(context.stage) panel.innerHTML=gradeDirectory(context.stage)+catalogNotes();
      else panel.innerHTML=stageDirectory();
    } catch(error) {
      if(current()) panel.innerHTML=heading("","暂时无法打开")+'<p role="alert">'+safe(error.message)+'</p><div class="school-recover"><button class="button quiet" type="button" data-school-retry>重新读取</button>'+link({},'返回学段目录','button quiet')+'</div>';
    }
  }
  panel.addEventListener("click",event=>{
    if(event.target.closest("[data-school-print]")) window.print();
    if(event.target.closest("[data-school-retry]")) go(selected);
  });
  panel.addEventListener("toggle",async event=>{
    const details=event.target;
    if(!details.matches?.(".first-proof") || !details.open || details.dataset.loaded) return;
    details.dataset.loaded="pending";
    const output=details.querySelector(".first-proof-body");
    const mode=panel.querySelector('input[name="schoolMode"]:checked').value;
    const route=scope(selected), ticket=generationTicket(route,mode);
    output.textContent="正在排版…";
    try {
      const preview=await request("/api/school-papers/preview",{method:"POST",data:{...route,grade:Number(route.grade),mode,seed:ticket.seed}});
      if(!details.isConnected) return;
      const group=preview.sections[0], first=group.items[0];
      output.innerHTML='<p class="proof-instruction">'+safe(group.instruction)+'</p>'+stimulus(group.stimulus)+
        '<ol class="exam-items">'+question(first,false,preview.assessment_type!=="activity",preview)+'</ol>';
      details.dataset.loaded="ready";
    } catch(error) {
      delete details.dataset.loaded;
      output.textContent=error.message+"　收起后可重试。";
    }
  },true);
  panel.addEventListener("change",event=>{
    if(event.target.name!=="schoolMode") return;
    const mode=event.target.value, {subject,grade}=resolve(selected);
    selected={...scope(selected),mode};
    setMode(mode);
    panel.querySelector(".school-structure").innerHTML=blueprint(subject.profiles?.[mode],subject.assessment_type==="activity",paperCaption(grade,subject,mode));
  });
  panel.addEventListener("submit",async event=>{
    if(event.target.id!=="school-build") return;
    event.preventDefault();
    if(busy) return;
    const form=event.target,r=selected, context=resolve(r);
    const mode=new FormData(form).get("schoolMode");
    const ticket=generationTicket(r,mode);
    const errorMsg=form.querySelector("[role=alert]"), submit=form.querySelector("button[type=submit]");
    busy=true;form.querySelector(".school-modes").disabled=true;submit.disabled=true;submit.textContent="正在生成…";errorMsg.hidden=true;
    try {
      const p=await request("/api/school-papers",{method:"POST",data:{...scope(r),grade:Number(context.grade.grade),mode,...ticket}});
      if(pendingKey.endsWith(":"+ticket.request_id)) pendingKey="";
      if(panel.contains(form) && form.isConnected && !panel.closest("[hidden]")) go(paperRoute(p,false));
    } catch(error) {
      errorMsg.hidden=false;errorMsg.textContent=error.message;
    } finally {
      busy=false;form.querySelector(".school-modes").disabled=false;submit.disabled=false;submit.textContent=context.subject.assessment_type==="activity" || Number(r.grade)<=2?'生成活动单 →':'生成并预览试卷 →';
    }
  });
  return {enter,trail,paperArticle};
}
