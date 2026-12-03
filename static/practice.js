"use strict";

function createPracticeWorkspace({request, notice, escape, types}) {
  const root = document.getElementById("practice-workspace");
  const state = {papers:[], versions:[], id:"", version:0, report:null, detail:null, item:"", token:"", mode:"queue",
    filter:"all", metricId:"", metricOrder:"exam", busy:false, sequence:0, sessionId:"", origin:""};
  const states = {draft:"正在作答", submitted:"待批阅", ready:"成绩已齐", released:"已发布"};
  const events = {created:"创建作答", invited:"安排考试", started:"开始计时作答", deadline:"到时收卷", submitted:"考生交卷",
    mark:"保存批阅", release:"发布成绩", reopen:"撤回成绩", rotate:"更换作答链接"};
  const marks = {blank:"未作答", auto:"自动计分", teacher:"人工批阅"};
  const post = (path, data) => request(path, {method:"POST", data});
  const attemptPath = id => "/api/practice/attempts/" + encodeURIComponent(id);
  const badge = item => item.state === "submitted" && !item.result.pending ? "ready" : item.state;
  const choiceLetter = i => String.fromCharCode(65 + i);
  const stamp = value => value ? new Intl.DateTimeFormat("zh-CN",{dateStyle:"medium",timeStyle:"short"}).format(new Date(value)) : "";
  const opt = (value, text, selected) => `<option value="${escape(value)}"${selected ? " selected" : ""}>${escape(text)}</option>`;
  const label = (caption, value, tone) => `<div class="practice-stat ${tone}"><dt>${caption}</dt><dd>${value}</dd></div>`;
  const chosen = () => state.detail?.items.find(item => item.id === state.item);
  const focus = selector => root.querySelector(selector)?.focus({preventScroll:true});
  const linked = credential => (state.origin || location.origin) + "/practice#" + credential;
  const tag = row => `<span class="practice-tag practice-${badge(row)}">${states[badge(row)]}</span>`;
  const error = problem => notice(problem.message, true);

  function renderLink() {
    const box = root.querySelector("#practice-link-slot");
    if (!box) return;
    box.innerHTML = state.token ? `<div class="practice-link">
      <label class="field">本地作答链接<input id="practice-link-value" type="password" readonly value="${escape(linked(state.token))}"></label>
      <div class="practice-actions"><a class="button primary" target="_blank" rel="noopener noreferrer" href="${escape(linked(state.token))}">打开考生界面</a>
      <button type="button" data-practice="copy" class="button quiet">复制链接</button><button type="button" data-practice="reveal" class="button quiet" aria-pressed="false">显示链接</button></div>
      <p class="muted">链接仅对应一条作答，仍可用来查看成绩。关闭后如需恢复链接，可在作答详情更换。</p></div>` : "";
  }

  function paint() {
    if (!state.report) {
      root.innerHTML = '<div class="practice-empty practice-no-paper"><img src="/static/assets/practice-daylight.webp" width="880" height="586" alt=""><div><h2>还没有冻结试卷</h2><p>从题库完成组卷并冻结版本后，就可以在这里发起练习。</p><button type="button" data-view="assessments" class="button primary">打开蓝图与组卷</button></div></div>';
      return;
    }
    const {paper,counts,session} = state.report;
    updateViewContext("practice",{id:paper.id,version:paper.version,sessionId:state.sessionId},{["paper:"+paper.id]:paper.title});
    root.innerHTML = `<div class="practice-controls">
      <div class="practice-brief">
        <div class="practice-paper"><h2>${escape(paper.title)}</h2><p class="muted">V${paper.version} · ${paper.question_count} 题 · 满分 ${paper.total_points} 分 · 建议 ${paper.duration} 分钟</p></div>
        ${session ? `<p class="practice-surface">当前场次 · <strong>${escape(session.title)}</strong> <button type="button" class="button quiet" data-view="exams" data-exam-id="${escape(state.sessionId)}">返回场次档案</button></p>` : `<div class="practice-selects">
          <label class="field">试卷<select id="practice-paper">${state.papers.map(item => opt(item.id,item.title,state.id === item.id)).join("")}</select></label>
          <label class="field">冻结版本<select id="practice-version">${state.versions.map(item => opt(item.version,"V" + item.version,state.version === item.version)).join("")}</select></label>
        </div>`}
        <dl class="practice-summary" aria-label="当前试卷作答概况">
          ${label("正在作答",counts.draft,"ink")}${label("已交卷",counts.submitted+counts.released,"lilac")}${label("待批简答",counts.waiting,"amber")}${label("成绩已发布",counts.released,"coral")}
        </dl>
      </div>
      <img class="practice-photo" src="/static/assets/practice-daylight.webp" width="880" height="586" alt="" decoding="async">
    </div>
    <div class="practice-toolbar">
      <div role="group" aria-label="作答工作区">
        <button type="button" class="button quiet" data-practice="queue" aria-pressed="${state.mode === "queue"}">作答队列</button>
        <button type="button" class="button quiet" data-practice="metrics" aria-pressed="${state.mode === "metrics"}">题目诊断</button>
      </div>
      <button type="button" data-practice="refresh" class="button quiet">刷新记录</button>
    </div>
    <div id="practice-content"></div>`;
    if (state.mode === "queue") paintQueue();
    else paintMetrics();
  }

  function paintQueue() {
    const content = root.querySelector("#practice-content");
    const queue = state.report.attempts.filter(row => state.filter === "all" || state.filter === badge(row));
    content.innerHTML = `<div class="practice-workgrid">
      <aside class="work-panel practice-sidebar" aria-label="发起与选择作答">
        ${state.sessionId ? '<h2>本场批阅</h2><p class="muted">下方只列出这一场的已开答记录，成绩请回到场次档案发布。</p>' : `<form id="practice-create">
          <h2>发起练习</h2><p class="muted">为本试卷创建一条独立作答，建议使用匿名代号。</p>
          <label class="field">考生代号<input name="alias" maxlength="32" placeholder="例如 A-01" required></label>
          <button class="button primary" type="submit">生成作答链接</button>
        </form>`}
        <div id="practice-link-slot" aria-live="polite"></div>
        <div class="practice-queue-head"><h3>作答队列</h3><label class="field"><span class="practice-sr">作答状态</span><select id="practice-filter">
           ${opt("all","全部状态",state.filter === "all")}${Object.entries(states).map(([key,val]) => opt(key,val,state.filter === key)).join("")}
        </select></label></div>
        <div class="practice-queue">${queue.length ? queue.map(row => `<button type="button" data-practice="attempt" data-id="${row.id}" aria-pressed="${state.detail?.id === row.id}"><span><strong>${escape(row.alias)}</strong><small>${row.answered} / ${state.report.paper.question_count} 题作答${row.result?.pending ? " · " + row.result.pending + " 题待批" : ""}</small></span>${tag(row)}</button>`).join("") : '<p class="empty">这一状态下暂无作答。</p>'}</div>
      </aside>
      <section id="practice-inspector" aria-label="作答批阅"></section>
    </div>`;
    renderLink();
    paintDetail();
  }

  function shownAnswer(item, value) {
    if (!value || (Array.isArray(value) && !value.length)) return "未作答";
    return Array.isArray(value) ? value.map(i => `${choiceLetter(i)}. ${item.options[i]}`).join("\n") : value;
  }

  function paintDetail() {
    const pane = root.querySelector("#practice-inspector");
    const attempt = state.detail;
    if (!attempt) {
      pane.innerHTML = '<div class="work-panel practice-empty"><h2>选择一条作答</h2><p>交卷后可核对客观题计分，给简答题评分和撰写评语。</p></div>';
      return;
    }
    const item = chosen();
    const mark = item && attempt.marks[item.id];
    const response = item && attempt.answers[item.id];
    const showMarkForm = item?.type === "brief" && response && attempt.state === "submitted";
    pane.innerHTML = `<article class="work-panel practice-detail">
      <div class="practice-detail-heading"><div><p class="practice-meta">版本 V${attempt.paper.version}</p><h2 tabindex="-1" id="practice-focus">${escape(attempt.alias)}</h2><p class="muted">${attempt.submitted ? "交卷于 " + stamp(attempt.submitted) : "作答进度 " + attempt.answered + " / " + attempt.paper.question_count}</p></div>${tag(attempt)}</div>
      ${attempt.result ? `<div class="practice-scoreline"><div><strong>${attempt.result.points}</strong> / ${attempt.paper.total_points} 分</div><div>${attempt.result.pending ? `已计分 ${attempt.result.graded} 题 · 待批 ${attempt.result.pending} 题` : "全卷计分完成"}</div><progress aria-label="本卷计分进度" max="${attempt.paper.question_count}" value="${attempt.result.graded}"></progress></div>` : ""}
      ${attempt.state === "draft" ? '<p class="practice-surface">作答保存在本机，交卷后才显示答题与计分信息。</p>' : `
        <div class="practice-item-strip" role="group" aria-label="选择要查看的题目">${attempt.items.map(q => {
          const score = attempt.marks[q.id];
          const tone = !score ? "pending" : score.points === q.points ? "full" : "adjust";
          const status = !score ? "待批" : score.points === q.points ? "满分" : score.points + " 分";
          return `<button type="button" class="practice-slot ${tone}" data-practice="item" data-id="${q.id}" aria-current="${state.item === q.id ? "true" : "false"}" aria-label="第 ${q.id} 题，${types[q.type]}，${status}"><strong>${q.id}</strong><small>${status}</small></button>`;
        }).join("")}</div>
        ${item ? `<div class="practice-item">
          <p class="practice-meta">第 ${item.id} 题 · ${types[item.type]} · ${item.points} 分 · ${escape(item.section)}</p><h3>${escape(item.stem)}</h3>
          <div class="practice-compare">
            <section class="practice-answer"><h4>考生作答</h4><p>${escape(shownAnswer(item,response))}</p></section>
            <section class="practice-reference"><h4>阅卷参考</h4><p>${escape(shownAnswer(item,item.answer))}</p></section>
          </div>
          <details class="practice-provenance"><summary>解析与教材原文</summary><p>${escape(item.explanation)}</p>
            ${item.quote ? `<blockquote>${escape(item.quote)}<small>${escape(item.chapter_title)} · ${escape(item.locator)}${item.question_version ? " · 题库 V" + item.question_version : ""}</small></blockquote>` : ""}</details>
          ${showMarkForm ? `<form id="practice-mark" class="practice-mark" tabindex="-1">
            <label class="field">给分（0 至 ${item.points}）<input name="points" type="number" min="0" max="${item.points}" required value="${mark?.points ?? ""}"></label>
            <label class="field">给考生的评语<textarea name="feedback" maxlength="800" rows="2" placeholder="写出得分依据或下一步改进">${escape(mark?.feedback)}</textarea></label>
            <button type="submit" class="button primary">保存批阅</button>
          </form>` : mark ? `<p class="practice-marked">${marks[mark.method]} · 得 ${mark.points} / ${item.points} 分${mark.feedback ? " · " + escape(mark.feedback) : ""}</p>` : ""}
        </div>` : ""}`}
      <div class="practice-actions practice-detail-actions">
        ${attempt.state === "submitted" && !attempt.exam ? `<button type="button" data-practice="release" class="button primary"${attempt.result.pending ? " disabled" : ""}>向考生发布成绩</button>` : ""}
        ${attempt.state === "released" ? '<button type="button" data-practice="reopen" class="button quiet">撤回并重新批阅</button>' : ""}
        <button type="button" data-practice="rotate" class="button quiet">更换作答链接</button>
      </div>
      <details class="practice-provenance"><summary>操作记录 <span>${attempt.history.length} 条</span></summary>
        <ul>${attempt.history.map(entry => `<li><strong>${events[entry.action]}</strong> <time>${stamp(entry.created)}</time>
          ${entry.action === "mark" ? ` · 第 ${entry.body.item_id} 题 ${entry.body.previous_points === null ? "给 " : entry.body.previous_points + " → "}${entry.body.points} 分` : ""}
          ${entry.body.reason ? " · " + escape(entry.body.reason) : ""}</li>`).join("")}</ul>
      </details>
      </article>`;
  }

  function metricScore(item) {
    return item.score_mean === null ? null : Math.round(100 * item.score_mean / item.points);
  }

  function paintMetricDetail() {
    const panel = root.querySelector("#practice-metric-detail");
    const item = state.report.metrics.find(row => row.id === state.metricId);
    if (!item) {
      panel.innerHTML = '<p class="empty">这份试卷暂无题目可分析。</p>';
      return;
    }
    const score = metricScore(item);
    const sample = item.submitted;
    const denominator = item.type === "multiple" ? "可多选，各选项分别计数。" : "作答人数按已提交的有效选择计数。";
    panel.innerHTML = `<article class="practice-question-report">
      <div class="practice-question-top"><div>
        <p class="practice-meta">第 ${item.id} 题 · ${types[item.type]} · ${escape(item.section)}</p>
        <h3>${escape(item.stem)}</h3>
      </div><div class="practice-score-figure">
        <small>平均得分</small>
        <strong>${score === null ? "—" : item.score_mean}<span>${score === null ? "" : " / " + item.points}</span></strong>
        <span>${score === null ? (sample ? "待评分" : "暂无样本") : "分"}</span>
      </div></div>
      <dl class="practice-evidence-counts">
        <div><dt>已作答</dt><dd>${item.answered}<small> / ${sample} 份</small></dd></div>
        <div><dt>已计分</dt><dd>${item.graded}<small> / ${sample} 份</small></dd></div>
        <div><dt>满分</dt><dd>${item.full_marks}<small> 份</small></dd></div>
      </dl>
      ${sample && item.choice_counts.length ? `<div class="practice-choice-report">
        <h4>选项分布</h4><p>${denominator}</p>
        <ol class="practice-choice-list">${item.choice_counts.map((count,i) => `<li>
          <span class="practice-choice-letter">${choiceLetter(i)}</span>
          <div><span>${escape(item.options[i])}</span>
          <progress aria-label="选 ${choiceLetter(i)} 的份数" max="${sample}" value="${count}"></progress></div>
          <strong>${count} 份</strong>
        </li>`).join("")}</ol>
      </div>` : `<p class="practice-metric-note">${item.choice_counts.length ? "收到交卷后显示选项分布。" : "简答题可在作答队列查看原文与教师批阅。"}</p>`}
    </article>`;
  }

  function paintMetrics() {
    const content = root.querySelector("#practice-content");
    const {metrics,counts} = state.report;
    const sample = counts.submitted+counts.released;
    if (!metrics.some(item => item.id === state.metricId)) state.metricId = metrics[0]?.id || "";
    const sorted = state.metricOrder === "score"
      ? [...metrics].sort((a,b) => (metricScore(a) ?? Infinity) - (metricScore(b) ?? Infinity) || Number(a.id) - Number(b.id))
      : metrics;
    content.innerHTML = `<section class="practice-metrics">
      <aside class="practice-item-index" aria-label="试卷题目索引">
        <div class="practice-index-heading"><h2>逐题表现</h2>
          <label class="field"><span class="practice-sr">题目排序</span><select id="practice-metric-sort">
            ${opt("exam","按题号",state.metricOrder === "exam")}${opt("score","得分率从低到高",state.metricOrder === "score")}
          </select></label>
        </div>
        <p>仅统计本版本已交卷的 ${sample} 份作答。</p>
        <ol class="practice-metric-list">${sorted.map(item => {
          const score = metricScore(item);
          return `<li><button type="button" data-practice="metric-item" data-id="${escape(item.id)}" aria-pressed="${state.metricId === item.id}">
            <span class="practice-metric-number">${escape(item.id)}</span><span class="practice-index-label"><strong>${escape(item.section)}</strong><small>${types[item.type]}</small></span>
            <span class="practice-mini-score">${score === null ? "—" : score + "%"}</span>
          </button></li>`;
        }).join("")}</ol>
      </aside>
      <section id="practice-metric-detail" aria-label="已选题目表现" aria-live="polite"></section>
    </section>`;
    paintMetricDetail();
  }

  async function report() {
    state.report = await fetchReport(state.id,state.version,state.sessionId);
  }

  function fetchReport(paper, version, session) {
    const params = new URLSearchParams({paper_id:paper,version:String(version)});
    if (session) params.set("session_id",session);
    return request("/api/practice/report?" + params);
  }

  async function loadPaper(paperId, version) {
    const generation = ++state.sequence;
    const raw = await request("/api/papers/" + encodeURIComponent(paperId));
    if (generation !== state.sequence) return;
    const selected = raw.versions.some(item => item.version === version) ? version : raw.latest_version;
    const result = await fetchReport(raw.id,selected,state.sessionId);
    if (generation !== state.sequence) return;
    const sameEdition = state.id === raw.id && state.version === selected;
    Object.assign(state,{id:raw.id,version:selected,versions:raw.versions,report:result,detail:null,item:"",
      token:"",filter:"all",metricId:sameEdition ? state.metricId : ""});
    paint();
  }

  async function enter(preferred, origin) {
    const generation=++state.sequence;
    state.papers = (await request("/api/papers")).items;
    if (generation!==state.sequence) return;
    state.sessionId=preferred?.sessionId || "";
    state.origin=origin || "";
    const requested = preferred || {id:state.id,version:state.version};
    const paper = state.papers.find(item => item.id === requested.id) || (!requested.id && state.papers[0]);
    if(preferred?.id && !paper) {state.report=null;root.textContent="该试卷不在当前工作区。";return;}
    if (paper) await loadPaper(paper.id,requested.id === paper.id ? requested.version : 0);
    else {state.report = null; paint();}
  }

  function keepItem() {
    state.item = state.detail.items.find(item => !state.detail.marks[item.id])?.id || state.detail.items[0]?.id || "";
  }

  async function locked(fn) {
    if (state.busy) return;
    state.busy = true;
    root.setAttribute("aria-busy","true");
    try {await fn();}
    catch (problem) {error(problem);}
    finally {state.busy = false; root.removeAttribute("aria-busy");}
  }

  async function openAttempt(id) {
    if (state.detail?.id !== id) state.token = "";
    state.detail = await request(attemptPath(id));
    keepItem();
    paintQueue();
    focus("#practice-focus");
    if (window.matchMedia("(max-width: 760px)").matches) root.querySelector("#practice-focus")?.scrollIntoView({block:"start"});
  }

  async function action(name, data = {}) {
    const {id,revision} = state.detail;
    const detail = await post(attemptPath(id) + "/" + name, {revision,...data});
    state.token = detail.credential || state.token;
    delete detail.credential;
    state.detail = detail;
    await report();
    paint();
    focus(name === "mark" ? "#practice-mark" : "#practice-focus");
  }

  root.addEventListener("click", event => {
    const button = event.target.closest("button[data-practice]");
    if (!button || state.busy) return;
    const {practice,id} = button.dataset;
    if (["queue","metrics"].includes(practice)) {
      state.mode = practice;
      paint();
      focus(`[data-practice="${practice}"]`);
      return;
    }
    if (practice === "item") {
      state.item = id;
      paintDetail();
      focus(`[data-practice="item"][data-id="${id}"]`);
      return;
    }
    if (practice === "metric-item") {
      if (state.metricId === id) return;
      state.metricId = id;
      root.querySelector('[data-practice="metric-item"][aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", "true");
      paintMetricDetail();
      return;
    }
    if (practice === "copy") {
      const input = root.querySelector("#practice-link-value");
      const reveal = () => {root.querySelector('[data-practice="reveal"]').click();input.focus();input.select();};
      if (navigator.clipboard) navigator.clipboard.writeText(input.value).then(() => notice("已复制本地作答链接。"), reveal);
      else reveal();
      return;
    }
    if (practice === "reveal") {
      const input = root.querySelector("#practice-link-value");
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      button.textContent = visible ? "隐藏链接" : "显示链接";
      button.setAttribute("aria-pressed",String(visible));
      return;
    }
    locked(async () => {
      if (practice === "attempt") await openAttempt(id);
      if (practice === "refresh") {
        if (state.detail) {
          const wasDraft = state.detail.state === "draft";
          state.detail = await request(attemptPath(state.detail.id));
          if (wasDraft && state.detail.state !== "draft") keepItem();
        }
        await report();
        paint();
        focus('[data-practice="refresh"]');
      }
      if (practice === "release" && window.confirm("发布后，这位考生可以在作答链接查看分数和教师评语。现在发布？")) {
        await action(practice);
        notice("成绩和评语已发布。");
      }
      if (practice === "reopen") {
        const reason = window.prompt("输入撤回原因，成绩将暂时从考生界面隐藏。");
        if (reason) await action(practice,{reason});
      }
      if (practice === "rotate" && window.confirm("旧链接将立即失效。要生成新的作答链接吗？")) {
        await action(practice);
        root.querySelector("#practice-link-value")?.focus();
        notice("新链接已生成，旧链接已停用。");
      }
    });
  });

  root.addEventListener("change", event => {
    if (state.busy) return;
    const {id,value} = event.target;
    if (id === "practice-paper") locked(() => loadPaper(value,0));
    if (id === "practice-version") locked(() => loadPaper(state.id,Number(value)));
    if (id === "practice-filter") {state.filter = value; paintQueue(); focus("#practice-filter");}
    if (id === "practice-metric-sort") {state.metricOrder = value; paintMetrics(); focus("#practice-metric-sort");}
  });

  root.addEventListener("submit", event => {
    event.preventDefault();
    const data = new FormData(event.target);
    locked(async () => {
      if (event.target.id === "practice-create") {
        const created = await post("/api/practice/attempts",{paper_id:state.id,paper_version:state.version,alias:data.get("alias")});
        state.detail = await request(attemptPath(created.id));
        state.token = created.credential;
        state.filter = "all";
        keepItem();
        await report();
        paint();
        focus("#practice-link-value");
        notice("作答链接已生成。");
      }
      if (event.target.id === "practice-mark") {
        await action("mark",{item_id:state.item,points:Number(data.get("points")),feedback:data.get("feedback")});
        notice("本题分数和评语已保存。");
      }
    });
  });

  return {enter};
}
