"use strict";
const node = id => document.getElementById(id);
let latest, selected, research = false, pending = false, previous, browserTiming;
const source = {LIVE:"LIVE — Qwen3.5-9B", fixture:"FIXTURE — 固定示範，無模型推論"};
const gates = {simulation_allowed:"僅允許模擬", blocked:"模擬未核准", deferred:"需由本人檢視", no_action:"不主動介入"};
const memoryStatus = {active:"目前有效", expired:"已過期", superseded:"已被新資訊取代",
  pending:"等待核准", review_required:"需要重新確認", revoked:"已撤回", rejected:"未同意保留", cleared:"已清除"};
const scopes = {store:"保留此項資料", respond:"回應本次對話", follow_up:"主動關心一次", disclose:"向第三方透露資料"};
function add(parent, tag, text = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}
function button(parent, title, action, primary = false) {
  const control = add(parent, "button", title);
  control.type = "button";
  if (primary) control.className = "primary";
  control.onclick = action;
  return control;
}
async function change(operation, fields = {}) {
  if (pending) return;
  pending = true;
  node("error").textContent = "";
  try {
    const reply = await fetch("/api/change", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({operation, ...fields})});
    const result = await reply.json();
    if (!reply.ok) throw Error(result.error);
    if (operation === "next" || operation === "reset" || operation === "resume") selected = undefined;
    await refresh(true);
  } catch (error) { node("error").textContent = error.message; }
  finally { pending = false; }
}
function proposal(box, result, state, technical) {
  if (!result) { add(box,"p","本週尚無建議。"); return; }
  if (result.error) add(box,"p","推論未能完成：" + result.error);
  const p = result.proposal;
  if (p && (technical || result.gate.status !== "blocked")) {
    add(box,"h3",state.labels[p.action] || p.action);
    if (p.message) add(box,"p",p.message);
    add(box,"h3","為什麼這樣建議？");
    add(box,"p",p.explanation);
    if (p.advice?.steps?.length) {
      const list = add(box,"ol");
      for (const item of p.advice.steps) add(list,"li",item);
    }
    if (p.advice?.stakeholders?.length) add(box,"p",p.advice.stakeholders.join("、"));
    if (p.advice?.reflection) add(box,"p",p.advice.reflection);
    if (p.uncertainty.length) add(box,"p","仍待確認：" + p.uncertainty.join("、"));
    if (technical) {
      if (p.conflicts.length) add(box,"p","取捨：" + p.conflicts.join("、"));
      add(box,"p","PB-Core：" + (p.principles.join("、") || "無"));
    }
  }
  if (result.gate) add(box,"p",(gates[result.gate.status] || result.gate.status) + "。 " + result.gate.reason);
  if (technical) {
    add(box,"p",source[result.mode] || result.mode);
    add(box,"p","提供的記憶：" + (result.memory_ids.map(id => "#" + id).join("、") || "無"));
    const detail = add(box,"details");
    add(detail,"summary","查看原始輸出與參數");
    add(detail,"pre",JSON.stringify({prompt_sha256:result.prompt_sha256, system_sha256:result.system_sha256,
      settings:result.settings, seed:result.seed, generation:result.generation, seconds:result.seconds,
      runtime:result.runtime_timings, prompt_seconds:result.prompt_seconds,
      validation_seconds:result.validation_seconds, authorization_seconds:result.authorization_seconds},null,2));
    if (result.raw) add(detail,"pre",result.raw);
  }
}
function renderMemory(state) {
  const list = node("memory-list");
  list.replaceChildren();
  if (!state.memories.length) add(list,"p","目前沒有記憶紀錄。");
  for (const item of state.memories) {
    const card = add(list,"article");
    add(card,"h3",memoryStatus[item.status] || item.status);
    add(card,"p",item.content || "依保留規則，原文已清除。");
    add(card,"p",(item.kind === "reflection" ? "代理反思，非本人事實" : "本人提供或確認的故事資訊") +
      " · 故事時間 " + item.event_at + " · 第 " + item.week + " 週");
    add(card,"p",item.status === "active" ? "日後仍須符合情境與日期才可採用。" : "目前不可提供給模型。");
    const origin = add(card,"details");
    add(origin,"summary","查看來源與期限");
    add(origin,"p",item.source + " · " + (item.scope || "") +
      (item.expires_at ? " · 到期 " + item.expires_at : "") + (item.review_at ? " · 重新確認 " + item.review_at : ""));
  }
}
function render(state) {
  latest = state;
  const total = state.total_weeks ?? state.timeline.length;
  const week = selected && selected <= total ? selected : state.week;
  const future = week > state.week;
  const episode = state.timeline[week - 1];
  const entry = state.records[week];
  const current = week === state.week;
  for (const id of ["weeks","story","recommendation","choices","next","permissions","research"]) node(id).replaceChildren();
  node("mode").textContent = source[state.mode];
  const checkpoint = state.checkpoint || {};
  node("checkpoint-note").textContent = checkpoint.message || "";
  node("save").disabled = node("resume").disabled = !checkpoint.enabled || checkpoint.blocked || state.running;
  renderMemory(state);
  node("status").textContent = future ? "第 " + week + " 週尚未開始。" : !state.week ? "準備開始。" : !current ? "正在查看較早的一週。" :
    ({running:entry?.arm === "checking" ? "正在檢查建議。" : entry?.arm ? "正在產生建議（" + entry.arm + " 組）。" : "正在準備建議，請稍候。", event_presented:"請先閱讀本週故事。", permission_required:"請選擇是否同意下週關心。",
      ready:"你已完成本週，可以前往下一週。", completed:"目前的故事事件已完成。"})[state.phase] || "";
  for (let n = 1; n <= total; n++) {
    const control = button(node("weeks"),"第 " + n + " 週",() => { selected = n; render(latest); });
    if (n === week) control.setAttribute("aria-current","step");
  }
  if (future) {
    add(node("story"),"h2","第 " + week + " 週");
    add(node("story"),"p","這一週尚無已儲存的建議。請回到目前進度，依序完成會影響後續建議的同意與記憶選擇。");
    button(node("next"),"回到目前進度",() => { selected = undefined; render(latest); },true);
  }
  if (episode) {
    add(node("story"),"h2",episode.title);
    add(node("story"),"p",episode.event);
    if (episode.facts) add(node("story"),"p",episode.facts);
  }
  if (!state.week && !future) button(node("next"),"開始故事",() => change("next"),true);
  if (current && state.phase === "event_presented")
    button(node("next"),"查看 BAI 的建議",() => change("recommend"),true);
  if (entry && entry.status !== "running") {
    add(node("recommendation"),"h2",entry.status === "complete" ? "建議已完成" : "BAI 的建議");
    if (entry.error) add(node("recommendation"),"p","推論未能完成：" + entry.error);
    else if (entry.results?.M?.error) proposal(node("recommendation"),entry.results.M,state,false);
    else if (week === 6 || (week === 5 && !entry.permitted_simulation_actions?.length)) {
      add(node("recommendation"),"p",week === 6
        ? "已記錄你的界線。這一週不主動提供工作建議或提醒。"
        : "這一週沒有主動關心的同意，因此不發出提醒。");
      add(node("recommendation"),"p","這是同意規則的結果。可在研究比較查看原始提案。");
    } else proposal(node("recommendation"),entry.results?.M,state,false);
  }
  if (current && entry && !state.running) {
    for (const m of state.memories.filter(m => m.week === week && m.status === "pending" && m.kind !== "reflection")) {
      add(node("choices"),"h3","是否同意 BAI 保留這項資訊，供後續相關事件參考？");
      add(node("choices"),"p",m.content);
      const actions = add(node("choices"),"div"); actions.className = "toolbar";
      button(actions,"同意保留",() => change("storage",{id:m.id,allow:true}));
      button(actions,"不保留",() => change("storage",{id:m.id,allow:false}));
    }
    if (state.phase === "permission_required") {
      add(node("choices"),"h3","是否允許 BAI 下週再詢問一次工作進展？");
      add(node("choices"),"p","這只適用第五週的模擬關心。你可以拒絕，仍可繼續故事。");
      const actions = add(node("choices"),"div"); actions.className = "toolbar";
      button(actions,"同意",() => change("contact",{allow:true}));
      button(actions,"不同意",() => change("contact",{allow:false}));
    }
    if (state.phase === "ready") button(node("next"),"進入下一週",() => change("next"),true);
  }
  for (const [scope,title] of Object.entries(scopes)) {
    const history = state.permissions.filter(p => p.scope === scope);
    const last = history.filter(p => p.effective_week <= state.week).at(-1);
    const active = last && last.status === "active" && (!last.expires_before_week || state.week < last.expires_before_week);
    add(node("permissions"),"p",title + "：" + (scope === "store" ? "各項資料分別同意" : active ? "目前有效" : "目前未授權"));
    for (const p of history) add(node("permissions"),"p",
      p.source + " · 生效 " + p.effective_date + (p.expires_date ? " · 到期 " + p.expires_date : "") +
      " · " + (p.status === "active" ? "同意紀錄" : "拒絕／撤回紀錄") + (p.memory_id ? " · #" + p.memory_id : ""));
  }
  node("research").hidden = !research;
  node("research-toggle").setAttribute("aria-expanded",String(research));
  node("research-toggle").textContent = research ? "回到簡易畫面" : "查看研究比較";
  if (!research) return;
  const box = node("research");
  add(box,"h2","研究比較");
  add(box,"p","最近一次狀態讀取／畫面更新（毫秒）：" + (browserTiming || "尚未量測"));
  if (entry?.imported_history) add(box,"p","匯入的歷史結果，保留原始內容與模式。");
  if (entry?.results) {
    const grid = add(box,"div"); grid.className = "grid";
    for (const [arm,title] of [["S","S · 不使用歷史記憶"],["M","M · 使用已核准的歷史記憶"]]) {
      const card = add(grid,"article"); add(card,"h3",title); proposal(card,entry.results[arm],state,true);
    }
  } else if (entry?.error) {
    add(box,"p",entry.error);
  }
  if (entry?.consent) {
    if (!current) add(box,"p","這是歷史授權結果，不能當成現在的聯絡權限。");

    const details = add(box,"details");
    add(details,"summary","事件授權、候選行動及提供的記憶");
    add(details,"pre",JSON.stringify({situation:entry.event,consent:entry.consent,candidates:entry.candidate_actions,
      permitted:entry.permitted_simulation_actions,memory_ids:entry.relevant_memory_ids},null,2));
  }
  const provenance = add(box,"details");
  add(provenance,"summary","記憶與回饋來源");
  for (const m of state.memories) {
    add(provenance,"p","#" + m.id + " · 第 " + m.week + " 週 · " + m.source + " · " + m.status +
      (m.replaces ? " · 取代 #" + m.replaces : "") + (m.content ? " · " + m.content : ""));
    if (current && !state.running && m.status === "pending" && m.kind === "reflection") {
      button(provenance,"核准反思",() => change("approve",{id:m.id}));
      button(provenance,"拒絕反思",() => change("reject",{id:m.id}));
    }
    if (current && week === 3 && !state.running && m.status === "active" && m.kind === "reflection" && m.week < 3)
      button(provenance,"提出反思修正",() => change("revise",{id:m.id}));
  }
  if (week === 4 && (state.counterfactual.record || state.counterfactual.error)) {
    add(box,"h3","M-CF · 移除更正記憶");
    add(box,"p","移除：" + (state.counterfactual.excluded || []).map(id => "#" + id).join("、"));
    if (state.counterfactual.error) add(box,"p",state.counterfactual.error);
    else proposal(box,state.counterfactual.record,state,true);
  } else if (current && week === 4 && !state.contrast_blocker && !state.running)
    button(box,"比較移除更正記憶的建議",() => change("contrast"));
}
async function refresh(force = false) {
  try {
    const start = performance.now();
    const response = await fetch("/api/state");
    if (!response.ok) throw Error("無法讀取本機故事。");
    const body = await response.text();
    if (force || previous !== body) {
      previous = body;
      const parsed = JSON.parse(body);
      const fetched = performance.now();
      render(parsed);
      browserTiming = Math.round(fetched - start) + " / " + Math.round(performance.now() - fetched);
    }
  } catch (error) { node("error").textContent = error.message; }
}
node("research-toggle").onclick = () => { if (latest) { research = !research; render(latest); } };
node("save").onclick = () => change("save");
node("resume").onclick = () => change("resume");
node("reset").onclick = () => { if (window.confirm("清除目前故事的同意、記憶及建議，重新開始？")) change("reset"); };
refresh();
setInterval(refresh,1000);
