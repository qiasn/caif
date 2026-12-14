"use strict";
const node = id => document.getElementById(id);
let selected, lastState, pending = false, lastBody;
const labels = {pending:"待審核", active:"已核准", superseded:"已取代", revoked:"已撤回",
  rejected:"已拒絕", cleared:"已清除", expired:"已失效", proposed:"已提出", approved:"已核准",
  reset:"重新開始", clear:"清除", week_started:"開始本週", fact:"事實", preference:"偏好",
  correction:"更正", feedback:"回饋", reflection:"代理反思", simulation_allowed:"允許畫面內模擬",
  blocked:"已阻擋", deferred:"待人工檢視", no_action:"不介入"};
function put(parent, tag, text) {
  const child = document.createElement(tag);
  child.textContent = text;
  parent.append(child);
  return child;
}
function button(parent, title, fn, disabled = false) {
  const b = put(parent, "button", title);
  b.type = "button";
  b.disabled = disabled;
  b.onclick = fn;
  return b;
}
async function change(data) {
  if (pending) return;
  pending = true;
  node("error").textContent = "";
  try {
    const response = await fetch("/api/change", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    if (data.operation === "start") selected = data.week;
    if (data.operation === "reset") selected = undefined;
    await refresh(true);
  } catch (err) {
    node("error").textContent = err.message;
  } finally { pending = false; }
}
function panel(parent, arm, r, state) {
  const box = put(parent, "article", "");
  put(box, "h3", arm === "S" ? "S｜本週資訊" : "M｜本週資訊與核准記憶");
  const p = r.proposal;
  if (p) {
    put(box, "p", state.actions[p.action]);
    put(box, "p", p.explanation);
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
  if (r.error) put(box, "p", r.error);
  put(box, "p", "獨立授權：" + (labels[r.gate.status] || r.gate.status) + "。 " + r.gate.reason);
  if (arm === "M") {
    put(box, "p", r.memory_ids.length ? "本次使用的核准記憶：" : "本次沒有使用核准記憶。");
    for (const id of r.memory_ids) {
      const item = state.memories.find(m => m.id === id);
      put(box, "p", item?.content || "此項內容已撤銷或取代。");
    }
  }
  const details = put(box, "details", "");
  put(details, "summary", "查看技術紀錄與原始輸出");
  put(details, "pre", JSON.stringify({memory_ids:r.memory_ids, prompt_sha256:r.prompt_sha256,
    system_sha256:r.system_sha256, generation:r.generation, seconds:r.seconds}, null, 2));
  if (r.raw) put(details, "pre", r.raw);
}
function render(s) {
  lastState = s;
  node("mode").textContent = s.mode === "LIVE" ? "LIVE｜本機模型推論" : "測試資料｜固定示範，無模型推論";
  for (const id of ["timeline", "answers", "memory", "audit", "feedback"]) node(id).replaceChildren();
  s.timeline.forEach((title, i) => {
    const week = i + 1;
    button(node("timeline"), s.records[week] ? "重看 " + title : title,
      () => s.records[week] ? (selected = week, render(lastState)) : change({operation:"start", week}),
      !s.records[week] && (s.running || week !== s.week + 1));
  });
  const review = selected || s.week;
  const r = s.records[review];
  node("event-title").textContent = s.timeline[(r ? review : s.week) - 1] || "準備開始";
  node("event").textContent = r?.event || s.event || "";
  node("facts").textContent = r?.facts || s.facts || "";
  node("status").textContent = r?.status === "running" ? "處理中：" + (r.arm || "準備本機工作程序")
    : r?.status === "complete" ? "比較紀錄｜第 " + review + " 週" : r?.error || "";
  if (r?.results) for (const arm of ["S", "M"]) panel(node("answers"), arm, r.results[arm], s);
  for (const [choice, title] of [["accepted", "可以採用"], ["rejected", "暫不採用"], ["corrected", "先納入配偶意願"]]) {
    if (choice === "corrected" && s.week !== 3) continue;
    button(node("feedback"), title, () => change({operation:"feedback", choice}), s.running || !s.records[s.week]?.results);
  }
  for (const m of s.memories) {
    if (!m.content) continue;
    const entry = put(node("memory"), "article", "");
    put(entry, "h3", labels[m.kind] + " · " + labels[m.status]);
    put(entry, "p", m.content);
    const provenance = put(entry, "details", "");
    put(provenance, "summary", "查看來源與同意範圍");
    put(provenance, "p", "#" + m.id + " · 第 " + m.week + " 週 · " + m.source + " · " + m.verification);
    put(provenance, "p", m.scope + " · " + m.retention + (m.replaces ? " · 取代 #" + m.replaces : ""));
    const operations = m.status === "pending" ? [["approve", m.replaces ? "核准並取代舊記憶" : "核准"], ["reject", "拒絕"]]
      : [["revoke", "撤回"]];
    const controls = put(entry, "div", "");
    controls.className = "buttons";
    for (const [operation, title] of operations) button(controls, title, () => change({operation,id:m.id}), s.running);
  }
  for (const a of s.audit) put(node("audit"), "p", a.at + " · " + (labels[a.operation] || a.operation) +
    (a.memory_id ? " #" + a.memory_id : " · 第 " + a.week + " 週"));
  node("reset").disabled = node("clear").disabled = s.running;
}
async function refresh(force = false) {
  try {
    const response = await fetch("/api/state");
    if (!response.ok) throw Error("無法讀取本機狀態。");
    const body = await response.text();
    if (force || body !== lastBody) {
      lastBody = body;
      render(JSON.parse(body));
    }
  } catch (err) { node("error").textContent = err.message; }
}
node("clear").onclick = () => { if (window.confirm("清除本故事的記憶及目前可重看的比較紀錄？")) change({operation:"clear"}); };
node("reset").onclick = () => { if (window.confirm("清除本故事的記憶並回到第一週？")) change({operation:"reset"}); };
refresh();
setInterval(refresh, 1000);
