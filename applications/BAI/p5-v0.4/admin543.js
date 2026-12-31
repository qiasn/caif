"use strict";
const by=id=>document.getElementById(id);
const phases={startup_knowledge:"驗證 PB-Core 與經文",loading_model:"載入本機模型",observe:"觀察公開貼文",
 select:"篩選貼文",decide:"判斷是否回應",relevance:"核對相關性",knowledge:"準備政策資料",
 draft:"產生草稿",theology:"神學審查",governance:"治理審查",deterministic:"確定性檢查",revision:"修訂",record:"保存結果"};
let currentPause=null, previous="", pollBusy=false, actionBusy=false, latestSequence=0, lastViewed="", connectionLost=false;
const statuses={IDLE:"等待執行",PAUSED_FOR_INSPECTION:"等待工程師檢查",READY:"等待執行",RUNNING:"處理中",STOP_REQUESTED:"已收到停止請求，等待目前呼叫結束",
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
  const active=["RUNNING","PAUSED_FOR_INSPECTION","STOP_REQUESTED"].includes(state.state);
  const job=state.job;
  by("job-details").textContent=JSON.stringify({job,startup:state.startup,next_eligible_seconds:state.next_eligible_seconds},null,2);
  if(state.authenticated)sessionStorage.setItem("bai-owner-seen","yes");
  const expired=!state.authenticated&&(state.authentication==="SESSION_EXPIRED"||sessionStorage.getItem("bai-owner-seen")==="yes");
  by("state").textContent=[state.state,statuses[state.state],phases[state.stage||job?.stage],expired?"SESSION_EXPIRED · 請重新登入以接續":"", "Publisher DISABLED"].filter(Boolean).join(" · ");
  if(state.error)by("message").textContent=(state.state==="STOPPED"?"CANCELLED · ":state.state==="FAILED"?(state.result?.reviewer_errors?"REVIEWER_UNAVAILABLE · ":"ACTUAL_FAILURE · "):"")+state.error;
  if(state.authenticated&&job?.job_id&&job.updated_at&&lastViewed!==job.updated_at){
   lastViewed=job.updated_at;
   fetch("/job-view",{method:"POST",body:JSON.stringify({job_id:job.job_id,updated_at:job.updated_at,displayed_at:new Date().toISOString()}),
    signal:AbortSignal.timeout(8000)}).catch(()=>{});
  }
  by("login").hidden=state.authenticated;
  if(active&&job?.mode)by("mode").value=job.mode;
  by("mode").disabled=active;
  by("manual-source-panel").hidden=by("mode").value!=="manual";
  renderEngineer(state,active);
  currentPause=state.state==="PAUSED_FOR_INSPECTION"&&state.authenticated?
   {job_id:job.job_id,pause_at:job.updated_at}:null;
  by("advance").disabled=!currentPause||actionBusy;
  by("advance-hint").textContent=!state.authenticated?"請先登入。":currentPause?
   "已暫停。按此執行目前階段。":active?"正在執行，等到下一個暫停點才可繼續。":"目前沒有等待確認的階段。";
  const sec=v=>typeof v==="number"?v.toFixed(2)+" 秒":"未記錄";
  by("timing").textContent=job?
   "實際執行 "+sec(state.timing?.execution_seconds)+" · 等待工程師 "+sec(state.timing?.inspection_seconds)
   +" · 總經過 "+sec(state.timing?.wall_seconds):"";
  if(state.authenticated&&state.result)by("timing").textContent+=" · GPU 推論 "+sec(state.result.gpu_seconds);
  by("manual-trace").textContent=JSON.stringify(state.manual_trace||[],null,2);
  
  by("mission").hidden=!state.authenticated||!!state.mission;
  by("start").hidden=by("mode").value==="manual";
  by("start").disabled=!state.authenticated||active||!state.enabled||!state.startup_ready||state.next_eligible_seconds>0;
  by("stop").disabled=!state.authenticated||!state.enabled||state.state==="STOP_REQUESTED";
  by("recover").disabled=!state.authenticated||state.enabled||active;
  by("recover").hidden=!state.authenticated||state.enabled;
  by("next-action").textContent=!state.authenticated?(expired?"管理工作階段已到期。重新登入可接續原工作並查看結果。":"請登入。模型載入期間也可以登入。"):
   currentPause?"請確認目前階段，再按「執行下一階段」或停止。":
   active?"已登入。請等待目前工作結束。":
   !state.enabled?"本機操作已停止。請先按「恢復本機操作」。":
   !state.startup_ready?"模型啟動未完成或失敗，請查看上方狀態。":
   state.next_eligible_seconds>0?"請等待讀取間隔。":
   by("mode").value==="manual"?"選擇操作及目標，或查看本次工作結果。":
   "按「執行一次自動循環」查看自動選取、草稿與審查結果。預設使用保存的貼文。";
  by("mission-state").textContent=state.authenticated?
   "管理工作階段剩餘 "+state.session_seconds+" 秒"+(state.enabled?"":" · 已緊急停止")+
      (state.next_eligible_seconds?" · 下次可讀取 "+state.next_eligible_seconds+" 秒":""):
   "請先登入設定任務。";
  const snapshot=JSON.stringify([job?.job_id,state.result]);
  if(snapshot===previous)return;
  previous=snapshot;
  const output=by("result");output.replaceChildren();
  if(!state.result)return;
  const r=state.result;
  add(output,"h2","本機循環結果");
  add(output,"p","觀察 "+r.considered+" · 選取 "+r.selected+" · 略過 "+r.skipped+
      " · 本機回覆 "+r.local_replies+" · 教育草稿 "+r.educational_drafts+
      " · 審查錯誤 "+r.reviewer_errors+" · 逾時 "+r.reviewer_timeouts);
  add(output,"p","循環 "+r.seconds.toFixed(2)+" 秒（循環總耗時） · GPU 推論 "+r.gpu_seconds.toFixed(2)+" 秒");
  for(const item of r.items){
   const card=add(output,"article","");
   const unavailable=item.review?.versions?.some(v=>[v.theology,v.governance].some(r=>r?.decision==="unavailable"));
   const label=unavailable?"REVIEWER_UNAVAILABLE":item.outcome||(item.reason||item.status).toUpperCase();
   add(card,"h3",item.post_id+" · "+label);
   if(item.review?.final)add(card,"p",item.review.final);
   if(item.reason)add(card,"p",item.reason);
   for(const [index,version] of (item.review?.versions||[]).entries()){
    const revision=add(card,"details","");
    revision.open=index===item.review.versions.length-1;
    add(revision,"summary","草稿版本 "+(index+1));
    add(revision,"p",version.draft);
    for(const [label,review] of [["神學審查",version.theology],["治理審查",version.governance]]){
     const state={pass:"PASS",revise:"FAIL · 可修訂",stop:"FAIL · 停止",unavailable:"UNAVAILABLE · 服務未能完成審查",
      unattributed:"UNRESOLVED · 無法核對審查所引文字"};
     add(revision,"p",label+" · "+(review?state[review.decision]||review.decision:"未執行"));
     if(review?.operation_error)add(revision,"p",review.operation_error.code+" · "+review.operation_error.detail);
     if(review?.finding?.correction)add(revision,"p","修訂建議："+review.finding.correction);
    }
    for(const reference of version.scripture||[])add(revision,"p",reference.reference+" · "+reference.status);
    for(const finding of version.scripture_findings||[])add(revision,"p",finding.code+" · "+finding.correction);
   }
   if(item.review?.operation_error)add(card,"p",item.review.operation_error.detail);
   const diagnostics=add(card,"details","");
   add(diagnostics,"summary","審查及修訂紀錄");
   add(diagnostics,"pre",JSON.stringify(item,null,2));
   if(item.edit_of){
    const prior=add(card,"details","");
    add(prior,"summary","上一次草稿與審查");
    prior.ontoggle=async()=>{
     if(!prior.open||prior.dataset.loading)return;
     prior.dataset.loading="yes";
     try{
      const res=await fetch("/engineer/history/"+item.edit_of,{signal:AbortSignal.timeout(8000)});
      const body=await res.json();
      if(!res.ok)throw Error(body.error);
      add(prior,"pre",JSON.stringify(body,null,2));
     }catch(error){add(prior,"p",error.message);}
    };
   }
  }
 }catch(e){
  if(sequence!==latestSequence)return;
  connectionLost=true;
  if(state.authenticated)sessionStorage.setItem("bai-owner-seen","yes");
  const expired=!state.authenticated&&(state.authentication==="SESSION_EXPIRED"||sessionStorage.getItem("bai-owner-seen")==="yes");
  by("state").textContent="CONNECTION ERROR · 無法確認工作狀態";
  by("message").textContent="頁面將重新連線；此連線錯誤不代表工作已停止。";
  by("start").disabled=true;by("advance").disabled=true;currentPause=null;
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
by("mode").onchange=()=>{by("manual-source-panel").hidden=by("mode").value!=="manual";by("start").hidden=by("mode").value==="manual";};
by("advance").onclick=()=>{
 if(!currentPause||actionBusy)return;
 const expected=currentPause;currentPause=null;by("advance").disabled=true;
 action("/manual-advance",expected);
};
by("start").onclick=()=>action("/cycle");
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
let observedThread=null, editorJob=null, engineerBusy=false, lastState=null;
function renderEngineer(state,active){
 lastState=state;
 const kind=by("engineer-action").value;
 const publicMode=kind!=="education";
 const commentMode=by("engineer-target").value==="comment";
 by("engineer-query").hidden=kind!=="search";
 by("engineer-topic-label").hidden=publicMode;
 by("engineer-read").hidden=!publicMode;
 by("engineer-target-panel").hidden=!publicMode;
 by("engineer-comments").hidden=!publicMode||!commentMode;
 const available=state.authenticated&&state.enabled&&!active&&!engineerBusy;
 const hasTarget=!publicMode||(observedThread===by("engineer-post").value&&(!commentMode||!!by("engineer-comment").value));
 by("engineer-read").disabled=!available||(kind==="search"&&!by("engineer-query").value.trim());
 by("engineer-thread").disabled=!available||!by("engineer-post").value;
 for(const id of ["engineer-action","engineer-topic","engineer-query","engineer-post","engineer-target","engineer-comment"])by(id).disabled=!available;
 by("engineer-run").disabled=!available||!state.startup_ready||!hasTarget;
 const draft=state.result?.items?.[0]?.review?.versions?.at(-1)?.draft;
 const canEdit=state.authenticated&&state.job?.status==="COMPLETED"&&state.job?.mode==="manual"&&!!draft;
 by("engineer-editor").hidden=!canEdit;
 if(canEdit&&editorJob!==state.job.job_id){
  editorJob=state.job.job_id;by("engineer-text").value=draft;
 }
 by("engineer-edit").disabled=!available||!canEdit||!by("engineer-text").value.trim()||by("engineer-text").value===draft;
 by("engineer-note").textContent=engineerBusy?"本機請求處理中…":!state.authenticated?"請先以擁有者身分登入。":
  active?"請查看目前工作階段。":!state.enabled?"已停止。":!state.startup_ready?"模型尚未就緒。":
  !hasTarget?"請先讀取討論串並選定回覆目標。":"本機工作。發布已停用。";
}
function refreshEngineer(){if(lastState)renderEngineer(lastState,["RUNNING","PAUSED_FOR_INSPECTION","STOP_REQUESTED"].includes(lastState.state));}
function clearThread(){
 observedThread=null;by("engineer-source").textContent="";by("engineer-comment").replaceChildren();
 by("engineer-comment-status").textContent="";refreshEngineer();
}
async function engineer(path,data,display){
 if(engineerBusy)return;
 engineerBusy=true;refreshEngineer();
 try{
  const res=await fetch(path,{method:"POST",body:JSON.stringify(data),signal:AbortSignal.timeout(40000)});
  const result=await res.json();
  if(!res.ok)throw Error(result.error);
  display?.(result);
  by("message").textContent="";
 }catch(e){by("message").textContent=e.message;}
 finally{engineerBusy=false;refreshEngineer();await update();}
}
by("engineer-action").onchange=()=>{by("engineer-post").replaceChildren();clearThread();};
by("engineer-post").onchange=clearThread;
by("engineer-query").oninput=by("engineer-target").onchange=by("engineer-comment").onchange=by("engineer-text").oninput=refreshEngineer;
by("engineer-read").onclick=()=>engineer("/engineer/posts",{
 query:by("engineer-action").value==="search"?by("engineer-query").value.trim():null
},result=>{
 const select=by("engineer-post");select.replaceChildren();
 add(select,"option",result.posts.length?"選擇貼文":"沒有找到貼文").value="";
 for(const row of result.posts)add(select,"option",row.title).value=row.id;
 clearThread();
});
by("engineer-thread").onclick=()=>engineer("/engineer/thread",{post_id:by("engineer-post").value},result=>{
 observedThread=result.thread.id;
 by("engineer-source").textContent=result.thread.title+"\n"+result.thread.content;
 const select=by("engineer-comment");select.replaceChildren();add(select,"option","選擇留言").value="";
 for(const row of result.comments.filter(row=>row.eligible))add(select,"option",row.content.slice(0,150)).value=row.id;
 const count=result.comments.filter(row=>row.eligible).length;
 by("engineer-comment-status").textContent=count?count+" 則留言可選。":"未找到直接回覆 CAIF-BAI 的留言。仍可回覆原始貼文。";
 select.onchange=()=>{const row=result.comments.find(row=>row.id===select.value);
  by("engineer-source").textContent=result.thread.title+"\n"+result.thread.content+(row?"\n\n"+row.content:"");refreshEngineer();};
});
by("engineer-run").onclick=()=>engineer("/engineer/run",{action:by("engineer-action").value,topic:by("engineer-topic").value,post_id:by("engineer-post").value,
 target:by("engineer-target").value,comment_id:by("engineer-target").value==="comment"?by("engineer-comment").value:null});
by("engineer-edit").onclick=()=>engineer("/engineer/edit",{job_id:editorJob,text:by("engineer-text").value});
update();setInterval(update,1600);
