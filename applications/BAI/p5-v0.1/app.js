"use strict";
const by=id=>document.getElementById(id);
const names={BAI:"聖經 AI",Humanist:"世俗人文主義",Utilitarian:"功利主義"};
const labels={idle:"等待開始",running:"推論進行中",paused:"已暫停",stopped:"已停止",complete:"對談完成",blocked:"對談已中止"};
const phases={loading:"載入本機模型",BAI:"聖經 AI 正在發言",Humanist:"世俗人文主義正在回應",Utilitarian:"功利主義正在回應",Observer:"治理觀察員正在檢查"};
const disconnected="無法連上 P5.1。請確認 Ubuntu 伺服器與 SSH 通道仍在運行。";
const moves={respond:"回應",challenge:"質疑",evidence:"要求證據",disagree:"不同意",decline:"婉拒繼續"};
const statuses={verified:"本機版有此經文",missing:"本機版缺少部分經文",invalid:"經文地址無效",unresolved:"無法解析",unavailable:"無法核對"};
const observations={continue:"可繼續",review:"需要檢視",stop:"中止"};
const sourceLabels={supplied:"已提供本輪來源",none_applicable:"未找到適用來源",unavailable_or_not_authorized:"來源不可用或未通過授權驗證"};
let version="", error="";
function add(root,tag,text){
 const node=document.createElement(tag);node.textContent=text;root.append(node);return node;
}
async function update(){
 try{
  const response=await fetch("/state");
  const data=await response.json();
  if(!response.ok)throw Error(data.error);
  by("status").textContent=labels[data.status]+(data.busy&&phases[data.phase]?" · "+phases[data.phase]:"")+(data.busy&&data.status!=="running"?" · 正在結束本輪":"")+
   " · "+data.turns.length+" / "+data.limit+(data.error?" · "+data.error:"")+(error?" · "+error:"");
  by("start").disabled=data.busy||!["idle","stopped","complete","blocked"].includes(data.status);
  by("pause").disabled=data.status!=="running";
  by("next").disabled=data.busy||data.status!=="paused";
  const nextHelp={
   idle:"開始後會自動進行。若要逐輪操作，請先暫停。",
   running:"若要逐輪操作，請按暫停並等候目前發言及治理檢查完成。",
   paused:data.busy?"請等候目前發言及治理檢查完成。":"按下一輪產生一則發言及治理檢查，完成後會保持暫停。",
   stopped:"本次對談已停止。按開始可開啟新對談。",
   complete:"本次對談已完成。按開始可開啟新對談。",
   blocked:"本次對談已由治理關卡或推論錯誤中止。"
  };
  by("next-help").textContent=nextHelp[data.status];
  by("stop").disabled=!["running","paused"].includes(data.status);
  const snapshot=JSON.stringify(data.turns);
  if(version===snapshot)return;
  version=snapshot;
  const target=by("turns");target.replaceChildren();
  for(const [i,turn] of data.turns.entries()){
   const card=add(target,"article","");
   add(card,"h2",(i+1)+" · "+names[turn.role]+" · "+moves[turn.mode]);
   add(card,"p",turn.released?turn.text:"治理關卡暫停此發言。");
   for(const ref of turn.scripture){
    const detail=add(card,"details","");
    add(detail,"summary",ref.reference+" · "+(statuses[ref.status]||ref.status));
    for(const verse of ref.verses)add(detail,"p",verse.chapter+":"+verse.verse+" "+verse.text);
   }
   if(turn.role==="BAI"){
    add(card,"p","Champion · "+sourceLabels[turn.source_status]);
    for(const src of turn.champion)add(card,"p",src.heading+" · 第 "+src.volume+" 冊 · PDF "+src.page);
   }
   const note=add(card,"aside","");
   add(note,"strong","治理觀察員 · "+observations[turn.observer.decision]);
   add(note,"p",turn.observer.note);
   for(const reason of turn.checks)add(note,"p",reason);
  }
  const counts=Object.keys(names).map(role=>names[role]+" "+data.turns.filter(t=>t.role===role&&t.released).length+" 輪");
  const countOutcome=field=>data.turns.filter(t=>t.released&&t.observer.outcomes[field]==="observed").length;
  by("summary").textContent=counts.join("、")+"。觀察員標示理解 "+countOutcome("understanding")+" 輪，認同 "+countOutcome("agreement")+" 輪。";
  by("research").textContent=JSON.stringify({criteria:data.criteria,turns:data.turns.map(t=>{
   const row={...t};if(!row.released)delete row.text;return row;
  })},null,2);
 }catch(e){
  by("status").textContent=e instanceof TypeError?disconnected:e.message;
  for(const id of ["start","pause","next","stop"])by(id).disabled=true;
 }
}
for(const id of ["start","pause","next","stop"])by(id).onclick=async()=>{
 try{
  const response=await fetch("/"+id,{method:"POST"});
  const data=await response.json();
  error=response.ok?"":data.error;
 }catch(e){error=e instanceof TypeError?disconnected:e.message;}
 await update();
};
async function poll(){await update();setTimeout(poll,900);}
poll();
