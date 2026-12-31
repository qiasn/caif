"use strict";
const by=id=>document.getElementById(id);
const phases={startup_knowledge:"驗證 PB-Core 與經文",loading_model:"載入本機模型",observe:"觀察公開貼文",
 select:"篩選貼文",decide:"判斷是否回應",relevance:"核對相關性",knowledge:"準備政策資料",
 draft:"產生草稿",theology:"神學審查",governance:"治理審查",deterministic:"確定性檢查",revision:"修訂",record:"保存結果"};
let previous="";
function add(parent,tag,text){
 const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
}
async function update(){
 try{
  const response=await fetch("/state54",{signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error("無法讀取本機狀態。");
  const state=await response.json();
  by("state").textContent=[state.state,phases[state.stage],state.stage?state.elapsed_seconds+" 秒":"", "Publisher DISABLED"].filter(Boolean).join(" · ");
  if(state.error)by("message").textContent=state.error;
  by("login").hidden=state.authenticated;
  by("mission").hidden=!state.authenticated||!!state.mission;
  by("start").disabled=!state.authenticated||!state.mission||state.state==="BUSY"||!state.enabled||!state.startup_ready;
  by("stop").disabled=!state.authenticated||!state.enabled;
  by("mission-state").textContent=state.authenticated?
   "管理工作階段剩餘 "+state.session_seconds+" 秒"+(state.enabled?"":" · 已緊急停止"):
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
 }catch(e){by("message").textContent=e.message;by("start").disabled=true;}
}
async function action(path,data={}){
 by("message").textContent="";
 try{
  const response=await fetch(path,{method:"POST",body:JSON.stringify(data),signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error((await response.json()).error);
 }catch(e){by("message").textContent=e.message;}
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
by("start").onclick=()=>action("/cycle");
by("stop").onclick=()=>action("/stop");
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
