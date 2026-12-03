"use strict";

function createOptimizationDisplay(escape) {
  const goals = {
    balanced:{name:"综合均衡", detail:"兼顾知识覆盖、避重和难度目标"},
    coverage:{name:"扩大覆盖", detail:"优先覆盖更多独立知识点"},
    fresh:{name:"减少旧题", detail:"优先减少历史卷中反复出现的题"},
    fit:{name:"贴近难度", detail:"优先缩小每题与难度目标的偏差"},
  };
  const defaults = () => ({preset:"balanced",target_ease:60,excluded_question_ids:[],avoid:null});
  const option = (value, label, selected = false) =>
    `<option value="${escape(value)}"${selected ? " selected" : ""}>${escape(label)}</option>`;

  function configure(blueprint, seed, availablePapers, strategy, reference) {
    const configurations = Object.entries(goals).map(([key,value]) =>
      `<label class="solver-choice">
        <input type="radio" name="solver-goal" value="${key}"${strategy.preset === key ? " checked" : ""}>
        <span><strong>${value.name}</strong><small>${value.detail}</small></span></label>`).join("");
    const assignments = blueprint.sections.map(section =>
      `<li><span>${escape(section.title)}</span><strong>${section.count} 题</strong></li>`).join("");
    return `<header class="solver-title">
      <div><button type="button" class="solver-back" data-assess="close-optimizer">← 返回蓝图</button>
        <h2 tabindex="-1" id="solver-focus">组卷策略台</h2><p>${escape(blueprint.title)} · ${blueprint.sections.length} 个题组</p></div>
      <span class="solver-caption">固定题组约束与满分<br>比较同一题库的选题结果</span>
    </header>
    <div class="solver-grid">
      <form id="solver-form" class="solver-instrument">
        <section class="solver-constraints"><h3>蓝图约束</h3><ul>${assignments}</ul></section>
        <fieldset><legend>优化方向</legend><div class="solver-goals">${configurations}</div></fieldset>
        <div class="solver-range-block">
          <label for="solver-target"><strong>目标给分率</strong><output id="solver-target-output" for="solver-target">${strategy.target_ease}%</output></label>
          <input id="solver-target" type="range" min="30" max="90" step="5" value="${strategy.target_ease}">
          <small>低分率对应更具挑战的试题。小样本回退到题库标签。</small>
        </div>
        <label class="field">回避旧卷<select id="solver-reference">${option("","无需回避")}
          ${availablePapers.map(item => option(item.id,item.title,item.id === strategy.avoid?.paper_id)).join("")}</select></label>
        ${reference ? `<label class="field">指定回避版本<select id="solver-reference-version">${reference.versions.map(item =>
          option(item.version,"冻结 V" + item.version,item.version === strategy.avoid?.version)).join("")}</select></label>` : ""}
        <details class="solver-more"${strategy.excluded_question_ids.length ? " open" : ""}>
          <summary>手动排除与复算设置</summary>
          <label class="field">排除题库编号<textarea id="solver-exclude" rows="2" placeholder="每行一个编号">${escape(strategy.excluded_question_ids.join("\n"))}</textarea></label>
          <label class="field">组卷种子<input id="solver-seed" type="number" min="0" max="2147483647" required value="${seed}"></label>
        </details>
        <button type="submit" class="button primary">比较组卷结果</button>
      </form>
      <div class="solver-result" id="solver-outcome" aria-live="polite"></div>
    </div>`;
  }

  const disclosure = (value, cap, name, tone) => value === null
    ? ""
    : `<meter class="solver-meter ${tone}" min="0" max="${Math.max(cap,1)}" value="${value}" aria-label="${name}"></meter>`;

  function metric(title, key, description, cap, baseline, selected) {
    const a = baseline[key], b = selected[key];
    return `<div class="solver-metric"><header><strong>${title}</strong><small>${description}</small></header>
      <div><span>${a ?? "—"}</span>${disclosure(a,cap,"配额基准"+title,"base")}</div>
      <div><span>${b ?? "—"}</span>${disclosure(b,cap,"优化方案"+title,"best")}</div></div>`;
  }

  function comparison(packet) {
    const {baseline,selected,policy,weights,known_point_candidates,excluded_hard,available_bank} = packet.optimization;
    const maxItems = Math.max(packet.assigned,1);
    const uses = Math.max(selected.mean_exposure || 0,baseline.mean_exposure || 0,1);
    const state = packet.ready ? "配额已满足" : "题库存在缺口";
    return `<section class="solver-report">
      <div class="solver-head"><div><p class="solver-kicker">${goals[policy.preset].name} · 种子 ${packet.seed}</p>
        <h3>同题库方案对照</h3></div><span class="solver-status ${packet.ready ? "ready" : "shortage"}">${state} · ${packet.assigned}/${packet.blueprint.question_count} 题</span></div>
      <p class="solver-count">可用题库 ${available_bank} 道 · 回避或手动排除 ${excluded_hard} 道 · 可覆盖知识点 ${known_point_candidates} 个。</p>
      ${packet.excluded ? `<p class="solver-count">${packet.excluded} 道来源校验失败的题目不进入两套方案。</p>` : ""}
      <div class="solver-table" aria-label="基线和优化方案比较">
        <div class="solver-table-labels"><span>比较指标</span><strong>配额基准</strong><strong>优化方案</strong></div>
        ${metric("独立知识点","knowledge","越多覆盖越广",maxItems,baseline,selected)}
        ${metric("旧题复用","reused","道数 · 越少越好",maxItems,baseline,selected)}
        ${metric("平均历史出现","mean_exposure","次数／题 · 越少越好",uses,baseline,selected)}
        ${metric("目标平均偏差","mean_fit_gap","百分点 · 越低越贴近",100,baseline,selected)}
      </div>
      <p class="solver-score"><strong>加权代价</strong> ${baseline.objective} → <b>${selected.objective}</b><small>覆盖 ${weights.coverage} · 复用 ${weights.exposure} · 难度 ${weights.fit}。代价越低越符合当前权重。</small></p>
      <p class="solver-count">优化卷中 ${selected.history_supported} 道达到本地历史作答门槛。其余题目依据题库标签，估计仅用于组卷取舍。</p>
    </section>`;
  }

  function results(packet, blueprintSaved, levels, types) {
    if (!packet?.optimization) {
      return '<section class="solver-empty"><h3>先比较，再冻结</h3><p>按同一题库和组卷种子计算配额基准，再按左侧目标计算优化方案。展开题组，可查看实际入选依据。</p></section>';
    }
    const {reasons,constraint_witnesses} = packet.optimization;
    const bottlenecks = (constraint_witnesses || []).map(item => `<li><strong>${item.groups.map(escape).join("、")}</strong>
      <span>合计需要 ${item.demand} 题，符合条件的独立候选 ${item.candidates} 道，至少缺 ${item.minimum_missing} 道。</span></li>`).join("");
    return `${comparison(packet)}
    ${bottlenecks ? `<section class="solver-bottleneck"><h3>配额为何无法填满</h3><ul>${bottlenecks}</ul></section>` : ""}
    <section class="solver-audit"><h3>逐组查看入选依据</h3>
      ${packet.sections.map((section,index) => `<details class="solver-group"${index === 0 ? " open" : ""}>
        <summary><strong>${escape(section.title)}</strong><span class="${section.shortage ? "solver-warning" : ""}">${section.assigned}/${section.count} 题${section.shortage ? ` · 缺 ${section.shortage} 题` : ""}</span></summary>
        ${section.items.length ? `<ol>${section.items.map(question => {
          const data = reasons[question.question_id];
          return `<li><strong>${escape(question.stem)}</strong><small>${escape(question.knowledge)} · ${escape(question.locator)} · ${types[question.type]} · ${levels[question.difficulty]}</small>
            ${reason(data)}
            <button type="button" class="solver-back solver-exclusion" data-assess="exclude-item" data-id="${escape(question.question_id)}">本次排除这道题</button>
          </li>`;
        }).join("")}</ol>` : '<p class="solver-count">暂无能够分配的题目。</p>'}</details>`).join("")}
      </section>
      <div class="solver-footer">
        <p>${!packet.ready ? "补充题库或放宽题组条件后重新比较。" : blueprintSaved ? "冻结会保存当前选题和比对证据。稍后仍可回看这个版本。" : "请先返回蓝图保存，再冻结选定结果。"}</p>
        <button type="button" class="button primary" data-assess="freeze" id="freeze-optimized"${packet.ready && blueprintSaved ? "" : " disabled"}>冻结优化卷</button>
      </div>`;
  }

  function reason(data) {
    if (!data) return "";
    const scope = {new:"新增知识点",repeated:"沿用知识点",ambiguous:"多出处重题"}[data.coverage];
    return `<div class="solver-evidence">
      <span class="solver-evidence-topic">${scope}</span>
      <span class="solver-evidence-reuse">封存前历史出现 ${data.exposure} 次</span>
      <span class="solver-evidence-fit">参考给分率 ${data.expected_ease_pct}% · ${data.basis === "smoothed" ? data.samples + " 份作答平滑" : "题库标签"}</span>
    </div>`;
  }

  function frozen(packet) {
    if (!packet?.optimization) return "";
    const {policy} = packet.optimization;
    return `<details class="solver-frozen">
      <summary>组卷策略快照 · ${goals[policy.preset].name}</summary>${comparison(packet)}
    </details>`;
  }

  return {defaults,configure,results,frozen,reason};
}
