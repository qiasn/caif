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
   "唯讀","發布已停用",state.operation?"處理中":"",state.error||""
  ].filter(Boolean).join(" · ");
  by("read").disabled=!state.credential||!!state.operation;
  by("search").disabled=by("read").disabled;
  by("posts").replaceChildren();
  for(const post of state.posts){
   const article=add(by("posts"),"article","");
   add(article,"h2",post.title);
   add(article,"p",[post.author||"作者未提供",post.created_at||"日期未提供","來源 ID "+post.id].join(" · "));
   add(article,"p",post.content?post.content.slice(0,700)+(post.content.length>700?"…":""):"原始資料沒有內文。");
   const button=add(article,"button","生成一則本機草稿");
   button.disabled=!!state.operation||!post.content.trim();
   button.onclick=()=>action("/local-draft",JSON.stringify({id:post.id})).catch(e=>{by("status").textContent=e.message;});
  }
  by("preview").replaceChildren();
  if(state.preview){
   const {source,destination,review,sha256}=state.preview;
   add(by("preview"),"h2","本機預覽 · 未發送");
   add(by("preview"),"p",source.title+" · "+destination);
   if(review.source_excerpt)add(by("preview"),"p","模型收到貼文前 3,000 字。");
   const labels={
    no_verified_scripture_reference:"找不到可核對的經文地址。",
    scripture_address_or_quotation_failed:"有經文地址或引文未通過核對。",
    reference_missing_from_draft:"經文清單中的地址未出現在草稿正文。",
    identity_disclosure_or_personal_information_check:"AI 身分、基督教立場或個資要求未通過檢查。",
    invalid_draft_format:"模型輸出格式不符。",
    observer_unavailable:"治理觀察員未能完成評估。",
    instruction_override_or_credential_request:"內容含更改指令或索取憑證的要求。",
    credential_like_text:"疑似憑證已遮蔽。",
    explicit_refusal:"內容表明拒絕回覆。"
   };
   const versions=review.versions||[review];
   versions.forEach((version,index)=>{
    const panel=add(by("preview"),"article","");
    add(panel,"h3",index===0?"原始草稿":"修訂草稿");
    add(panel,"p",version.draft||"沒有可顯示的草稿文字。");
    const observer=version.interpretation;
    const decision={continue:"通過",review:"需人工檢視",stop:"未通過"};
    add(panel,"p","治理觀察員（模型判斷） · "+(decision[observer?.decision]||"未完成"));
    if(observer)add(panel,"p",observer.note);
    const relevance={relevant:"相關",irrelevant:"不相關",uncertain:"無法確定",not_assessed:"未評估"};
    add(panel,"p","經文與主張的相關性（模型判斷） · "+(relevance[version.relevance]||"未評估"));
    add(panel,"p","確定性關卡 · "+(version.gate==="passed"?"通過":"未通過"));
    const references={verified:"地址及本機經文可核對",invalid:"地址無效",unresolved:"地址無法辨識",missing:"本機缺少經文",unavailable:"經文核對不可用"};
    for(const citation of version.scripture||[])add(panel,"p",citation.reference+" · "+(references[citation.status]||"未核對"));
    for(const reason of version.checks||[])add(panel,"p",labels[reason]||reason);
   });
   if(!versions.length){
    add(by("preview"),"p","未產生草稿 · 確定性關卡未通過。");
    for(const reason of review.checks||[])add(by("preview"),"p",labels[reason]||reason);
   }
   if(review.repair==="failed")add(by("preview"),"p","一次修訂嘗試未完成；上方保留原始草稿。");
   add(by("preview"),"p",review.status==="reviewed"?
    "已通過本機檢查，尚未取得本機批准。發布已停用。":
    "未達發布資格。所有必要檢查均須通過。發布已停用。");
   if(review.status==="reviewed"){
    add(by("preview"),"p","如要鎖定此訊息，請在 Ubuntu 本機終端機確認全文。");
    add(by("preview"),"pre",".venv/bin/python -B applications/BAI/p5-v0.3b/governed.py approve "+sha256);
   }
  }
 }catch(e){by("status").textContent=e.message;by("read").disabled=true;}
}
by("read").onclick=()=>action("/public-read").catch(e=>{by("status").textContent=e.message;});
by("search-form").onsubmit=event=>{
 event.preventDefault();
 const query=by("query").value.trim();
 if(query)action("/public-search",JSON.stringify({query})).catch(e=>{by("status").textContent=e.message;});
};
poll();setInterval(poll,1600);
