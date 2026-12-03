"use strict";

function createAssessmentWorkspace({request, notice, escape, types, levels}) {
  const view = document.getElementById("view-assessments");
  const panel = document.getElementById("assessment-workspace");
  const solver = createOptimizationDisplay(escape);
  const model = {materials:[], blueprints:[], papers:[], editor:null, chapters:[], paper:null, preview:null,
    dirty:false, edition:"student", busy:false, seed:17, policy:solver.defaults(), reference:null};
  const post = (path, data, binary = false) => request(path, {method:"POST", data, binary});
  const controls = selector => panel.querySelector(selector);
  const options = (entries, value) => entries.map(([key,label]) =>
    `<option value="${escape(key)}"${key === value ? " selected" : ""}>${escape(label)}</option>`).join("");
  const firstSection = title => ({title,count:1,points:10,type:"",difficulty:"",chapter_id:""});

  function paintShelf() {
    document.getElementById("blueprint-count").textContent = model.blueprints.length;
    document.getElementById("paper-count").textContent = model.papers.length;
    document.getElementById("blueprint-shelf").innerHTML = model.blueprints.length ? model.blueprints.map(item =>
      `<button type="button" data-assess="open-blueprint" data-id="${escape(item.id)}" ${!model.paper && model.editor?.id === item.id ? 'aria-current="true"' : ""}>
      <strong>${escape(item.title)}</strong><small>${item.question_count} 题 · ${item.total_points} 分 · V${item.version}</small></button>`).join("") :
      '<p>保存蓝图后可重复组卷。</p>';
    document.getElementById("paper-shelf").innerHTML = model.papers.length ? model.papers.map(item =>
      `<button type="button" data-assess="open-paper" data-id="${escape(item.id)}" ${model.paper?.id === item.id ? 'aria-current="true"' : ""}>
      <strong>${escape(item.title)}</strong><small>卷档 V${item.latest_version} · ${item.question_count} 题</small></button>`).join("") :
      '<p>冻结后的试卷保存在这里。</p>';
  }

  async function refresh() {
    const [blueprints,papers] = await Promise.all([request("/api/blueprints"), request("/api/papers")]);
    model.blueprints = blueprints.items;
    model.papers = papers.items;
    paintShelf();
  }

  async function chaptersFor(id) {
    const source = id ? await request("/api/materials/" + encodeURIComponent(id)) : null;
    model.chapters = source?.chapters || [];
  }

  function formPlan() {
    const data = new FormData(controls("#blueprint-form"));
    const sections = [];
    for (const row of panel.querySelectorAll("[data-section]")) {
      const field = name => row.querySelector("[data-field='" + name + "']").value;
      sections.push({title:field("title"),count:Number(field("count")),points:Number(field("points")),
        type:field("type"),difficulty:field("difficulty"),chapter_id:field("chapter_id")});
    }
    return {id:model.editor.id,version:model.editor.version,title:data.get("title"),material_id:data.get("material"),
      duration:Number(data.get("duration")),sections};
  }

  function reportTotals() {
    const {sections} = formPlan();
    const count = sections.reduce((total, item) => total + item.count, 0);
    const points = sections.reduce((total, item) => total + item.count * item.points, 0);
    controls("[data-total-groups]").textContent = sections.length;
    controls("[data-total-questions]").textContent = count;
    controls("[data-total-points]").textContent = points;
    controls("#blueprint-status").textContent = model.dirty ? "有未保存更改" : model.editor.id ? "已保存" : "尚未保存";
    controls("#freeze-paper").disabled = !(model.editor.id && !model.dirty && model.preview?.ready);
  }

  function sectionFields(section, index) {
    const sectionOptions = model.chapters.map(item => [item.id,item.title]);
    return `<fieldset class="blueprint-section" data-section>
      <legend>题组 ${index + 1}</legend>
      <div class="section-editor-title"><label class="field">名称<input data-field="title" maxlength="48" required value="${escape(section.title)}"></label>
        <button type="button" class="button quiet" data-assess="remove-section" data-index="${index}" ${model.editor.sections.length < 2 ? "disabled" : ""}>移除</button></div>
      <div class="section-fields">
        <label class="field">题型<select data-field="type">${options([["","不限"],...Object.entries(types)],section.type)}</select></label>
        <label class="field">难度<select data-field="difficulty">${options([["","不限"],...Object.entries(levels)],section.difficulty)}</select></label>
        <label class="field">章节<select data-field="chapter_id">${options([["","全教材"],...sectionOptions],section.chapter_id)}</select></label>
        <label class="field">题量<input type="number" min="1" max="50" required data-field="count" value="${section.count}"></label>
        <label class="field">每题分<input type="number" min="1" max="100" required data-field="points" value="${section.points}"></label>
      </div></fieldset>`;
  }

  function paintPreview() {
    const target = controls("#assembly-preview");
    if (!target) return;
    if (!model.preview) {
      target.innerHTML = '<p class="assessment-empty">预检会从已入库题目中查找符合蓝图的题，并标出缺口。</p>';
      return;
    }
    const result = model.preview;
    const missing = result.blueprint.question_count - result.assigned;
    const incompleteGroups = result.sections.filter(section => section.shortage > 0).length;
    const hasSharedShortage = result.sections.some(section => section.shortage > 0 && section.available >= section.count);
    target.innerHTML = `<div class="readiness-summary ${result.ready ? "ready" : "shortage"}"><strong>${result.ready ? "配额已满足" : "配额未满足"}</strong>
      <span>已配 ${result.assigned} / ${result.blueprint.question_count} 题 · 可用题库 ${result.banked} 题</span>
      ${missing ? `<span class="readiness-shortfall">${incompleteGroups} 个题组未满，共缺 ${missing} 题</span>` : ""}</div>
      <div class="readiness-sections">${result.sections.map(section => {
        const fill = section.assigned / section.count * 100;
        const shared = section.shortage > 0 && section.available >= section.count;
        return `<details class="readiness-row">
          <summary>
            <span class="quota-title">${escape(section.title)}</span>
            <strong class="quota-ratio">已配 ${section.assigned} / ${section.count}</strong>
            <span class="quota-track" aria-hidden="true" data-quota-filled="${fill}"><span></span></span>
            ${section.shortage ? `<span class="quota-missing">缺 ${section.shortage} 题${shared ? " · 题源重叠" : ""}</span>` : ""}
          </summary>
          <div class="readiness-detail">
            <p>本组可匹配 ${section.available} 题${shared ? "，部分题目与其他组共用。" : "。"}</p>
            ${section.items.length ? `<ol>${section.items.map(item => `<li>${escape(item.stem)}<small>${escape(item.chapter_title)} · ${escape(item.locator)}</small></li>`).join("")}</ol>` : ""}
          </div>
        </details>`;
      }).join("")}</div>
      ${hasSharedShortage ? '<p class="quota-overlap-note">同一道题只能分配给一个题组。题源重叠时可补充题库，或调整组卷条件。</p>' : ""}
      ${result.excluded ? `<p class="assessment-empty">${result.excluded} 道已入库题目的来源验证失败，未纳入组卷。</p>` : ""}
      ${!result.ready ? '<button type="button" class="button quiet bank-jump" data-view="bank">去题库审校</button>' : ""}`;
    target.querySelectorAll(".quota-track").forEach(track => {
      track.style.setProperty("--quota-filled", track.dataset.quotaFilled + "%");
    });
  }

  function paintEditor() {
    view.dataset.folder="detail";
    updateViewContext("assessments",{id:null,version:null,teacherEdition:null,blueprintId:model.editor.id,new:model.editor.id?null:"1"},model.editor.id?{["blueprint:"+model.editor.id]:model.editor.title}:{},true);
    const item = model.editor;
    panel.innerHTML = `<div class="assessment-editor-layout" id="blueprint-layout">
      <form id="blueprint-form" class="work-panel blueprint-editor">
        <div class="heading-row"><h2>${item.id ? "编辑蓝图" : "新建蓝图"}</h2><span id="blueprint-status" class="tag" aria-live="polite"></span></div>
        <dl class="blueprint-totals" aria-label="蓝图合计"><div><dt>题组</dt><dd data-total-groups></dd></div><div><dt>题量</dt><dd data-total-questions></dd></div><div><dt>满分</dt><dd data-total-points></dd></div></dl>
        <div class="blueprint-fields">
          <label class="field blueprint-name">蓝图名称<input name="title" required maxlength="80" value="${escape(item.title)}"></label>
          <label class="field">教材<select id="blueprint-material" name="material" required>${options(model.materials.map(m => [m.id,m.title]),item.material_id)}</select></label>
          <label class="field">限时（分钟）<input name="duration" type="number" min="5" max="240" required value="${item.duration}"></label>
        </div>
        <div class="blueprint-sections">${item.sections.map(sectionFields).join("")}</div>
        <div class="assessment-actions">
          <button type="button" class="button quiet" data-assess="add-section" ${item.sections.length >= 12 ? "disabled" : ""}>添加题组</button>
          <button type="submit" class="button primary">保存蓝图</button>
        </div>
      </form>
      <section class="work-panel assembly-panel" aria-labelledby="assembly-heading">
        <div class="heading-row"><div><h2 id="assembly-heading">题库预检</h2><p>同一种子和相同题库可复现选题。</p></div></div>
        <label class="field">组卷种子<input id="assembly-seed" type="number" min="0" max="2147483647" value="${model.seed}" required></label>
        <div id="assembly-preview" aria-live="polite"></div>
        <div class="assessment-actions">
          <button type="button" class="button quiet" data-view="parallel" data-blueprint-id="${escape(item.id || "")}">打开平行卷</button>
          <button type="button" class="button quiet" data-assess="open-optimizer">策略组卷</button>
          <button type="button" class="button quiet" data-assess="preview">核对配额</button>
          <button type="button" id="freeze-paper" class="button primary" data-assess="freeze" disabled>冻结试卷</button>
        </div>
      </section></div><section id="solver-workspace" class="solver-workspace" aria-labelledby="solver-focus" hidden></section>`;
    paintPreview();
    reportTotals();
    paintShelf();
  }

  function paintPaper() {
    const paper = model.paper, {blueprint,sections,seed} = paper.snapshot;
    const teacher = model.edition === "teacher";
    view.dataset.folder="detail";
    updateViewContext("assessments",{id:paper.id,version:paper.version,teacherEdition:teacher,blueprintId:null,new:null},{["paper:"+paper.id]:paper.title},true);
    panel.innerHTML = `<div class="paper-control work-panel">
        <div class="heading-row"><div><h2>${escape(paper.title)}</h2><p>${blueprint.question_count} 题 · 满分 ${blueprint.total_points} 分 · 限时 ${blueprint.duration} 分钟</p></div><span class="tag">已冻结 · V${paper.version}</span></div>
        <div class="paper-controls">
          <label class="field">版本<select id="paper-version">${options(paper.versions.map(item => [String(item.version), `V${item.version}${item.version === paper.latest_version ? "（最新）" : ""}`]),String(paper.version))}</select></label>
          <label class="field">重新组卷种子<input id="revision-seed" type="number" min="0" max="2147483647" required value="${seed === 2147483647 ? 0 : seed + 1}"></label>
          <button class="button quiet" type="button" data-assess="revise" ${paper.version !== paper.latest_version ? "disabled" : ""}>生成新版本</button>
        </div>
        <p class="muted">蓝图 V${blueprint.version} · 组卷种子 ${seed}。版本保存当时入库题目快照。</p>
        ${solver.frozen(paper.snapshot)}
        ${paper.snapshot.parallel ? `<p class="muted">此卷来自平行卷 ${paper.snapshot.parallel.edition} · V1。<button type="button" class="parallel-back" data-view="parallel"
        data-pair-id="${escape(paper.snapshot.parallel.id)}" data-blueprint-id="${escape(paper.blueprint_id)}">查看冻结卷对</button></p>` : ""}
        <div class="actions"><button type="button" class="button primary" data-view="practice" data-paper-id="${escape(paper.id)}" data-paper-version="${paper.version}">用这个版本发起练习</button><button type="button" class="button quiet" data-view="exams" data-paper-id="${escape(paper.id)}" data-paper-version="${paper.version}">安排考试场次</button></div>
      </div>
      <section class="work-panel frozen-sheet" aria-label="试卷预览">
        <div class="sheet-toolbar"><div class="paper-editions" role="group" aria-label="试卷用途">
          <button type="button" class="button quiet" data-assess="edition" data-edition="student" aria-pressed="${!teacher}">考生卷</button>
          <button type="button" class="button quiet" data-assess="edition" data-edition="teacher" aria-pressed="${teacher}">教师版</button>
        </div><div class="paper-exports">
          <a class="button quiet" href="${escape(routeHash("sheet",{id:paper.id,version:paper.version,edition:teacher?"teacher":null}))}">打开打印版</a>
          <button type="button" class="button quiet" data-assess="export-paper" data-format="md">Markdown</button>
          <button type="button" class="button primary" data-assess="export-paper" data-format="docx">下载 Word</button>
        </div></div>
        <div class="frozen-paper-body" role="region" aria-label="当前卷面">正在排版…</div>
        ${teacher && paper.snapshot.optimization?.reasons ? '<details class="solver-frozen"><summary>逐题组卷依据</summary>'+sections.flatMap(section=>section.items).map((q,i)=>'<p>第 '+(i+1)+' 题</p>'+solver.reason(paper.snapshot.optimization.reasons[q.question_id])).join("")+'</details>' : ""}
      </section>`;
    const body=panel.querySelector(".frozen-paper-body");
    const query=new URLSearchParams({paper_id:paper.id,version:String(paper.version),edition:model.edition});
    request("/api/teaching-sheet?"+query).then(sheet=>{
      if(body.isConnected) body.innerHTML=school.paperArticle(sheet);
    }).catch(error=>{ if(body.isConnected) body.textContent=error.message; });
    paintShelf();
  }

  async function openEditor(item) {
    await chaptersFor(item.material_id);
    model.paper = null;
    model.preview = null;
    model.editor = item;
    model.dirty = false;
    model.policy = solver.defaults();
    model.reference = null;
    paintEditor();
  }

  const blank = () => ({title:"章节测验",duration:45,material_id:model.preferred || model.materials[0]?.id,
    sections:[firstSection("第一题组")]});

  async function openPaper(id, version = "") {
    const paper = await request("/api/papers/" + encodeURIComponent(id) + (version ? "?version=" + encodeURIComponent(version) : ""));
    model.paper = paper;
    paintPaper();
  }

  async function lock(action) {
    if (model.busy) return;
    const active = document.activeElement;
    model.busy = true;
    view.inert = true;
    view.setAttribute("aria-busy","true");
    try {await action();}
    catch(error) {notice(error.message,true);}
    finally {
      model.busy = false;
      view.inert = false;
      view.removeAttribute("aria-busy");
      if (view.contains(active) && !active.disabled) active.focus({preventScroll:true});
    }
  }

  function modified() {
    model.dirty = true;
    model.preview = null;
    paintPreview();
    reportTotals();
  }

  async function save() {
    const form = controls("#blueprint-form");
    if (!form?.reportValidity()) return;
    const plan = formPlan();
    const result = await post("/api/blueprints" + (plan.id ? "/" + encodeURIComponent(plan.id) : ""), plan);
    model.editor = result;
    model.dirty = false;
    model.preview = null;
    await refresh();
    paintEditor();
    notice(`蓝图已保存 · V${result.version}`);
  }

  async function preflight() {
    const seed = controls("#assembly-seed");
    if (!controls("#blueprint-form").reportValidity() || !seed.reportValidity()) return;
    model.seed = Number(seed.value);
    model.preview = await post("/api/assembly/preview", {...formPlan(),seed:model.seed});
    paintPreview();
    reportTotals();
  }

  function showSolver() {
    const area = controls("#solver-workspace");
    const plan = formPlan();
    const papers = model.papers.filter(item => item.material_id === plan.material_id);
    area.innerHTML = solver.configure(plan,model.seed,papers,model.policy,model.reference);
    paintSolverOutput();
  }

  function paintSolverOutput() {
    controls("#solver-outcome").innerHTML = solver.results(model.preview,Boolean(model.editor.id && !model.dirty),levels,types);
  }

  function solverPolicy() {
    const paper = controls("#solver-reference").value;
    const selectedVersion = controls("#solver-reference-version")?.value;
    return {preset:controls('input[name="solver-goal"]:checked').value,target_ease:Number(controls("#solver-target").value),
      excluded_question_ids:controls("#solver-exclude").value.trim().split(/[\s,，]+/).filter(Boolean),
      avoid:paper && selectedVersion ? {paper_id:paper,version:Number(selectedVersion)} : null};
  }

  async function preflightSolver() {
    const seed = controls("#solver-seed");
    if (!controls("#solver-form").reportValidity()) return;
    model.policy = solverPolicy();
    model.seed = Number(seed.value);
    controls("#assembly-seed").value = String(model.seed);
    model.preview = await post("/api/assembly/preview", {...formPlan(),seed:model.seed,strategy:model.policy});
    paintSolverOutput();
  }

  function openSolver() {
    if (!controls("#blueprint-form").reportValidity() || !controls("#assembly-seed").reportValidity()) return;
    model.seed = Number(controls("#assembly-seed").value);
    model.preview = null;
    controls("#blueprint-layout").hidden = true;
    controls("#solver-workspace").hidden = false;
    showSolver();
    window.scrollTo({top:0,behavior:"instant"});
  }

  function closeSolver() {
    const policyForm = controls("#solver-form");
    if (policyForm) model.policy = solverPolicy();
    model.preview = null;
    controls("#solver-workspace").hidden = true;
    controls("#blueprint-layout").hidden = false;
    paintPreview();
    reportTotals();
  }

  async function setReference(id) {
    const seed = controls("#solver-seed");
    if (seed.validity.valid) model.seed = Number(seed.value);
    model.policy = solverPolicy();
    const ref = id ? await request("/api/papers/" + encodeURIComponent(id)) : null;
    model.reference = ref && ref.snapshot.blueprint.material_id === formPlan().material_id ? ref : null;
    model.policy.avoid = model.reference ? {paper_id:id,version:ref.latest_version} : null;
    model.preview = null;
    showSolver();
    requestAnimationFrame(() => controls(model.reference ? "#solver-reference-version" : "#solver-reference")?.focus({preventScroll:true}));
    if (ref && !model.reference) notice("请选择与当前蓝图使用同一教材的回避卷。",true);
  }

  async function freeze() {
    if (!model.preview?.ready || model.dirty || !model.editor?.id) return;
    const paper = await post("/api/papers", {blueprint_id:model.editor.id,blueprint_version:model.editor.version,
      seed:model.seed,preview_token:model.preview.preview_token,strategy:model.preview.optimization?.policy});
    model.paper = paper;
    model.edition = "student";
    await refresh();
    paintPaper();
    notice("试卷 V1 已冻结。");
  }

  async function revision() {
    const field = controls("#revision-seed");
    if (!field.reportValidity()) return;
    model.paper = await post(`/api/papers/${encodeURIComponent(model.paper.id)}/revisions`,
      {version:model.paper.version,seed:Number(field.value)});
    await refresh();
    paintPaper();
    notice(`已冻结 V${model.paper.version}。原版本仍可打开。`);
  }

  async function exportPaper(format) {
    const {id,title,version} = model.paper;
    const blob = await post(`/api/papers/${encodeURIComponent(id)}/export`, {format,version,edition:model.edition}, true);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${title}-V${version}-${model.edition === "teacher" ? "教师版" : "考生卷"}.${format}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    notice("已导出冻结版本。");
  }

  view.addEventListener("submit", event => {
    if (event.target.id === "blueprint-form" || event.target.id === "solver-form") {
      event.preventDefault();
      lock(event.target.id === "blueprint-form" ? save : preflightSolver);
    }
  });

  view.addEventListener("input", event => {
    if (event.target.id === "assembly-seed") {
      model.preview = null;
      paintPreview();
      reportTotals();
    } else if (event.target.closest("#blueprint-form")) modified();
    else if (event.target.closest("#solver-form")) {
      if (event.target.id === "solver-target") controls("#solver-target-output").textContent = event.target.value + "%";
      if (model.preview) {model.preview = null; paintSolverOutput();}
    }
  });

  view.addEventListener("change", event => {
    const {id,value} = event.target;
    if (id === "blueprint-material") lock(async () => {
      const draft = formPlan();
      try {await chaptersFor(value);}
      catch(error) {controls("#blueprint-material").value = model.editor.material_id; throw error;}
      model.editor = {...draft,sections:draft.sections.map(section => ({...section,chapter_id:""}))};
      model.policy = solver.defaults();
      model.reference = null;
      paintEditor();
    });
    if (id === "paper-version") lock(() => openPaper(model.paper.id,value));
    if (id === "solver-reference") lock(() => setReference(value));
  });

  view.addEventListener("click", event => {
    const button = event.target.closest("button[data-assess]");
    if (!button) return;
    const {assess,id,index,edition,format} = button.dataset;
    if (assess === "open-optimizer") {openSolver(); controls("#solver-focus")?.focus({preventScroll:true}); return;}
    if (assess === "close-optimizer") {closeSolver(); controls('[data-assess="open-optimizer"]')?.focus(); return;}
    if (assess === "exclude-item") {
      const input = controls("#solver-exclude");
      input.value = [...new Set([...solverPolicy().excluded_question_ids,id])].join("\n");
      input.closest("details").open = true;
      model.preview = null;
      paintSolverOutput();
      input.focus();
      return;
    }
    if (model.dirty && !model.paper && ["new", "open-blueprint", "open-paper"].includes(assess)
        && !window.confirm("蓝图尚有未保存修改。确定切换吗？")) return;
    const actions = {
      new: () => openEditor(blank()),
      "open-blueprint": async () => openEditor(await request("/api/blueprints/" + encodeURIComponent(id))),
      "open-paper": () => openPaper(id),
      preview: preflight, freeze, revise: revision, "export-paper": () => exportPaper(format),
    };
    if (actions[assess]) {lock(actions[assess]); return;}
    if (assess === "edition") {
      model.edition = edition;
      paintPaper();
      controls(`[data-edition="${edition}"]`)?.focus();
      return;
    }
    if (assess === "add-section" || assess === "remove-section") {
      model.editor = formPlan();
      if (assess === "remove-section") model.editor.sections.splice(Number(index),1);
      else {
        let serial = model.editor.sections.length + 1;
        while (model.editor.sections.some(item => item.title === "题组 " + serial)) serial++;
        model.editor.sections.push(firstSection("题组 " + serial));
      }
      model.dirty = true;
      model.preview = null;
      paintEditor();
      controls("[data-section]:last-child input")?.focus();
    }
  });

  return {enter(materials, preferred, selection) {
    model.materials = materials;
    model.preferred = preferred;
    view.dataset.folder=selection?.id || selection?.blueprintId || selection?.new?"detail":"shelf";
    panel.innerHTML="";
    return lock(async () => {
      await refresh();
      if (selection?.id) {
        model.edition=selection.teacherEdition?"teacher":"student";
        await openPaper(selection.id,selection.version);
      } else if (selection?.blueprintId) {
        await openEditor(await request("/api/blueprints/"+encodeURIComponent(selection.blueprintId)));
      } else if (selection?.new) {
        if (!model.dirty || model.editor?.id) await openEditor(blank());
        else paintEditor();
      } else {
        view.dataset.folder="shelf";
        panel.innerHTML="";
      }
    });
  }};
}
