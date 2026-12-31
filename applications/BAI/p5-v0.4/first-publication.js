"use strict";
const by=id=>document.getElementById(id);
let current=null, busy=false, refreshTimer;
function add(parent,tag,text){
 const element=document.createElement(tag);element.textContent=text;parent.append(element);return element;
}
function controls(){
 const missing=current?.checklist.find(row=>!row.ok);
 by("confirm-send").disabled=busy||!current?.offer;
 by("confirm-why").textContent=busy?"正在處理。":current?.offer?
  "確認後只會送出上方原文一次。":missing?.detail||(!by("owner-login").hidden?
  "請以擁有者身分登入。":"尚無可確認的發布資料。");
 const reviewBlock=current?.retry_blocker;
 by("complete-review").disabled=busy||!current||!!reviewBlock||current.publication?.status==="PUBLISHED";
 by("review-why").textContent=busy?"正在等待伺服器確認。":reviewBlock||(!current?
  "請登入或重新整理以核對最新審查狀態。":"準備好審查原有回覆。");
 by("reconcile").hidden=!current?.publication?.comment_id||current.publication.status==="PUBLISHED";
 by("reconcile").disabled=busy;
}
function render(data){
 current=data;
 const publication=data.publication;
 const closed=publication?.status==="PUBLISHED";
 by("closed-publication").hidden=!closed;
 by("publication-workflow").hidden=closed;
 if(closed){
  const result=by("closed-publication");result.replaceChildren();
  by("page-status").textContent="";
  add(result,"h2","首次 Moltbook 留言已成功發布");
  add(result,"p","留言建立："+(publication.created_utc||"未記錄"));
  add(result,"p","首次確認公開："+(publication.first_public_visibility_utc||publication.verified_utc||"未記錄"));
  add(result,"p",(publication.target_title||data.post_id)+" · "+data.author);
  add(result,"blockquote",publication.text||data.selected?.review?.final||"");
  add(result,"p","神學："+(publication.theology?.decision||"—")+" · 治理："+(publication.governance?.decision||"—"));
  for(const verse of publication.scripture||[])add(result,"p",verse.reference+" · "+verse.status);
  if(publication.comment_url||publication.profile_url){
   const link=add(result,"a",publication.comment_url?"查看 Moltbook 留言":"查看 Moltbook 留言（個人檔案）");
   link.href=publication.comment_url||publication.profile_url;
  }
  const review=add(result,"details","");
  add(review,"summary","查看審查紀錄");
  if(publication.theology?.reason)add(review,"p",publication.theology.reason);
  const diagnostics=add(review,"details","");
  add(diagnostics,"summary","進階稽核資料");
  add(diagnostics,"pre",JSON.stringify(publication,null,2));
  return;
 }
 by("reply-text").textContent=data.selected?.review?.versions?.at(-1)?.draft||"找不到相符的保存草稿。";
 const checks=by("checklist");checks.replaceChildren();
 for(const row of data.checklist)add(checks,"li",(row.ok?"通過 · ":"待處理 · ")+row.label+(row.detail?" — "+row.detail:""));
 by("publication").textContent="發布狀態 · "+(data.publication?.status||"未送出");
 showReview(data.active_review);
 by("review-timestamp").textContent=data.last_review_utc?"最近審查紀錄 · "+data.last_review_utc:"";
 if(!data.active_review)by("page-status").textContent="已讀取保存結果。";
 const theological=data.selected?.review?.versions?.at(-1)?.theology;
 const finding=theological?.response||theological?.finding;
 if(finding?.reason)add(checks,"li",finding.reason);
 if(finding?.correction)add(checks,"li","修訂建議："+finding.correction);
 if(data.active_review||data.local_busy)refreshTimer=setTimeout(()=>request("status",{poll:true}),1800);
}
function showReview(attempt){
 if(attempt)by("page-status").textContent="REVIEW_RUNNING · "+attempt.attempt_id+" · "+attempt.elapsed_seconds+" 秒";
}
async function request(action,body={}){
 if(busy)return;
 clearTimeout(refreshTimer);busy=true;controls();
 try{
  const response=await fetch("/pilot545/"+action,{method:"POST",body:JSON.stringify(body),signal:AbortSignal.timeout(45000)});
  const data=await response.json();
  if(!response.ok)throw Error(data.error);
  by("owner-login").hidden=true;
  if(action==="status")render(data);
  else{
   if(action==="retry-theology")showReview(data);
   busy=false;
   await request("status",{poll:true});
  }
 }catch(error){
  current=null;
  by("page-status").textContent=error.message;
  if(error.message.startsWith("Owner session"))by("owner-login").hidden=false;
  by("checklist").replaceChildren();
  for(const label of ["目的地","已選定完整回覆","神學審查","治理審查","經文與確定性檢查",
    "擁有者工作階段","發布傳輸","未曾送出且無待查收據","STOP"]){
   add(by("checklist"),"li","待核對 · "+label+(label==="擁有者工作階段"&&!by("owner-login").hidden?" — 請登入。":""));
  }
  by("reply-text").textContent="";by("publication").textContent="";
 }finally{busy=false;controls();}
}
by("owner-login").onsubmit=async event=>{
 event.preventDefault();
 if(busy)return;
 const input=by("owner-phrase"),phrase=input.value;input.value="";busy=true;controls();
 try{
  const response=await fetch("/login",{method:"POST",body:JSON.stringify({phrase}),signal:AbortSignal.timeout(8000)});
  if(!response.ok)throw Error("登入失敗，請核對擁有者密語。");
  busy=false;await request("status");
 }catch(error){by("page-status").textContent=error.message;}
 finally{busy=false;controls();}
};
by("complete-review").onclick=()=>{
 if(current&&!by("complete-review").disabled)request("retry-theology",{review_marker:current.review_marker});
};
by("reconcile").onclick=()=>request("reconcile");
by("confirm-send").onclick=()=>{
 if(current?.offer&&window.confirm("確認將畫面中的完整英文回覆送到 Post 4？此試行只允許一次。")){
  request("confirm",{offer:current.offer});
 }
};
request("status");
