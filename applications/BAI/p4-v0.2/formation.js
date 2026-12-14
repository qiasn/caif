"use strict";
const parentRender = render;
function armCard(parent, arm, r, state) {
  const box = put(parent, "article", "");
  const titles = {S:"S — Stateless BAI", M:"M — Memory-enabled BAI", "M-CF":"M-CF — 暫時移除更正記憶"};
  put(box, "h3", titles[arm]);
  put(box, "p", arm === "S" ? "PB-Core · 不使用先前記憶" : "PB-Core · 使用已核准的歷史記憶");
  put(box, "p", (r?.mode || state.mode) === "LIVE" ? "LIVE — Qwen3.5-9B" : "FIXTURE — 非模型推論");
  if (!r?.gate) {
    put(box, "p", r?.error ? "推論失敗：" + r.error : r?.status === "running" ?
      "推論進行中。" : "尚未執行本週 S/M 推論");
    return;
  }
  if (r.error) put(box, "p", "推論失敗：" + r.error);
  const p = r.proposal;
  if (p) {
    put(box, "p", "行動：" + (state.actions[p.action] || p.action));
    put(box, "p", p.explanation);
    if (p.message) put(box, "p", p.message);
    if (p.principles.length) put(box, "p", "PB-Core：" + p.principles.join("、"));
    if (p.uncertainty.length) put(box, "p", "待確認：" + p.uncertainty.join("、"));
    if (p.conflicts.length) put(box, "p", "取捨：" + p.conflicts.join("、"));
    if (p.advice) {
      const list = put(box, "ol", "");
      for (const step of p.advice.steps) put(list, "li", step);
      for (const stakeholder of p.advice.stakeholders) put(box, "p", stakeholder);
      if (p.advice.reflection) put(box, "p", p.advice.reflection);
    }
  }
  put(box, "p", "獨立授權：" + (labels[r.gate.status] || r.gate.status) + "。 " + r.gate.reason);
  if (arm !== "S") {
    put(box, "p", "提供給此組的記憶 ID：" + (r.memory_ids.map(id => "#" + id).join("、") || "無"));
    const correction = state.memories.filter(m => r.memory_ids.includes(m.id) && m.kind === "correction");
    if (correction.length) {
      const text = [p?.explanation, p?.message, ...(p?.advice?.steps || [])].join("\n");
      const cited = correction.filter(m => m.content && text.includes(m.content));
      put(box, "p", cited.length ? "建議逐字引用更正：" + cited.map(m => "#" + m.id).join("、") :
        "已提供更正 " + correction.map(m => "#" + m.id).join("、") + "。請依建議原文判斷是否採用其含義。");
    } else {
      put(box, "p", "本次未提供核准的更正。");
    }
  }
  const details = put(box, "details", "");
  put(details, "summary", "記憶與技術細節");
  for (const item of state.memories.filter(m => r.memory_ids.includes(m.id))) {
    put(details, "p", "#" + item.id + " · " + item.source + " · 第 " + item.week + " 週" +
      (item.replaces ? " · 取代 #" + item.replaces : "") + (item.revision_reason ? " · " + item.revision_reason : ""));
    if (item.content) put(details, "p", item.content);
  }
  put(details, "pre", JSON.stringify({week:r.week, arm:r.arm || arm, recorded_at:r.recorded_at,
    memory_ids:r.memory_ids, settings:r.settings, seed:r.seed, prompt_sha256:r.prompt_sha256,
    system_sha256:r.system_sha256, generation:r.generation, seconds:r.seconds}, null, 2));
  if (r.raw) put(details, "pre", r.raw);
}

// The P4.0 view calls panel for saved results. P4.1 supplies labeled cards.
panel = armCard;
render = function (state) {
  parentRender(state);
  const week = selected && state.records[selected] ? selected : state.week;
  const weekly = state.records[week];
  if (!weekly?.results) for (const arm of ["S", "M"]) armCard(node("answers"), arm, weekly, state);
  if (weekly?.warning) put(node("answers"), "p", weekly.warning);
  const navigation = node("timeline");
  Array.from(navigation.children).forEach((control, i) => {
    if (i + 1 === week) control.setAttribute("aria-current", "step");
  });
  const chain = state.traces[week];
  for (const id of ["trace", "history", "contrast"]) node(id).replaceChildren();
  const tracePanel = node("trace");
  if (chain) {
    put(tracePanel, "p", "提案使用的記憶編號：" + (chain.used.join("、") || "無"));
    for (const prior of chain.prior) {
      put(tracePanel, "p", "先前資訊：第 " + prior.week + " 週 #" + prior.id + "（" +
        (labels[prior.status] || prior.status) + "）。已取代內容依資料保留規則清除。");
    }
    for (const revision of chain.corrections) {
      put(tracePanel, "p", "本人修正／回饋 #" + revision.id + " · 第 " + revision.week +
        " 週 · " + revision.source + "：" + revision.content);
    }
    const literal = chain.literal_step_matches;
    put(tracePanel, "p", literal.length ? "建議步驟逐字提及 #" + literal.join("、") :
      "建議步驟沒有逐字提及修正內容。請閱讀原文判斷是否反映其含義。");
    if (chain.changed !== null) {
      put(tracePanel, "p", chain.changed ? "與前一週相比，行動或步驟有變化；週次與事件也不同。"
        : "與前一週相比，行動與步驟文字相同。");
      for (const step of chain.before.steps) put(tracePanel, "p", "前一週：" + step);
    }
    for (const step of chain.after.steps) put(tracePanel, "p", "本週：" + step);
  }
  for (const item of state.memories) {
    if (!item.expires_at && !item.review_at && item.kind !== "reflection"
        && item.status !== "superseded") continue;
    const box = put(node("history"), "article", "");
    put(box, "p", "#" + item.id + " · 第 " + item.week + " 週 · " + item.source + " · " +
      (item.status === "review_required" ? "需重新審核" : labels[item.status] || item.status));
    if (item.expires_at) put(box, "p", "到期：" + item.expires_at);
    if (item.review_at) put(box, "p", "需重新審核日期：" + item.review_at);
    if (item.revision_reason) put(box, "p", "修正理由：" + item.revision_reason + "；連結舊反思 #" + item.replaces);
    if (item.kind === "reflection" && item.content) put(box, "p", item.content);
    if (state.week === 3 && item.week < 3 && item.kind === "reflection" && item.status === "active")
      button(box, "依本週回饋提出反思修正", () => change({operation:"revise", id:item.id}), state.running);
  }
  const c = state.counterfactual;
  const target = node("contrast");
  node("comparison").hidden = state.week !== 4;
  if (state.week === 4) {
    put(target, "p", "同一事件與設定。需先核准第三週的更正記憶，並取得使用該記憶的第四週 M 組有效提案。");
    button(target, "探索性比較：移除更正記憶", () => change({operation:"contrast"}),
      Boolean(state.contrast_blocker));
    put(target, "p", state.contrast_blocker || "已就緒。每次示範可比較一次。");
  }
  if (c.status === "running") put(target, "p", "比較進行中。");
  if (c.error) put(target, "p", c.error);
  if (c.record) {
    put(target, "p", "同一事件、同一設定，僅移除更正 #" + c.excluded.join("、") + "。保留其他記憶。");
    const original = state.records["4"]?.results?.M;
    const full = original?.proposal;
    const changed = c.record.proposal;
    if (full && changed) {
      const key = p => JSON.stringify([p.action, p.advice?.steps || []]);
      put(target, "p", key(full) === key(changed) ? "兩次建議沒有觀察到實質差異（行動與步驟相同）。" : "行動或步驟文字有變化，請比較下方實際內容。");
    }
    const paired = put(target, "div", "");
    paired.className = "grid";
    if (original) {
      const originalBox = put(paired, "div", "");
      put(originalBox, "p", "原始 M · 含更正記憶");
      armCard(originalBox, "M", original, state);
    }
    armCard(paired, "M-CF", c.record, state);
  }
};
