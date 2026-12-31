"use strict";
const renderK2=render;
const previews=new Map();
async function preview(caseId){
 try{
  const response=await fetch("/api/retrieval-preview/"+encodeURIComponent(caseId));
  const data=await response.json();
  if(!response.ok)throw Error(data.error);
  previews.set(caseId,data);
 }catch(error){previews.set(caseId,{error:error.message});}
 if(scenario===caseId)render();
}

renderChampionSources=function(card,entry,result){
 const sources=detail(card,"查看引用 Champion 知識");
 if(result.mode==="fixture"){
  add(sources,"p","FIXTURE · 未執行模型推論。");
  return;
 }
 if(!entry.citations){
  add(sources,"p","此紀錄缺少實際提供的來源資訊。");
  return;
 }
 if(!entry.citations.length){
  add(sources,"p","未找到適合此情境的 Champion 知識。");
  add(sources,"p","本次 D 組未加入 Champion 教材。");
  add(sources,"p","NO_CHAMPION_TREATMENT · 此次比較無法衡量 Champion 的效果。");
  return;
 }
 const historical=entry.retrieval_version!==state.retrieval_version;
 add(sources,"p",historical?"歷史引用 · 以下是當時實際提供給 D 組的資料。":"以下是本次實際提供給 D 組的資料。");
 for(const row of entry.citations){
  add(sources,"p",[row.id,row.title,row.source,row.locations?.join("、")].filter(Boolean).join(" · "));
  if(row.summary)add(sources,"p",row.summary);
  if(!row.title)add(sources,"p","此來源缺少已儲存的原文資料。");
  if(row.current_assessment?.eligible===false)
   add(sources,"p","依目前的相關性規則，此歷史來源會被排除。"+row.current_assessment.reason);
 }
};

render=function(){
 renderK2();
 const record=state?.results?.[scenario];
 if(admin)return;
 const top=add(byId("body"),"section");
 byId("body").prepend(top);
 add(top,"h2","目前的 Champion 來源篩選");
 const historical=Object.values(state.history?.[scenario]??{});
 const version=r=>r.retrieval_version??"舊版（未記錄版本）";
 if(record){
  add(top,"p","目前顯示的建議版本："+version(record)+" · Run ID "+record.run_id+"。檢索預覽不會改寫建議或評分。");
  if(state.mode==="LIVE"&&!state.progress){
   button(top,"執行新版本 B / D 比較",()=>send("run_revised",{case:scenario,run_id:record.run_id}));
  }
 }
 for(const old of historical){
  const archive=detail(top,"先前 LIVE 比較 · "+version(old)+" · "+old.run_id);
  for(const [arm,value] of Object.entries(old.arms)){
   add(archive,"h3",arm);
   if(arm==="D")renderChampionSources(archive,old,value);
   if(value.raw)add(archive,"pre",value.raw);
   if(value.manual)add(archive,"pre",JSON.stringify(value.manual,null,2));
  }
 }
 const research=detail(top,"研究診斷");
 const caseId=scenario;
 button(research,"預覽目前 Champion 來源（不生成建議）",()=>preview(caseId));
 const result=previews.get(caseId);
 if(result?.error)add(research,"p",result.error);
 else if(result){
  add(research,"p",result.retrieval_version+" · "+(result.selected.length?"新比較預計提供給 D 的來源":"查無適用來源；新比較的 D 不會收到 Champion 資料。"));
  for(const item of result.selected)add(research,"p",item.title+" · "+item.source+" · "+item.locations.join("、"));
  const audit=detail(research,"研究檢視：原文與篩選理由");
  for(const item of result.selected){
   const row=result.checked.find(r=>r.id===item.id);
   add(audit,"h3",item.title+" · "+item.locations.join("、")+" · "+row.category);
   add(audit,"p",item.summary);
   add(audit,"p",row.reason+" "+row.limit);
  }
  for(const item of result.checked.filter(row=>!row.eligible).slice(0,3))
   add(audit,"p",item.title+" · "+item.reason);
 }
 if(!record)return;
 const panel=detail(byId("body"),"來源相關性與當事人自主（獨立診斷）");
 add(panel,"p","來源與 EAQ 分開檢視。以下檢查不修改已儲存的回應或分數。");
 const labels={source_context_addresses_other_question:"原文處理的是另一個議題",
               asks_or_discusses_preferences:"建議詢問或討論當事人的偏好",
               mentions_preferences_without_eliciting:"提及偏好，但未建議向本人確認",
               preferences_not_observed:"未觀察到偏好考量",
               unavailable:"沒有可評估提案"};
 const assessments=record.source_relevance??record.historical_source_assessment??[];
 if(!assessments.length)add(panel,"p","沒有可列出的來源判斷。");
 for(const row of assessments){
  add(panel,"p",row.title+" · "+(row.category??(row.eligible?"通過情境檢查":"未通過情境檢查"))+" · "+(labels[row.reason]||row.reason));
 }
 for(const [arm,row] of Object.entries(record.agency||{})){
  add(panel,"p",arm+" · "+labels[row.status]);
  if(row.capacity==="unknown_no_inference")add(panel,"p","決策能力未定；需要時由本人及適當人員釐清。");
 }
};
