"use strict";

function createRescoreWorkspace({request,notice,escape,types}) {
  const root = document.getElementById("rescore-workspace");
  const state = {sessions:[],catalog:null,slot:0,rule:"replace",answer:[],preview:null,record:null,
    reason:"",note:"",requestId:"",fileSignature:"",sequence:0,busy:false};
  const rules = {
    replace:["更换答案键","仅新答案组合得满分。原答案可能失去分数。"],
    accept_alternate:["接受额外答案组合","原答案和备选答案分别按完整组合匹配。"],
    full_credit:["已交卷全员满分","本题所有已交卷作答获满分，包括本题空白。"],
  };
  const statuses = {pending:"待决定",adopted:"已采纳",declined:"未采纳",superseded:"已接替"};
  const events = {filed:"记录复核单",adopted:"采纳备选口径",declined:"未采纳本次口径",superseded:"由新版接替"};
  const effect = {raises:"加分",lowers:"减分",unchanged:"不变"};
  const currentItem = () => state.catalog?.items.find(item=>item.slot===state.slot);
  const api = suffix => "/api/exam-sessions/"+encodeURIComponent(state.catalog.session.id)+"/rescoring"+suffix;
  const link = key => "/proposals/"+encodeURIComponent(key);
  const option = (value,label,selected) => `<option value="${escape(value)}"${selected?" selected":""}>${escape(label)}</option>`;
  const badge = record => `<span class="rescore-status ${record.status}">${statuses[record.status]}${record.edition?" · 校正 V"+record.edition:""}</span>`;
  const stamp = value => new Intl.DateTimeFormat("zh-CN",{dateStyle:"medium",timeStyle:"short"}).format(new Date(value));
  const marked = index => String.fromCharCode(65+index);
  const asKey = indexes => indexes.length?indexes.map(marked).join(" + "):"全员满分";
  const signed = value => value===0?"0":(value>0?"+":"−")+Math.abs(value);
  const fixed = value => value===null?"—":Number(value).toFixed(2);
  const send = (path,data) => request(api(path),{method:"POST",data});
  const recordName = entry => entry.edition?"校正 V"+entry.edition:"复核单 "+entry.id.slice(0,6);

  function header(data) {
    return `<div class="rescore-context"><div><h2>${escape(data.session.title)}</h2>
      <p>${escape(data.paper.title)} · 冻结 V${data.paper.version} · ${data.cohort.manual+data.cohort.deadline} 份已交卷</p>
      <label class="field">复核场次<select data-rescore-field="session">${state.sessions.map(row=>option(row.id,row.title,row.id===data.session.id)).join("")}</select></label>
      <div class="rescore-context-actions"><button class="button quiet" type="button" data-view="diagnostics" data-exam-id="${escape(data.session.id)}" data-exam-slot="${state.slot}">返回质量诊断</button>
      <button class="button quiet" type="button" data-rescore="archive">跳到复核档案</button></div></div>
      <figure><img src="/static/assets/quality-diagnostics.webp" width="900" height="600" alt="" decoding="async"></figure></div>`;
  }

  function itemSetup() {
    const item=currentItem();
    if(!item) return `<section class="rescore-empty"><h2>这份试卷没有客观题</h2><p>简答题请进入场次批阅。</p>
      <button class="button primary" type="button" data-view="practice" data-paper-id="${state.catalog.paper.id}" data-paper-version="${state.catalog.paper.version}" data-session-id="${state.catalog.session.id}">打开本场批阅</button></section>`;
    const canSetKey=state.rule!=="full_credit";
    return `<section class="rescore-setup" aria-labelledby="rescore-setup-title"><header><h2 id="rescore-setup-title">题号与计分口径</h2><span>卷面 V${state.catalog.paper.version}</span></header>
      <label class="field">选择冻结客观题<select data-rescore-field="item">${state.catalog.items.map(row=>option(row.slot,`第 ${row.slot} 题 · ${types[row.type]} · ${row.points} 分`,row.slot===state.slot)).join("")}</select></label>
      <div class="rescore-question"><p>第 ${item.slot} 题 · ${types[item.type]} · ${item.points} 分</p><h3>${escape(item.stem)}</h3></div>
      <label class="field">计分口径<select data-rescore-field="policy">${Object.entries(rules).map(([key,value])=>option(key,value[0],key===state.rule)).join("")}</select></label>
      <p id="rescore-rule-desc" class="rescore-muted">${rules[state.rule][1]}</p>
      <fieldset class="rescore-options"><legend>${canSetKey?"选择备选答案":"冻结卷选项"} <small>原答案 ${asKey(item.answer)}</small></legend>
      ${item.options.map((text,i)=>`<label class="${state.answer.includes(i)&&canSetKey?"chosen":""}">
        ${canSetKey?`<input type="${item.type==="multiple"?"checkbox":"radio"}" name="rescore-option" value="${i}"${state.answer.includes(i)?" checked":""}>`:""}
        <span class="rescore-option-letter">${marked(i)}</span><span>${escape(text)}</span>
        ${item.answer.includes(i)?'<small>原答案</small>':""}</label>`).join("")}</fieldset>
      <details class="rescore-source"><summary>${escape(item.source.chapter_title || "教材依据")} · 冻结出处</summary>
      ${item.source.quote?`<blockquote>${escape(item.source.quote)}</blockquote>`:""}
      <div><span>${escape(item.source.locator || "")} · 题库 V${item.source.question_version}</span>
      ${item.source.point_id?`<button class="button quiet" type="button" data-view="evidence" data-evidence-material="${escape(item.source.material_id)}" data-evidence-point="${escape(item.source.point_id)}">定位教材原文</button>`:""}</div></details>
      <div class="rescore-run"><span>试算使用本场已经交卷的真实作答。</span><button type="button" class="button primary" data-rescore="calculate">${state.preview?"重新试算":"试算影响"}</button></div></section>`;
  }

  function comparison(report, isSaved=false) {
    const {impact,rule,item}=report;
    const all=impact.all, released=impact.released, complete=impact.complete;
    const affected=released.raises+released.lowers;
    const denominator=Math.max(all.n,1);
    const scorePeak=Math.max(1,...impact.complete_scores.map(row=>Math.max(row.before,row.after)));
    return `<section class="rescore-impact" aria-labelledby="rescore-impact-title">
      <header><div><h2 id="rescore-impact-title" tabindex="-1">计分影响</h2>
      <p>${isSaved?"已封存的试算":"当前试算"} · 第 ${item.slot} 题 · ${all.n} 份交卷 · ${stamp(report.observed_at)}</p></div>
      <span class="rescore-seal" title="题号、口径与成绩基线的指纹 ${report.seal}">${report.seal.slice(0,8)}</span></header>
      <dl class="rescore-keys"><div><dt>冻结答案</dt><dd>${asKey(item.answer)}</dd><small>${all.baseline_full} 份满分</small></div>
        <div><dt>${escape(rules[rule.policy][0])}</dt><dd>${rule.policy==="accept_alternate"?asKey(item.answer)+" 或 ":""}${asKey(rule.answer)}</dd><small>${all.scenario_full} 份满分</small></div></dl>
      <ul class="rescore-deltas" aria-label="逐人分差人数汇总">
        ${Object.entries(effect).map(([key,label])=>`<li class="${key}"><span>${label}</span>
          <span class="rescore-track" aria-hidden="true"><i data-rescore-fill="${all[key]/denominator}"></i></span><strong>${all[key]} 人</strong></li>`).join("")}
      </ul>
      <div class="rescore-release">${affected?`<strong>原成绩已发布的 ${affected} 人会有分差</strong>`:"<strong>原已发布人群无分差</strong>"}<span>
        已发布 ${released.n} 份 · 加分 ${released.raises} · 减分 ${released.lowers} · 原发布记录保留</span></div>
      <div class="rescore-total"><div><h3>完整评分卷总分</h3><p>${complete.n} 份完整评分 · ${impact.pending.n} 份仍待批阅<span> · 本题空白 ${all.blank} 份</span></p></div>
      <div class="rescore-mean"><span>原平均 <strong>${fixed(complete.mean_before)}</strong></span><span>备选平均 <strong>${fixed(complete.mean_after)}</strong></span></div></div>
      ${impact.complete_scores.length?`<details class="rescore-hist"><summary>查看完整卷的总分分布</summary><div class="rescore-mini-table">
      <table><thead><tr><th scope="col">总分</th><th scope="col">原口径</th><th scope="col">备选口径</th></tr></thead>
      <tbody>${impact.complete_scores.map(row=>`<tr><th scope="row">${row.points} 分</th><td><span>${row.before} 人</span><i aria-hidden="true" data-rescore-fill="${row.before/scorePeak}"></i></td><td><span>${row.after} 人</span><i aria-hidden="true" data-rescore-fill="${row.after/scorePeak}"></i></td></tr>`).join("")}</tbody></table></div></details>`:""}
      </section>`;
  }

  function filedForm() {
    return `<form class="rescore-file" id="rescore-file"><label class="field">发起依据<textarea name="reason" rows="2" maxlength="500" required placeholder="记录这次核对的依据，例如相同概念存在两种准确表述。">${escape(state.reason)}</textarea></label>
      <button class="button primary" type="submit">保存复核单</button></form>`;
  }
  
  function emptyPreview() {
    const item=currentItem();
    const cohort=state.catalog.cohort;
    const selected=state.rule==="full_credit" || state.answer.length>0;
    const optionKey=selected?asKey(state.answer):"待选择";
    return `<section class="rescore-impact rescore-placeholder" aria-labelledby="rescore-ready-title"><header>
      <div><h2 id="rescore-ready-title">计分影响</h2><p>试算后的分差将按实际交卷与已发布成绩分别列出。</p></div></header>
      <dl class="rescore-keys"><div><dt>冻结答案</dt><dd>${asKey(item.answer)}</dd><small>本题 ${item.points} 分</small></div>
      <div><dt>${rules[state.rule][0]}</dt><dd>${state.rule==="accept_alternate" && selected?asKey(item.answer)+" 或 ":""}${optionKey}</dd><small>${selected?"待试算":"请选择备选答案"}</small></div></dl>
      <ul class="rescore-input-basis"><li><span>已交卷</span><strong>${cohort.manual+cohort.deadline} 份</strong></li>
      <li><span>到时收卷</span><strong>${cohort.deadline} 份</strong></li><li><span>缺考</span><strong>${cohort.absent} 人</strong></li></ul></section>`;
  }

  function archive(data) {
    return `<section class="rescore-archive" id="rescore-archive" aria-labelledby="rescore-archive-title"><div><h2 id="rescore-archive-title" tabindex="-1">复核档案</h2><p>按题归档。新版采纳时可接替同题已采纳记录。</p></div>
      ${data.proposals.length?`<div class="rescore-mini-table"><table><thead><tr><th scope="col">题号</th><th scope="col">发起时间</th><th scope="col">记录状态</th><th scope="col">操作</th></tr></thead>
      <tbody>${data.proposals.map(entry=>`<tr><th scope="row">第 ${entry.slot} 题</th><td>${stamp(entry.created)}</td><td>${badge(entry)}</td>
      <td><button type="button" class="button quiet" data-rescore="open" data-id="${entry.id}">查看${recordName(entry)}</button></td></tr>`).join("")}</tbody></table></div>`:
        '<p class="rescore-empty-line">还没有复核单。完成试算后可以在这里归档。</p>'}</section>`;
  }

  function audit(entry) {
    const from=entry.active && entry.active.id!==entry.id ? entry.active : null;
    const pending=entry.status==="pending";
    const ledger=entry.status==="adopted" && entry.current_seal;
    const reason=entry.current_seal?"":"当前场次的评分或发布状态已变化。保留封存结果，重新试算可生成新的复核单。";
    return `<section class="rescore-audit" aria-labelledby="rescore-audit-title">
      <div class="rescore-audit-head"><div><h2 id="rescore-audit-title" tabindex="-1">${recordName(entry)}</h2>
      <p>第 ${entry.slot} 题 · 修订 ${entry.revision} · ${stamp(entry.created)}</p></div>${badge(entry)}</div>
      ${reason?`<p class="rescore-stale" role="status">${reason}</p>`:""}
      <div class="rescore-origin-note"><h3>发起依据</h3><p>${escape(entry.reason)}</p></div>
      ${pending?`<form id="rescore-decision">
        <label class="field">决定理由<textarea name="note" rows="2" required maxlength="500" placeholder="说明为什么采纳或不采纳该备选口径。">${escape(state.note)}</textarea></label>
        ${from?`<label class="rescore-replace"><input type="checkbox" name="replace">确认接替同题校正 V${from.edition}</label>`:""}
        <div class="rescore-decision-actions"><button class="button quiet" name="decision" value="decline" type="submit">不采纳</button>
        <button class="button primary" name="decision" value="adopt" type="submit"${entry.current_seal?"":" disabled"}>确认采纳备选口径</button></div>
        <p class="rescore-muted">采纳生成独立的教师校正记录。考生端继续查看原发布成绩。</p></form>`:""}
      <h3>处理留痕</h3><ol class="rescore-events">${entry.events.map(event=>`<li><span><strong>${events[event.action]}</strong><time datetime="${event.created}">${stamp(event.created)}</time></span>
      <p>${escape(event.note)}</p>${event.related_proposal?`<button type="button" class="button quiet" data-rescore="open" data-id="${event.related_proposal}">查阅关联版本</button>`:""}</li>`).join("")}</ol>
      <div class="rescore-audit-actions"><button class="button quiet" type="button" data-rescore="refresh">刷新档案</button>
      <a class="button quiet" href="${api(link(entry.id)+"/export")}">导出影响 CSV</a>
      ${entry.report.impact.all.n>=5?`<a class="button quiet" href="${api(link(entry.id)+"/agent-summary")}">下载智能体摘要</a>`:""}
      ${ledger?'<button type="button" class="button primary" data-rescore="ledger" aria-describedby="rescore-ledger-scope">下载逐席核对单</button>':""}</div>
      ${ledger?'<p class="rescore-muted" id="rescore-ledger-scope">逐席核对单含考生代号，仅供教师本地核对。</p>':""}</section>`;
  }

  function paint() {
    const data=state.catalog;
    if(!data) {
      root.innerHTML='<section class="rescore-empty"><h2>暂无已关场测验</h2><p>关场后可从质量诊断选择客观题开始复核。</p><button type="button" class="button quiet" data-view="exams">考试场次</button></section>';
      return;
    }
    updateViewContext("rescoring",{id:data.paper.id,version:data.paper.version,examId:data.session.id,slot:state.slot},{["paper:"+data.paper.id]:data.paper.title,["exam:"+data.session.id]:data.session.title});
    let work;
    if(state.record) work=`<div class="rescore-backbar"><button type="button" class="button quiet" data-rescore="new">对本题再试算</button><span>档案中的分差按当时冻结的交卷与评分计算。</span></div><div class="rescore-spread saved">${comparison(state.record.report,true)}${audit(state.record)}</div>`;
    else if(!currentItem()) work=itemSetup();
    else work=`<div class="rescore-spread">${itemSetup()}<div class="rescore-preview">${state.preview?comparison(state.preview)+filedForm():emptyPreview()}</div></div>`;
    root.innerHTML=header(data)+work+archive(data);
    for(const row of root.querySelectorAll("[data-rescore-fill]")) row.style.setProperty("--rescore-fill",Number(row.dataset.rescoreFill));
  }

  function setup(slot) {
    state.slot=state.catalog.items.some(item=>item.slot===slot)?slot:state.catalog.items[0]?.slot || 0;
    Object.assign(state,{rule:"replace",answer:[],preview:null,record:null,reason:"",note:"",requestId:"",fileSignature:""});
  }

  async function enter(selection={}) {
    const sequence=++state.sequence;
    const sessions=(await request("/api/exam-sessions")).items.filter(item=>item.phase==="closed");
    if(sequence!==state.sequence) return;
    state.sessions=sessions;
    const chosen=sessions.find(row=>row.id===(selection.examId || state.catalog?.session.id)) || (!selection.examId && sessions[0]);
    if(selection.examId && !chosen) throw new Error("找不到指定的已关场测验。");
    if(!chosen) {
      state.catalog=null;
      paint();
      return;
    }
    const data=await request("/api/exam-sessions/"+encodeURIComponent(chosen.id)+"/rescoring");
    if(sequence!==state.sequence) return;
    if(selection.slot && !data.items.some(item=>item.slot===selection.slot)) throw new Error("这个题号不属于该场次可复核的客观题。");
    const different=state.catalog?.session.id!==chosen.id || (selection.slot && selection.slot!==state.slot);
    state.catalog=data;
    if(different) setup(selection.slot);
    paint();
  }

  async function lock(action,focus) {
    if(state.busy) return;
    state.busy=true;
    root.inert=true;
    root.setAttribute("aria-busy","true");
    let ok=false;
    try {await action();ok=true;}
    catch(error) {notice(error.message,true);}
    finally {
      state.busy=false;
      root.inert=false;
      root.removeAttribute("aria-busy");
      if(ok && focus) root.querySelector(focus)?.focus({preventScroll:true});
    }
  }

  async function openRecord(key) {
    const data=await request(api(link(key)));
    state.record=data;
    state.slot=data.slot;
    state.note="";
    paint();
  }

  async function refreshCabinet() {
    state.catalog=await request(api(""));
  }

  const proposalRule = () => ({slot:state.slot,policy:state.rule,answer:state.rule==="full_credit"?[]:[...state.answer].sort((a,b)=>a-b)});

  root.addEventListener("change",event=>{
    const target=event.target;
    const {rescoreField:field}=target.dataset;
    if(field==="session") lock(()=>enter({examId:target.value}),'[data-rescore-field="session"]');
    if(field==="item") {
      setup(Number(target.value));
      paint();
      root.querySelector('[data-rescore-field="item"]')?.focus({preventScroll:true});
    }
    if(field==="policy") {
      Object.assign(state,{rule:target.value,preview:null,answer:[]});
      paint();
      root.querySelector('[data-rescore-field="policy"]')?.focus({preventScroll:true});
    }
    if(target.name==="rescore-option") {
      state.answer=Array.from(root.querySelectorAll('[name="rescore-option"]:checked'),input=>Number(input.value));
      for(const input of root.querySelectorAll('[name="rescore-option"]')) input.closest("label").classList.toggle("chosen",input.checked);
      if(state.preview) {
        state.preview=null;
        paint();
        root.querySelector(`[name="rescore-option"][value="${target.value}"]`)?.focus({preventScroll:true});
      } else root.querySelector(".rescore-preview").innerHTML=emptyPreview();
      const choice=root.querySelector(`[name="rescore-option"][value="${target.value}"]`)?.closest("label");
      if(choice) {
        choice.classList.remove("rescore-ripple");
        requestAnimationFrame(()=>{ if(choice.isConnected) choice.classList.add("rescore-ripple"); });
      }
    }
  });

  root.addEventListener("input",event=>{
    if(event.target.name==="reason") state.reason=event.target.value;
    if(event.target.name==="note") state.note=event.target.value;
  });

  root.addEventListener("click",event=>{
    const button=event.target.closest("button[data-rescore]");
    if(!button || state.busy) return;
    const {rescore:action,id}=button.dataset;
    if(action==="archive") {
      const heading=root.querySelector("#rescore-archive-title");
      heading?.scrollIntoView({block:"start"});
      heading?.focus({preventScroll:true});
    }
    if(action==="new") {
      setup(state.slot);
      paint();
      root.querySelector('[data-rescore-field="item"]')?.focus({preventScroll:true});
    }
    if(action==="calculate") lock(async ()=>{
      state.preview=await send("/preview",proposalRule());
      paint();
    },"#rescore-impact-title");
    if(action==="open" || action==="refresh") lock(async ()=>{
      await refreshCabinet();
      await openRecord(id || state.record.id);
      root.querySelector("#rescore-audit-title")?.scrollIntoView({block:"nearest"});
    },"#rescore-audit-title");
    if(action==="ledger") lock(async ()=>{
      const key=state.record.id;
      let report;
      try {report=await request(api(link(key)+"/seat-ledger"),{binary:true});}
      catch(error) {
        if(error.status===409) await openRecord(key);
        throw error;
      }
      const url=URL.createObjectURL(report);
      const download=document.createElement("a");
      download.href=url;
      download.download="教师逐席核对单.csv";
      download.click();
      setTimeout(()=>URL.revokeObjectURL(url),1500);
    },'[data-rescore="ledger"]');
  });

  root.addEventListener("submit",event=>{
    const form=event.target;
    if(form.id!=="rescore-file" && form.id!=="rescore-decision") return;
    event.preventDefault();
    const fields=new FormData(form);
    if(form.id==="rescore-file") lock(async ()=>{
      const payload={...proposalRule(),seal:state.preview.seal,reason:fields.get("reason")};
      const signature=JSON.stringify(payload);
      if(state.fileSignature!==signature) {
        state.fileSignature=signature;
        state.requestId=globalThis.crypto?.randomUUID?.() || `rescore-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      }
      const data=await send("/proposals",{...payload,request_id:state.requestId});
      state.record=data;
      await refreshCabinet();
      paint();
      notice("复核单已保存。");
    },"#rescore-audit-title");
    if(form.id==="rescore-decision") lock(async ()=>{
      const decision=event.submitter?.value;
      const entry=state.record;
      const replaces=entry.active && entry.active.id!==entry.id ? entry.active.id : null;
      if(decision==="adopt" && replaces && !fields.get("replace")) throw new Error("请先确认接替现有校正版本。");
      const data=await send(link(entry.id)+"/decision",{revision:entry.revision,decision,note:fields.get("note"),replaces});
      state.record=data;
      await refreshCabinet();
      paint();
      notice(decision==="adopt"?"已生成独立校正记录。":"已记录未采纳决定。");
    },"#rescore-audit-title");
  });
  return {enter};
}
