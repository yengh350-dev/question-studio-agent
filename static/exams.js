"use strict";

function createExamWorkspace({request, notice, escape}) {
  const root=document.getElementById("exam-workspace");
  const state={archive:[],papers:[],paper:null,report:null,mode:"setup",tokens:new Map(),selected:new Set(),
    origin:"",requestId:"",payload:"",busy:false,sequence:0};
  const phases={scheduled:["待开考","◷"],open:["开放作答","◉"],closed:["已关场","■"],
    waiting:["待开考","◷"],ready:["待开答","◇"],running:["作答中","◉"],absent:["缺考","—"],
    expired:["到时收卷","■"],submitted:["已交卷","▤"],released:["已发布","✓"],pending:["待批简答","✎"]};
  const post=(path,data)=>request(path,{method:"POST",data});
  const path=id=>"/api/exam-sessions/"+encodeURIComponent(id);
  const option=(value,label,selected)=>`<option value="${escape(value)}"${selected?" selected":""}>${escape(label)}</option>`;
  const dateFormat=new Intl.DateTimeFormat("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
  const time=value=>value?dateFormat.format(new Date(value)):"—";
  const fieldTime=value=>{
    const date=new Date(value);
    return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,19);
  };
  const tag=phase=>`<span class="exam-status ${phase}"><span aria-hidden="true">${phases[phase][1]}</span>${phases[phase][0]}</span>`;
  const url=seat=>(state.origin || location.origin)+"/practice#"+state.tokens.get(seat);
  const ready=row=>row.state==="submitted" && row.result?.pending===0;
  const localZone=Intl.DateTimeFormat().resolvedOptions().timeZone || "本机时区";
  const focus=selector=>root.querySelector(selector)?.focus({preventScroll:true});
  const setupDefaults=()=>({title:"",opens_at:fieldTime(Date.now()+300000),closes_at:fieldTime(Date.now()+3900000),aliases:"",minutes:state.paper?.duration || 45});

  function archive() {
    const chosen=state.mode==="report"?state.report?.paper:state.paper;
    const version=state.mode==="report"?chosen?.version:state.version;
    const archive=state.scope && chosen ? state.archive.filter(row=>row.paper_id===chosen.id && row.paper_version===version):state.archive;
    return `<aside class="exam-archive" aria-label="场次档案">
      <div class="exam-archive-heading"><span class="exam-meta">场次档案</span><button type="button" data-exam="setup" class="button quiet">新建场次</button></div>
      ${archive.length?`<ol>${archive.map(item=>`<li><button type="button" data-exam="open" data-id="${item.id}" aria-pressed="${state.report?.id===item.id && state.mode==="report"}">
        <span><strong>${escape(item.title)}</strong><small>${time(item.opens_at)} · ${item.roster} 人</small></span>${tag(item.phase)}</button></li>`).join("")}</ol>`:'<p class="muted">创建后的场次会在这里保留。</p>'}
      <figure class="exam-photo"><img src="/static/assets/exam-session.webp" width="900" height="600" alt="" decoding="async"><figcaption>排考设置 · 本地卷档</figcaption></figure>
    </aside>`;
  }

  function setup() {
    if (!state.papers.length) return '<div class="exam-empty"><h2>先冻结一份试卷</h2><p>场次会固定使用你所选的卷档版本。</p><button class="button primary" type="button" data-view="assessments">前往蓝图与组卷</button></div>';
    const form=state.form;
    return `<article class="exam-document"><header class="exam-section-head"><div><p class="exam-meta">排定时间与名单</p><h2 id="exam-title" tabindex="-1">场次设置</h2></div><p>创建后将锁定卷档、名单和时间窗口。</p></header>
      <form id="exam-create">
        <div class="exam-form-grid">
          <label class="field exam-full">场次名称<input required maxlength="80" name="title" placeholder="例如 期末限时测验 · 一班" value="${escape(form.title)}"></label>
          <label class="field">试卷<select name="paper" required>${state.papers.map(item=>option(item.id,item.title,state.paper?.id===item.id)).join("")}</select></label>
          <label class="field">冻结版本<select name="version" required>${(state.paper?.versions || []).map(item=>option(item.version,"V"+item.version,state.version===item.version)).join("")}</select></label>
          <label class="field">开考<input type="datetime-local" name="opens_at" required step="1" value="${escape(form.opens_at)}"></label>
          <label class="field">关场<input type="datetime-local" name="closes_at" required step="1" value="${escape(form.closes_at)}"></label>
          <label class="field">作答限时（分钟）<input type="number" name="minutes" required min="1" max="240" value="${escape(form.minutes)}"></label>
          <p class="exam-rule"><strong>${escape(localZone)}</strong><span>个人交卷截止取开答加限时、关场时间两者中较早的一刻。</span></p>
          <label class="field exam-full">考生代号，每行一个<textarea name="aliases" rows="4" required maxlength="4000" placeholder="例如 课堂-01&#10;课堂-02">${escape(form.aliases)}</textarea><small>最多 120 人，建议使用匿名代号。每人一条专属链接。</small></label>
        </div><button class="button primary" type="submit">创建场次并生成邀请</button>
      </form></article>`;
  }

  function rowTemplate(row, data) {
    const credential=state.tokens.has(row.id), eligible=data.phase==="closed" && ready(row);
    const grade=row.result ? row.result.points+" / "+data.paper.total_points+" 分" : "—";
    const marks=row.result?.pending ? row.result.pending+" 道简答待批" : row.finish_reason==="deadline"?"已保存答案已收卷":"";
    return `<li class="exam-seat"><label class="exam-select-seat"><input type="checkbox" data-seat="${row.id}" aria-label="选择 ${escape(row.alias)}"${eligible?"":" disabled"}${state.selected.has(row.id)?" checked":""}><span></span></label>
      <div class="exam-seat-name"><strong>${escape(row.alias)}</strong><span>${row.answered} / ${data.paper.question_count} 题已存${row.submitted?" · "+time(row.submitted)+" 交卷":""}</span></div>
      <div class="exam-seat-status">${tag(row.phase)}${row.result?.pending?tag("pending"):""}</div>
      <div class="exam-seat-score"><strong>${grade}</strong>${marks?`<small>${marks}</small>`:""}</div>
      <div class="exam-seat-actions">${credential?`<a class="button quiet" data-exam-link="${row.id}" href="${escape(url(row.id))}" target="_blank" rel="noopener noreferrer">打开作答</a><button class="button quiet" type="button" data-exam="copy" data-id="${row.id}">复制链接</button>`:`<button class="button quiet" type="button" data-exam="rotate" data-id="${row.id}">重发链接</button>`}</div></li>`;
  }

  function report() {
    const data=state.report,c=data.counts;
    const filters=[["名册",c.roster],["已开答",c.started],["交卷",c.submitted],["缺考",c.absent],["待批简答",c.pending_short],["已发布",c.released]];
    const rep=`data-view="practice" data-paper-id="${data.paper.id}" data-paper-version="${data.paper.version}" data-session-id="${data.id}"`;
    const tokenCount=data.seats.filter(row=>state.tokens.has(row.id)).length;
    return `<article class="exam-document exam-roster"><header class="exam-section-head"><div><p class="exam-meta">${escape(data.paper.title)} · V${data.paper.version} · ${data.paper.question_count} 题</p><h2 id="exam-title" tabindex="-1">${escape(data.title)}</h2></div>${tag(data.phase)}</header>
      <div class="exam-timeline"><div><span>开考</span><time datetime="${data.opens_at}">${time(data.opens_at)}</time></div><div><span>每人</span><strong>${data.duration_minutes} 分钟</strong></div><div><span>关场</span><time datetime="${data.closes_at}">${time(data.closes_at)}</time></div></div>
      <dl class="exam-tally">${filters.map(([label,value])=>`<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>
      <div class="exam-toolbar"><div><h3>应考名册</h3><p class="muted">读取于 ${time(data.server_now)} · ${escape(localZone)}</p></div><div class="exam-toolbar-actions"><button class="button quiet" type="button" data-exam="refresh">刷新状态</button>
      <a class="button quiet" href="${path(data.id)}/export">导出名册 CSV</a><button class="button quiet" type="button" ${rep}>本场批阅与诊断</button>
      ${data.phase==="closed"?`<button class="button primary" type="button" data-view="diagnostics" data-exam-id="${data.id}">测验质量诊断</button>`:""}</div></div>
      ${tokenCount?`<p class="exam-invite-note">当前页面已保留 ${tokenCount} 条邀请。请分别发给对应考生。</p>`:""}
      <ol class="exam-seats">${data.seats.map(row=>rowTemplate(row,data)).join("")}</ol>
      <div class="exam-release"><div><strong>发布成绩</strong><p>${data.phase==="closed"?"勾选已完成批阅的作答，再向所选考生发布。":"关场后可向已完成批阅的考生发布成绩。"}</p></div>
      <div class="exam-release-actions">
        ${data.phase==="closed" && c.publishable>1 ? `<button type="button" class="button quiet" data-exam="select-ready">${state.selected.size===c.publishable?"取消全选":"全选可发布成绩"}</button>` : ""}
        <button type="button" class="button primary" data-exam="publish"${state.selected.size?"":" disabled"}>发布所选 <span data-exam-selected>${state.selected.size}</span> 份</button>
      </div></div></article>`;
  }

  function paint() {
    const activeReport=state.mode==="report" && state.report, paper=activeReport?activeReport.paper:state.paper;
    if(paper) updateViewContext("exams",{examId:activeReport?.id,id:paper.id,version:activeReport?paper.version:state.version},{["paper:"+paper.id]:paper.title,...(activeReport?{["exam:"+activeReport.id]:activeReport.title}:{})},state.historyStep===true);
    state.historyStep=false;
    root.innerHTML=`<div class="exam-grid">${archive()}${state.mode==="report"?report():setup()}</div>`;
  }

  function syncSelection() {
    root.querySelector('[data-exam="publish"]').disabled=!state.selected.size;
    root.querySelector("[data-exam-selected]").textContent=state.selected.size;
    const selectReady=root.querySelector('[data-exam="select-ready"]');
    if (selectReady) selectReady.textContent=state.selected.size===state.report.counts.publishable?"取消全选":"全选可发布成绩";
  }

  function readForm() {
    const node=root.querySelector("#exam-create");
    if (!node) return;
    const data=new FormData(node);
    state.form=Object.fromEntries(["title","aliases","minutes","opens_at","closes_at"].map(key=>[key,data.get(key)]));
  }

  async function selectPaper(id, version) {
    state.paper=id ? await request("/api/papers/"+encodeURIComponent(id)) : null;
    state.version=state.paper?.versions.some(item=>item.version===version)?version:state.paper?.latest_version;
  }

  async function refresh() {
    const data=await request(path(state.report.id));
    state.report=data;
    state.selected=new Set(data.seats.filter(row=>ready(row) && data.phase==="closed" && state.selected.has(row.id)).map(row=>row.id));
    state.archive=(await request("/api/exam-sessions")).items;
    paint();
  }

  async function enter(selection,origin) {
    const generation=++state.sequence;
    state.scope=Boolean(selection?.id || selection?.examId);
    state.origin=origin || "";
    const [papers,sessions]=await Promise.all([request("/api/papers"),request("/api/exam-sessions")]);
    if (generation!==state.sequence) return;
    Object.assign(state,{papers:papers.items,archive:sessions.items,selected:new Set()});
    const reportId=selection?.examId || (!selection?.id && (state.report?.id || state.archive[0]?.id));
    if (reportId) {
      const result=await request(path(reportId));
      if (generation!==state.sequence) return;
      Object.assign(state,{report:result,mode:"report"});
    } else {
      if(selection?.id && !state.papers.some(paper=>paper.id===selection.id)) throw new Error("指定试卷不在当前工作区。");
      const id=selection?.id || state.papers[0]?.id;
      await selectPaper(id,selection?.version);
      if (generation!==state.sequence) return;
      Object.assign(state,{mode:"setup",form:setupDefaults()});
    }
    paint();
  }

  async function lock(run) {
    if (state.busy) return;
    state.busy=true;
    root.inert=true;
    root.setAttribute("aria-busy","true");
    try {await run();}
    catch (error) {notice(error.message,true);}
    finally {state.busy=false;root.inert=false;root.removeAttribute("aria-busy");}
  }

  root.addEventListener("change",event=>{
    const input=event.target;
    if (input.matches("[data-seat]")) {
      if (input.checked) state.selected.add(input.dataset.seat);
      else state.selected.delete(input.dataset.seat);
      syncSelection();
    }
    if (input.name==="version") state.version=Number(input.value);
    if (input.name==="paper") {
      const id=input.value;
      readForm();
      lock(async ()=>{
        await selectPaper(id);
        paint();
      }).then(()=>focus('[name="paper"]'));
    }
  });

  root.addEventListener("submit",event=>{
    if (event.target.id!=="exam-create") return;
    event.preventDefault();
    readForm();
    lock(async ()=>{
      const form=state.form;
      const data={paper_id:state.paper.id,paper_version:state.version,title:form.title,
        duration_minutes:Number(form.minutes),opens_at:new Date(form.opens_at).toISOString(),closes_at:new Date(form.closes_at).toISOString(),
        aliases:form.aliases.split(/\r?\n/).map(line=>line.trim()).filter(Boolean)};
      const signature=JSON.stringify(data);
      if (state.payload!==signature) {
        state.requestId=globalThis.crypto?.randomUUID?.() || `exam-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        state.payload=signature;
      }
      const result=await post("/api/exam-sessions",{...data,request_id:state.requestId});
      for (const row of result.invitations) state.tokens.set(row.id,row.credential);
      delete result.invitations;
      Object.assign(state,{report:result,mode:"report"});
      await refresh();
      notice(result.created?"场次与考生邀请已创建。":"已找到同一场次。需要新链接时可逐位重发。");
    }).then(()=>focus("#exam-title"));
  });

  root.addEventListener("click",event=>{
    const button=event.target.closest("button[data-exam]");
    if (!button || state.busy) return;
    const {exam:action,id}=button.dataset;
    if (action==="select-ready") {
      const select=state.selected.size!==state.report.counts.publishable;
      for (const checkbox of root.querySelectorAll("[data-seat]:enabled")) {
        checkbox.checked=select;
        if (select) state.selected.add(checkbox.dataset.seat);
        else state.selected.delete(checkbox.dataset.seat);
      }
      syncSelection();
      return;
    }
    if (action==="copy") {
      const fallback=()=>window.prompt("复制这条考生专属链接",url(id));
      if (navigator.clipboard) navigator.clipboard.writeText(url(id)).then(()=>notice("考生专属链接已复制。"),fallback);
      else fallback();
      return;
    }
    if (action==="rotate" && !window.confirm("重发会让原作答链接立即失效。继续？")) return;
    if (action==="publish" && !window.confirm(`向所选 ${state.selected.size} 位考生发布成绩？`)) return;
    lock(async ()=>{
      if (action==="setup" || action==="open") state.historyStep=true;
      if (action==="setup") {
        await selectPaper(state.report?.paper.id || state.papers[0]?.id,state.report?.paper.version);
        Object.assign(state,{mode:"setup",form:setupDefaults(),payload:"",requestId:""});
        paint();
      }
      if (action==="open") {
        Object.assign(state,{report:await request(path(id)),mode:"report",selected:new Set()});
        paint();
      }
      if (action==="refresh") await refresh();
      if (action==="rotate") {
        const row=state.report.seats.find(seat=>seat.id===id);
        const result=await post("/api/practice/attempts/"+encodeURIComponent(id)+"/rotate",{revision:row.revision});
        state.tokens.set(id,result.credential);
        await refresh();
        notice("新链接已生成，旧链接已停用。");
      }
      if (action==="publish") {
        const seats=state.report.seats.filter(row=>state.selected.has(row.id)).map(({id,revision})=>({id,revision}));
        try {state.report=await post(path(state.report.id)+"/publish",{seats});}
        catch (error) {if (error.status===409) await refresh(); throw error;}
        state.selected.clear();
        await refresh();
        notice("所选成绩已发布。");
      }
    }).then(()=>focus(action==="refresh"?'[data-exam="refresh"]':"#exam-title"));
  });
  return {enter};
}
