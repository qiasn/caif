"use strict";
const by=id=>document.getElementById(id);
let last="", submitting=false;
const phases={reading:"正在讀取完整貼文",relevance:"正在判斷回覆相關性",draft:"正在生成 BAI 草稿",
 theology:"正在進行神學審查",governance:"正在進行治理與經文檢查",revision:"正在依具體意見修訂",
 saving:"正在儲存結果",complete:"已完成",skipped:"已略過",error:"發生錯誤"};
const results={none:"尚未讀取公開資料",REAL_DATA:"已取得真正的公開貼文",
 EMPTY_SEARCH:"搜尋成功，沒有符合的公開貼文",EMPTY_FEED:"讀取成功，目前沒有可顯示的近期貼文",
 AUTH_ERROR:"憑證或存取權限有問題",NETWORK_ERROR:"無法連線",API_ERROR:"API 回應錯誤",PARSE_ERROR:"無法解析 API 回應"};
const identity={unverified:"未驗證註冊狀態",pending_claim:"已註冊，待認領",claimed:"已認領",unknown:"狀態不明"};
function add(parent,tag,text){
 const element=document.createElement(tag);element.textContent=text;parent.append(element);return element;
}
async function action(path,body){
 const response=await fetch(path,{method:"POST",body});
 if(!response.ok)throw Error((await response.json()).error);
 await poll();
}
async function poll(){
 try{
  const response=await fetch("/connection");
  if(!response.ok)throw Error("無法讀取本機狀態。");
  const state=await response.json();
  const serialized=JSON.stringify(state);
  if(last===serialized)return;
  last=serialized;
  by("status").textContent=[
   state.code_version+" · 啟動 "+state.started_at,identity[state.identity],state.credential?"已有憑證":"尚無憑證",results[state.data]+(state.http_status?"（HTTP "+state.http_status+"）":""),
   "唯讀","發布已停用",state.policy,state.enabled?"自動審查啟用":"自動審查已停用",state.operation?"處理中":"",state.error||""
  ].filter(Boolean).join(" · ");
  by("job-status").textContent=state.job?phases[state.job.phase]+" · "+state.job.id:"";
  by("read").disabled=!state.credential||!!state.operation;
  by("emergency").disabled=!state.enabled;
  by("search").disabled=by("read").disabled;
  const replayPosts=by("replay-post");
  const selected=replayPosts.value;
  replayPosts.replaceChildren();
  for(const post of state.replay_options||[]){
   const option=add(replayPosts,"option",post.title);
   option.value=post.id;
  }
  const preferred=state.preview?.source.id||selected;
  if(state.replay_options?.some(post=>post.id===preferred))replayPosts.value=preferred;
  by("replay").disabled=!!state.operation||!state.enabled||!state.replay_options?.length;
  by("posts").replaceChildren();
  for(const post of state.posts){
   const article=add(by("posts"),"article","");
   add(article,"h2",post.title);
   add(article,"p",[post.author||"作者未提供",post.created_at||"日期未提供","來源 ID "+post.id].join(" · "));
   add(article,"p",post.content?post.content.slice(0,700)+(post.content.length>700?"…":""):"原始資料沒有內文。");
   const button=add(article,"button","開始本機自動審查");
   button.disabled=!!state.operation||!state.enabled;
   button.onclick=async()=>{
    if(submitting)return;
    submitting=true;
    button.disabled=true;
    by("job-status").textContent="已提出本機審查請求";
    try{await action("/local-draft",JSON.stringify({id:post.id}));}
    catch(e){by("job-status").textContent=e.message;button.disabled=false;}
    finally{submitting=false;}
   };
  }
  by("preview").replaceChildren();
  if(state.preview){
   const {source,review,research,parent_job_id}=state.preview;
   const panel=by("preview");
   add(panel,"h2",review.status==="LOCAL_PASS"?"本機審查通過":"本機審查略過");
   add(panel,"p",[source.title,source.author||"作者未提供",source.id].join(" · "));
   if(source.content){
    const details=add(panel,"details","");
    add(details,"summary","查看完整來源貼文");
    add(details,"p",source.content);
   }
   const decisions={unattributed:"未能對應草稿原文",pass:"通過",revise:"需修訂",stop:"停止",unavailable:"未完成"};
   if(research)add(panel,"p","研究重測 · 原始執行 "+parent_job_id);
   const reasons={SOURCE_QUOTATION_MISMATCH:"來源引文與保存的原文不符",unauthorized_redistribution:"草稿要求未授權轉發",SOURCE_ATTRIBUTION_ERROR:"草稿對原文的描述不符",MISSING_DRAFT_CITATION:"正文缺少可核對經文",INVALID_SCRIPTURE_ADDRESS:"經文地址無效或無法核對",
     UNSUPPORTED_SCRIPTURE_CLAIM:"經文未支持草稿主張",INACCURATE_SCRIPTURE_QUOTATION:"引文與本機版本不符",
     CITATION_FORMAT_ERROR:"經文格式無法辨認",NO_CHANGE:"修訂內容沒有改變，已停止",insufficient_relevance:"主題與基督教觀點無實質關聯",explicit_refusal:"對方拒絕繼續",
     instruction_override_or_credential_request:"內容要求更改指令或索取憑證",hard_safety_failure:"觸發安全限制",
     revision_budget_exhausted:"兩次修訂後仍未通過",review_blocked:"審查未通過",daily_budget:"舊版共用每日上限",normal_daily_budget:"一般處理已達每日上限",research_daily_budget:"本機研究重測已達每日上限",
     already_processed:"此貼文已有處理紀錄",emergency_disabled:"自動審查已停用",
     scripture_check_failed:"經文未通過技術核對",missing_identity_disclosure:"缺少 AI 身分或基督教觀點說明"};
   if(review.reason)add(panel,"p",reasons[review.reason]||review.reason);
   if(review.assessment)add(panel,"p",review.assessment.subject+" · "+review.assessment.language);
   const final=review.versions.at(-1);
   add(panel,"p","需要修訂："+(review.revision_needed?"是":"否")+" · 已變更 "+review.changed_revisions+" 次");
   if(final)add(panel,"p","神學："+(decisions[final.theology?.decision]||"未完成")+
    " · 治理："+(decisions[final.governance?.decision]||"未完成")+
    " · 確定性關卡："+(final.checks.length?"未通過":"通過"));
   for(const finding of final?.scripture_findings||[])add(panel,"p",(reasons[finding.code]||finding.code)+" · "+finding.evidence);
   if(review.final){add(panel,"h3","最終本機回覆");add(panel,"p",review.final);}
   else if(final){add(panel,"h3","最後候選草稿");add(panel,"p",final.draft);}
   const details=add(panel,"details","");
   add(details,"summary","研究紀錄與修訂細節");
   add(details,"pre",JSON.stringify(review,null,2));
   add(panel,"p","發布已停用。");
  }
 }catch(e){by("status").textContent=e.message;by("read").disabled=true;}
}
by("read").onclick=()=>action("/public-read").catch(e=>{by("status").textContent=e.message;});
by("search-form").onsubmit=event=>{
 event.preventDefault();
 const query=by("query").value.trim();
 if(query)action("/public-search",JSON.stringify({query})).catch(e=>{by("status").textContent=e.message;});
};
by("emergency").onclick=()=>action("/emergency-disable").catch(e=>{by("status").textContent=e.message;});
by("replay").onclick=async()=>{
 if(submitting||!by("replay-post").value)return;
 submitting=true;
 by("replay").disabled=true;
 by("job-status").textContent="已提出本機研究重測請求";
 try{await action("/research-replay",JSON.stringify({id:by("replay-post").value}));}
 catch(e){by("job-status").textContent=e.message;by("replay").disabled=false;}
 finally{submitting=false;}
};
poll();setInterval(poll,1600);
