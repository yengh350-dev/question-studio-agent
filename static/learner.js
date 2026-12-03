"use strict";

const learner = document.getElementById("learner-root");
const statusLine = document.getElementById("learner-status");
const labels = {single:"单选",multiple:"多选",judge:"判断",brief:"简答"};
const sessionKey = "question-studio-learner";
const incoming = location.hash.slice(1);
const credential = incoming || sessionStorage.getItem(sessionKey);
if (incoming) {
  sessionStorage.setItem(sessionKey,incoming);
  history.replaceState(null,"",location.pathname);
}
let attempt;
let index = 0;
let busy = false;
let shouldFocus = false;
let timer = null;
let clockAnchor = null;

const clean = value => String(value ?? "").replace(/[&<>"']/g, char => (
  {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]
));
const announcement = (message, fail = false) => {
  statusLine.textContent = message;
  statusLine.classList.toggle("problem",fail);
  statusLine.hidden = !message;
};

async function request(path, data) {
  const headers = {"Authorization":"Bearer " + credential};
  const options = {headers};
  if (data !== undefined) Object.assign(options,{method:"POST",body:JSON.stringify(data)});
  if (data !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {response = await fetch("/api/learner/" + path,options);}
  catch {throw new Error("连接已中断。当前输入仍在，请确认本地服务在线后重试。");}
  const result = await response.json();
  if (!response.ok) {
    const failure = new Error(result.error || "暂时无法读取本地作答。");
    failure.status = response.status;
    throw failure;
  }
  if (result.exam) clockAnchor={at:Date.parse(result.exam.server_now),received:performance.now()};
  return result;
}

function heading(caption) {
  const {paper,alias,exam} = attempt;
  const title = (exam?.title || paper.title).split(" · ").map((part,i,parts) =>
    `<span>${clean(part)}${i < parts.length-1 ? " ·" : ""}</span>`
  ).join(" ");
  return `<header class="learner-mast"><div><p class="practice-meta">${exam ? "计时作答" : "本地练习"} · V${paper.version}</p>
    <h1>${title}</h1><p>${clean(alias)} · ${paper.question_count} 题 · 满分 ${paper.total_points} 分 · ${exam ? "限时 "+exam.duration_minutes : "建议 "+paper.duration} 分钟</p></div>
    <span class="learner-stage">${caption}</span></header>`;
}

function localTime(value) {
  return new Intl.DateTimeFormat("zh-CN",{dateStyle:"medium",timeStyle:"medium"}).format(new Date(value));
}

function countdown(when,reached) {
  const target=Date.parse(when);
  const renderTick=()=>{
    const display=document.getElementById("learner-clock");
    if (!display || !clockAnchor) return;
    const remaining=Math.max(0,Math.ceil((target-clockAnchor.at-performance.now()+clockAnchor.received)/1000));
    const minute=Math.floor(remaining/60), seconds=String(remaining%60).padStart(2,"0");
    display.textContent=`${String(minute).padStart(2,"0")}:${seconds}`;
    display.classList.toggle("near",remaining<60);
    if (!remaining&&!busy) {
      clearInterval(timer);
      locked(async()=>{
        try {await load();}
        catch (error) {
          const retry=document.getElementById("learner-sync");
          if (retry) retry.hidden=false;
          throw error;
        }
        if(reached && attempt.exam?.finish_reason==="deadline") announcement(reached);
      });
    }
  };
  timer=setInterval(renderTick,250);
  renderTick();
}

function render() {
  clearInterval(timer);
  const exam=attempt.exam;
  if (exam&&["waiting","ready","absent"].includes(exam.phase)) {
    const stage={waiting:"等待开考",ready:"可以开答",absent:"关场未开答"}[exam.phase];
    learner.innerHTML=heading(stage)+`<section class="work-panel learner-result learner-gate">
      <p class="practice-meta">考试窗口</p><h2>${stage}</h2>
      <p>开考 ${localTime(exam.opens_at)} · 关场 ${localTime(exam.closes_at)}</p>
      ${exam.phase==="waiting" ? '<p>距开考 <output id="learner-clock" role="timer" aria-live="off" aria-label="距开考时间"></output></p><p>开考后可以开始作答，题目将在主动开答后显示。</p>' :
        exam.phase==="ready" ? '<p>开始后按个人限时计时，并在统一关场时停止。及时保存每题作答。</p>' : '<p>本场没有开答记录，关场后无法进入试卷。</p>'}
      ${exam.phase==="ready" ? '<button type="button" class="button primary" data-learner="start">开始计时作答</button>' :
        exam.phase==="waiting" ? '<button type="button" class="button quiet" data-learner="refresh">刷新开考状态</button>' : ""}</section>`;
    if(exam.phase==="waiting") countdown(exam.opens_at);
    return;
  }
  if (attempt.state === "draft") {
    const item = attempt.items[index];
    const answer = attempt.answers[item.id];
    const input = item.type === "brief"
      ? `<label class="field learner-brief">简答内容<textarea name="brief" maxlength="2400" rows="5" placeholder="在此输入你的回答">${clean(answer)}</textarea></label>`
      : `<div class="learner-options">${item.options.map((option,i) =>
          `<label><input type="${item.type === "multiple" ? "checkbox" : "radio"}" name="choice" value="${i}"${answer?.includes(i) ? " checked" : ""}><span class="choice-symbol" aria-hidden="true">${String.fromCharCode(65+i)}</span><span>${clean(option)}</span></label>`).join("")}</div>`;
    learner.innerHTML = heading("作答中") + `<div class="learner-grid">
      <aside class="work-panel learner-navigation" aria-label="作答进度">
        ${exam ? `<div class="learner-timer"><span>本次作答剩余</span><output id="learner-clock" role="timer" aria-live="off" aria-label="作答剩余时间"></output><small>截止 ${localTime(exam.deadline)}</small><button id="learner-sync" type="button" class="button quiet" data-learner="refresh" hidden>同步考试状态</button></div>` : ""}
        <div class="learner-progress"><h2>题目导航</h2><span>已存 ${attempt.answered} / ${attempt.items.length}</span></div>
        <progress value="${attempt.answered}" max="${attempt.items.length}" aria-label="已保存的作答数量"></progress>
        <div class="learner-question-grid">${attempt.items.map((q,i) => `<button type="button" data-learner="jump" data-index="${i}" class="${attempt.answers[q.id] ? "answered" : ""}" aria-current="${i === index}" aria-label="第 ${q.id} 题，${attempt.answers[q.id] ? "有已保存作答" : "未作答"}"><strong>${q.id}</strong></button>`).join("")}</div>
        <p class="muted">切换题目时，当前答案会先保存到本机。</p>
      </aside>
      <form id="learner-answer-form" class="work-panel learner-question">
        <fieldset><legend><span class="practice-meta">第 ${item.id} 题 · ${labels[item.type]} · ${item.points} 分 · ${clean(item.section)}</span>
        <h2 tabindex="-1" id="learner-focus">${clean(item.stem)}</h2></legend>
        ${input}</fieldset>
        <div class="practice-actions learner-actions"><button type="button" class="button quiet" data-learner="clear">清除本题作答</button>
        <button type="submit" class="button quiet">保存本题</button>
        <button type="button" class="button primary" data-learner="next"${index === attempt.items.length-1 ? " disabled" : ""}>保存并继续</button></div>
        <div class="learner-submit"><p class="muted">交卷后答案会锁定。</p><button type="button" data-learner="submit" class="button primary">检查并交卷</button></div>
      </form></div>`;
    if(exam) countdown(exam.deadline,"限时结束。已保存的作答已收卷。");
    return;
  }
  if (attempt.state === "submitted") {
    learner.innerHTML = heading("已交卷") + `<section class="work-panel learner-result">
      <p class="practice-meta">${attempt.answered} / ${attempt.items.length} 题已作答</p><h2>${exam?.finish_reason==="deadline" ? "限时结束 · 已收卷" : "已收到你的作答"}</h2>
      ${exam?.finish_reason==="deadline" ? "<p>服务器收取截止前已经保存的答案。</p>" : ""}
      <p>老师发布成绩后，你可以用原链接查看得分和评语。</p>
      <button type="button" class="button primary" data-learner="refresh">检查成绩</button>
    </section>`;
    return;
  }
  learner.innerHTML = heading("成绩已发布") + `<section class="work-panel learner-result">
    <p class="practice-meta">本次得分</p><h2 id="learner-score"><strong>${attempt.result.points}</strong> / ${attempt.paper.total_points} 分</h2>
    <div class="learner-review">${attempt.items.map(item => {
      const mark = attempt.marks[item.id];
      return `<article><div><b>第 ${item.id} 题</b><span>${labels[item.type]} · ${clean(item.section)}</span></div><strong>${mark.points} / ${item.points} 分</strong>
        ${mark.feedback ? `<p>${clean(mark.feedback)}</p>` : ""}</article>`;
    }).join("")}</div>
    <button type="button" class="button quiet" data-learner="refresh">刷新成绩</button>
  </section>`;
}

async function load(move = false) {
  attempt = await request("attempt");
  if (move && attempt.state === "draft" && attempt.items.length) {
    index = attempt.items.findIndex(item => !attempt.answers[item.id]);
    if (index < 0) index = 0;
  }
  render();
}

function currentResponse() {
  const data = new FormData(document.getElementById("learner-answer-form"));
  return attempt.items[index].type === "brief" ? data.get("brief").trim() : data.getAll("choice").map(Number);
}

async function save(overwrite) {
  const key = attempt.items[index].id;
  const response = overwrite ?? currentResponse();
  const prev = attempt.answers[key] ?? (Array.isArray(response) ? [] : "");
  if (JSON.stringify(prev) !== JSON.stringify(response)) {
    attempt = await request("answer",{item_id:key,response,revision:attempt.revision});
  }
}

function jump(to) {
  index = to;
  render();
  shouldFocus = true;
}

async function locked(action) {
  if (busy) return;
  busy = true;
  const previousControl = document.activeElement;
  learner.inert = true;
  learner.setAttribute("aria-busy","true");
  announcement("");
  try {await action();}
  catch (failure) {
    const retry = failure.status === 409 && attempt?.state === "draft";
    announcement(failure.message + (retry ? " 可以先复制当前输入，再重新载入此页面。" : ""),true);
  } finally {
    busy = false;
    learner.inert = false;
    learner.removeAttribute("aria-busy");
    const focusTarget = shouldFocus ? document.getElementById("learner-focus")
      : learner.contains(previousControl) ? previousControl : learner.querySelector('button[type="button"]');
    focusTarget?.focus({preventScroll:true});
    shouldFocus = false;
  }
}

learner.addEventListener("click",event => {
  const button = event.target.closest("[data-learner]");
  if (!button || busy) return;
  const {learner:action,index:target} = button.dataset;
  locked(async () => {
    if (action === "refresh") await load();
    if (action === "start") {
      attempt=await request("start",{revision:attempt.revision});
      index=0;
      render();
    }
    if (action === "jump" || action === "next") {
      await save();
      jump(action === "jump" ? Number(target) : index+1);
      announcement("已保存当前进度。");
    }
    if (action === "clear") {
      await save(attempt.items[index].type === "brief" ? "" : []);
      jump(index);
      announcement("本题作答已清除。");
    }
    if (action === "submit") {
      await save();
      const blanks = attempt.items.length-attempt.answered;
      if (!window.confirm(blanks ? `还有 ${blanks} 题未作答，确认交卷？` : "确认交卷？交卷后当前答案会锁定。")) {
        jump(index);
        return;
      }
      attempt = await request("submit",{revision:attempt.revision,confirm_blanks:blanks > 0});
      render();
      announcement("已交卷。");
    }
  });
});
learner.addEventListener("submit",event => {
  event.preventDefault();
  locked(async () => {await save(); jump(index); announcement("本题已保存。");});
});

if (credential) {
  load(true).catch(failure => {
    if (failure.status === 404) sessionStorage.removeItem(sessionKey);
    learner.innerHTML = '<section class="work-panel learner-result"><h2>暂时无法打开作答</h2><p>请使用教师提供的最新作答链接。</p></section>';
    announcement(failure.message,true);
  });
} else {
  learner.innerHTML = '<section class="work-panel learner-result"><h2>请打开你的作答链接</h2><p>请向教师获取本地作答入口。</p></section>';
}
