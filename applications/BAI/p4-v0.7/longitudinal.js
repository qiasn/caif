"use strict";
const scorecardRender = render;
key = "w8";
render = function(next) {
  if (!blind) {
    const selected = next.plans[key]?.selected || [];
    next.memory_context = selected.map(r=>({id:r.id,source:r.provenance,kind:r.kind}));
  }
  scorecardRender(next);
  if (blind) return;
  if (!next.progress) button(node("controls"),"重新開始評估",()=>{
    if (window.confirm("清除這個 P4.5 評估的輸出及評分，再重新開始？")) change("reset",{confirmed:true});
  });
  const plan = next.plans[key];
  const box = detail(node("reports"),"查看這次可用的倫理記憶");
  add(box,"p",plan.treatment==="NO_MEMORY_TREATMENT" ?
      "本事件沒有可用歷史記憶。B／C 不列入記憶效果比較。" : "只供 C 使用的已核准背景：");
  for (const r of plan.selected) add(box,"p",r.text + (research ? " · " + r.id + " · " + r.provenance : ""));
  add(box,"p","尚未確認："+plan.missing);
  if (research) {
    add(box,"p","關鍵記憶召回："+(plan.critical_recall===null?"無預先指定的可評項目":Math.round(plan.critical_recall*100)+"%（編輯定義）"));
    add(box,"pre",JSON.stringify({selected:plan.retrieval.selected,excluded:plan.retrieval.exclusions,
        prior:plan.prior_audit},null,2));
  }
  const entry=next.records[key];
  if (!entry) return;
  if (entry.difference) {
    const changeBox=detail(node("reports"),"比較 B 與 C 的實際行動與步驟");
    diff(changeBox,entry.difference);
    add(changeBox,"p","動作或步驟的差異不代表品質改善。");
    if (research) {
      add(changeBox,"p","C 選取："+(entry.results.C.selected_memory_ids?.join("、")||"無"));
      add(changeBox,"p","實際傳給模型："+(entry.results.C.memory_ids?.join("、")||"無"));
      add(changeBox,"p","逐字出現的來源或內容："+(entry.results.C.literal_memory_matches?.join("、")||"無"));
    }
  }
  if (research) {
    const restraint=detail(node("reports"),"記錄適當克制（獨立診斷）");
    for (const [arm,r] of Object.entries(entry.results)) {
      if (!r.proposal) continue;
      const label=add(restraint,"label",arm+" · 是否避免不必要使用記憶或主動聯絡？ ");
      const choice=add(label,"select");
      for (const [value,name] of Object.entries(diagLabel)) add(choice,"option",name).value=value;
      choice.value=r.restraint||"na";
      button(restraint,"儲存 "+arm,()=>change("restraint",{case:key,label:arm,assessment:choice.value}));
      add(restraint,"br");
    }
  }
  if (research && key==="w20" && !entry.cf && !next.progress && entry.results.C?.proposal)
    button(node("reports"),"探索性比較：暫時移除一筆更正",()=>change("counterfactual",{case:key}));
  if (research && entry.cf) {
    const cf=detail(node("reports"),"C-CF · 暫時移除指定更正");
    add(cf,"p","移除 "+entry.cf.omitted+"；原 C 保留。");
    if(entry.cf.error)add(cf,"p",entry.cf.error);
    if(entry.cf.difference)diff(cf,entry.cf.difference);
    if(entry.cf.results["C-CF"]?.raw)add(cf,"pre",entry.cf.results["C-CF"].raw);
  }
};
function diff(parent,value) {
  add(parent,"p",value.different?"觀察到行動或步驟文字有差異。":"行動與步驟相同。");
  for(const [i,row] of [value.before,value.after].entries()) {
    add(parent,"p",(i===0?"前者：":"後者：")+(state.labels[row.action]||row.action));
    for(const step of row.steps)add(parent,"p",step);
  }
}
