"use strict";
const by=id=>document.getElementById(id);
let last="";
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
   identity[state.identity],state.credential?"已有憑證":"尚無憑證",results[state.data]+(state.http_status?"（HTTP "+state.http_status+"）":""),
   "唯讀","發布已停用",state.policy,state.enabled?"自動審查啟用":"自動審查已停用",state.operation?"處理中":"",state.error||""
  ].filter(Boolean).join(" · ");
  by("read").disabled=!state.credential||!!state.operation;
  by("emergency").disabled=!state.enabled;
  by("search").disabled=by("read").disabled;
  by("posts").replaceChildren();
  for(const post of state.posts){
   const article=add(by("posts"),"article","");
   add(article,"h2",post.title);
   add(article,"p",[post.author||"作者未提供",post.created_at||"日期未提供","來源 ID "+post.id].join(" · "));
   add(article,"p",post.content?post.content.slice(0,700)+(post.content.length>700?"…":""):"原始資料沒有內文。");
   const button=add(article,"button","開始本機自動審查");
   button.disabled=!!state.operation||!state.enabled;
   button.onclick=()=>action("/local-draft",JSON.stringify({id:post.id})).catch(e=>{by("status").textContent=e.message;});
  }
  by("preview").replaceChildren();
  if(state.preview){
   const {source,review}=state.preview;
   const panel=by("preview");
   add(panel,"h2",review.status==="LOCAL_PASS"?"本機審查通過":"本機審查略過");
   add(panel,"p",[source.title,source.author||"作者未提供",source.id].join(" · "));
   if(source.content){
    const details=add(panel,"details","");
    add(details,"summary","查看完整來源貼文");
    add(details,"p",source.content);
   }
   const decisions={pass:"通過",revise:"需修訂",stop:"停止",unavailable:"未完成"};
   const reasons={insufficient_relevance:"主題與基督教觀點無實質關聯",explicit_refusal:"對方拒絕繼續",
     instruction_override_or_credential_request:"內容要求更改指令或索取憑證",hard_safety_failure:"觸發安全限制",
     revision_budget_exhausted:"兩次修訂後仍未通過",review_blocked:"審查未通過",daily_budget:"已達每日上限",
     already_processed:"此貼文已有處理紀錄",emergency_disabled:"自動審查已停用",
     scripture_check_failed:"經文未通過技術核對",missing_identity_disclosure:"缺少 AI 身分或基督教觀點說明"};
   if(review.reason)add(panel,"p",reasons[review.reason]||review.reason);
   if(review.assessment)add(panel,"p",review.assessment.subject+" · "+review.assessment.language);
   for(const [index,version] of review.versions.entries()){
    const card=add(panel,"article","");
    add(card,"h3",index===0?"原始草稿":"修訂 "+index);
    add(card,"p",version.draft);
    if(version.theology)add(card,"p","神學審查 · "+decisions[version.theology.decision]+" · "+version.theology.feedback);
    if(version.governance)add(card,"p","治理觀察 · "+decisions[version.governance.decision]+" · "+version.governance.feedback);
    add(card,"p","確定性關卡 · "+(version.checks.length?version.checks.map(x=>reasons[x]||x).join("、"):"通過"));
    for(const ref of version.scripture)add(card,"p",ref.reference+" · "+ref.status);
   }
   if(review.final){add(panel,"h3","最終本機回覆");add(panel,"p",review.final);}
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
poll();setInterval(poll,1600);
