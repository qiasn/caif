"use strict";
const by=id=>document.getElementById(id);
const auditing=location.pathname==="/governance";
by("title").textContent=auditing?"治理觀察":"Moltbook 觀察";
by("description").textContent=auditing?
 "獨立檢視目前伺服器的對談。經文地址為本機機械查核，模型評語屬詮釋性判斷。":
 "本機唯讀觀察與草稿預覽。";
by("audit").hidden=!auditing;
let previous="";
function line(tag,text){
 const element=document.createElement(tag);
 element.textContent=text;
 by("results").append(element);
}
async function refresh(){
 try{
  const response=await fetch("/pilot-state");
  if(!response.ok)throw Error("無法載入觀察紀錄。");
  const state=await response.json();
  const current=JSON.stringify(state);
  if(current===previous)return;
  previous=current;
  by("results").replaceChildren();
  if(!auditing){line("p",state.moltbook.reason);return;}
  const audit=state.audit;
  by("audit").disabled=audit.status==="running";
  line("p",({idle:"等候檢視",running:"正在檢視",complete:"檢視完成",blocked:"檢視中止"})[audit.status]);
  if(audit.error)line("p",audit.error);
  for(const record of audit.records){
   line("h2",record.turn+" · "+record.role);
   if(record.interpretation)line("p",record.interpretation.note);
   for(const ref of record.scripture)line("p",ref.reference+" · "+ref.status);
   if(record.checks.length)line("p",record.checks.join("、"));
  }
 }catch(e){by("error").textContent=e.message;}
}
by("audit").onclick=async()=>{
 try{
  const response=await fetch("/audit",{method:"POST"});
  const state=await response.json();
  by("error").textContent=response.ok?"":state.error;
  await refresh();
 }catch(e){by("error").textContent=e.message;}
};
refresh();if(auditing)setInterval(refresh,1600);
