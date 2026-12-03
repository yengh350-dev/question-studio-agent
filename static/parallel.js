"use strict";

function createParallelWorkspace({request,notice,escape}) {
  const root = document.getElementById("parallel-workspace");
  const state = {blueprints:[],papers:[],archives:[],blueprint:null,reference:null,report:null,busy:false,ticket:0};
  const choices = {balanced:"综合均衡",coverage:"扩大覆盖",fresh:"减少旧题",fit:"贴近难度"};
  const edition = ["A","B"];
  const field = id => root.querySelector("#pair-"+id);
  const post = (path,data,binary=false) => request(path,{method:"POST",data,binary});
  const opt = (key,label,selected) => `<option value="${escape(key)}"${selected ? " selected" : ""}>${escape(label)}</option>`;
  const value = (number,suffix="") => number === null ? "—" : number+suffix;
  const format = record => new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(record.created));

  function render(input = {}) {
    if (!state.blueprint) {
      root.innerHTML = '<section class="parallel-paper"><h2>先保存一份蓝图</h2><p>同一份蓝图的题组、题数和分值会同时用于 A 卷与 B 卷。</p><button type="button" class="button primary" data-view="assessments">打开蓝图与组卷</button></section>';
      return;
    }
    const {blueprint:b} = state;
    root.innerHTML = `<div class="parallel-grid"><aside class="parallel-ledger">
      <form id="parallel-form">
        <h2>双卷共用蓝图</h2>
        <label class="field">组卷蓝图<select id="pair-blueprint">${state.blueprints.map(row=>opt(row.id,row.title+" · V"+row.version,row.id===b.id)).join("")}</select></label>
        <p class="parallel-plan">${b.question_count} 题 / 卷 · ${b.total_points} 分 / 卷</p>
        <ol class="parallel-group-brief">${b.sections.map(group=>`<li><span>${escape(group.title)}</span><strong>${group.count} 题 × ${group.points} 分</strong></li>`).join("")}</ol>
        <label class="field">卷对名称<input id="pair-title" required maxlength="75" value="${escape(input.title || b.title.slice(0,69)+" · 平行卷")}"></label>
        <label class="field">共用题上限<input id="pair-overlap" type="number" required min="0" max="${b.question_count}" value="${input.overlap??0}"></label>
        <p class="parallel-plan">按规范化题干识别共用。设为 0 时两卷题干完全分离。</p>
        <details class="parallel-settings"${input.settings ? " open" : ""}><summary>优化与回避设置</summary>
          <label class="field">优化方向<select id="pair-goal">${Object.entries(choices).map(([key,name])=>opt(key,name,key===(input.goal||"balanced"))).join("")}</select></label>
          <label class="field">目标给分率（%）<input id="pair-target" type="number" min="30" max="90" value="${input.target??60}" required></label>
          <label class="field">回避单份旧卷<select id="pair-reference">${opt("","无需回避",!state.reference)}
            ${state.papers.filter(row=>row.material_id===b.material_id).map(row=>opt(row.id,row.title,row.id===state.reference?.id)).join("")}</select></label>
          ${state.reference ? `<label class="field">回避版本<select id="pair-reference-version">${state.reference.versions.map(row=>opt(row.version,"V"+row.version,row.version===(input.referenceVersion??state.reference.latest_version))).join("")}</select></label>` : ""}
          <label class="field">组卷种子<input id="pair-seed" type="number" min="0" max="2147483647" value="${input.seed??17}" required></label>
        </details>
        <button type="submit" class="button primary">计算双卷方案</button>
      </form>
      <section class="parallel-archives"><h3>卷对存档</h3>${state.archives.length ? state.archives.map(row=>
        `<button type="button" class="parallel-archive" data-parallel="archive" data-id="${escape(row.id)}"${state.report?.id===row.id ? ' aria-current="true"' : ""}>
         <strong>${escape(row.title)}</strong><small>${format(row)} · 共用 ${row.overlap} 题</small></button>`).join("") : '<p>两卷共同冻结后出现在这里。</p>'}</section>
    </aside><div class="parallel-output" id="parallel-output" aria-live="polite"></div></div>`;
    renderOutput();
  }

  function formInput() {
    return {title:field("title").value,overlap:Number(field("overlap").value),goal:field("goal").value,
      target:Number(field("target").value),seed:Number(field("seed").value),
      referenceVersion:field("reference-version") ? Number(field("reference-version").value) : null,
      settings:root.querySelector(".parallel-settings").open};
  }

  function payload() {
    const input = formInput(), {blueprint:b,reference} = state;
    return {blueprint_id:b.id,blueprint_version:b.version,title:input.title,seed:input.seed,max_overlap:input.overlap,
      strategy:{preset:input.goal,target_ease:input.target,
        avoid:reference ? {paper_id:reference.id,version:input.referenceVersion} : null}};
  }

  function scoring(report) {
    const {stats,baseline,balance,options:r} = report;
    const baselineTotal = baseline.first + baseline.second;
    const missing = report.requested - report.filled;
    return `<section class="parallel-paper parallel-comparison">
      <header><div><p class="parallel-kicker">${report.id ? "已冻结的卷对" : "候选分配结果"} · 蓝图 V${report.blueprint.version}</p>
        <h2 id="parallel-result-title" tabindex="-1">${escape(r.title)}</h2></div>
        <span class="parallel-status ${missing ? "missing" : ""}">${missing ? "合计缺 "+missing+" 题" : "两卷配额齐备"}</span></header>
      <div class="parallel-allocation">
        <span><strong>${baselineTotal} / ${report.requested}</strong>顺序基准</span>
        <span class="parallel-arrow" aria-hidden="true">→</span><span><strong>${report.filled} / ${report.requested}</strong>联合分配</span>
        <p>同一题库、同一共用上限。基准先固定 A卷，再为 B卷做最大分配。</p>
      </div>
      <div class="parallel-ease">
        <div class="parallel-numbers">${stats.map((item,i)=>`<div><span>${edition[i]} 卷参考给分率</span><strong>${value(item.mean_ease,"%")}</strong>
          <progress aria-label="${edition[i]} 卷参考给分率" value="${item.mean_ease??0}" max="100"></progress></div>`).join("")}</div>
        <p>${balance ? `固定选题内复平衡 ${balance.before_gap} → ${balance.after_gap} 个百分点差 · ${balance.components} 个可交换组件`
            : "配额未齐，暂不做卷间调平。"} </p>
      </div>
      <dl class="parallel-footnotes">
        <div><dt>共用题干</dt><dd>${report.overlap} / ${r.max_overlap} 道</dd></div>
        <div><dt>两卷独立知识点</dt><dd>${report.unique_coverage} 个</dd></div>
        <div><dt>排除后候选</dt><dd>${report.available_bank} 道 · 排除 ${report.excluded_hard}</dd></div>
      </dl>
      <p class="parallel-plan">参考给分率按分值加权。标签先验与足量同版本历史用于选题辅助，正式使用需教师复核。</p>
    </section>`;
  }

  function matrix(report) {
    const {forms,stats} = report;
    return `<section class="parallel-paper parallel-breakdown"><h3>逐个题组对读</h3>
      <div class="parallel-table">
        <div class="parallel-table-line parallel-table-head"><span>约束</span>
        ${stats.map((row,i)=>`<strong>${edition[i]}卷<small>${row.items} 题 · ${row.points} 分 · ${row.coverage} 个知识点</small></strong>`).join("")}</div>
        ${forms[0].map((a,i)=>`<div class="parallel-table-line"><div><strong>${escape(a.title)}</strong><small>每卷 ${a.count} 题 × ${a.points} 分<br>${a.available} 道独立候选题干</small></div>
          ${[a,forms[1][i]].map(group=>`<div class="parallel-table-value ${group.shortage ? "missing" : ""}">
            <strong>${group.assigned} / ${group.count} 题</strong><progress aria-label="${escape(group.title)}实配题数" value="${group.assigned}" max="${group.count}"></progress>
            ${group.shortage ? `<small>缺 ${group.shortage} 题</small>` : ""}</div>`).join("")}</div>`).join("")}
      </div>
      <div class="parallel-rows">${forms.map((groups,i)=>`<details><summary>${edition[i]} 卷入选清单</summary>
        <p class="parallel-plan">平均历史收录 ${value(stats[i].mean_exposure)} 次／题 · 历史数据支持 ${stats[i].observed_items} 题</p>
        <ul>${groups.map(group=>group.items.map(item=>`<li>${escape(item.stem)}<small>${escape(item.knowledge)} · ${escape(item.locator)} · 参考给分率 ${item.estimate.expected_ease_pct}%</small></li>`).join("")).join("")}</ul>
      </details>`).join("")}</div>
    </section>`;
  }

  function renderOutput() {
    const output = root.querySelector("#parallel-output");
    const report = state.report;
    if (!report) {
      output.innerHTML = '<section class="parallel-paper parallel-idle"><h2>两卷共同满足同一套配额</h2><p>计算后，可以逐组对照两卷的实配题、共享题干及参考给分率，并在一次操作中冻结两卷。</p></section>';
      return;
    }
    const buttons = (report.papers || []).map(paper=>
      `<button type="button" class="button quiet" data-parallel="download" data-id="${escape(paper.id)}" data-edition="${escape(paper.edition)}">下载 ${escape(paper.edition)} 卷考生版</button>`).join("");
    output.innerHTML = scoring(report)+matrix(report)+`<section class="parallel-paper parallel-actions">
      <p>${report.id ? "两卷已同时冻结，独立的卷档也可供教师阅览和发起练习。" :
        report.ready ? "冻结会同时创建两份试卷并保留当前对照与复算信息。" : "可扩大题库，或在可接受的范围内提高共用题上限。"}</p>
      <div>${report.id ? buttons : `<button type="button" class="button primary" data-parallel="freeze"${report.ready ? "" : " disabled"}>同时冻结 A／B 卷</button>`}</div></section>`;
  }

  async function syncArchives() {
    state.archives = (await request("/api/paper-pairs")).items;
  }

  async function chooseBlueprint(key) {
    state.blueprint = await request("/api/blueprints/"+encodeURIComponent(key));
    state.report = null;
    state.reference = null;
    render();
  }

  async function locked(action) {
    if (state.busy) return;
    const prior = document.activeElement;
    state.busy = true;
    root.setAttribute("aria-busy","true");
    root.inert = true;
    try {await action();}
    catch(error) {notice(error.message,true);}
    finally {
      root.inert = false;
      root.removeAttribute("aria-busy");
      state.busy = false;
      if (root.contains(prior) && !prior.disabled) prior.focus({preventScroll:true});
    }
  }

  root.addEventListener("input",event=>{
    if (state.report && event.target.closest("#parallel-form")) {state.report=null;renderOutput();}
  });
  root.addEventListener("change",event=>{
    if (event.target === field("blueprint")) locked(()=>chooseBlueprint(event.target.value));
    if (event.target === field("reference")) {
      const old = formInput();
      locked(async()=>{
        state.reference = event.target.value ? await request("/api/papers/"+encodeURIComponent(event.target.value)) : null;
        state.report = null;
        render({...old,referenceVersion:null,settings:true});
        requestAnimationFrame(()=>field("reference")?.focus({preventScroll:true}));
      });
    }
  });
  root.addEventListener("submit",event=>{
    if (event.target.id!=="parallel-form") return;
    event.preventDefault();
    locked(async()=>{
      state.report = await post("/api/assembly/pair-preview",payload());
      renderOutput();
      if (matchMedia("(max-width:760px)").matches) requestAnimationFrame(()=>root.querySelector("#parallel-result-title")?.scrollIntoView({block:"start"}));
    });
  });
  root.addEventListener("click",event=>{
    const button = event.target.closest("[data-parallel]");
    if (!button) return;
    const {parallel,id,edition:version} = button.dataset;
    locked(async()=>{
      if (parallel === "archive") {
        state.report = await request("/api/paper-pairs/"+encodeURIComponent(id));
        root.querySelectorAll(".parallel-archive").forEach(row=>{if(row.dataset.id===id)row.setAttribute("aria-current","true");else row.removeAttribute("aria-current");});
        renderOutput();
      }
      if (parallel === "freeze" && state.report?.ready && !state.report.id) {
        const input = formInput();
        state.report = await post("/api/paper-pairs",{...payload(),preview_token:state.report.preview_token});
        await syncArchives();
        render(input);
        notice("A 卷与 B 卷已共同冻结。");
      }
      if (parallel === "download") {
        const blob = await post("/api/papers/"+encodeURIComponent(id)+"/export",{format:"docx",version:1,edition:"student"},true);
        const link = document.createElement("a"), href = URL.createObjectURL(blob);
        link.href = href;
        link.download = state.report.options.title + "-" + version + "卷.docx";
        link.click();
        setTimeout(()=>URL.revokeObjectURL(href),1000);
      }
    });
  });

  async function enter(selection) {
    const token = ++state.ticket;
    root.innerHTML = '<p class="empty" role="status">正在读取平行卷工作区…</p>';
    const [blueprints,archives,papers] = await Promise.all([request("/api/blueprints"),request("/api/paper-pairs"),request("/api/papers")]);
    if (token!==state.ticket) return;
    Object.assign(state,{blueprints:blueprints.items,archives:archives.items,papers:papers.items,report:null,reference:null});
    const key = selection?.blueprintId || state.blueprint?.id;
    const selected = state.blueprints.find(row=>row.id===key) || state.blueprints[0] || null;
    state.blueprint = selected;
    if (selection?.pairId) state.report = await request("/api/paper-pairs/"+encodeURIComponent(selection.pairId));
    if (token===state.ticket) render();
  }

  return {enter};
}
