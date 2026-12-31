"use strict";
const by=id=>document.getElementById(id);
const phases={startup_knowledge:"驗證 PB-Core 與經文",loading_model:"載入本機模型",observe:"觀察公開貼文",
 select:"篩選貼文",decide:"判斷是否回應",relevance:"核對相關性",knowledge:"準備政策資料",
 draft:"產生草稿",theology:"神學審查",governance:"治理審查",deterministic:"確定性檢查",revision:"修訂",record:"保存結果"};
let previous="", pollBusy=false, actionBusy=false, latestSequence=0, lastViewed="", connectionLost=false;
const statuses={READY:"等待執行",RUNNING:"處理中",STOP_REQUESTED:"已收到停止請求，等待目前呼叫結束",
 STOPPED:"已停止",COMPLETED:"已完成",FAILED:"失敗，無須繼續等待"};
function add(parent,tag,text){
 const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
}
async function update(){
 if(pollBusy)return;
 pollBusy=true;
 const sequence=++latestSequence;
 try{
  const response=await fetch("/state54",{signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error("無法讀取本機狀態。");
  const state=await response.json();
  if(sequence!==latestSequence)return;
  if(connectionLost){
   by("message").textContent="";
   connectionLost=false;
  }
  const active=["RUNNING","STOP_REQUESTED"].includes(state.state);
  const job=state.job;
  by("job-details").textContent=JSON.stringify({job,startup:state.startup,next_eligible_seconds:state.next_eligible_seconds},null,2);
  by("state").textContent=[state.state,statuses[state.state],phases[state.stage||job?.stage],active?state.elapsed_seconds+" 秒":"", "Publisher DISABLED"].filter(Boolean).join(" · ");
  if(state.error)by("message").textContent=state.error;
  if(state.authenticated&&job?.job_id&&job.updated_at&&lastViewed!==job.updated_at){
   lastViewed=job.updated_at;
   fetch("/job-view",{method:"POST",body:JSON.stringify({job_id:job.job_id,updated_at:job.updated_at,displayed_at:new Date().toISOString()}),
    signal:AbortSignal.timeout(8000)}).catch(()=>{});
  }
  by("login").hidden=state.authenticated;
  if(active&&job?.mode)by("mode").value=job.mode;
  by("mode").disabled=active;
  by("manual-source-panel").hidden=by("mode").value!=="manual";
  const source=by("manual-source"),selectedSource=source.value;
  const sourceKey=JSON.stringify(state.saved_sources||[]);
  if(source.dataset.sources!==sourceKey){
   source.dataset.sources=sourceKey;
   source.replaceChildren();
   add(source,"option","依任務選取來源").value="";
   for(const row of state.saved_sources||[])add(source,"option",row.title).value=row.id;
   if((state.saved_sources||[]).some(row=>row.id===selectedSource))source.value=selectedSource;
  }
  source.disabled=active||state.mission?.scope==="public";
  by("advance").disabled=!state.authenticated||!state.manual_waiting||state.state!=="RUNNING";
  by("manual-trace").textContent=JSON.stringify(state.manual_trace||[],null,2);
  if(state.manual_waiting)by("message").textContent="已暫停在階段邊界。請查看資料後按「執行下一階段」。";
  by("mission").hidden=!state.authenticated||!!state.mission;
  by("start").disabled=!state.authenticated||active||!state.enabled||!state.startup_ready||state.next_eligible_seconds>0;
  by("stop").disabled=!state.authenticated||!state.enabled||state.state==="STOP_REQUESTED";
  by("recover").disabled=!state.authenticated||state.enabled||active;
  by("recover").hidden=!state.authenticated||state.enabled;
  by("next-action").textContent=!state.authenticated?"請登入一次。模型載入期間也可以登入。":
   state.manual_waiting?"請查看階段資料，再按「執行下一階段」或停止。":
   active?"已登入。請等待目前工作結束。":
   !state.enabled?"本機操作已停止。請先按「恢復本機操作」。":
   !state.startup_ready?"模型啟動未完成或失敗，請查看上方狀態。":
   state.next_eligible_seconds>0?"請等待讀取間隔。":
   "按「執行一次自動循環」查看自動選取、草稿與審查結果。預設使用保存的貼文。";
  by("mission-state").textContent=state.authenticated?
   "管理工作階段剩餘 "+state.session_seconds+" 秒"+(state.enabled?"":" · 已緊急停止")+
      (state.next_eligible_seconds?" · 下次可讀取 "+state.next_eligible_seconds+" 秒":""):
   "請先登入設定任務。";
  const snapshot=JSON.stringify(state.result);
  if(snapshot===previous)return;
  previous=snapshot;
  const output=by("result");output.replaceChildren();
  if(!state.result)return;
  const r=state.result;
  add(output,"h2","本機循環結果");
  add(output,"p","觀察 "+r.considered+" · 選取 "+r.selected+" · 略過 "+r.skipped+
      " · 本機回覆 "+r.local_replies+" · 教育草稿 "+r.educational_drafts+
      " · 審查錯誤 "+r.reviewer_errors+" · 逾時 "+r.reviewer_timeouts);
  add(output,"p","循環 "+r.seconds.toFixed(2)+" 秒 · GPU 推論 "+r.gpu_seconds.toFixed(2)+" 秒");
  for(const item of r.items){
   const card=add(output,"article","");
   add(card,"h3",item.post_id+" · "+item.status);
   if(item.review?.final)add(card,"p",item.review.final);
   if(item.reason)add(card,"p",item.reason);
   for(const version of item.review?.versions||[]){
    for(const review of [version.theology,version.governance]){
     if(review?.operation_error)add(card,"p","UNAVAILABLE · "+review.operation_error.code+" · "+review.operation_error.detail);
    }
   }
   if(item.review?.operation_error)add(card,"p",item.review.operation_error.detail);
   const diagnostics=add(card,"details","");
   add(diagnostics,"summary","審查及修訂紀錄");
   add(diagnostics,"pre",JSON.stringify(item,null,2));
  }
 }catch(e){
  if(sequence!==latestSequence)return;
  connectionLost=true;
  by("state").textContent="CONNECTION ERROR · 無法確認工作狀態";
  by("message").textContent="頁面將重新連線；此連線錯誤不代表工作已停止。";
  by("start").disabled=true;
 }finally{pollBusy=false;}
}
async function action(path,data={}){
 if(actionBusy&&path!=="/stop")return;
 actionBusy=true;
 if(path==="/login")by("login-submit").disabled=true;
 ++latestSequence;
 by("message").textContent="";
 try{
  const response=await fetch(path,{method:"POST",body:JSON.stringify(data),signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error((await response.json()).error);
 }catch(e){by("message").textContent=e.message;}
 actionBusy=false;
 if(path==="/login")by("login-submit").disabled=false;
 await update();
}
by("login").onsubmit=event=>{
 event.preventDefault();const input=by("phrase"),phrase=input.value;input.value="";
 action("/login",{phrase});
};
by("mission").onsubmit=event=>{
 event.preventDefault();
 action("/mission",{scope:by("scope").value,strategies:new FormData(by("mission")).getAll("strategy")});
};
by("mode").onchange=()=>{by("manual-source-panel").hidden=by("mode").value!=="manual";};
by("advance").onclick=()=>action("/manual-advance");
by("start").onclick=()=>action("/cycle",{
 mode:by("mode").value,
 post_id:by("mode").value==="manual"&&!by("manual-source").disabled?by("manual-source").value||null:null
});
by("stop").onclick=()=>action("/stop");
by("recover").onclick=()=>action("/recover");
by("replay").ontoggle=async()=>{
 if(!by("replay").open)return;
 const out=by("recordings");out.replaceChildren();
 try{
  const response=await fetch("/replay",{signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error("無法讀取回放。");
  for(const run of (await response.json()).runs){
   add(out,"h3",run.label+" · "+run.title);
   add(out,"p",run.draft);
  }
 }catch(e){add(out,"p",e.message);}
};
update();setInterval(update,1600);
