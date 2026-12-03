"use strict";

function createEvidenceWorkspace({request, escape, notice, onPick}) {
  const root = document.getElementById("evidence-workspace");
  const labels = {threshold:"数值边界",condition:"条件与结论",definition:"术语定义",sequence:"操作顺序"};
  const roleNames = {clause:"原文句",condition:"适用前提",conclusion:"原文结论",concept:"待定义术语",definition:"定义正文",operator:"比较符",boundary:"数值",unit:"单位",source:"原文引用"};
  const basisNames = {derived:"可复算推导",passage:"原文练习",edited:"教师改写 · 需复核", "model-source":"模型草稿 · 引用已匹配",rebound:"换版草稿 · 需复核"};
  const filters = {all:"全部",supported:"可推导",passage:"原文阅读"};
  const state = {materials:[],material:"",chapter:"",filter:"all",offset:0,limit:12,point:"",claim:"",report:null,ticket:0,direct:null};

  function option(value,label,isSelected) {
    return `<option value="${escape(value)}"${isSelected ? " selected" : ""}>${escape(label)}</option>`;
  }

  function selectedClaim() {
    const claims = state.report?.point?.claims || [];
    return claims.find(claim=>claim.id===state.claim) || claims[0];
  }

  function render() {
    const data = state.report;
    if (!data) {
      root.innerHTML = `<section class="evidence-sheet evidence-empty"><p>导入一份教材，就可以查阅可推导的原文。</p><button class="button primary" data-action="upload">导入教材</button></section>`;
      return;
    }
    const coverage = Math.round(data.supported / Math.max(1,data.point_count) * 100);
    root.innerHTML = `<div class="evidence-layout">
      <aside class="evidence-ledger" aria-label="教材与章节索引">
        <div class="evidence-ledger-head"><span>教材索引</span><strong>${data.point_count} 段</strong></div>
        <label class="field">当前教材<select id="evidence-source">${state.materials.map(item=>option(item.id,item.title,item.id===data.material_id)).join("")}</select></label>
        <div class="evidence-index-stat"><strong>${data.supported}</strong><span>段具备可推导结构<br>识别 ${data.unique_claims} 条独立依据</span></div>
        <progress class="evidence-coverage" aria-label="可推导段落比例 ${coverage}%" value="${data.supported}" max="${Math.max(1,data.point_count)}"></progress>
        <label class="field">章节<select id="evidence-chapter">${option("","全部章节",state.chapter==="")}
          ${data.chapters.map(chapter=>option(chapter.id,chapter.title+" · "+chapter.supported+"/"+chapter.total,chapter.id===state.chapter)).join("")}</select></label>
        <div class="evidence-filter" role="group" aria-label="原文筛选">${Object.entries(filters).map(([key,value])=>
          `<button type="button" data-proof="filter" data-value="${key}" aria-pressed="${state.filter===key}">${value}</button>`).join("")}</div>
        <div class="evidence-rows">${data.items.length ? data.items.map(row =>
          `<button type="button" class="evidence-row" data-proof="point" data-value="${escape(row.id)}"${data.point?.id===row.id ? ' aria-current="true"' : ""}>
            <strong>${escape(row.label)}</strong><small>${escape(row.locator)} · ${row.kinds.length ? row.kinds.map(kind=>labels[kind]).join("／") : "原文阅读"}</small>
            ${row.repeated ? '<span class="evidence-repeat">重引</span>' : ""}</button>`).join("") : '<p class="evidence-muted">此筛选下暂无原文。</p>'}</div>
        <div class="evidence-pagination"><button type="button" class="evidence-back" data-proof="prev"${data.offset ? "" : " disabled"}>上一页</button>
          <span>${data.total ? data.offset+1 : 0}–${Math.min(data.offset+data.limit,data.total)} / ${data.total}</span>
          <button type="button" class="evidence-back" data-proof="next"${data.offset+data.limit<data.total ? "" : " disabled"}>下一页</button></div>
      </aside>
      <div class="evidence-reading" id="evidence-reading"></div>
    </div>`;
    renderReading();
  }

  function highlights(quote, parts) {
    const line = Array.from(quote);
    let cursor = 0;
    const chunks = [];
    for (const span of [...parts].sort((a,b)=>a.start-b.start)) {
      if (span.start < cursor || span.end > line.length || span.end <= span.start) continue;
      chunks.push(escape(line.slice(cursor,span.start).join("")));
      chunks.push(`<mark class="evidence-mark" data-role="${escape(span.role)}">${escape(line.slice(span.start,span.end).join(""))}</mark>`);
      cursor = span.end;
    }
    chunks.push(escape(line.slice(cursor).join("")));
    return chunks.join("");
  }

  function renderReading() {
    const target = root.querySelector("#evidence-reading");
    const point = state.report.point;
    if (!point) {
      target.innerHTML = '<section class="evidence-sheet evidence-empty"><h2>选择一个原文段落</h2><p>调整筛选条件，可以继续查看其它出处。</p></section>';
      return;
    }
    const hasExactClaim = point.claims.some(claim=>claim.id===state.claim);
    const direct = !hasExactClaim && state.direct;
    const selected = direct ? null : selectedClaim();
    if (!direct) state.claim = selected?.id || "";
    const options = point.claims.map((claim,index)=>`<button type="button" data-proof="claim" data-value="${claim.id}"
      aria-pressed="${selected?.id===claim.id}">${labels[claim.kind]}${point.claims.length>1 ? " "+(index+1) : ""}</button>`).join("");
    const roles = selected?.parts.map((part,index)=>`<li><span>第 ${index+1} 项</span><div><strong>${roleNames[part.role] || "步骤 "+part.role.slice(5)}</strong>
      <p>${escape(part.text)}</p></div><small>第 ${part.start+1}${part.end > part.start+1 ? "–"+part.end : ""} 字</small></li>`).join("");
    target.innerHTML = `<article class="evidence-sheet">
      <header class="evidence-source-head"><div><p class="evidence-kicker">${escape(point.chapter_title)} · ${escape(point.locator)}</p>
        <h2 tabindex="-1" id="evidence-point-title">${escape(point.label)}</h2></div>
        <span class="evidence-pill ${selected ? "valid" : "passage"}">${selected ? selected.label : direct ? "题目引用" : "原文阅读"}</span></header>
      <blockquote class="evidence-original">${highlights(point.quote,selected?.parts || (direct ? [direct] : []))}</blockquote>
      <div class="evidence-reading-meta"><span>原文位置 · ${escape(point.locator)}</span><span>按段内字符高亮</span></div>
      ${options ? `<div class="evidence-clause-tabs" role="group" aria-label="选择依据">${options}</div>` : ""}
    </article>
    <section class="evidence-proof">
      <div class="evidence-proof-copy"><h3>${selected ? "可用于命题的依据" : "待教师判读"}</h3>
        <p>${selected ? explain(selected.kind) : direct ? "正在显示当前题目保留的原文字段。可另选本段的结构化依据核对。" : "此段可用作原文练习。严格模式只采用能定位到明确句式的段落。"} </p>
        ${selected?.occurrences>1 ? `<p class="evidence-repeat-note">教材中出现 ${selected.occurrences} 次。同题型与难度下按同一依据处理。</p>` : ""}
      </div>
      ${selected ? `<ol class="evidence-parts">${roles}</ol>` : ""}
      <div class="evidence-paper-note">
        <details><summary>校验与定位</summary><p>证据索引 SHA-256</p><code>${escape(state.report.index_digest)}</code>
          ${selected ? `<p>本句证据 SHA-256</p><code>${escape(selected.source_hash)}</code>` : ""}</details>
        ${!direct && state.material!=="demo-algorithms" ? `<button type="button" class="button primary" data-proof="use">${selected ? "用此依据配置 1 道题" : "用此段配置原文题"}</button>` : '<button type="button" class="button quiet" data-view="compose">返回出题</button>'}
      </div>
    </section>`;
  }

  function explain(kind) {
    return {threshold:"复算读数与阈值的关系，并检查等于阈值时是否包含边界。",
      condition:"只核对条件与结论的对应位置。倒置关系不能替代原文。",
      definition:"对照待定义术语与明确写出的定义，检查两者是否调换。",
      sequence:"用原文顺序核对步骤，区别流程的相邻关系和调换。"}[kind];
  }

  async function load(focus = false) {
    if (!state.material) {state.report=null;render();return;}
    const ticket = ++state.ticket;
    const params = new URLSearchParams({offset:String(state.offset),limit:String(state.limit),state:state.filter});
    if (state.chapter) params.set("chapter_id",state.chapter);
    if (state.point) params.set("point_id",state.point);
    root.setAttribute("aria-busy","true");
    try {
      const data = await request("/api/materials/"+encodeURIComponent(state.material)+"/evidence?"+params);
      if (ticket !== state.ticket) return;
      state.report = data;
      updateViewContext("evidence",{materialId:state.material,chapterId:state.chapter || (state.point && data.point?.chapter_id) || null,pointId:state.point,claimId:state.claim,start:state.direct?.start,end:state.direct?.end});
      render();
      if (focus) {
        const pointTitle = root.querySelector("#evidence-point-title");
        pointTitle?.focus({preventScroll:true});
        if (matchMedia("(max-width:760px)").matches) pointTitle?.scrollIntoView({block:"start"});
      }
    } finally {
      if (ticket === state.ticket) root.removeAttribute("aria-busy");
    }
  }

  function reset() {
    state.offset = 0;
    state.point = "";
    state.claim = "";
    state.direct = null;
  }

  root.addEventListener("change", event => {
    const {id,value} = event.target;
    if (id === "evidence-source") {
      state.material = value;
      state.chapter = "";
      state.filter = "all";
    } else if (id === "evidence-chapter") state.chapter = value;
    else return;
    reset();
    load().then(()=>root.querySelector("#"+id)?.focus()).catch(error=>notice(error.message,true));
  });

  root.addEventListener("click", event => {
    const button = event.target.closest("button[data-proof]");
    if (!button) return;
    const {proof,value} = button.dataset;
    if (proof === "claim") {
      state.claim = value;
      updateViewContext("evidence",{claimId:value,start:null,end:null});
      state.direct = null;
      renderReading();
      root.querySelector("[data-proof=claim][aria-pressed=true]")?.focus({preventScroll:true});
      return;
    }
    if (proof === "use" && state.report?.point && !root.hasAttribute("aria-busy")) {
      onPick(state.material,state.report.point,selectedClaim()).catch(error=>notice(error.message,true));
      return;
    }
    if (proof === "filter") {
      state.filter = value;
      reset();
    } else if (proof === "point") {
      state.point = value;
      state.claim = "";
      state.direct = null;
    } else {
      state.offset += (proof === "prev" ? -1 : 1) * state.limit;
      state.point = "";
      state.claim = "";
      state.direct = null;
    }
    load(proof==="point").catch(error=>notice(error.message,true));
  });

  function audit(question) {
    const e = question.evidence;
    if (!e) return "";
    const checks = e.checks.map(check=>`<li><span>${escape(check.case)}</span><strong>${check.matches ? "满足规定" : "不满足"}</strong></li>`).join("");
    return `<section class="evidence-audit"><div class="evidence-source-head"><h3>选项与原文核对</h3><span class="evidence-pill ${e.basis==="derived" ? "valid" : "passage"}">${basisNames[e.basis] || "原文证据"}</span></div>
      ${checks ? `<ul class="evidence-audit-cases">${checks}</ul><p class="evidence-muted">这里显示读数实际是否满足规定，供教师核对选项中的正反陈述。</p>` : ""}
      ${e.basis==="edited" ? '<p class="evidence-muted">题目已改写。请按当前选项与引用重新核对答案。</p>' : ""}
      <button type="button" class="evidence-back" data-view="evidence" data-evidence-material="${escape(question.material_id)}" data-evidence-point="${escape(question.point_id)}"
         data-evidence-claim="${escape(e.span_id)}" data-evidence-start="${e.spans[0]?.start ?? ""}" data-evidence-end="${e.spans[0]?.end ?? ""}">查看高亮原文 →</button></section>`;
  }

  async function enter(materials, defaultMaterial, selection) {
    state.materials = materials;
    state.report = null;
    state.material = selection?.materialId || defaultMaterial || materials[0]?.id || "";
    state.chapter = selection?.chapterId || "";
    state.filter = "all";
    reset();
    state.point = selection?.pointId || "";
    state.claim = selection?.claimId || "";
    if (Number.isInteger(selection?.start) && Number.isInteger(selection?.end) && selection.end > selection.start) {
      state.direct = {role:"source",start:selection.start,end:selection.end};
    }
    root.innerHTML = '<p class="empty" role="status">正在读取教材证据…</p>';
    return load(Boolean(selection?.pointId));
  }

  return {enter,audit};
}
