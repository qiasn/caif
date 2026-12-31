"use strict";
(() => {
 const by=id=>document.getElementById(id);
 const set=(id,text)=>{by(id).textContent=text;};
 const stages={startup_knowledge:"正在核對 PB-Core 與本機經文",loading_model:"正在載入並驗證本機模型",knowledge:"正在準備經文與政策資料",deterministic:"正在驗證確定性關卡",queued:"已排入本機審查",reading:"正在讀取討論串",relevance:"正在判斷與貼文的相關性",
  draft:"正在產生草稿",theology:"正在進行神學審查",governance:"正在進行治理及經文檢查",
  revision:"正在修訂並重新驗證",saving:"正在儲存本機候選",verifying_destination:"正在核對目前發布目標",
  publishing:"正在提交已授權的回覆"};
 let state=null, pending="", threadSignature="", outputSignature="", mode="original";
 const add=(parent,tag,text)=>{
  const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
 };
 function control(id,help,reason){
  by(id).disabled=!!reason;
  set(help,reason);
 }
 function controls(){
  const busy=!!pending||!!state?.busy;
  const active=state?.emergency_enabled;
  const candidate=state?.candidate;
  const passing=candidate?.review.status==="LOCAL_PASS"&&!candidate.publication;
  const authorized=passing&&state.authorized_candidate===candidate.id;
  const cooling=state?.read_cooldown>0?"請等候讀取間隔 "+state.read_cooldown+" 秒。":"";
  const loading=busy?"正在執行操作，請稍候。":"";
  const offline=!state?"尚未連接本機伺服器。":"";
  by("thread-progress").hidden=!busy;
  set("thread-readiness",!state?"ERROR · 無法確認本機狀態":busy?"BUSY · 本機處理中":
   state.readiness==="ERROR"?"ERROR · 請查看下方原因":"READY · "+(state.model_ready?"本機模型已載入":"下一次推論會載入模型"));
  const stage=stages[state?.stage]||(pending?"等待伺服器回應":"本機工作進行中");
  set("thread-stage",stage+" · "+(state?.elapsed_seconds??0)+" 秒");
  by("thread-mode").disabled=busy;
  by("thread-comment").disabled=busy;
  by("comment-selection").hidden=mode!=="comment";
  control("thread-load","thread-load-help",offline||loading||(!active?"緊急停用已啟動。":"")||
   (!by("thread-post").value.trim()?"請輸入公開貼文 ID。":"")||cooling);
  control("thread-step","prepare-help",offline||loading||(state?.startup_failed?"啟動檢查失敗，請查看原因並重新啟動。":"")||(!active?"緊急停用已啟動。":"")||
   (!state?.target?"請先選擇有效的回覆目標。":""));
  const authReason=offline||loading||(!active?"緊急停用已啟動。":"")||
   (!state?.owner_controls?"Publisher DISABLED · 啟動時需要 --owner-controls。":"")||
   (!state?.target?"請先選擇有效的回覆目標。":"")||
   (candidate?.publication?"這份候選已有發布結果。":"")||
   (state.publication_stop?"發布已停止（"+state.publication_stop+"）；仍可本機準備。":"")||
   (state.target_attempted?"此目標已有發布嘗試紀錄。":"")||
   (!candidate?"請先準備本機回覆。":"")||
   (!passing?"候選未通過審查，無法授權。":"")||
   (authorized?"這份候選已授權。":"");
  by("publisher-secret").disabled=!!authReason;
  control("publisher-enable","publisher-help",authReason||(!by("publisher-secret").value?"請輸入本機解鎖詞。":""));
  control("publisher-send","send-help",offline||loading||(!passing?"需要尚未發布的 LOCAL_PASS 候選。":"")||
   (!authorized?"Publisher DISABLED · 請先授權這份候選。":"")||cooling);
  control("publisher-stop","stop-help",offline||(!state?.scope?"目前沒有可撤銷的發布授權。":""));
 }
 function render(){
  const signature=JSON.stringify(state.thread);
  if(threadSignature!==signature){
   threadSignature=signature;
   const history=by("thread-history"),picker=by("thread-comment");
   history.replaceChildren();picker.replaceChildren();
   add(picker,"option","選擇回覆目標").value="";
   if(state.thread){
    add(history,"h3",state.thread.title);
    add(history,"p",state.thread.content);
    for(const row of Object.values(state.thread.comments)){
     const eligible=state.directed_ids.includes(row.id);
     add(history,"p",row.author+" · "+row.id+" · "+(eligible?"指向 CAIF-BAI":"不符合回覆條件")+" · "+row.content);
     if(eligible)add(picker,"option",row.author+" · "+row.id).value=row.id;
    }
   }
  }
  if(state.target){
   mode=state.target.mode;
   by("thread-mode").value=mode;
   if(mode==="comment")by("thread-comment").value=state.target.comment_id;
  }
  set("thread-help",mode==="comment"&&!state.directed_ids.length?
   "此頁沒有符合條件的留言。留言須提及 @CAIF-BAI 或直接回覆 CAIF-BAI。":
   mode==="original"?"回覆原始貼文時不需要選擇留言。":"只列出指向 CAIF-BAI 的留言。");
  set("publisher-status",state.authorized_candidate?"AUTHORIZED_TO_PUBLISH · Publisher ENABLED":"Publisher DISABLED");
  if(state.prepare_status==="failed"&&!state.busy)
   set("thread-message","本機準備失敗，已停止，無須繼續等待。"+(state.error?" "+state.error:""));
  else if(state.prepare_status==="skipped"&&!state.busy)
   set("thread-message","本機準備已結束，未產生可發布的回覆。"+(state.candidate?.review.reason?" "+state.candidate.review.reason:""));
  else if(state.prepare_status==="complete"&&!state.busy&&!state.error)
   set("thread-message","本機準備已完成，請查看下方候選。");
  else if(state.error)set("thread-message",state.error);
  const snapshot=JSON.stringify([state.candidate,state.authorized_candidate,state.history]);
  if(outputSignature!==snapshot){
   outputSignature=snapshot;
   const output=by("thread-output"), receipts=by("thread-receipts"), c=state.candidate;
   output.replaceChildren();receipts.replaceChildren();
   if(c){
    const final=c.review.versions?.at(-1);
    const status=c.publication?.status==="published"?"PUBLISHED":state.authorized_candidate===c.id?"AUTHORIZED_TO_PUBLISH":c.review.status;
    add(output,"h3",status);
    add(output,"p","目標 "+c.target.post_id+(c.target.comment_id?" · 留言 "+c.target.comment_id:" · 原始貼文"));
    add(output,"p",c.review.final||final?.draft||c.review.reason||"無草稿");
    const labels={identity_claim_not_addressed:"未明確將身分主張歸於原作者並表明不認同",
     acts_1_11_return_direction:"使徒行傳 1:11 的再來方向描述不準確"};
    const checks=(final?.checks||[]).map(code=>labels[code]||code);
    const scripture=final?.scripture?.map(ref=>ref.reference+" · "+ref.status).join("、");
    add(output,"p","神學 "+(final?.theology?.decision||"未完成")+" · 治理 "+(final?.governance?.decision||"未完成")+
     " · 經文 "+(scripture||"無已驗證經文")+" · 確定性關卡 "+(checks.join("、")||(final?"通過":"未完成")));
    for(const review of [final?.theology,final?.governance]){
     if(review?.operation_error)add(output,"p","UNAVAILABLE · "+review.operation_error.code+" · "+review.operation_error.detail);
    }
    if(c.review.operation_error)add(output,"p",c.review.operation_error.detail);
    add(output,"p",c.publication?.error||c.review.reason||
     (status==="LOCAL_PASS"?"符合本機審查。發布前仍須授權。":"候選 "+c.id));
    const detail=add(output,"details","");
    add(detail,"summary","草稿、修訂與治理明細");
    add(detail,"pre",JSON.stringify(c.review.versions,null,2));
   }
   for(const row of state.history)add(receipts,"p",[row.status,row.comment_id,row.error,row.post_id,row.parent_id].filter(Boolean).join(" · "));
  }
  if(state.startup_metrics||state.performance||state.api_timings?.length)
   set("thread-performance",JSON.stringify({startup:state.startup_metrics,latest:state.performance,api:state.api_timings},null,2));
  controls();
 }
 async function refresh(){
  try{
   const response=await fetch("/thread-state",{signal:AbortSignal.timeout(8000)});
   if(!response.ok)throw Error("無法取得本機發布狀態。");
   state=await response.json();
   render();
  }catch(e){
   state=null;
   set("thread-message","目前無法確認伺服器狀態。請檢查連線；頁面會繼續查詢。");
   controls();
  }
 }
 async function action(path,data){
  if(pending&&path!=="/publisher-stop")return;
  pending=path;
  set("thread-message","");
  controls();
  try{
   const response=await fetch(path,{method:"POST",signal:AbortSignal.timeout(8000),headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
   const result=await response.json();
   if(!response.ok)throw Error(result.error);
  }catch(e){set("thread-message",e.message);}
  finally{pending="";await refresh();}
 }
 function selectTarget(){
  mode=by("thread-mode").value;
  if(!state?.thread){controls();return;}
  action("/thread-select",{mode,post_id:state.thread.id,comment_id:mode==="comment"?by("thread-comment").value:null});
 }
 by("thread-mode").onchange=selectTarget;
 by("thread-comment").onchange=selectTarget;
 by("thread-post").oninput=controls;
 by("publisher-secret").oninput=controls;
 by("thread-load").onclick=()=>{
  mode="original";by("thread-mode").value=mode;by("publisher-secret").value="";
  action("/thread-load",{post_id:by("thread-post").value.trim()});
 };
 by("thread-step").onclick=()=>action("/thread-step",state.target);
 by("publisher-send").onclick=()=>action("/publisher-send",{candidate_id:state.candidate.id});
 by("publisher-stop").onclick=()=>action("/publisher-stop",{});
 by("publisher-authorization").onsubmit=event=>{
  event.preventDefault();
  const field=by("publisher-secret"),secret=field.value;field.value="";
  action("/publisher-authorize",{candidate_id:state.candidate.id,secret});
 };
 let playback=[];
 function displayPlayback(){
  const result=playback[Number(by("playback-run").value)];
  const panel=by("playback-output");panel.replaceChildren();
  if(!result)return;
  add(panel,"h3",result.label);
  add(panel,"p",result.title+" · "+result.utc+" · "+result.id);
  add(panel,"p",result.draft);
  add(panel,"p","經文 · "+result.scripture.map(ref=>ref.reference).join("、"));
  add(panel,"p","歷史審查結果。此回放無法授權或發布。");
 }
 by("playback-run").onchange=displayPlayback;
 by("demo-playback").ontoggle=async()=>{
  if(!by("demo-playback").open)return;
  try{
   const response=await fetch("/thread-playback",{signal:AbortSignal.timeout(8000)});
   if(!response.ok)throw Error("無法讀取已保存的回放。");
   playback=(await response.json()).runs;
   const picker=by("playback-run");picker.replaceChildren();
   playback.forEach((run,i)=>{add(picker,"option",run.title+" · "+run.utc).value=String(i);});
   if(playback.length){picker.value="0";displayPlayback();}
   else set("playback-output","目前沒有可回放的完整審查紀錄。");
  }catch(e){set("playback-output",e.message);}
 };
 controls();refresh();setInterval(refresh,1600);
})();
