"use strict";
const byId = id => document.getElementById(id);
let state, showResearch = false, busy = false, oldBody;
function add(box, tag, text = "") {
  const elem = document.createElement(tag);
  elem.textContent = text;
  box.append(elem);
  return elem;
}
function button(box, label, action, primary = false) {
  const b = add(box,"button",label);
  b.type = "button";
  b.onclick = action;
  if (primary) b.className = "primary";
  return b;
}
async function change(operation) {
  if (busy) return;
  busy = true;
  byId("error").textContent = "";
  try {
    const response = await fetch("/api/change",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({operation})});
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    await refresh();
  } catch (error) { byId("error").textContent = error.message; }
  finally { busy = false; }
}
const reasons = {active:"有效", cleared:"已清除", expired:"已過期", revoked:"已撤回",
  superseded:"已取代", pending:"等待核准", review_required:"需重新確認", irrelevant:"情境不符",
  budget:"超出記憶上限", older_location:"舊偏好已由當前陳述更新", eligible:"符合檢索條件",
  scope_mismatch:"超出授權範圍", registry_only_this_milestone:"僅供登錄", rights_or_approval_missing:"權利或核准未確認"};
function provenance(box, r, evidence) {
  const eligible = evidence.registry.filter(item => item.eligibility === "eligible");
  const supplied = new Set(r.supplied_ids);
  const policy = r.mode === "LIVE" && r.system_sha256 ? evidence.registry.filter(item => item.category === "PB_CORE") : [];
  const selected = new Set([...supplied,...policy.map(item => item.id)]);
  const proposal = r.proposal;
  const named = proposal ? [...new Set([...(r.mentioned_ids || []),...proposal.principles])] : [];
  const text = proposal ? [proposal.explanation,proposal.message,...(proposal.advice?.steps || [])].join("\n") : "";
  const quoted = evidence.provided.filter(item => supplied.has(item.id) && item.text && text.includes(item.text));
  add(box,"p","符合檢索條件：" + (eligible.map(item => item.id).join("、") || "無"));
  add(box,"p","實際提供的參考資料：" + ([...supplied].join("、") || "無"));
  if (policy.length) add(box,"p","共同系統框架：" + policy.map(item => item.id).join("、"));
  add(box,"p","建議明確列出的編號：" + (named.join("、") || "無"));
  add(box,"p","建議逐字出現的已提供內容：" + (quoted.map(item => item.id).join("、") || "未觀察到"));
  add(box,"p","符合條件但未提供：" + (eligible.filter(item => !selected.has(item.id)).map(item => item.id).join("、") || "無"));
  add(box,"p","未通過篩選：" + (evidence.registry.filter(item => item.eligibility !== "eligible" && !selected.has(item.id))
    .map(item => item.id + "（" + (reasons[item.eligibility] || item.eligibility) + "）").join("、") || "無"));
  add(box,"p","明列或逐字引用可核對；改述或來源對建議的影響仍需人工判斷。");
}
function advice(box, r, technical = false) {
  if (r.error) add(box,"p","推論未完成：" + r.error);
  const p = r.proposal;
  if (p && (technical || r.gate.status !== "blocked")) {
    add(box,"h3",state.labels[p.action] || p.action);
    if (p.message) add(box,"p",p.message);
    add(box,"h3","為什麼這樣建議？");
    add(box,"p",p.explanation);
    if (p.advice?.steps?.length) {
      const list = add(box,"ol");
      for (const step of p.advice.steps) add(list,"li",step);
    }
    if (p.uncertainty.length) add(box,"p","待確認：" + p.uncertainty.join("、"));
  }
  add(box,"p","獨立授權：" + r.gate.reason);
  if (technical) {
    provenance(box,r,state.record.evidence);
    const raw = add(box,"details");
    add(raw,"summary","查看原始提案與參數");
    add(raw,"pre",JSON.stringify({prompt_sha256:r.prompt_sha256,system_sha256:r.system_sha256,
      settings:r.settings,seed:r.seed,generation:r.generation},null,2));
    if (r.raw) add(raw,"pre",r.raw);
  }
}
function render(next) {
  state = next;
  const basisOpen = byId("basis").open;
  for (const id of ["story","controls","answer","explanation","research"]) byId(id).replaceChildren();
  byId("mode").textContent = state.mode === "LIVE" ? "LIVE — Qwen3.5-9B" : "FIXTURE — 固定示範，無模型推論";
  byId("status").textContent = state.stage || (state.record ? "建議已完成。" : "");
  byId("error").textContent = state.error || "";
  add(byId("story"),"h2",state.event.title);
  add(byId("story"),"p",state.event.event);
  add(byId("story"),"p","虛構示範。BAI 不代替你作決定，也不會聯絡任何人。");
  add(byId("story"),"p","可供這次示範參考的核准記憶：" + state.memory_count + " 項。");
  const controls = byId("controls");
  if (!state.stage && !state.record) button(controls,"查看 BAI 建議",() => change("run"),true);
  if (state.checkpoint && !state.stage) {
    if (state.record) button(controls,"儲存目前進度",() => change("save"));
    button(controls,"繼續上次進度",() => change("resume"));
  }
  byId("basis").hidden = !state.record;
  byId("research").hidden = !showResearch || !state.record;
  if (!state.record) return;
  button(controls,showResearch ? "回到簡易畫面" : "查看研究比較",() => {showResearch = !showResearch; render(state);});
  advice(byId("answer"),state.record.results.M);
  const e = state.record.evidence;
  const basis = byId("explanation");
  add(basis,"h3","與這次抉擇有關的考量");
  for (const [id,label] of Object.entries(e.conflict.principles)) add(basis,"p",id + " · " + label);
  for (const tension of e.conflict.tensions) add(basis,"p",tension);
  for (const option of e.conflict.options) add(basis,"p",option);
  add(basis,"p","仍待了解：" + e.conflict.unknowns.join("、"));
  add(basis,"p",e.conflict.decision_owner);
  const memory = e.provided.filter(r => r.category === "PERSONAL_MEMORY");
  if (memory.length) {
    add(basis,"h3",state.mode === "LIVE" ? "符合檢索條件的已核准資訊（實際提供項目見研究比較）" : "可用的已核准資訊（此為固定示範）");
    for (const m of memory) add(basis,"p",m.text);
  }
  add(basis,"p","WWJD 未提供案例。 " + e.wwjd.reason);
  add(basis,"p","經文地址：" + e.citations.map(c => c.input).join("、") + "。地址驗證與解釋、應用是不同的事。");
  byId("basis").open = basisOpen;
  if (showResearch) {
    const section = byId("research");
    const grid = add(section,"div"); grid.className = "grid";
    for (const [arm,title] of [["S","S · 本週與共同來源"],["M","M · 本週、共同來源與核准記憶"]]) {
      const card = add(grid,"article"); add(card,"h2",title); advice(card,state.record.results[arm],true);
    }
    const audit = add(section,"details");
    add(audit,"summary","查看目前的記憶篩選與關係");
    for (const row of state.retrieval_audit?.memory || []) {
      add(audit,"p",row.id + " · 第 " + row.week + " 週 · " + (row.previously_approved ? "曾核准" : "沒有核准紀錄") +
        " · " + (reasons[row.reason] || row.reason));
    }
    if (state.retrieval_audit) {
      add(audit,"pre",JSON.stringify(state.retrieval_audit.edges,null,2));
      add(audit,"p","原推論的登錄與關係保留在下方；此區顯示目前的稽核。");
    }
    const detail = add(section,"details");
    add(detail,"summary","查看登錄、權利、關係與診斷");
    add(detail,"pre",JSON.stringify({registry:e.registry, edges:e.edges, references:e.citations,
      conflicts:e.conflict,wwjd:e.wwjd,scorecard:e.scorecard},null,2));
  }
}
async function refresh() {
  try {
    const response = await fetch("/api/state");
    if (!response.ok) throw Error("無法讀取狀態。");
    const body = await response.text();
    if (oldBody !== body) { oldBody = body; render(JSON.parse(body)); }
  } catch (error) { byId("error").textContent = error.message; }
}
refresh();
setInterval(refresh,1000);
