"use strict";

function createQualityWorkspace({request, notice, escape, types}) {
  const root = document.getElementById("quality-workspace");
  const state = {sessions:[],session:"",snapshot:"",report:null,item:"",order:"priority",sequence:0,busy:false};
  const path = (session,snapshot) => "/api/exam-sessions/"+encodeURIComponent(session)+"/quality"+
    (snapshot?"/snapshots/"+encodeURIComponent(snapshot):"");
  const date = stamp => new Intl.DateTimeFormat("zh-CN",{dateStyle:"medium",timeStyle:"short"}).format(new Date(stamp));
  const pct = value => value===null?"—":new Intl.NumberFormat("zh-CN",{style:"percent",maximumFractionDigits:1}).format(value);
  const number = (value,digits=2) => value===null?"—":Number(value).toFixed(digits);
  const reasons = {small_n:"样本尚少",too_few_items:"题量不足",no_item_variance:"题分无变异",
    no_rest_variance:"其余题总分无变异",no_total_variance:"总分无变异",partial_credit:"简答允许部分得分"};
  const opt = (value,label,selected) => `<option value="${escape(value)}"${selected?" selected":""}>${escape(label)}</option>`;
  const pill = flag => `<span class="quality-flag ${flag.code}">${escape(flag.title)}</span>`;
  const severity = item => item.flags[0]?.priority || 100;
  const selectAttribute = (item,source) => `type="button" data-quality="${source}" data-id="${item.id}" aria-pressed="${item.id===state.item}"`;
  const goToExams = id => `<button class="button quiet" type="button" data-view="exams"${id?` data-exam-id="${escape(id)}"`:""}>查看场次</button>`;

  function frame(data) {
    const snapshot = data.snapshot;
    const endpoint = path(state.session,state.snapshot);
    const alpha = data.alpha;
    const {partial,roster,deadline,absent} = data.cohort;
    const alphaReason = alpha.value===null?` · ${reasons[alpha.reason]}`:"";
    return `<section class="quality-context" aria-labelledby="quality-cohort">
      <div class="quality-context-main">
        <div class="quality-cohort-head"><div><p class="quality-eyebrow">场次与冻结卷</p><h2 id="quality-cohort">${escape(data.session.title)}</h2>
        <p>${escape(data.paper.title)} · V${data.paper.version} · ${data.paper.question_count} 题 · 满分 ${data.paper.total_points} 分</p></div>
        <span class="quality-mode ${snapshot?"frozen":""}">${snapshot?"已存快照":"当前统计"}</span></div>
        <div class="quality-controls">
          <label class="field">场次<select data-quality-filter="session">${state.sessions.map(row=>opt(row.id,row.title,state.session===row.id)).join("")}</select></label>
          <label class="field">统计记录<select data-quality-filter="snapshot">${opt("","当前统计",!state.snapshot)}
          ${data.snapshots.map(row=>opt(row.id,"快照 · "+date(row.created)+" · "+row.digest.slice(0,6),row.id===state.snapshot)).join("")}</select></label>
          <div class="quality-header-actions">
            ${snapshot?"":'<button class="button quiet" type="button" data-quality="refresh">刷新</button><button class="button primary" type="button" data-quality="freeze">保存快照</button>'}
            <a class="button quiet" href="${endpoint}/export">导出汇总 CSV</a>
            ${data.finished_n>=10?`<a class="button quiet" href="${endpoint}/agent-summary" title="只包含题号、样本量和统计值">下载智能体摘要</a>`:""}
          </div>
        </div>
      </div>
      <figure class="quality-photo"><img src="/static/assets/quality-diagnostics.webp" width="900" height="600" alt="" decoding="async"></figure>
    </section>
    <dl class="quality-metrics">
      <div><dt>已交卷 / 名册</dt><dd>${data.finished_n}<span> / ${roster}</span></dd><small>到时收卷 ${deadline} · 缺考 ${absent}</small></div>
      <div><dt>完整评分</dt><dd>${data.complete_n}<span> 份</span></dd><small>待批简答的卷 ${partial} 份</small></div>
      <div><dt>全卷内部一致性 <i>α</i></dt><dd>${number(alpha.value,3)}</dd><small>${alpha.n} 份完整卷${alphaReason}</small></div>
      <div><dt>${snapshot?"快照采样时间":"统计采样时间"}</dt><dd class="quality-datetime">${date(data.observed_at)}</dd><small>口径 ${escape(data.method)} · ${escape(data.digest.slice(0,8))}</small></div>
    </dl>`;
  }

  function plot(data) {
    const plotted = data.items.filter(item=>item.score_rate!==null && item.item_rest.value!==null);
    const groups = [];
    for (const item of plotted) {
      const coordinate=[item.score_rate,item.item_rest.value];
      // Group marks whose hit targets would otherwise overlap on a narrow chart.
      const group=groups.find(({anchor})=>Math.hypot((anchor[0]-coordinate[0])*.94,(anchor[1]-coordinate[1])*.28)<.078);
      if(group) group.items.push(item);
      else groups.push({anchor:coordinate,items:[item]});
    }
    return `<section class="quality-plot-panel" aria-labelledby="quality-plot-title">
      <div class="quality-panel-head"><div><h2 id="quality-plot-title">题目表现分布</h2><p>横轴为平均得分率，纵轴为与其余题总分的相关系数。</p></div>
      <span>${plotted.length}/${data.items.length} 题可绘制</span></div>
      ${plotted.length?`<div class="quality-chart" aria-label="散点图，全部读数见下方逐题表">
        <div class="quality-axis-y" aria-hidden="true"><span>+1</span><span>+0.5</span><span>0</span><span>−0.5</span><span>−1</span></div>
        <div class="quality-plot-field">
          <div class="quality-chart-guides" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></div>
          ${groups.map(({items})=>{
            const coordinate=items.reduce(([x,y],item)=>[x+item.score_rate/items.length,y+item.item_rest.value/items.length],[0,0]);
            const active=items.some(item=>item.id===state.item);
            const mark=items.some(item=>item.flags.length);
            const list=items.map(item=>item.id);
            const text=list.length===1?list[0]:"×"+list.length;
            const title=list.length===1?`第 ${text} 题 · 得分率 ${pct(coordinate[0])} · 相关 ${number(coordinate[1])}`:
              `第 ${list.join("、")} 题 · 点位相近，点击依次查看`;
            return `<button type="button" class="quality-point${mark?" flagged":""}" data-quality="plot" data-ids="${list.join(",")}"
            data-x="${coordinate[0]}" data-y="${coordinate[1]}" aria-pressed="${active}" aria-label="${escape(title)}" title="${escape(title)}">${text}</button>`;
          }).join("")}
        </div>
        <div class="quality-axis-x" aria-hidden="true"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div>
      </div><p class="quality-plot-caption">圆点为题号，橘边标记复核提示。× 为重叠处的题数，可以连续点击查看，精确数值见下表。</p>`:
      `<div class="quality-plot-empty"><strong>暂时没有可绘制题目</strong><p>作图需要有效的题目–其余总分相关，至少 ${data.limits.item_rest} 份完整评分卷，并且两组分数都有差异。</p></div>`}
    </section>`;
  }

  function triage(data) {
    const flagged = data.items.filter(item=>item.flags.length).sort((a,b)=>severity(a)-severity(b)||Number(a.id)-Number(b.id));
    return `<aside class="quality-review" aria-labelledby="quality-review-title">
      <header><p class="quality-eyebrow">教研复核</p><h2 id="quality-review-title">优先查看</h2><p>${flagged.length} 题出现复核提示</p></header>
      ${flagged.length?`<ol>${flagged.slice(0,4).map(item=>`<li><button ${selectAttribute(item,"inspect")}>
        <span class="quality-index">${item.id.padStart(2,"0")}</span><span>${pill(item.flags[0])}<strong>${escape(item.stem)}</strong>
        <small>${escape(item.flags[0].action)}</small></span><span aria-hidden="true">↘</span></button></li>`).join("")}</ol>
        ${flagged.length>4?`<p class="quality-more">其余 ${flagged.length-4} 题可在逐题表中按复核优先级查看。</p>`:""}`:
      '<p class="quality-no-flags">当前样本未触发复核提示。先查看下表的评分样本和抑制原因。</p>'}
    </aside>`;
  }

  function table(data) {
    const rows=[...data.items];
    if(state.order==="priority") rows.sort((a,b)=>severity(a)-severity(b)||Number(a.id)-Number(b.id));
    if(state.order==="score") rows.sort((a,b)=>(a.score_rate??2)-(b.score_rate??2)||Number(a.id)-Number(b.id));
    return `<section class="quality-table-panel" aria-labelledby="quality-table-title">
      <div class="quality-panel-head"><div><h2 id="quality-table-title">逐题测量</h2><p>得分率以已评分份数为分母。短答待评分与已经记零的空白作答分别计数。</p></div>
      <label class="field">排序<select data-quality-filter="order">${opt("priority","复核优先",state.order==="priority")}
      ${opt("exam","卷面题号",state.order==="exam")}${opt("score","得分率从低到高",state.order==="score")}</select></label></div>
      <div class="quality-scroll" tabindex="0" role="region" aria-label="逐题数据表，可横向滚动">
        <table><thead><tr><th scope="col">题目</th><th scope="col">平均得分率</th><th scope="col">满分 95% 区间</th><th scope="col">题目–其余总分</th><th scope="col">空白 / 待评分</th><th scope="col">复核提示</th></tr></thead>
        <tbody>${rows.map(item=>{
          const full=item.full_credit, rest=item.item_rest;
          const interval=full.interval?`${pct(full.interval.lower)}–${pct(full.interval.upper)}`:reasons[full.reason];
          return `<tr class="${item.id===state.item?"selected":""}">
            <th scope="row"><button ${selectAttribute(item,"inspect")}>第 ${item.id} 题 <small>${types[item.type]} · ${item.points} 分</small></button></th>
            <td><strong>${pct(item.score_rate)}</strong><small>${item.mean_score===null?"":number(item.mean_score)+" / "+item.points+" 分 · "}${item.n_graded} 份已评分</small></td>
            <td>${interval}<small>${full.successes===null?"":`满分 ${full.successes} / `}${full.n} 份已评分</small></td>
            <td>${rest.reason?reasons[rest.reason]:number(rest.value)}<small>${rest.n} 份完整评分</small></td>
            <td>${item.n_blank} / ${item.n_pending}<small>${item.n_answered} 份已作答</small></td>
            <td>${item.flags.length?pill(item.flags[0]):"—"}${item.flags.length>1?`<small>另有 ${item.flags.length-1} 条</small>`:""}</td>
          </tr>`;
        }).join("")}</tbody></table></div></section>`;
  }

  function itemDetail(data) {
    const item=data.items.find(row=>row.id===state.item);
    if(!item) return "";
    const {source}=item;
    const options=item.options.map(option=>`<li class="${option.key?"key":""}"><span class="quality-option-label">${option.label}</span>
      <div><strong>${escape(option.text)}</strong>${option.key?'<small>答案键</small>':""}
      <div class="quality-option-track" aria-hidden="true"><i data-bar="${option.rate??0}"></i></div></div>
      <span class="quality-option-value">${option.selected===null?"样本尚少":`${option.selected} / ${option.n} · ${pct(option.rate)}`}</span></li>`).join("");
    return `<article class="quality-inspector" aria-labelledby="quality-item-title">
      <header><p class="quality-eyebrow">第 ${item.id} 题 · ${types[item.type]} · ${item.points} 分 · ${escape(item.section)}</p>
      <h2 id="quality-item-title" tabindex="-1">${escape(item.stem)}</h2></header>
      <div class="quality-inspector-grid"><section><h3>${options?"选项选择":"简答计分"}</h3>
      ${options?`<p>分母为 ${item.n_answered} 份已选作答。空白 ${item.n_blank} 份。${item.type==="multiple"?"多选的各选项分别计数，比率可合计超过 100%。":""}</p><ul class="quality-options">${options}</ul>`:
        `<p>已评分 ${item.n_graded} 份 · 待批 ${item.n_pending} 份 · 空白 ${item.n_blank} 份。允许部分得分，采用原始分与得分率呈现结果。</p>`}
      ${item.flags.length?`<h3>复核依据</h3><ul class="quality-flag-details">${item.flags.map(flag=>`<li>${pill(flag)} <span>${escape(flag.action)}${flag.code==="distractor"?" 涉及选项 "+escape(flag.detail.options.join("、"))+"。":""}</span></li>`).join("")}</ul>`:""}</section>
      <aside class="quality-source"><h3>冻结题目依据</h3><p>${escape(source.chapter_title || "教材")}${source.locator?" · "+escape(source.locator):""} · 题库 V${source.question_version}</p>
      ${source.quote?`<blockquote>${escape(source.quote)}</blockquote>`:""}
      <div><button class="button quiet" type="button" data-view="assessments" data-paper-id="${escape(data.paper.id)}" data-paper-version="${data.paper.version}" data-teacher-edition="true">打开冻结教师卷</button>
      ${source.point_id?`<button class="button quiet" type="button" data-view="evidence" data-evidence-material="${escape(source.material_id)}" data-evidence-point="${escape(source.point_id)}">定位教材原文</button>`:""}</div></aside></div>
      ${item.type!=="brief"?`<div class="quality-rescore-actions"><button type="button" class="button primary" data-view="rescoring" data-exam-id="${escape(data.session.id)}" data-exam-slot="${item.id}">试算本题计分修订</button></div>`:""}
    </article>`;
  }

  function methods(data) {
    const limits=data.limits;
    return `<details class="quality-methods"><summary>统计口径、抑制条件与使用范围</summary>
      <ul><li>平均得分使用单题已评分记录，至少 ${limits.descriptive} 份。客观题的满分比例包含记零的空白作答，Wilson 95% 区间从 ${limits.wilson} 份起计算。</li>
      <li>题目–其余总分是单题得分与同一份卷其余题原始分之和的 Pearson 相关，使用完成所有评分的卷，至少 ${limits.item_rest} 份。</li>
      <li>原始 Cronbach α 同样使用完整评分卷，至少 ${limits.alpha} 份和 ${limits.alpha_items} 道题。总分无变异时不计算。负值原样显示。</li>
      <li>复核提示为课堂启发。请结合题干、教材证据、教学目标和计分方式作判断。当前统计会随复评变化，快照保存生成时的汇总值。</li></ul></details>`;
  }

  function position() {
    for(const point of root.querySelectorAll(".quality-point")) {
      point.style.setProperty("--point-x",(Number(point.dataset.x)*100)+"%");
      point.style.setProperty("--point-y",((1-Number(point.dataset.y))*50)+"%");
    }
    for(const bar of root.querySelectorAll("[data-bar]")) bar.style.setProperty("--bar-fill",Number(bar.dataset.bar));
  }

  function paint() {
    const data=state.report;
    if(!data) {
      root.innerHTML=`<section class="quality-blank"><h2>暂无已关场测验</h2><p>关场后即可核对这一版试卷的题目表现。</p>${goToExams("")}</section>`;
      return;
    }
    updateViewContext("diagnostics",{id:data.paper.id,version:data.paper.version,examId:data.session.id,slot:state.item},{["paper:"+data.paper.id]:data.paper.title,["exam:"+data.session.id]:data.session.title});
    root.innerHTML=frame(data)+`<div class="quality-analysis-grid">${plot(data)}${triage(data)}</div>`+table(data)+itemDetail(data)+methods(data);
    const back=document.querySelector(".quality-heading button[data-view='exams']");
    if(back) back.dataset.examId=state.session;
    position();
  }

  function accept(data,session,snapshot) {
    Object.assign(state,{report:data,session,snapshot});
    if(!data.items.some(row=>row.id===state.item)) {
      const primary=[...data.items].sort((a,b)=>severity(a)-severity(b)||Number(a.id)-Number(b.id))[0];
      state.item=primary?.id || "";
    }
    paint();
  }

  async function enter(preferred,preferredSlot) {
    const sequence=++state.sequence;
    const sessions=(await request("/api/exam-sessions")).items.filter(item=>item.phase==="closed");
    if(sequence!==state.sequence) return;
    state.sessions=sessions;
    const target=sessions.find(item=>item.id===(preferred||state.session)) || (!preferred && sessions[0]);
    if(preferred && !target) throw new Error("找不到指定的已关场测验。");
    if(!target) {
      state.report=null;
      paint();
      return;
    }
    const snapshot=target.id===state.session?state.snapshot:"";
    const data=await request(path(target.id,snapshot));
    if(sequence!==state.sequence) return;
    if(preferredSlot && !data.items.some(item=>Number(item.id)===preferredSlot)) throw new Error("该场次没有这个题号。");
    if(preferredSlot) state.item=String(preferredSlot);
    else if(target.id!==state.session) state.item="";
    accept(data,target.id,snapshot);
  }

  async function lock(action,focus) {
    if(state.busy) return;
    state.busy=true;
    root.inert=true;
    root.setAttribute("aria-busy","true");
    try {await action();}
    catch(error) {notice(error.message,true);}
    finally {
      state.busy=false;
      root.inert=false;
      root.removeAttribute("aria-busy");
      if(focus) root.querySelector(focus)?.focus({preventScroll:true});
    }
  }

  async function open(session,snapshot) {
    const changed=session!==state.session;
    const data=await request(path(session,snapshot));
    if(changed) state.item="";
    accept(data,session,snapshot);
  }

  root.addEventListener("change",event=>{
    const element=event.target;
    const field=element.dataset.qualityFilter;
    if(!field) return;
    const selector=`[data-quality-filter="${field}"]`;
    if(field==="session") lock(()=>open(element.value,""),selector);
    if(field==="snapshot") lock(()=>open(state.session,element.value),selector);
    if(field==="order") {
      state.order=element.value;
      paint();
      root.querySelector(selector)?.focus({preventScroll:true});
    }
  });

  root.addEventListener("click",event=>{
    const button=event.target.closest("button[data-quality]");
    if(!button || state.busy) return;
    const {quality:action,id,ids}=button.dataset;
    if(action==="plot" || action==="inspect") {
      const group=ids?.split(",") || [];
      state.item=id || group[(group.indexOf(state.item)+1)%group.length];
      paint();
      if(action==="inspect") {
        const focus=root.querySelector("#quality-item-title");
        focus?.scrollIntoView({block:"nearest"});
        focus?.focus({preventScroll:true});
      } else root.querySelector(`[data-ids="${ids}"]`)?.focus({preventScroll:true});
      return;
    }
    if(action==="refresh") lock(()=>open(state.session,""),'[data-quality="refresh"]');
    if(action==="freeze") lock(async ()=>{
      const saved=await request(path(state.session,"")+"/snapshots",{method:"POST",data:{digest:state.report.digest}});
      accept(saved,state.session,saved.snapshot.id);
      notice("已保存当前诊断快照。");
    },'[data-quality-filter="snapshot"]');
  });
  return {enter};
}
