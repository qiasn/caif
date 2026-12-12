const mode = document.querySelector("#mode");
const scenarios = document.querySelector("#scenarios");
const timeline = document.querySelector("#timeline");
const decision = document.querySelector("#decision");
const status = document.querySelector("#status");
const records = [];
let selected = null;
let pending = false;

function add(parent, tag, value) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  parent.append(item);
  return item;
}

const sources = {fixture: "預設測試提案（Fixture）", llm: "本機模型推論"};
const outcomes = {simulation_allowed: "通過模擬關卡", blocked: "授權關卡阻擋", no_action: "不介入"};

function show(record) {
  selected = record.id;
  decision.replaceChildren();
  const {event, gate, actions, authorization, policy} = record;
  const proposal = record.decision;
  add(decision, "h3", event.title + " · #" + record.id);
  add(decision, "p", event.detail);
  add(decision, "p", "模擬時間 " + event.timestamp).className = "meta";
  add(decision, "p", outcomes[gate.status] + " · " + gate.reason).className = "gate " + gate.status;

  const fields = add(decision, "dl");
  for (const [label, value] of [
    ["提案來源", sources[record.decision_source] ?? "未知來源"],
    ["是否建議介入", proposal.intervene ? "是" : "否"],
    ["建議動作", actions.find(action => action.id === proposal.proposed_action)?.label ?? proposal.proposed_action],
    ["PB-Core 原則", proposal.principles.join("、") || "未標示"],
    ["倫理衝突", proposal.ethical_conflicts.join("；")],
    ["安全與授權要求", proposal.safety_requirements.join("；")],
    ["情境中的同意", authorization.consented_actions.length ? "已有指定動作的同意" : "無指定動作的同意"],
    ["人工核准要求", actions.find(action => action.id === proposal.proposed_action)?.requires_human ? "需要人工核准" : "此情境無額外要求"],
    ["說明", proposal.explanation],
  ]) {
    add(fields, "dt", label);
    add(fields, "dd", value);
  }
  const details = add(decision, "details");
  add(details, "summary", "查看結構化紀錄 · " + policy.version);
  add(details, "pre", JSON.stringify(record, null, 2));
  renderLog();
}

function renderLog() {
  timeline.replaceChildren();
  if (!records.length) add(timeline, "li", "目前沒有事件。");
  for (const record of [...records].reverse()) {
    const row = add(timeline, "li");
    const view = add(row, "button", "#" + record.id + " " + record.event.title);
    view.type = "button";
    view.setAttribute("aria-pressed", String(record.id === selected));
    view.addEventListener("click", () => show(record));
    const replay = add(row, "button", "重播");
    replay.type = "button";
    replay.setAttribute("aria-label", "重播事件 " + record.id);
    replay.disabled = pending;
    replay.addEventListener("click", () => send("replay", {record_id: record.id}));
    const label = record.replay_of === null ? outcomes[record.gate.status] : "重播 #" + record.replay_of;
    add(row, "div", record.event.timestamp.slice(11, 16) + " · " + label).className = "meta";
  }
}

async function send(path, data) {
  if (pending) return;
  pending = true;
  const buttons = scenarios.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  renderLog();
  status.textContent = "正在處理模擬事件…";
  try {
    const response = await fetch("/api/" + path, {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    });
    const record = await response.json();
    if (!response.ok) throw new Error(record.error);
    records.push(record);
    show(record);
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message || "無法處理事件。";
  } finally {
    pending = false;
    for (const button of buttons) button.disabled = false;
    renderLog();
  }
}

async function init() {
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error("無法連線至本機模擬服務。");
  const state = await response.json();
  mode.textContent = "合成事件 · " + (sources[state.source] ?? "未知來源") +
    (state.model_inference ? "" : " · 未啟用模型推論");
  for (const family of state.families) {
    const button = add(scenarios, "button", family.title);
    button.type = "button";
    button.addEventListener("click", () => send("trigger", {family: family.id}));
  }
  records.push(...state.log);
  if (records.length) show(records.at(-1));
  else renderLog();
}
init().catch(error => { status.textContent = error.message; });
