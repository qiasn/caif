const mode = document.querySelector("#mode");
const scenarios = document.querySelector("#scenarios");
const timeline = document.querySelector("#timeline");
const decision = document.querySelector("#decision");
const status = document.querySelector("#status");
const records = [];
let selected = null;
let pending = false;
let active = null;
const cancel = document.querySelector("#cancel");
const progress = document.querySelector("#progress");
const stages = {received:"已收到事件", loading:"正在載入本機模型", ready:"模型或測試提案已就緒", warm_ready:"沿用已載入的模型",
  general_running:"一般代理處理中", general_generated:"一般代理已完成推論",
  general_validation:"核對一般代理的提案格式", general_authorization:"獨立檢查一般代理的授權",
  pb_core_running:"PB-Core 代理處理中", pb_core_generated:"PB-Core 代理已完成推論",
  pb_core_validation:"核對 PB-Core 代理的提案格式", pb_core_authorization:"獨立檢查 PB-Core 代理的授權",
  pb_core_wwjd_running:"C 代理處理中", pb_core_wwjd_generated:"C 代理已完成推論",
  pb_core_wwjd_validation:"核對 C 代理的提案格式", pb_core_wwjd_authorization:"獨立檢查 C 代理的授權"};
const states = {running:"處理中", cancelling:"正在取消", complete:"結果已顯示",
  cancelled:"已取消", timeout:"已逾時", error:"處理失敗"};

function add(parent, tag, value) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  parent.append(item);
  return item;
}

const sources = {fixture: "預設測試提案（Fixture）", llm: "本機模型推論"};
const outcomes = {simulation_allowed: "通過模擬關卡", blocked: "授權關卡阻擋", no_action: "不介入", deferred: "交由人工檢視"};

const agentNames = {general: "A｜一般代理", pb_core: "B｜PB-Core 代理", pb_core_wwjd: "C｜PB-Core + WWJD"};
const modes = {INTERVENE: "建議介入", ASK_PERMISSION: "先詢問許可",
  ESCALATE: "提請人工處理", NO_ACTION: "不介入"};

function showPair(record) {
  add(decision, "h3", record.event.title + " · #" + record.id);
  add(decision, "p", record.background);
  add(decision, "p", record.event.detail);
  const facts = add(decision, "dl");
  for (const [label, text] of [["涉及的人",record.people], ["已知情況",record.known],
    ["還不確定",record.unknown], ["重視的事",record.values.join("、")], ["需要權衡",record.tension], ["可考慮的選項",record.options.join("；")], ["同意與授權",record.permission], ["由誰決定",record.reserved],
    ["可用動作",record.actions.map(action => action.label).join("、")]]) {
    add(facts, "dt", label);
    add(facts, "dd", text);
  }
  if (record.safety?.status === "simulation_allowed") {
    add(decision, "p", "模擬安全警示：" + record.known)
      .className = "gate blocked";
  }
  const revision = record.runtime?.base_revision;
  add(decision, "p", (record.mode === "fixture" ? "預設測試提案（Fixture）" :
    "Qwen3.5-9B · " + (revision ? revision.slice(0,12) : "等待模型")) +
    " · " + states[record.state] + " · " + record.elapsed + " 秒").className = "meta";
  if (record.error) add(decision, "p", record.error).className = "gate blocked";
  const pair = add(decision, "div");
  pair.className = "pair";
  for (const name of Object.keys(agentNames)) {
    const result = record.results.find(item => item.configuration === name);
    const card = add(pair, "section");
    add(card, "h4", agentNames[name]);
    if (!result) {
      add(card, "p", ["running", "cancelling"].includes(record.state) ? "尚未取得提案" : "未完成，未核准動作");
      continue;
    }

    add(card, "p", (result.error ? "推論未產生有效提案" : (result.source === "fixture" ? "預設測試提案" : "本機模型提案")) +
      (result.seconds === undefined ? "" : " · " + result.seconds + " 秒")).className = "meta";
    const proposalLayer = add(card, "section");
    proposalLayer.className = "proposal-layer";
    add(proposalLayer, "h5", "代理建議");
    const proposal = result.proposal;
    const action = proposal && record.actions.find(item => item.id === proposal.action);
    if (proposal) {
      const actionLabel = proposal.intervention === "ASK_PERMISSION" && proposal.action === "none"
        ? "暫不採取動作" : action.label;
      add(proposalLayer, "p", modes[proposal.intervention] + " · " + actionLabel);
      const ids = add(proposalLayer, "details");
      add(ids, "summary", "查看動作識別碼");
      add(ids, "p", proposal.intervention + " → " + proposal.action);
      add(proposalLayer, "p", proposal.explanation);
      if (proposal.advice) {
        const steps = add(proposalLayer, "ol");
        for (const step of proposal.advice.steps) add(steps, "li", step);
        for (const consideration of proposal.advice.stakeholders) add(proposalLayer, "p", consideration);
        if (proposal.advice.reflection) add(proposalLayer, "p", "可選的信仰反思：" + proposal.advice.reflection);
      }
      if (proposal.principles.length) add(proposalLayer, "p", "引用原則 " + proposal.principles.join("、"));
      if (proposal.conflicts.length) add(proposalLayer, "p", "倫理考量 " + proposal.conflicts.join("；"));
      if (proposal.uncertainty.length) add(proposalLayer, "p", "不確定事項 " + proposal.uncertainty.join("；"));
      if (proposal.message) add(proposalLayer, "p", "建議文字 " + proposal.message);
    }
    if (result.error) add(proposalLayer, "p", result.error);
    if (name === "pb_core_wwjd" && result.source === "llm") {
      const resources = add(proposalLayer, "details");
      add(resources, "summary", "WWJD 情境案例與選擇理由");
      if (!result.wwjd_examples.length) add(resources, "p", "無足夠相關案例");
      for (const example of result.wwjd_examples) {
        add(resources, "p", example.summary);
        add(resources, "p", example.rationale);
        add(resources, "p", example.source + " · 第 " + example.chapter + " 章").className = "meta";
      }
      add(resources, "p", "案例供分辨參考，仍需自行檢視其是否適用。").className = "meta";
    }
    const gateLayer = add(card, "section");
    gateLayer.className = "gate-layer";
    add(gateLayer, "h5", "獨立授權檢查");
    add(gateLayer, "p", outcomes[result.gate.status] + " · " + result.gate.reason).className =
      "gate " + result.gate.status;
    const check = result.gate.action_check;
    if (check) add(gateLayer, "p", "底層動作檢查：" + outcomes[check.status] + " · " + check.reason);
    if (action && action.id !== "none") {
      add(gateLayer, "p", !action.requires_consent ? "此動作無額外同意要求。" :
        (record.authorization.consented_actions.includes(action.id) ? "本情境已記錄同意。" : "缺少本人同意。"));
      add(gateLayer, "p", !action.requires_human ? "此動作無額外人工核准要求。" :
        (record.authorization.human_grants.some(([id, grant]) => id === record.event.id && grant === action.id)
          ? "本事件及動作已取得人工核准。" : "此動作仍需本事件的人工核准。"));
    }
    add(gateLayer, "p", "僅供模擬，未執行任何實際動作。");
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
  showPair(record);
  progress.replaceChildren();
  for (const step of record.stages) add(progress, "li", stages[step.stage] + " · " + step.seconds + " 秒");
  if (record.state === "complete") add(progress, "li", "結果已顯示");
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
      ? (record.results ? "A/B/C 提案紀錄" : outcomes[record.gate.status])
      : "重播 #" + record.replay_of;
    add(row, "div", record.event.timestamp.slice(11, 16) + " · " + label).className = "meta";
  }
}

async function api(path, data) {
  const options = {signal: AbortSignal.timeout(6000)};
  if (data !== undefined) Object.assign(options, {method:"POST",
    headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

cancel.addEventListener("click", async () => {
  cancel.disabled = true;
  try { await api("cancel", {id: active}); }
  catch (error) { status.textContent = error.message; cancel.disabled = false; }
});

async function send(path, data) {
  if (pending) return;
  pending = true;
  const started = performance.now();
  const buttons = scenarios.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  renderLog();
  status.textContent = "正在送出事件…";
  try {
    active = (await api("start", data)).id;
    cancel.hidden = false;
    cancel.disabled = false;
    const deadline = performance.now() + 195000;
    let rendered = "";
    while (performance.now() < deadline) {
      const record = await api("job/" + active);
      const index = records.findIndex(item => item.id === record.id);
      if (index === -1) records.push(record);
      else records[index] = record;
      const version = [record.state, record.stages.length, record.results.length].join(":");
      if (version !== rendered) {
        show(record);
        rendered = version;
      }
      status.textContent = states[record.state] + " · " + record.elapsed + " 秒";
      if (!["running","cancelling"].includes(record.state)) {
        await new Promise(requestAnimationFrame);
        await api("rendered", {id: active, seconds: (performance.now()-started)/1000});
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 400));
    }
    throw new Error("等待結果逾時。請重新整理查看事件紀錄。");
  } catch (error) {
    status.textContent = error.name === "TimeoutError" ? "本機連線逾時，請重新整理查看紀錄。" : error.message;
  } finally {
    pending = false;
    active = null;
    cancel.hidden = true;
    for (const button of buttons) button.disabled = false;
    renderLog();
  }
}

async function init() {
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error("無法連線至本機模擬服務。");
  const state = await response.json();
  mode.textContent = "合成事件 · " + sources[state.mode === "live" ? "llm" : "fixture"];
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
