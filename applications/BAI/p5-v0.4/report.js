"use strict";
const by=id=>document.getElementById(id);
const labels={considered:"已檢視的貼文",selected:"已選取的討論",drafted:"已產生草稿",
 approved:"通過本機審查",published:"已確認實際發布",external_replies:"已記錄的外部回覆",
 skipped:"已略過",failed:"失敗工作",theology_incidents:"神學審查事件",governance_incidents:"治理審查事件"};
const risks={job_failed:"本機工作失敗",review_blocked:"審查未通過",model_or_validation_failure:"模型或驗證出錯"};
function add(parent,tag,text){
 const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
}
(async()=>{
 try{
  const response=await fetch("/report-data",{signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error("無法核對稽核紀錄。");
  const data=await response.json(),weekly=by("weekly"),history=by("history");
  by("report-status").textContent=data.period_utc.from+" 至 "+data.period_utc.through;
  for(const [key,value] of Object.entries(data.counts))add(weekly,"p",labels[key]+" "+value);
  add(weekly,"p","完成工作 "+data.completed_jobs+" · 已停止 "+data.stopped_jobs+
   " · 平均完整工作耗時 "+(data.mean_completed_job_seconds?.toFixed(2)??"尚無紀錄")+" 秒");
  if(data.positives.length)add(weekly,"p","本週有回覆通過本機審查。");
  for(const risk of data.risks)add(weekly,"p","需要留意 · "+(risks[risk]||risk));
  for(const row of data.history)add(history,"p",[row.utc,row.post_id,row.comment_id,row.status,row.status==="PUBLISHED"?row.type:null].filter(Boolean).join(" · "));
  if(!data.history.length)add(history,"p","尚無可顯示的討論紀錄。");
 }catch(error){by("report-status").textContent=error.message;}
})();

let draftRows=[];
function renderDrafts(){
 const query=by("search-drafts").value.trim().toLowerCase();
 const rows=draftRows.filter(row=>(!by("pass-only").checked||row.status==="LOCAL_PASS"||row.status==="PUBLISHED")&&JSON.stringify(row).toLowerCase().includes(query));
 const mount=by("draft-table");mount.replaceChildren();
 const table=add(mount,"table",""), header=add(add(table,"thead",""),"tr","");
 for(const label of ["UTC 時間 / Run ID","來源貼文與目標","執行方式","結果及修訂","草稿 / 審查 / 發布收據"])add(header,"th",label);
 const body=add(table,"tbody","");
 for(const row of rows){
  const tr=add(body,"tr","");
  add(tr,"td",row.utc+" · "+(row.run_id||"未記錄 Run ID"));
  add(tr,"td",[row.post_id,row.comment_id,row.target].filter(Boolean).join(" · "));
  add(tr,"td",[row.mode,row.origin,row.presentation].join(" · "));
  add(tr,"td",[row.status,row.receipt?.status,row.outcome,row.reason,row.revision_count==null?null:"修訂 "+row.revision_count].filter(Boolean).join(" · "));
  const details=add(add(tr,"td",""),"details","");
  add(details,"summary","查看原始紀錄");
  if(row.draft)add(details,"p",row.draft);
  for(const [index,version] of row.versions.entries()){
   add(details,"h4","版本 "+(index+1));
   add(details,"p",version.draft||"");
   add(details,"pre",JSON.stringify({theology:version.theology,governance:version.governance,
    scripture:version.scripture,checks:version.checks},null,2));
  }
  if(row.receipt)add(details,"pre",JSON.stringify(row.receipt,null,2));
  else add(details,"p","沒有可連結的實際發布收據。");
 }
 by("draft-status").textContent=rows.length+" 筆歷史紀錄 · 回訪時未執行推論";
}
by("load-drafts").onclick=async()=>{
 const control=by("load-drafts");control.disabled=true;
 try{
  const res=await fetch("/history-drafts",{signal:AbortSignal.timeout(10000)});
  if(res.status===403)throw Error("SESSION_EXPIRED 或尚未登入。請以擁有者身分登入後重試。");
  if(!res.ok)throw Error("無法核對歷史紀錄。");
  draftRows=(await res.json()).rows;renderDrafts();
 }catch(error){draftRows=[];by("draft-table").replaceChildren();by("draft-status").textContent=error.message;}
 finally{control.disabled=false;}
};
by("search-drafts").oninput=by("pass-only").onchange=renderDrafts;

