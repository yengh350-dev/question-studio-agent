"use strict";

const TYPES = {single:"单选", multiple:"多选", brief:"简答", judge:"判断"};
const LEVELS = {easy:"基础", medium:"进阶", hard:"挑战"};
const STATUSES = {draft:"草稿", review:"待审校", banked:"已入库", discarded:"已废弃"};
const VIEWS = {home:"出题工作台", school:"学段命题", sheet:"试卷卷面", material:"教材", chapter:"章节", compose:"按教材出题", materials:"教材书架", evidence:"教材证据台", revisions:"教材换版", bank:"审校与题库", assessments:"试卷与课堂", practice:"作答与讲评", parallel:"平行卷实验室", exams:"考试场次",diagnostics:"测验质量诊断",rescoring:"答案键复核"};
const $ = id => document.getElementById(id);
const escape = value => String(value ?? "").replace(/[&<>"']/g, char => (
  {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]
));
const state = {
  view:"home", route:{}, visit:0, batch:null, batchQuestions:[], allQuestions:[], names:{}, materials:[], material:null, chapters:new Set(), points:{}, status:"draft",
  questions:[], focused:"", selected:new Set(), filterTimer:null, currentRequest:0, detailRequest:0, evidence:null, materialRequest:0,
};
let toastTimer;

async function request(path, options = {}) {
  const init = {...options};
  if (init.data !== undefined) {
    init.body = JSON.stringify(init.data);
    init.headers = {"Content-Type":"application/json"};
    delete init.data;
  }
  const response = await fetch(path, init);
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    const error = new Error(failure.error || "未能完成操作，请确认本地服务仍在线。");
    error.status = response.status;
    throw error;
  }
  return options.binary ? response.blob() : response.json();
}

function notice(text, error = false) {
  clearTimeout(toastTimer);
  const el = $("toast");
  el.textContent = text;
  el.classList.toggle("error", error);
  el.hidden = false;
  toastTimer = setTimeout(() => {el.hidden = true;}, error ? 7000 : 4200);
}
function errorNotice(error) {notice(error.message, true);}
const assessments = createAssessmentWorkspace({request, notice, escape, types:TYPES, levels:LEVELS});
const practice = createPracticeWorkspace({request, notice, escape, types:TYPES});
const exams = createExamWorkspace({request, notice, escape});
const quality = createQualityWorkspace({request, notice, escape, types:TYPES});
const rescoring = createRescoreWorkspace({request, notice, escape, types:TYPES});
const evidence = createEvidenceWorkspace({request, notice, escape, onPick:prepareEvidence});
const parallel = createParallelWorkspace({request, notice, escape});
const revisions = createRevisionsWorkspace({request,notice,escape,refreshMaterials:async()=>{
  const materials=await refreshMaterials();
  await refreshStats();
  return materials;
}});

const school = createSchoolWorkspace({request, escape, routeHash, go:selection=>showView("school",true,selection), setMode:mode=>updateViewContext("school",{mode})});
const studyViews = ["home","materials","material","chapter","compose","evidence","revisions"];
const routeKeys = ["stage","grade","subject","paper","edition","revise","issue","proof","code","archive","page","mode","materialId","chapterId","new","items","status","search","kind","level","questionId","examId","slot","id","version","sessionId","teacherEdition","blueprintId","pairId","pointId","claimId","start","end"];
function cleanRoute(selection = {}) {
  const route = {};
  for (const key of routeKeys) {
    const value = selection?.[key];
    if (value === undefined || value === null || value === "" || value === false) continue;
    if (["version","slot","start","end"].includes(key)) {
      const n=Number(value);
      if (Number.isInteger(n) && n >= (key==="start" ? 0 : 1)) route[key]=n;
    } else if (key==="teacherEdition") {if (value===true || value==="true") route[key]=true;}
    else route[key]=String(value);
  }
  return route;
}
function routeHash(view, selection={}) {
  const params=new URLSearchParams(cleanRoute(selection));
  return "#"+view+(params.size?"?"+params:"");
}
function currentBookId() {
  try {return localStorage.getItem("question-studio-last-book") || "";} catch {return "";}
}
function rememberBook(id) {
  try {localStorage.setItem("question-studio-last-book",id);} catch {}
}
function crumbTrail() {
  const v=state.view,r=state.route, b=state.materials.find(book=>book.id===r.materialId);
  const chapter=state.material?.id===r.materialId && state.material.chapters.find(c=>c.id===r.chapterId);
  const list=[];
  const add=(view,label,route)=>list.push({view,label,route});
  if(v==="school") {
    add("home",VIEWS.home);
    for(const entry of school.trail(r)) add("school",entry.label,entry.route);
    return list;
  }
  if (studyViews.includes(v) || (["sheet","bank"].includes(v) && r.items)) {
    add("home",VIEWS.home);
    if(v==="materials") add(v,VIEWS[v]);
    if(r.materialId) add("material",b?.title || "教材",{materialId:r.materialId});
    if(r.chapterId) add("chapter",chapter?.title || state.names["chapter:"+r.chapterId] || "章节",{materialId:r.materialId,chapterId:r.chapterId});
    if((v==="material" && !r.materialId) || (v==="chapter" && !r.chapterId)) add(v,VIEWS[v]);
    if(["compose","evidence","revisions"].includes(v)) add(v,VIEWS[v],r);
    if(v==="sheet") add("sheet",r.edition==="teacher"?"教师卷":"学生卷",r);
    if(v==="bank") {
      add("sheet","试卷卷面",{materialId:r.materialId,chapterId:r.chapterId,items:r.items});
      add("bank","本次草稿",{...r,questionId:null});
    }
  } else if(v==="bank") add(v,VIEWS[v],{...r,questionId:null});
  else {
    const paper={id:r.id,version:r.version}, exam={...paper,examId:r.examId};
    add("assessments",VIEWS.assessments);
    if(r.id) add("assessments",state.names["paper:"+r.id] || "试卷卷档",paper);
    if(v==="assessments" && (r.blueprintId || r.new)) add(v,state.names["blueprint:"+r.blueprintId] || "新建蓝图",r);
    if(["exams","diagnostics","rescoring"].includes(v)) {
      add("exams",r.examId ? (state.names["exam:"+r.examId] || "考试场次") : "考试场次",exam);
      if(v!=="exams") add("diagnostics",VIEWS.diagnostics,{...exam,slot:r.slot});
      if(v==="rescoring") add(v,(r.slot?"第 "+r.slot+" 题 · ":"")+VIEWS[v],r);
    } else if(v==="sheet") add(v,r.edition==="teacher"?"教师卷":"学生卷",r);
    else if(v!=="assessments") add(v,VIEWS[v],r);
  }
  if(v==="bank" && r.questionId) add(v,"单题审校",r);
  return list;
}
function paintCrumbs() {
  const trail=crumbTrail();
  $("crumb").innerHTML=trail.map((c,i)=>i===trail.length-1
    ? '<span aria-current="page">'+escape(c.label)+'</span>'
    : '<a href="'+escape(routeHash(c.view,c.route))+'">'+escape(c.label)+'</a><i aria-hidden="true">›</i>').join("");
  document.title = (document.documentElement.hasAttribute("data-trial-workspace") ? "【现场试用】" : "") + trail[trail.length-1].label+" · 题研工坊";
}
function updateViewContext(view,patch,names={},push=false) {
  if(state.view!==view) return;
  Object.assign(state.names,names);
  state.route=cleanRoute({...state.route,...patch});
  const url=routeHash(view,state.route);
  if(location.hash!==url) history[push?"pushState":"replaceState"]({},"",url);
  paintCrumbs();
}
function routeLink(view,label,route={},cls="button quiet") {
  return '<a class="'+cls+'" href="'+escape(routeHash(view,route))+'">'+escape(label)+'</a>';
}
async function openTeachingSheet(r, visit) {
  const panel=$("teaching-sheet"), teacher=r.edition==="teacher";
  panel.innerHTML='<p role="status">正在排版…</p>';
  const params = new URLSearchParams({edition:teacher?"teacher":"student"});
  let parent;
  if(r.id) {
    params.set("paper_id",r.id);params.set("version",r.version || "");
    parent=routeLink("assessments","返回这份冻结卷",{id:r.id,version:r.version,teacherEdition:teacher});
  } else {
    params.set("material_id",r.materialId || "");params.set("items",r.items || "");
    if(r.chapterId) params.set("chapter_id",r.chapterId);
    parent=routeLink("bank","审校本批题目",{materialId:r.materialId,chapterId:r.chapterId,items:r.items,status:"draft"});
  }
  try {
    const paper=await request("/api/teaching-sheet?"+params);
    if(visit!==state.visit) return;
    if(r.id) state.names["paper:"+r.id]=paper.title;
    if(!r.id && r.chapterId) state.names["chapter:"+r.chapterId]=paper.title.replace(/ · 课堂练习$/,"");
    params.set("format","docx");params.set("revision",paper.revision);
    const editionLink=(label,id)=>'<a href="'+escape(routeHash("sheet",{...r,edition:id}))+'" '+(teacher===(id==="teacher")?'aria-current="page"':'')+'>'+label+'</a>';
    panel.innerHTML='<div class="school-paper-top"><div class="edition-switch" aria-label="试卷用途">'+
      editionLink("学生卷",null)+editionLink("教师卷","teacher")+'</div><div class="school-paper-actions">'+parent+
      '<button type="button" id="teaching-print">打印此卷</button><a download href="/api/teaching-sheet?'+escape(params.toString())+'">下载 Word</a></div></div>'+school.paperArticle(paper);
    $("teaching-print").addEventListener("click",()=>window.print());
    document.body.classList.add("printing-school-paper");
  } catch(error) {
    if(visit===state.visit) panel.innerHTML='<p role="alert">'+escape(error.message)+'</p>'+parent;
  }
}

function unavailable(target,label) {
  const html='<div class="study-missing"><h2>'+escape(label)+'</h2>'+routeLink("materials","打开教材书架")+'</div>';
  const el=$({"material":"book-folder","chapter":"chapter-folder","compose":"compose-context"}[target] || "book-folder");
  el.innerHTML=html;
  if(target==="compose") $("builder").hidden=true;
}
async function showView(view, updateHash=true, selection=null) {
  if (!Object.hasOwn(VIEWS,view)) view="home";
  const r=cleanRoute(selection), visit=++state.visit, previous=state.view;
  ++state.materialRequest;
  if(state.material) $("material-picker").value=state.material.id;
  ++state.detailRequest;
  if(view==="bank") {
    const before=state.route.items;
    state.batch = r.items ? new Set(r.items.split(",").filter(Boolean)) : null;
    state.batchQuestions=[];
    if (before!==r.items || previous!=="bank") {
      state.selected.clear();
    }
    $("search").value=r.search || "";
    $("kind-filter").value=Object.hasOwn(TYPES,r.kind)?r.kind:"";
    $("level-filter").value=Object.hasOwn(LEVELS,r.level)?r.level:"";
    state.status=Object.hasOwn(STATUSES,r.status)?r.status:"draft";
    state.focused=r.questionId || "";
    $("view-bank").dataset.folder=r.questionId?"detail":"list";
    $("question-detail").hidden=!r.questionId;
    $("question-list").hidden=Boolean(r.questionId);
    if(r.questionId) $("question-detail").textContent="正在读取题目…";
  }
  document.body.classList.remove("printing-school-paper");
  state.view=view;state.route=r;
  if(updateHash && location.hash!==routeHash(view,r)) history.pushState({},"",routeHash(view,r));
  for(const id of Object.keys(VIEWS)) $("view-"+id).hidden=id!==view;
  const root=view==="school" || studyViews.includes(view) || (["bank","sheet"].includes(view) && r.items)?"home":view==="bank"?"bank":"assessments";
  document.querySelectorAll(".sidebar nav [data-view]").forEach(button=>{
    if(button.dataset.view===root) button.setAttribute("aria-current",view===root?"page":"location");
    else button.removeAttribute("aria-current");
  });
  paintCrumbs();
  window.scrollTo(0,0);
  if(view==="compose") {
    $("builder").inert=true;
    $("builder").setAttribute("aria-busy","true");
  }
  if(view==="bank") {
    $("bank-heading").textContent=r.questionId?"单题审校":state.batch?"本次生成的草稿":"审校与题库";
    $("bank-context").textContent=r.questionId?"核对本题的参考答案与教材原文，再记录审校决定。":state.batch?"这一批共 "+state.batch.size+" 题。按状态逐题核对原文，审校通过后即可入库。":"核对题目与原文，通过审校后可入库导出。";
    $("return-to-sheet").hidden=!r.items;
    if(r.items) $("return-to-sheet").href=routeHash("sheet",{materialId:r.materialId,chapterId:r.chapterId,items:r.items});
    paintStatusSelection();
  }
  try {
    if(view==="sheet") {
      await openTeachingSheet(r,visit);
      if(visit!==state.visit) return;
    }
    if(view==="school") await school.enter(r,()=>visit===state.visit);
    if(r.materialId && (studyViews.includes(view) || (view==="bank" && r.items))) {
      if(!state.materials.some(m=>m.id===r.materialId)) {
        if(["compose","material","chapter"].includes(view)) {unavailable(view,"这份教材不在当前工作区");return;}
        if(["evidence","revisions"].includes(view)) {$(view==="evidence"?"evidence-workspace":"revision-workspace").textContent="指定教材不在当前工作区。";return;}
      } else if(state.material?.id!==r.materialId) {
        $("material-picker").value=r.materialId;
        await loadMaterial(r.materialId);
        if(visit!==state.visit) return;
      }
    }
    if(["home","materials","material","chapter"].includes(view)) paintShelf();
    if(["material","chapter"].includes(view)) await showRecentBatches(view,visit);
    if(view==="compose") {
      const ch=r.chapterId && state.material?.chapters.find(c=>c.id===r.chapterId);
      if(r.chapterId && !ch) {unavailable(view,"这一章不在当前教材中");return;}
      if(!state.material) {unavailable(view,"先导入一份教材");return;}
      if(r.pointId) {
        const params=new URLSearchParams({point_id:r.pointId});
        const record=await request("/api/materials/"+encodeURIComponent(state.material.id)+"/evidence?"+params);
        if(visit!==state.visit) return;
        const point=record.point,claim=r.claimId && point?.claims.find(item=>item.id===r.claimId);
        if(!point || (r.chapterId && point.chapter_id!==r.chapterId) || (r.claimId && !claim)) {
          unavailable(view,"原文定位与当前章节不匹配");return;
        }
        applyEvidence(point,claim);
      }
      $("builder").hidden=false;
      if(ch) state.chapters=new Set([ch.id]);
      $("compose-scope").open=!ch;
      $("compose-context").textContent=[state.material.title,ch?.title].filter(Boolean).join(" / ");
      paintChapters();
      $("builder").inert=false;
      $("builder").removeAttribute("aria-busy");
    }
    if(view==="bank") {
      paintBankTabs();
      if(r.questionId) await loadQuestion(r.questionId);
      else await Promise.all([refreshBatchStats(),refreshQuestions()]);
    }
    if(view==="evidence") await evidence.enter(state.materials,state.material?.id,r);
    if(view==="revisions") await revisions.enter(state.materials,state.material?.id);
    if(view==="assessments") await assessments.enter(state.materials,state.material?.id,r);
    if(view==="parallel") await parallel.enter(r);
    if(view==="practice") await practice.enter(Object.keys(r).length?r:null,state.learnerOrigin);
    if(view==="exams") await exams.enter(r,state.learnerOrigin);
    if(view==="diagnostics") await quality.enter(r.examId,r.slot);
    if(view==="rescoring") await rescoring.enter(r);
    if(visit===state.visit) {
      paintCrumbs();
      if(updateHash || previous!==view) {
        const heading=$("view-"+view).querySelector("h1");
        if(heading) {heading.tabIndex=-1;heading.focus({preventScroll:true});}
      }
    }
  } catch(error) {
    if(visit!==state.visit) return;
    errorNotice(error);
    if(view==="compose" && r.pointId) unavailable(view,"指定原文暂时无法读取");
    if(["diagnostics","rescoring","exams"].includes(view)) {
      $({diagnostics:"quality-workspace",rescoring:"rescore-workspace",exams:"exam-workspace"}[view]).innerHTML='<p class="study-missing">指定记录暂时无法打开。'+routeLink("assessments","返回试卷与课堂")+'</p>';
    }
  }
}
function quotaInputs(parent, values, defaults) {
  $(parent).innerHTML = Object.entries(values).map(([id, label]) =>
    `<label>${label}<input type="number" min="0" max="50" required value="${defaults[id]}" data-quota="${id}" inputmode="numeric"></label>`
  ).join("");
}

$("draft-allocation").addEventListener("click",event=>{
  const target=event.target.closest("[data-edit-quota]");
  if(!target) return;
  $("compose-options").open=true;
  const field=$("type-quotas").querySelector('input[data-quota="'+target.dataset.editQuota+'"]');
  field?.focus();
  field?.select();
});

function quotaValues(parent) {
  return Object.fromEntries(Array.from($(parent).querySelectorAll("input"), input =>
    [input.dataset.quota, input.value === "" ? -1 : Number(input.value)]
  ));
}

function formRequest() {
  return {
    material_id:state.material?.id, chapter_ids:[...state.chapters], count:Number($("question-count").value),
    types:quotaValues("type-quotas"), difficulty:quotaValues("level-quotas"), mode:$("mode").value,
    point_counts:Object.fromEntries(Object.entries(state.points).filter(([,value]) => value !== 0)),
    evidence_policy:$("evidence-policy-field").hidden ? "balanced" : $("evidence-policy").value,
    evidence_claims:state.evidence?.claimId ? {[state.evidence.pointId]:state.evidence.claimId} : undefined,
  };
}

function evaluatePlan() {
  const showPolicy = state.material && state.material.id !== "demo-algorithms" && $("mode").value === "local";
  $("evidence-policy-field").hidden = !showPolicy;
  if (!showPolicy || (state.evidence && !state.points[state.evidence.pointId])) state.evidence = null;
  $("evidence-pinned").hidden = !state.evidence;
  if (state.evidence) $("evidence-pinned").textContent = "指定原文 · " + state.evidence.label + " · " + state.evidence.locator;
  const plan = formRequest(), output = $("plan-info");
  const sum = entries => Object.values(entries).reduce((a,b) => a+b, 0);
  const allValues = [...Object.values(plan.types), ...Object.values(plan.difficulty), ...Object.values(plan.point_counts)];
  let bad = !Number.isInteger(plan.count) || plan.count < 1 || plan.count > 50 ||
    allValues.some(n => !Number.isInteger(n) || n < 0 || n > 50) || !plan.chapter_ids.length;
  const included=["single","multiple","judge","brief"].filter(type=>plan.types[type]>0);
  $("draft-allocation").innerHTML=included.length ? included.map(type=>
    '<button type="button" data-edit-quota="'+type+'"><strong>'+TYPES[type]+'题</strong><span>'+plan.types[type]+' 题</span></button>').join("") : '<p>尚未分配题型。</p>';
  const pointTotal = sum(plan.point_counts);
  bad ||= sum(plan.types) !== plan.count || sum(plan.difficulty) !== plan.count || (pointTotal !== 0 && pointTotal !== plan.count);
  output.textContent = `题型 ${sum(plan.types)} / ${plan.count} · 难度 ${sum(plan.difficulty)} / ${plan.count} · 知识点 ${pointTotal || "均衡分配"}`;
  output.classList.toggle("invalid", bad);
  $("generate-button").disabled = bad || $("plan-form").ariaBusy === "true";
  return !bad;
}

function paintQuotas() {
  const points = (state.material?.chapters || []).filter(c => state.chapters.has(c.id)).flatMap(c => c.points);
  const allowed = new Set(points.map(p => p.id));
  state.points = Object.fromEntries(Object.entries(state.points).filter(([key]) => allowed.has(key)));
  $("point-quotas").innerHTML = points.map(point => `
    <label class="point-row"><span>${escape(point.label)}</span><input type="number" min="0" max="50" value="${state.points[point.id] || 0}" aria-label="${escape(point.label)}题量" data-point="${point.id}"></label>
  `).join("");
  evaluatePlan();
}

function paintChapters() {
  if (!state.material) {
    $("chapter-list").innerHTML = '<p class="empty">请先选择一份教材。</p>';
    return;
  }
  $("chapter-list").innerHTML = state.material.chapters.map((chapter, i) => `
    <details class="chapter">
      <summary><label><input type="checkbox" data-chapter="${chapter.id}" ${state.chapters.has(chapter.id) ? "checked" : ""} aria-label="选择 ${escape(chapter.title)}">${escape(chapter.title)}</label>
      <small>${chapter.points.length} 个知识点</small></summary>
      <ol>${chapter.points.map(p => `<li>${escape(p.label)} · ${escape(p.locator)}</li>`).join("")}</ol>
    </details>
  `).join("");
  paintQuotas();
}

async function loadMaterial(id) {
  const ticket = ++state.materialRequest;
  const item = await request("/api/materials/" + encodeURIComponent(id));
  if (ticket !== state.materialRequest || $("material-picker").value !== id) return;
  state.material = item;
  state.chapters = new Set(item.chapters.map(c => c.id));
  state.points = {};
  state.evidence = null;
  $("evidence-policy").value = "balanced";
  paintChapters();
  paintShelf();
  return item;
}

async function refreshMaterials(preferred) {
  const result = await request("/api/materials");
  state.materials = result.items;

  $("material-picker").innerHTML = state.materials.map(item =>
    `<option value="${escape(item.id)}">${escape(item.title)}${item.id === "demo-algorithms" ? "（演示）" : ""}</option>`
  ).join("");
  const current = [preferred,state.material?.id,currentBookId()].find(id=>state.materials.some(item=>item.id===id)) || state.materials[0]?.id;
  if (current) {
    $("material-picker").value = current;
    await loadMaterial(current);
  }
  return state.materials;
}

function paintShelf() {
  const r=state.route,book=state.material;
  const featured=state.materials.find(item=>item.id===currentBookId()) || state.materials[0];
  $("home-book").innerHTML=featured ? '<div class="study-book-title"><span>当前教材</span><strong>'+escape(featured.title)+'</strong></div>'+
    routeLink("material","选择章节出题 →",{materialId:featured.id},"button primary") :
    '<button class="button primary" data-action="upload">导入第一份教材</button>';
  $("home-library").innerHTML='<div><h2>教材书架</h2><p>已收录 '+state.materials.length+' 份教材</p></div>'+routeLink("materials","管理教材 →");
  $("material-shelf").innerHTML=state.materials.length ? state.materials.map(item=>'<a class="study-row" href="'+escape(routeHash("material",{materialId:item.id}))+'"><span><strong>'+escape(item.title)+'</strong><small>'+escape(item.filename)+' · '+item.chapter_count+' 章 · '+item.point_count+' 个知识点</small></span><b aria-hidden="true">›</b></a>').join("") : '<p class="empty">书架为空。导入 TXT、Markdown、PDF 或 Word 教材后即可选章出题。</p>';
  if(!["material","chapter"].includes(state.view)) return;
  if(!book || (r.materialId && book.id!==r.materialId)) {unavailable(state.view,"找不到这份教材");return;}
  if(!r.materialId) updateViewContext(state.view,{materialId:book.id});
  rememberBook(book.id);
  const bookRoute={materialId:book.id};
  if(state.view==="material") {
    $("book-folder").innerHTML='<header class="study-page-heading"><div class="book-kicker">教材</div><h1>'+escape(book.title)+'</h1><p>'+escape(book.filename)+' · '+book.chapters.length+' 章</p></header><section class="chapter-index"><h2>选择出题章节</h2>'+book.chapters.map((ch,i)=>'<a class="study-row" href="'+escape(routeHash("chapter",{...bookRoute,chapterId:ch.id}))+'"><span class="chapter-no">'+String(i+1).padStart(2,"0")+'</span><span><strong>'+escape(ch.title)+'</strong><small>'+ch.points.length+' 个知识点</small></span><b aria-hidden="true">›</b></a>').join("")+'</section><details class="study-tools"><summary>全书出题与教材维护</summary><div>'+routeLink("compose","跨章节出题",bookRoute)+routeLink("evidence","查阅教材证据",bookRoute)+routeLink("revisions","教材换版",bookRoute)+'</div></details>';
  } else {
    const ch=book.chapters.find(c=>c.id===r.chapterId);
    if(!ch) {unavailable("chapter","这一章不在当前教材中");return;}
    $("chapter-folder").innerHTML='<header class="study-chapter-header"><div class="book-kicker">'+escape(book.title)+'</div><h1>'+escape(ch.title)+'</h1><p>'+ch.points.length+' 个知识点 · 本章原文可逐条核对</p>'+routeLink("compose","用本章出题 →",{...bookRoute,chapterId:ch.id},"button primary")+'</header><section class="chapter-points"><h2>知识点与原文</h2>'+ch.points.map(p=>'<details><summary>'+escape(p.label)+'</summary><small>'+escape(p.locator)+'</small><blockquote>'+escape(p.quote)+'</blockquote>'+routeLink("evidence","追溯这条原文",{...bookRoute,chapterId:ch.id,pointId:p.id},"study-link")+'</details>').join("")+'</section>';
  }
}
async function showRecentBatches(view,visit) {
  const holder=$(view==="material"?"book-folder":"chapter-folder");
  if(!holder.querySelector("h1")) return;
  const {materialId,chapterId}=state.route;
  const params=chapterId?"?chapter_id="+encodeURIComponent(chapterId):"";
  const {items}=await request("/api/materials/"+encodeURIComponent(materialId)+"/batches"+params);
  if(visit!==state.visit || !items.length) return;
  const time=new Intl.DateTimeFormat("zh-CN",{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit"});
  const rows=items.map(batch=>{
    const ch=state.material.chapters.find(c=>c.id===batch.chapter_id);
    const title=(ch?.title || "跨章节")+" · "+batch.ids.length+" 题 · "+time.format(new Date(batch.created));
    return '<li>'+routeLink("sheet",title,{materialId,chapterId:batch.chapter_id,items:batch.ids.join(",")},"study-link")+'</li>';
  }).join("");
  holder.insertAdjacentHTML("beforeend",'<details class="recent-batches"><summary>最近出题记录（'+items.length+'）</summary><ul>'+rows+'</ul></details>');
}
async function refreshBatchStats() {
  if(state.view!=="bank" || !state.batch) return;
  const visit=state.visit;
  const p=new URLSearchParams({ids:[...state.batch].join(",")});
  if(state.route.materialId) p.set("material_id",state.route.materialId);
  const {items}=await request("/api/questions?"+p);
  if(visit!==state.visit) return;
  state.batchQuestions=items;
  if(!state.route.status && items.length) {
    const first=Object.keys(STATUSES).find(key=>items.some(q=>q.status===key));
    if(first!==state.status) {state.status=first;await refreshQuestions();}
  }
  paintBankTabs();
}
async function refreshStats() {
  const data=await request("/api/questions");
  state.allQuestions=data.items;
  $("review-count").textContent=data.items.filter(q=>q.status==="review").length || "";
  paintBankTabs();
}
function paintBankTabs() {
  const all=state.view==="bank" && state.batch ? state.batchQuestions : state.allQuestions;
  $("bank-status").innerHTML=Object.entries(STATUSES).map(([key,title])=>
    '<button type="button" data-status="'+key+'" class="tab '+(state.status===key?"active":"")+'" aria-pressed="'+(state.status===key)+'">'+title+'<small>'+all.filter(q=>q.status===key).length+'</small></button>').join("");
}
function paintStatusSelection() {
  document.querySelectorAll("[data-status]").forEach(button => {
    const active = state.status === button.dataset.status;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
}

function paintQuestions() {
  const list = $("question-list"), active = document.activeElement;
  const prior = list.contains(active) && (active.dataset.question || active.dataset.pick);
  const focusSelector = active?.dataset.pick ? "data-pick" : "data-question";
  list.innerHTML = state.questions.length ? state.questions.map(item => `
    <div class="question-row ${item.id === state.focused ? "current" : ""}">
      ${state.status === "banked" ? `<input type="checkbox" data-pick="${item.id}" aria-label="选择此题导出" ${state.selected.has(item.id) ? "checked" : ""}>` : ""}
      <button type="button" data-question="${item.id}" aria-pressed="${item.id === state.focused}">
        <span class="tags"><span class="tag">${TYPES[item.type]}</span><span class="tag difficulty-${escape(item.difficulty)}">${LEVELS[item.difficulty]}</span>
        ${item.duplicate ? '<span class="tag warn">近似题</span>' : ""}</span>
        <span class="stem">${escape(item.stem)}</span><span class="muted">${escape(item.knowledge)}</span>
      </button>
    </div>`
  ).join("") : '<p class="empty">没有符合条件的题目。</p>';
  if (prior) list.querySelector(`[${focusSelector}="${prior}"]`)?.focus({preventScroll:true});
  $("export-bar").hidden = !state.selected.size || state.status !== "banked";
  $("selection-count").textContent = `已选 ${state.selected.size} 题`;
}

function highlightQuestion() {
  $("question-list").querySelectorAll("[data-question]").forEach(button => {
    const focused = button.dataset.question === state.focused;
    button.setAttribute("aria-pressed", String(focused));
    button.closest(".question-row")?.classList.toggle("current", focused);
  });
}

function focusQuestionRow(id) {
  const list = $("question-list");
  const row = [...list.querySelectorAll("[data-question]")].find(button=>button.dataset.question===id) || list.querySelector("button");
  if (row) {
    row.focus({preventScroll:true});
    row.scrollIntoView({block:"nearest"});
  }
}

async function refreshQuestions() {
  const query = new URLSearchParams({status:state.status, search:$("search").value, kind:$("kind-filter").value, level:$("level-filter").value});
  if(state.batch) {query.set("ids",[...state.batch].join(","));if(state.route.materialId) query.set("material_id",state.route.materialId);}
  const ticket = ++state.currentRequest;
  const result = await request("/api/questions?" + query.toString());
  if (ticket !== state.currentRequest) return;
  state.questions = state.batch ? result.items.filter(item=>state.batch.has(item.id)) : result.items;
  paintQuestions();
}

function answerText(q) {
  return Array.isArray(q.answer) ? q.answer.map(i => String.fromCharCode(65+i)).join("、") : q.answer;
}

function paintDetail(q) {
  if (!q) {
    $("question-detail").innerHTML = '<p class="empty">选中题目可查看答案、出处与审校记录。</p>';
    return;
  }
  const next = {
    draft:[["review","提交审校"],["discarded","废弃"]],
    review:[["banked","确认入库"],["draft","退回草稿"],["discarded","废弃"]],
    banked:[["draft","退回编辑"],["discarded","移出并废弃"]],
    discarded:[["draft","恢复草稿"]],
  }[q.status];
  const canEdit = ["draft","review"].includes(q.status);
  $("question-detail").innerHTML = `
    <button class="button quiet mobile-back" type="button" data-action="back-to-questions">← 返回题目列表</button>
    <div class="tags"><span class="tag">${TYPES[q.type]}</span><span class="tag difficulty-${escape(q.difficulty)}">${LEVELS[q.difficulty]}</span><span class="tag status-${escape(q.status)}">${STATUSES[q.status]} · V${q.version}</span>${!q.evidence && q.mode === "local" && q.material_id !== "demo-algorithms" ? '<span class="tag warn">原文练习</span>' : ""}</div>
    <h2>${escape(q.stem)}</h2>
    ${q.options.length ? `<ol class="options">${q.options.map((value,i) =>
      `<li class="${q.answer.includes(i) ? "correct" : ""}"><strong>${String.fromCharCode(65+i)}.</strong> ${escape(value)}</li>`
    ).join("")}</ol>` : ""}
    <div class="answer"><strong>参考答案</strong>　${escape(answerText(q))}</div>
    <div class="answer"><strong>解析</strong>　${escape(q.explanation)}</div>
    <div class="evidence"><h3>原文依据</h3><blockquote><small>${escape(q.chapter_title)} · ${escape(q.knowledge)} · ${escape(q.locator)}</small>${escape(q.quote)}</blockquote></div>
    ${evidence.audit(q)}
    ${q.duplicate ? `<div class="evidence"><h3>近似题</h3><p class="muted">文本相似度 ${Math.round(q.duplicate.score*100)}%</p><p>${escape(q.duplicate.stem)}</p></div>` : ""}
    ${q.duplicate && q.status === "review" ? '<label class="note"><input id="ack" type="checkbox"> 已对照近似题，确认保留本题</label>' : ""}
    <label class="field">审校备注<input id="review-note" type="text" maxlength="300" placeholder="选填 · 写入操作记录"></label>
    <div class="actions">${next.map(([to,label],i) =>
      `<button type="button" class="button ${to === "discarded" ? "danger" : i === 0 ? "primary" : "quiet"}" data-transition="${to}">${label}</button>`
    ).join("")}${canEdit ? '<button type="button" class="button quiet" data-action="edit">编辑题目</button>' : ""}</div>
    <details class="history"><summary>审校记录 · ${q.history.length} 项</summary>
      <ol>${q.history.map(log => `<li>V${log.version} · ${escape(log.action.replace(/draft|review|banked|discarded|create|edit/g, k => STATUSES[k] || (k === "create" ? "创建" : "编辑")))} · ${escape(log.timestamp.slice(0,16).replace("T"," "))} UTC ${escape(log.note)}</li>`).join("")}</ol></details>`;
}

async function loadQuestion(id, reveal = false) {
  const version = ++state.detailRequest, detail = $("question-detail");
  state.focused = id;
  state.detail = null;
  highlightQuestion();
  if (!id) {
    detail.removeAttribute("aria-busy");
    paintDetail(null);
    return;
  }
  detail.setAttribute("aria-busy", "true");
  detail.innerHTML = '<p class="empty" role="status">正在读取题目…</p>';
  try {
    if(state.batch && !state.batch.has(id)) throw new Error("这道题不属于当前生成批次。");
    const item = await request("/api/questions/" + encodeURIComponent(id));
    if(state.batch && state.route.materialId && item.material_id!==state.route.materialId) throw new Error("这道题不属于当前教材。");
    if (version !== state.detailRequest) return;
    state.detail = item;
    paintDetail(item);
    if (reveal && state.view === "bank" && matchMedia("(max-width:820px)").matches) {
      detail.focus({preventScroll:true});
      detail.scrollIntoView({block:"start"});
    }
  } catch (error) {
    if (version !== state.detailRequest) return;
    detail.innerHTML = '<p class="empty">'+escape(error.message)+'</p>'+routeLink("bank","返回题目列表",{...state.route,questionId:null});
    throw error;
  } finally {
    if (version === state.detailRequest) detail.removeAttribute("aria-busy");
  }
}

function paintEditor(q) {
  const currentAnswer = Array.isArray(q.answer) ? q.answer.map(i => i+1).join(",") : q.answer;
  $("question-detail").innerHTML = `
    <div class="heading-row"><div><h2>编辑题目</h2><p>保存后会重新检查题型、答案索引、引用和重复题。</p></div></div>
    <form id="edit-form" class="editor">
      <label class="field">题干<textarea name="stem" maxlength="650" required>${escape(q.stem)}</textarea></label>
      ${q.options.length && q.type !== "judge" ? `<label class="field">选项 <small>每行一个，共四个</small><textarea name="options" required>${escape(q.options.join("\n"))}</textarea></label>` : ""}
      <label class="field">参考答案 ${Array.isArray(q.answer) ? "<small>填选项序号，多个用逗号隔开。判断题 1 为正确，2 为错误。</small>" : ""}
        <textarea name="answer" maxlength="1200" required>${escape(currentAnswer)}</textarea></label>
      <label class="field">解析<textarea name="explanation" maxlength="1200" required>${escape(q.explanation)}</textarea></label>
      <label class="field">原文引用<textarea name="quote" maxlength="600" required>${escape(q.quote)}</textarea></label>
      <div class="actions"><button class="button primary">保存改动</button><button type="button" class="button quiet" data-action="cancel-edit">取消</button></div>
    </form>`;
  $("edit-form").querySelector("textarea").focus();
}

async function mutateQuestion(operation, body) {
  const q = state.detail;
  if (!q) return;
  const locked = [...$("question-detail").querySelectorAll("button")];
  locked.forEach(button => {button.disabled = true;});
  try {
    await request(`/api/questions/${q.id}/${operation}`, {method:"POST",data:{...body, version:q.version}});
    await refreshStats();
    if(state.view==="bank" && state.route.questionId===q.id) await loadQuestion(q.id);
    notice(operation === "edit" ? "题目已保存。" : `题目已更新为${STATUSES[body.status]}。`);
  } catch(error) {
    if (error.status === 409 && state.view==="bank" && state.route.questionId===q.id) await loadQuestion(q.id);
    throw error;
  } finally {
    locked.forEach(button => {button.disabled = false;});
  }
}

async function exportSelection(format) {
  const data = {ids:[...state.selected], format, answers:$("include-answers").checked};
  const blob = await request("/api/export", {method:"POST",data,binary:true});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "题研工坊-试题集." + format;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  notice(`已导出 ${data.ids.length} 题。`);
}

function prepareEvidence(id,point,claim) {
  return showView("compose",true,{materialId:id,chapterId:point.chapter_id,pointId:point.id,claimId:claim?.id});
}
function applyEvidence(point,claim) {
  $("mode").value = "local";
  $("evidence-policy").value = claim ? "strict" : "balanced";
  $("question-count").value = "1";
  const kind = "single", level = claim?.kind === "threshold" ? "hard" : "medium";
  for (const input of $("type-quotas").querySelectorAll("input")) input.value = input.dataset.quota === kind ? 1 : 0;
  for (const input of $("level-quotas").querySelectorAll("input")) input.value = input.dataset.quota === level ? 1 : 0;
  state.chapters = new Set([point.chapter_id]);
  state.points = {[point.id]:1};
  state.evidence = {pointId:point.id,claimId:claim?.id,label:point.label,locator:point.locator};
  $("compose-options").open=true;
}

document.addEventListener("click", event => {
  const link=event.target.closest('a[href^="#"]');
  if(link && event.button===0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    const [view, query=""]=link.hash.slice(1).split("?");
    if(Object.hasOwn(VIEWS,view)) {
      event.preventDefault();
      showView(view,true,Object.fromEntries(new URLSearchParams(query)));
      return;
    }
  }
  const button = event.target.closest("button[data-view],button[data-action],button[data-material],button[data-use],button[data-status],button[data-question],button[data-transition],button[data-export]");
  if (!button) return;
  const data = button.dataset;
  if (data.gotoStatus) {
    state.status = data.gotoStatus;
    state.selected.clear();
    paintStatusSelection();
  }
  if (data.openQuestion) {
    request("/api/questions/"+encodeURIComponent(data.openQuestion)).then(async item=>{
      state.focused=item.id;
      state.status=item.status;
      state.selected.clear();
      $("search").value="";
      $("kind-filter").value="";
      $("level-filter").value="";
      await refreshStats();
      showView("bank",true,{status:item.status,questionId:item.id});
    }).catch(errorNotice);
    return;
  }
  if (data.view) {
    let selection={};
    if(data.view==="parallel") selection={blueprintId:data.blueprintId,pairId:data.pairId};
    if(data.paperId) selection={id:data.paperId,version:data.paperVersion,sessionId:data.sessionId,teacherEdition:data.teacherEdition};
    if(data.examId) selection={id:state.route.id,version:state.route.version,examId:data.examId,slot:data.examSlot};
    if(data.evidenceMaterial) selection={materialId:data.evidenceMaterial,pointId:data.evidencePoint,claimId:data.evidenceClaim,start:data.evidenceStart,end:data.evidenceEnd};
    if(data.view==="compose" && state.view==="evidence") selection={materialId:state.route.materialId,chapterId:state.route.chapterId};
    if(data.view==="bank" && data.gotoStatus) selection.status=data.gotoStatus;
    if(button.closest(".practice-heading") && state.route.id) selection={id:state.route.id,version:state.route.version,examId:data.view==="exams"?state.route.sessionId:null};
    if(button.closest(".exam-heading") && state.route.id) selection={id:state.route.id,version:state.route.version,sessionId:state.route.examId};
    showView(data.view,true,selection);
  }
  if (data.action === "upload") $("upload").click();
  if (data.action === "edit" && state.detail) paintEditor(state.detail);
  if (data.action === "cancel-edit") paintDetail(state.detail);
  if (data.action === "back-to-questions") {
    const id=state.route.questionId;
    showView("bank",true,{...state.route,questionId:null}).then(()=>focusQuestionRow(id));
  }

  if (data.status) {
    state.status = data.status;
    updateViewContext("bank",{status:data.status,questionId:null});
    state.selected.clear();
    paintStatusSelection();
    refreshQuestions().catch(errorNotice);
  }
  if (data.question) showView("bank",true,{...state.route,questionId:data.question,status:state.status});
  if (data.transition) mutateQuestion("transition", {status:data.transition, note:$("review-note")?.value || "", ack_duplicate:Boolean($("ack")?.checked)}).catch(errorNotice);
  if (data.export) exportSelection(data.export).catch(errorNotice);
});

document.addEventListener("change", async event => {
  const control = event.target, {chapter,pick} = control.dataset;
  if (chapter) {
    if (control.checked) state.chapters.add(chapter);
    else state.chapters.delete(chapter);
    updateViewContext("compose",{chapterId:state.chapters.size===1?[...state.chapters][0]:null,pointId:null,claimId:null});
    $("compose-context").textContent=[state.material.title,state.chapters.size+" 章"].join(" / ");
    paintQuotas();
  }
  if (pick) {
    if (control.checked) state.selected.add(pick);
    else state.selected.delete(pick);
    $("export-bar").hidden = !state.selected.size;
    $("selection-count").textContent = `已选 ${state.selected.size} 题`;
  }
  if (control.id === "material-picker" && control.value) showView("compose",true,{materialId:control.value});
  if (["mode","evidence-policy"].includes(control.id)) evaluatePlan();
  if (["kind-filter","level-filter"].includes(control.id)) {
    updateViewContext("bank",{kind:$("kind-filter").value,level:$("level-filter").value});
    refreshQuestions().catch(errorNotice);
  }
  if (control.id === "upload" && control.files[0]) {
    const file = control.files[0];
    notice("正在识别教材章节…");
    try {
      const item = await request("/api/materials?filename=" + encodeURIComponent(file.name), {
        method:"POST", body:file, headers:{"Content-Type":"application/octet-stream"}
      });
      await refreshMaterials(item.id);
      showView("material",true,{materialId:item.id});
      notice(item.already_imported ? "已打开之前导入的同一份教材。" : `已导入 ${item.chapters.length} 个章节。`);
    } catch(error) {errorNotice(error);}
    finally {control.value = "";}
  }
});

document.addEventListener("input", event => {
  const control = event.target;
  if (control.id==="question-count" && control.value && Number.isInteger(Number(control.value)) && Number(control.value)>0 && Number(control.value)<=50 && !$("compose-options").open) {
    for (const [key,base] of [["type-quotas",[3,2,2,1]],["level-quotas",[3,3,2]]]) {
      const inputs=[...$(key).querySelectorAll("input")], weights=inputs.map(input=>Math.max(0,Number(input.value)||0));
      const mix=weights.some(Boolean)?weights:base, sum=mix.reduce((a,b)=>a+b,0);
      const exact=mix.map(n=>Number(control.value)*n/sum), rounded=exact.map(Math.floor);
      const order=exact.map((v,i)=>({i,f:v-rounded[i]})).sort((a,b)=>b.f-a.f);
      for (const {i} of order.slice(0,Number(control.value)-rounded.reduce((a,b)=>a+b,0))) rounded[i]++;
      inputs.forEach((input,i)=>input.value=rounded[i]);
    }
  }
  if (control.dataset.point) state.points[control.dataset.point] = Number(control.value);
  if (control.dataset.point || control.dataset.quota || control.id === "question-count") evaluatePlan();
  if (control.id === "search") {
    updateViewContext("bank",{search:control.value});
    clearTimeout(state.filterTimer);
    state.filterTimer = setTimeout(() => refreshQuestions().catch(errorNotice), 160);
  }
});

document.addEventListener("submit", async event => {
  const form = event.target;
  if (form.id === "plan-form") {
    event.preventDefault();
    if ($("builder").inert || state.view!=="compose" || !evaluatePlan()) return;
    form.ariaBusy = "true";
    const button = $("generate-button"), original = button.innerHTML;
    button.disabled = true;
    button.textContent = "正在生成并核对原文…";
    try {
      const visit=state.visit, plan=formRequest(), source={materialId:plan.material_id,chapterId:plan.chapter_ids.length===1?plan.chapter_ids[0]:null};
      const generated = await request("/api/generate", {method:"POST",data:plan});
      if(visit!==state.visit) {
        await refreshStats();
        notice("题目已保存，可从教材中的最近出题记录查看。");
        return;
      }
      state.status = "draft";
      state.focused = "";
      $("search").value = "";
      $("kind-filter").value = "";
      $("level-filter").value = "";
      await refreshStats();
      showView("sheet",true,{...source,items:generated.items.map(q=>q.id).join(",")});
      const derived = generated.evidence_counts?.derived || 0, passage = generated.evidence_counts?.passage || 0;
      notice(`已生成 ${generated.count} 道草稿${derived || passage ? ` · 推导 ${derived} 道／原文练习 ${passage} 道` : ""}，已按题型编排成卷。`);
    } catch(error) {errorNotice(error);}
    finally {
      form.ariaBusy = "false";
      button.innerHTML = original;
      evaluatePlan();
    }
  }
  if (form.id === "edit-form" && state.detail) {
    event.preventDefault();
    const data = new FormData(form), item = state.detail;
    const answer = data.get("answer").trim();
    const updated = {stem:data.get("stem"), explanation:data.get("explanation"), quote:data.get("quote"),
      options:data.has("options") ? data.get("options").split("\n").map(line => line.trim()).filter(Boolean) : item.options,
      answer:Array.isArray(item.answer) ? answer.split(/[,，、\s]+/).map(i => Number(i)-1) : answer};
    mutateQuestion("edit", {question:updated}).catch(errorNotice);
  }
});

function currentRoute() {
  const [view, query=""]=location.hash.slice(1).split("?");
  if(view==="main") return;
  showView(view==="builder"?"compose":(view || "home"),false,Object.fromEntries(new URLSearchParams(query)));
}

async function boot() {
  quotaInputs("type-quotas", TYPES, {single:3,multiple:2,brief:2,judge:1});
  quotaInputs("level-quotas", LEVELS, {easy:3,medium:3,hard:2});
  for (const [id, map, label] of [["kind-filter",TYPES,"全部题型"],["level-filter",LEVELS,"全部难度"]]) {
    $(id).innerHTML = `<option value="">${label}</option>` + Object.entries(map).map(([key,val]) =>
      `<option value="${key}">${val}</option>`).join("");
  }
  const [health] = await Promise.all([request("/api/health"), refreshMaterials(), refreshStats()]);
  state.learnerOrigin = health.learner_origin || "";
  if (health.model_ready) {
    $("model-option").disabled = false;
    $("model-option").textContent = "模型 · 教材取证生成";
  }
  currentRoute();
}
window.addEventListener("hashchange", currentRoute);
boot().catch(errorNotice);
