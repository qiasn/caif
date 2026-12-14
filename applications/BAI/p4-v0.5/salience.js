"use strict";
const baseRender = render;
let metrics, metricsFailed = false;
const methods = {A:"最新記憶法", B:"原來檢索法", C:"倫理重要性檢索法"};
const reasons = {expired:"已過期", revoked:"已撤回", cleared:"已清除", superseded:"已取代",
  pending:"待核准", review_required:"待複核", no_decision_feature_match:"與本次決策的要點不符",
  topic_outside_query:"情境不符", overridden_by_current_facts:"已由本週事實更新",
  unauthorized_scope:"未授權", out_of_p43_scope:"不在本次範圍", eligible:"符合檢索條件"};
render = function(next) {
  baseRender(next);
  if (next.record) {
    const box = byId("answer");
    const fixture = next.record.results.M.mode === "fixture";
    add(box,"p",next.application_version + " · " + next.retrieval_version + " · 本次伺服器工作階段紀錄");
    if (fixture) add(box,"p","固定示範：已執行記憶檢索，但 S 與 M 均未向模型傳送提示。");
  }
  if (!showResearch && !next.record && !next.stage) {
    button(byId("controls"),"查看研究比較",() => {showResearch = true; render(next);});
  }
  if (!showResearch) return;
  byId("research").hidden = false;
  const box = byId("research");
  const panel = add(box,"details");
  panel.open = true;
  add(panel,"summary","倫理記憶檢索比較");
  for (const method of ["A","B","C"]) {
    add(panel,"h3",methods[method]);
    const result = next.retrieval_comparison?.[method];
    if (result) {
      for (const row of result.selected) add(panel,"p",row.id + " · " + row.description + " · " + row.reason);
      if (!result.selected.length) add(panel,"p","沒有選取記憶。");
      const excluded = add(panel,"details");
      add(excluded,"summary","未選取與排除原因");
      for (const [id,reason] of Object.entries(result.exclusions)) add(excluded,"p",id + " · " + (reasons[reason] || reason));
    } else add(panel,"p","尚未指定虛構進度檔。");
  }
  if (next.record) {
    const evidence = add(box,"section");
    add(evidence,"h3","S／M 的實際模型輸入");
    for (const [arm,result] of Object.entries(next.record.results)) {
      const isFixture = result.mode === "fixture";
      const ids = result.supplied_ids.filter(id => id.startsWith("MEM-"));
      add(evidence,"p",arm + " · " + (isFixture ? "FIXTURE（無模型呼叫）" : "LIVE（模型產出）") +
        " · 實際提供的記憶：" + (ids.join("、") || "無"));
      if (!isFixture) add(evidence,"p","提示 SHA-256：" + (result.prompt_sha256 || "未產生"));
    }
    add(evidence,"p","以上為本次伺服器工作階段保留的結果；重看不會再次推論。檢索選取不等於已傳送。");
  }
  const bench = add(box,"details");
  bench.open = true;
  add(bench,"summary","30／100／300 筆合成記憶：實測 CPU 基準");
  if (!metrics) {
    add(bench,"p",metricsFailed ? "無法載入實測結果。" : "正在載入實測結果。");
    return;
  }
  add(bench,"p","實測結果，每個規模六題。Precision@5 以五個位置為分母；未滿五筆的空位計入分母。");
  const pct = n => (100*n).toFixed(1) + "%";
  for (const size of ["30","100","300"]) {
    add(bench,"h3",size + " 筆");
    for (const method of ["A","B","C"]) {
      const row = metrics[size][method];
      add(bench,"p",methods[method] + " · Precision@5 " + pct(row.precision_at_5) + " · Recall@5 " +
        pct(row.recall) + " · 關鍵召回 " + pct(row.critical_recall) + " · 禁用記憶命中 " + row.violations +
        " · CPU 中位 " + row.latency_us.toFixed(1) + " μs · " + row.query_count + " 題");
      const details = add(bench,"details");
      add(details,"summary",methods[method] + "：各題關鍵記憶與排除紀錄");
      for (const q of row.queries) {
        const excluded = Object.entries(q.excluded_prohibited).map(([id,reason])=>id + "（" + (reasons[reason] || reason) + "）");
        add(details,"p",q.query + " · 已選關鍵 ID：" + (q.selected_critical_ids.join("、") || "無") +
          " · 已排除的禁用 ID：" + (excluded.join("、") || "無"));
      }
    }
  }
};
fetch("/api/benchmark").then(r=> {
  if (!r.ok) throw Error("benchmark");
  return r.json();
}).then(data=>{metrics=data;if(state)render(state);}).catch(()=>{metricsFailed=true;if(state)render(state);});
