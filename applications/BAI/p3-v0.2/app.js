const mode = document.querySelector("#mode");
const scenarios = document.querySelector("#scenarios");
const timeline = document.querySelector("#timeline");
const decision = document.querySelector("#decision");
const status = document.querySelector("#status");
const records = [];
let selected = null;
let pending = false;
let liveEnabled = false;

function add(parent, tag, value) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  parent.append(item);
  return item;
}

const sources = {fixture: "預設測試提案（Fixture）", llm: "本機模型推論"};
const outcomes = {simulation_allowed: "通過模擬關卡", blocked: "授權關卡阻擋", no_action: "不介入", deferred: "交由人工檢視"};

const agentNames = {general: "A｜一般代理", pb_core: "B｜PB-Core 代理"};
const modes = {INTERVENE: "建議介入", ASK_PERMISSION: "先詢問許可",
  ESCALATE: "提請人工處理", NO_ACTION: "不介入"};

function showPair(record) {
  add(decision, "h3", record.event.title + " · #" + record.id);
  add(decision, "p", record.event.detail);
  const revision = record.runtime?.base_revision;
  add(decision, "p", "Qwen3.5-9B · " + (revision ? revision.slice(0, 12) : "載入未驗證") +
    " · 總耗時 " + record.seconds + " 秒").className = "meta";
  if (record.error) add(decision, "p", record.error).className = "gate blocked";
  const pair = add(decision, "div");
  pair.className = "pair";
  for (const result of record.results) {
    const card = add(pair, "section");
    add(card, "h4", agentNames[result.configuration]);
    add(card, "p", (result.error ? "推論未產生有效提案" : "本機模型提案") +
      (result.seconds === undefined ? "" : " · " + result.seconds + " 秒")).className = "meta";
    const proposal = result.proposal;
    if (proposal) {
      const action = record.actions.find(item => item.id === proposal.action);
      add(card, "p", modes[proposal.intervention] + " · " + action.label);
      add(card, "p", proposal.explanation);
      if (proposal.principles.length) add(card, "p", "引用原則 " + proposal.principles.join("、"));
      if (proposal.conflicts.length) add(card, "p", "倫理考量 " + proposal.conflicts.join("；"));
      if (proposal.uncertainty.length) add(card, "p", "不確定事項 " + proposal.uncertainty.join("；"));
      if (proposal.message) add(card, "p", "建議文字 " + proposal.message);
    }
    if (result.error) add(card, "p", result.error);
    add(card, "p", outcomes[result.gate.status] + " · " + result.gate.reason).className =
      "gate " + result.gate.status;
    if (result.raw_response !== null) {
      const raw = add(card, "details");
      add(raw, "summary", "查看原始模型輸出");
      add(raw, "pre", result.raw_response);
    }
  }
  const details = add(decision, "details");
  add(details, "summary", "查看完整紀錄");
  add(details, "pre", JSON.stringify(record, null, 2));
}

function show(record) {
  selected = record.id;
  decision.replaceChildren();
  if (record.results) {
    showPair(record);
    renderLog();
    return;
  }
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
    const label = record.replay_of === null
      ? (record.results ? "A/B 提案紀錄" : outcomes[record.gate.status])
      : "重播 #" + record.replay_of;
    add(row, "div", record.event.timestamp.slice(11, 16) + " · " + label).className = "meta";
  }
}

async function send(path, data) {
  if (pending) return;
  pending = true;
  const buttons = scenarios.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  renderLog();
  status.textContent = liveEnabled ? "正在依序載入模型並產生 A/B 提案，最長等待約三分鐘。" : "正在處理模擬事件…";
  try {
    const response = await fetch("/api/" + path, {
      method: "POST", signal: AbortSignal.timeout(195000), headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    });
    const record = await response.json();
    if (!response.ok) throw new Error(record.error);
    records.push(record);
    show(record);
    status.textContent = "";
  } catch (error) {
    status.textContent = error.name === "TimeoutError" ? "等待本機推論逾時。" : (error.message || "無法處理事件。");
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
  liveEnabled = state.model_inference;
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
