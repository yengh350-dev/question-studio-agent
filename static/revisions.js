"use strict";

function createRevisionsWorkspace({request,notice,escape,refreshMaterials}) {
  const root = document.getElementById("revision-workspace");
  const statuses = {
    exact:{label:"原位一致",mark:"✓"}, relocated:{label:"原文迁移",mark:"↔"},
    edited:{label:"内容变化",mark:"Δ"}, ambiguous:{label:"多处候选",mark:"?"},
    missing:{label:"缺少原文",mark:"∅"},
  };
  const reason = {same_context:"原文与邻近适用说明一致，位置未变。",moved_context:"原文与适用说明一致，已重新定位。",
    manual_location:"题面可能仍引用旧版位置，需手工重写。",context_changed:"引用仍在，所在段落或适用范围已变化。",
    similar_text:"新版有相似段落。须重新确认旧题是否适用。",multiple_candidates:"有多个可疑位置。请先选择并核对完整原文。",
    no_candidate:"新版暂无足以定位的候选，请重新确认教材范围。",invalid_old_anchor:"旧题的位置无法核验。"};
  const flags = {number:"数字变化",unit:"单位变化",logic:"否定或比较关系变化",scope:"邻近适用范围变化"};
  const state = {materials:[],archive:[],archiveOffset:0,archiveTotal:0,old:"",new:"",report:null,filter:"",offset:0,row:"",candidate:"",busy:false,request:0};
  const input = key => root.querySelector("#revision-"+key);
  const active = () => state.report?.items.find(row=>row.question_id===state.row);
  const selected = () => active()?.candidates.find(item=>item.id===state.candidate);
  const post = (path,data) => request(path,{method:"POST",data});
  const option = (value,label,current) => `<option value="${escape(value)}"${current ? " selected" : ""}>${escape(label)}</option>`;
  const fmt = time => new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"}).format(new Date(time));
  const statusMark = key => `<span class="revision-status-mark" aria-hidden="true">${statuses[key].mark}</span>`;
  const statusTag = key => `<span class="revision-tag revision-${key}">${statusMark(key)}<span>${statuses[key].label}</span></span>`;

  function render() {
    const disabled = state.materials.length < 2;
    const {report} = state;
    root.innerHTML = `<div class="revision-layout">
      <aside class="revision-ledger">
        <form id="revision-form">
          <div class="revision-label">教材对照</div>
          <label class="field">旧版题库依据<select id="revision-old" required${disabled ? " disabled" : ""}>${option("","选择旧版教材",!state.old)}
            ${state.materials.map(item=>option(item.id,item.title,item.id===state.old)).join("")}</select></label>
          <label class="field">新版教材<select id="revision-new" required${disabled ? " disabled" : ""}>${option("","选择新版教材",!state.new)}
            ${state.materials.map(item=>option(item.id,item.title,item.id===state.new)).join("")}</select></label>
          <button type="submit" class="button primary"${disabled ? " disabled" : ""}>生成影响报告</button>
        </form>
        <div class="revision-example"><button type="button" class="revision-link" data-revision="example">加载档案质检换版演练 →</button>
          <p>带两份原创教材、六道题和一份冻结卷。</p></div>
        <section class="revision-archive"><h3>已保存报告</h3>
          ${state.archive.length ? state.archive.map(item=>`<button class="revision-archive-row" type="button" data-revision="archive"
              data-id="${escape(item.id)}" aria-current="${item.id===report?.id}"><strong>${escape(item.new.title)}</strong><small>${item.total} 题 · ${fmt(item.created)}</small></button>`).join("") : '<p>完成一次教材比对，即可回看当时的结果。</p>'}
          ${state.archiveTotal>12 ? pagination("archive",state.archiveOffset,12,state.archiveTotal) : ""}
        </section>
      </aside>
      <div class="revision-main" id="revision-main"></div></div>`;
    renderMain();
  }

  function pagination(key,offset,limit,total) {
    return `<div class="revision-pages"><button type="button" class="revision-link" data-revision="${key}-prev"${offset ? "" : " disabled"}>上一页</button>
      <span>${total ? offset+1 : 0}–${Math.min(offset+limit,total)} / ${total}</span>
      <button type="button" class="revision-link" data-revision="${key}-next"${offset+limit<total ? "" : " disabled"}>下一页</button></div>`;
  }

  function renderMain() {
    const body = input("main"), report = state.report;
    if (!report) {
      body.innerHTML = `<section class="revision-paper revision-blank"><h2>先看证据，再决定哪些题要改</h2>
        <p>比对新版和旧版，定位搬移、调整或缺失的原文。报告保存当时看到的题目版本和冻结卷引用数。</p></section>`;
      return;
    }
    body.innerHTML = `<section class="revision-paper revision-overview">
      <div class="revision-label">已保存的教材换版报告 · ${fmt(report.created)}</div>
      <h2 tabindex="-1" id="revision-report-title">${escape(report.new.title)}</h2>
      <p>${escape(report.old.title)} → ${escape(report.new.title)} · ${report.total} 道旧题</p>
      <div class="revision-metrics" role="group" aria-label="按原文差异筛选">
        <button type="button" data-revision="filter" data-id="" aria-pressed="${state.filter===""}">全部 <strong>${report.total}</strong></button>
        ${Object.entries(statuses).map(([key,{label}])=>`<button type="button" data-revision="filter" class="revision-${key}" data-id="${key}"
          aria-pressed="${key===state.filter}">${statusMark(key)}<span>${label}</span> <strong>${report.counts[key]}</strong></button>`).join("")}
      </div>
      <details class="revision-reference"><summary>历史冻结卷 · ${report.frozen_versions} 个版本</summary>
        ${report.paper_examples.length ? '<ul>'+report.paper_examples.map(p=>`<li>${escape(p.title)} · V${p.version}</li>`).join("")+'</ul>' : '<p>没有冻结卷引用旧教材。</p>'}
        <p>这里记录截至比较时的历史卷。新版操作只新增草稿，原卷继续保留自身快照。</p>
        <div>报告 SHA-256 <code>${escape(report.scope_digest)}</code></div>
      </details>
    </section>
    <section class="revision-results" aria-label="题目影响和原文差异">
      <aside class="revision-questions"><h3>题目核对清单</h3>
       ${report.items.length ? report.items.map(row=>`<button type="button" class="revision-row revision-${row.state}" data-revision="question" data-id="${escape(row.question_id)}" aria-current="${row.question_id===state.row}">
        ${statusTag(row.state)}<strong>${escape(row.knowledge)}</strong>
        <small>题库 V${row.question_version}${row.frozen_uses ? " · "+row.frozen_uses+" 个冻卷引用" : ""}${row.decision ? (row.decision.action==="clone" ? " · 已复制" : " · 已标记复核") : ""}</small></button>`).join("") : '<p>此范围暂无题目。</p>'}
       ${pagination("rows",report.offset,report.limit,report.matched)}
      </aside>
      <div id="revision-detail"></div>
    </section>`;
    renderDetail();
  }

  function marked(text, edits, side) {
    const chars = Array.from(text);
    let from = 0;
    let rendered = "";
    for (const edit of edits) {
      const [start,end] = [edit[side+"_start"],edit[side+"_end"]];
      if (start<from || end<=start || end>chars.length) continue;
      rendered += escape(chars.slice(from,start).join(""));
      rendered += `<mark class="revision-diff">${escape(chars.slice(start,end).join(""))}</mark>`;
      from = end;
    }
    return rendered+escape(chars.slice(from).join(""));
  }

  function segment(title,anchor,diff,side) {
    const heading = `<h4><span class="revision-source-mark" aria-hidden="true">${side==="old" ? "旧" : "新"}</span>${title}</h4>`;
    if (!anchor) return `<div class="revision-fragment revision-${side}">${heading}<p class="revision-source-empty">没有可定位的段落</p></div>`;
    return `<div class="revision-fragment revision-${side}">${heading}
      <p class="revision-locator">${escape(anchor.chapter_title)} · ${escape(anchor.locator)}</p>
      <blockquote>${marked(anchor.quote,diff,side)}</blockquote>
      ${anchor.guards.length ? `<details><summary>邻近适用说明</summary><ul>${anchor.guards.map(text=>`<li>${escape(text)}</li>`).join("")}</ul></details>` : ""}
    </div>`;
  }

  function renderDetail() {
    const target = input("detail"), row = active(), after = selected();
    if (!row) {target.innerHTML = '<p class="revision-paper">可从左侧选择需核对的题目。</p>';return;}
    const diff = after?.edits || [];
    const choices = row.candidates.length>1 ? `<label class="field">新版候选片段<select id="revision-candidate">${row.candidates.map(item=>
       option(item.id,item.label+" · "+item.locator,item.id===state.candidate)).join("")}</select></label>` : "";
    const note = row.decision ? `<p class="revision-record">${row.decision.action==="clone" ? "已产生新版草稿" : "已标记人工复核"} · ${fmt(row.decision.created)}
      ${row.decision.note ? "<br>"+escape(row.decision.note) : ""} <button type="button" class="revision-link" data-revision="history">记录详情</button></p>` : "";
    const ready = row.can_clone && row.candidates[0]?.id===state.candidate;
    target.innerHTML = `<article class="revision-paper revision-detail revision-${row.state}">
      <header class="revision-detail-title"><div><p class="revision-label">旧题 V${row.question_version} · ${row.frozen_uses} 个历史引用</p>
        <h3 tabindex="-1" id="revision-item-title">${escape(row.knowledge)}</h3></div>${statusTag(row.state)}</header>
      <details class="revision-stem"><summary>查看旧题</summary><p>${escape(row.stem)}</p></details>
      <p class="revision-reason">${reason[row.reason]}</p>
      ${choices}
      ${after?.flags.length ? `<div class="revision-flags">${after.flags.map(flag=>`<span><b aria-hidden="true">!</b><span>${flags[flag]}</span></span>`).join("")}</div>` : ""}
      <div class="revision-fragments">${segment("旧版原文",row.old,diff,"old")}${segment("新版原文",after,diff,"new")}</div>
      ${note}<div id="revision-history"></div>
      ${row.decision?.new_question_id ? `<div class="revision-actions"><button type="button" class="button primary" data-action="revision-question"
        data-open-question="${escape(row.decision.new_question_id)}">打开新版草稿</button></div>` : `
      <label class="field revision-note">教师备注 <textarea id="revision-note" maxlength="300" rows="2" placeholder="补充理由或需要重新核对的条件"></textarea></label>
      <div class="revision-actions">
        ${ready ? '<button type="button" class="button primary" data-revision="clone">复制为新版待审草稿</button>' : ""}
        <button type="button" class="button quiet" data-revision="defer">标记人工复核</button>
        ${after ? `<button type="button" class="revision-link" data-view="evidence" data-evidence-material="${escape(state.report.new.id)}"
          data-evidence-point="${escape(after.id)}">${ready ? "查看新版证据" : "到新版原文重新命题"} →</button>` : ""}
      </div>`}
    </article>`;
  }

  async function syncArchive() {
    const data = await request("/api/material-revisions?limit=12&offset="+state.archiveOffset);
    state.archive = data.items;
    state.archiveTotal = data.total;
  }

  function accept(report, keep=false) {
    state.report = report;
    if (!keep || !active()) {
      const row = report.items.find(item=>item.state==="edited") || report.items[0];
      state.row = row?.question_id || "";
    }
    if (!selected()) state.candidate = active()?.candidates[0]?.id || "";
  }

  async function getReport(id,keep=false) {
    const params = new URLSearchParams({state:state.filter,offset:String(state.offset),limit:"10"});
    accept(await request("/api/material-revisions/"+encodeURIComponent(id)+"?"+params),keep);
    renderMain();
  }

  async function lock(task) {
    if (state.busy) return;
    const previous = document.activeElement;
    state.busy=true;
    root.inert=true;
    root.setAttribute("aria-busy","true");
    try {await task();}
    catch(failure) {notice(failure.message,true);}
    finally {
      root.inert=false;
      root.removeAttribute("aria-busy");
      state.busy=false;
      if(root.contains(previous) && !previous.disabled) previous.focus({preventScroll:true});
    }
  }

  root.addEventListener("submit",event=>{
    if (event.target.id!=="revision-form") return;
    event.preventDefault();
    lock(async()=>{
      state.filter="";
      state.offset=0;
      state.candidate="";
      accept(await post("/api/material-revisions",{old_id:state.old,new_id:state.new}));
      await syncArchive();
      render();
    });
  });
  root.addEventListener("change",event=>{
    const {id,value} = event.target;
    if (id==="revision-old") state.old=value;
    if (id==="revision-new") state.new=value;
    if (id==="revision-candidate") {state.candidate=value;renderDetail();input("candidate")?.focus();}
  });
  root.addEventListener("click",event=>{
    const button=event.target.closest("[data-revision]");
    if (!button) return;
    const {revision,id} = button.dataset;
    if (revision==="question") {
      state.row=id;
      state.candidate=active()?.candidates[0]?.id || "";
      root.querySelectorAll(".revision-row").forEach(item=>item.setAttribute("aria-current",String(item.dataset.id===id)));
      renderDetail();
      if(matchMedia("(max-width:760px)").matches) input("item-title")?.scrollIntoView({block:"start"});
      input("item-title")?.focus({preventScroll:true});
      return;
    }
    lock(async()=>{
      if (revision==="example") {
        const report=await post("/api/material-revisions/example",{});
        state.materials=await refreshMaterials();
        state.old=report.old.id;
        state.new=report.new.id;
        state.filter="";
        state.offset=0;
        state.candidate="";
        accept(report);
        await syncArchive();
        render();
      } else if (revision==="archive") {
        state.filter="";
        state.offset=0;
        state.candidate="";
        await getReport(id);
        state.old=state.report.old.id;
        state.new=state.report.new.id;
        render();
      } else if (revision==="filter" || revision.startsWith("rows-")) {
        if (revision==="filter") {state.filter=id;state.offset=0;}
        else state.offset+=(revision.endsWith("next")?1:-1)*state.report.limit;
        state.candidate="";
        await getReport(state.report.id);
      } else if (revision.startsWith("archive-")) {
        state.archiveOffset+=(revision.endsWith("next")?12:-12);
        await syncArchive();
        render();
      } else if (revision==="clone" || revision==="defer") {
        const row=active();
        const mutation={question_id:row.question_id,action:revision,target_point:state.candidate||null,
          expected_decision:row.decision?.decision_id||0,note:input("note")?.value||""};
        await post("/api/material-revisions/"+encodeURIComponent(state.report.id)+"/decision",mutation);
        await getReport(state.report.id,true);
        notice(revision==="clone"?"已创建新版待审草稿。":"已记录人工复核。");
      } else if (revision==="history") {
        const q=active().question_id;
        const data=await request("/api/material-revisions/"+encodeURIComponent(state.report.id)+"/decisions?question_id="+encodeURIComponent(q));
        input("history").innerHTML = `<ul class="revision-history">${data.items.map(item=>`<li>${item.action==="clone"?"复制新版草稿":"标记人工复核"} · ${fmt(item.created)} ${escape(item.note)}</li>`).join("")}</ul>`;
      }
    });
  });

  async function enter(materials,old) {
    const ticket=++state.request;
    state.materials=materials;
    if(old && state.report?.old.id!==old) {state.report=null;state.new="";state.row="";}
    state.old=old||state.report?.old.id||state.old;
    state.archiveOffset=0;
    root.innerHTML='<p class="empty" role="status">正在读取教材版本报告…</p>';
    await syncArchive();
    if (ticket!==state.request) return;
    render();
  }

  return {enter};
}
