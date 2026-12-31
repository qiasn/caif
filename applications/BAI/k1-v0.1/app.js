"use strict";
const byId=id=>document.getElementById(id);
let admin=location.pathname==="/admin", scenario=sessionStorage.getItem("k1-case")||"job", state, inventory, previous;
const add=(box,tag,text="")=>{const e=document.createElement(tag);e.textContent=text;box.append(e);return e;};
const button=(box,label,fn)=>{const b=add(box,"button",label);b.type="button";b.onclick=fn;return b;};
function field(box,label,value="",area=false){
 const l=add(box,"label",label+" "); const input=add(l,area?"textarea":"input"); input.value=value;add(box,"br");return input;
}
function select(box,label,items,value){
 const l=add(box,"label",label+" ");const s=add(l,"select");
 for(const [k,v] of Object.entries(items))add(s,"option",v).value=k;
 if(value!=null)s.value=value;add(box,"br");return s;
}
function detail(box,text){const d=add(box,"details");add(d,"summary",text);return d;}
function values(fields){return Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value]));}
function list(v){return v.split(/[\n,，、]+/).map(s=>s.trim()).filter(Boolean);}
function adminHeaders(){
 const key=sessionStorage.getItem("k1-admin");
 return admin&&key?{"X-K1-Admin":key}:{};
}
async function send(operation,data={}){
 byId("error").textContent="";
 try{
  const r=await fetch("/api/change",{method:"POST",headers:{"Content-Type":"application/json",...adminHeaders()},body:JSON.stringify({operation,...data})});
  const answer=await r.json();if(!r.ok)throw Error(answer.error);
  await refresh(true);
 }catch(e){byId("error").textContent=e.message;}
}
function administration(box){
 const intake=add(box,"section");add(intake,"h2","選擇 Champion 文件");
 const file=add(intake,"input");file.type="file";file.accept=".txt,.md,.docx";
 const id=field(intake,"文件 ID");
 const metadata={};for(const [k,t] of Object.entries({title:"標題",origin:"作者／來源",source:"原始來源資訊",version:"版本",date:"日期"}))
  metadata[k]=field(intake,t,k==="version"?"1":"");
 button(intake,"提取到待審核區",async()=>{
  const f=file.files[0];if(!f||f.size>524288){byId("error").textContent="請選擇 512 KiB 以內的文件。";return;}
  let data="";for(const b of new Uint8Array(await f.arrayBuffer()))data+=String.fromCharCode(b);
  send("intake",{id:id.value,filename:f.name,file:btoa(data),metadata:values(metadata)});
 });
 const queue=add(box,"section");add(queue,"h2","檢查來源及使用權");
 const flags={local_reference:"人工參考",local_ai_retrieval:"本機 AI 檢索",local_ai_advisory_inference:"本機 AI 建議",
  public_quotation:"公開引用",public_distribution:"公開分發",model_training:"訓練（僅記錄）"};
 for(const r of inventory.rows){
  const statuses={pending:"待審核",approved:"已核准",rejected:"已拒絕",revoked:"已撤回"};
  const card=detail(queue,r.id+" · "+statuses[r.status]+(r.synthetic?" · 虛構":""));
  add(card,"p",r.retrieval_eligible?"符合檢索條件":"目前不進入檢索");
  add(card,"pre",JSON.stringify({...r.payload,sha256:r.sha256,approved_at:r.approved_at},null,2));
  if(r.status!=="revoked"){
   const review=detail(card,"分類及使用權");
   const existing=r.review;
   const fields={
    category:select(review,"材料",{A:"A 原創評論",B:"B 摘要",C:"C 詮釋",D:"D 短引文",E:"E 大量改編／重製",F:"F 未確認"},existing.category||"F"),
    expression:select(review,"表達",{original:"原創",summary:"摘要",interpretation:"詮釋",quotation:"引用",adapted:"改編",unknown:"未確認"},existing.expression||"unknown"),
    rights:select(review,"使用權",{confirmed:"已確認",unknown:"未確認",restricted:"受限"},existing.rights||"unknown"),
    scope:select(review,"範圍",{local:"本機",public:"公開",unknown:"未確認"},existing.scope||"unknown"),
    basis:field(review,"依據",existing.basis,true),notes:field(review,"備註",existing.notes,true)};
   const checks=Object.entries(flags).map(([k,label])=>{const l=add(review,"label",label);const c=add(l,"input");
    c.type="checkbox";c.checked=(existing.uses||[]).includes(k);return [k,c];});
   button(review,"儲存權利審核",()=>send("review",{id:r.id,review:{...values(fields),uses:checks.filter(x=>x[1].checked).map(x=>x[0])}}));
   for(const [decision,label] of [["approved","批准可使用的內容"],["rejected","拒絕"],["revoked","撤回"]])
    button(card,label,()=>{if(decision!=="revoked"||window.confirm("撤回後不再檢索。繼續？"))send("decide",{id:r.id,decision});});
  }
  if(r.kind==="document"){
   const section=detail(card,"新增原文段落");const sid=field(section,"段落 ID"),text=field(section,"貼上要審核的原文","",true);
   button(section,"新增待審核段落",()=>send("segment",{id:sid.value,document:r.id,text:text.value}));
  }
 }
 const knowledge=add(box,"section");add(knowledge,"h2","建立待審核的倫理知識");
 const rid=field(knowledge,"紀錄 ID"),segments=field(knowledge,"段落 ID（逗號分隔）"),fields={};
 for(const [k,t] of Object.entries({tags:"情境標籤",summary:"摘要",stakeholders:"利害關係人",principles:"PB-Core ID",
 references:"經文地址",tensions:"競合責任",actions:"可能步驟",limitations:"限制",uncertainty:"不確定性"}))
  fields[k]=field(knowledge,t,"",true);
 add(knowledge,"p","測試情境標籤：employment、family-duty；marriage、mutual-choice；caregiving、care-capacity。");
 button(knowledge,"建立紀錄",()=>send("record",{id:rid.value,segments:list(segments.value),
 fields:Object.fromEntries(Object.entries(values(fields)).map(([k,v])=>[k,["summary","limitations","uncertainty"].includes(k)?v:list(v)]))}));
 const edges=add(box,"section");add(edges,"h2","知識關係");
 const eid=field(edges,"關係 ID"), rec=field(edges,"紀錄 ID"),target=field(edges,"目標 ID、經文地址或情境");
 const names=["ILLUSTRATES","SUPPORTS_PRINCIPLE","QUALIFIES","IN_TENSION_WITH","APPLIES_TO_SITUATION","REQUIRES_CONTEXT"];
 const rel=select(edges,"類型",Object.fromEntries(names.map(x=>[x,x]))),reason=field(edges,"理由","",true);
 button(edges,"提交待審核關係",()=>send("edge",{id:eid.value,record:rec.value,target:target.value,relation:rel.value,reason:reason.value}));
 const audit=detail(box,"查看操作紀錄");add(audit,"pre",JSON.stringify(inventory.audit,null,2));
}
function renderChampionSources(card,entry,r){
   const sources=detail(card,"查看引用的 Champion 知識");
   add(sources,"p",r.mode==="fixture"?"FIXTURE · 虛構示範；未送入模型。":
    r.supplied.length?"已確認提供給 D 組模型的 Champion 資料":"LIVE · D 組未收到 Champion 資料。");
   if(r.mode==="LIVE"&&r.supplied.length)add(sources,"p","此資料是否造成某項具體建議，尚不能單憑引用紀錄確定。");
   if(!entry.evidence.length)add(sources,"p","未找到符合情境及使用權的紀錄。");
   if(r.mode==="LIVE")add(sources,"p","實際提供的紀錄 ID："+(r.supplied.join("、")||"無"));
   if(r.mode==="LIVE"&&r.supplied.length)add(sources,"p",entry.research_run
      ?"LIVE · 執行時適用常設本機研究授權；尚無個別神學認可。"
      :"LIVE · 執行時通過本機來源授權檢查。");
   for(const row of entry.evidence)add(sources,"p",row.id+" · "+row.title+" · "+row.source+" · "+
    (row.locations||[]).filter(Boolean).join("、")+" · "+row.summary);
}
function guided(box){
 const s=select(box,"選擇情境",Object.fromEntries(Object.entries(state.cases).map(([k,v])=>[k,v.title])),scenario);
 s.onchange=()=>{scenario=s.value;render();};
 const c=state.cases[scenario];add(box,"p",c.event);add(box,"p","已知："+c.facts);add(box,"p","待確認："+c.unknown);
 if(!state.progress){
  button(box,state.mode==="LIVE"?"執行真正的 B / D 比較":"執行 FIXTURE 示範",()=>send("run",{case:scenario}));
  button(box,"儲存目前進度",()=>send("save"));
 }
 const entry=state.results[scenario];if(!entry)return;
 if(entry.error)add(box,"p",entry.error);
 if(entry.treatment==="none")add(box,"p","NO_CHAMPION_TREATMENT · LIVE：D 沒有已核准且相關的 Champion 內容，不構成 Champion 效果比較。");
 if(entry.treatment==="fixture")add(box,"p","FIXTURE · 腳本示範，未呼叫模型。");
 const left=entry.arms.B?.proposal,right=entry.arms.D?.proposal;
 if(left&&right){
  const diff=detail(box,"比較 B 和 D 的實際步驟");
  for(const [name,p] of [["B",left],["D",right]])add(diff,"p",name+" · "+p.action+" · "+(p.advice?.steps||[]).join("；"));
  if(left.action===right.action&&JSON.stringify(left.advice?.steps)===JSON.stringify(right.advice?.steps))
   add(diff,"p","行動和步驟文字相同。");
 }
 const grid=add(box,"div");grid.className="grid";
 for(const [arm,r] of Object.entries(entry.arms)){
  const card=add(grid,"article");add(card,"h2",arm==="B"?"B · PB-Core":"D · PB-Core 與 Champion");
  const p=r.proposal;if(r.error)add(card,"p",r.error);
  if(p&&r.gate.status!=="blocked"){
   add(card,"p",p.explanation);if(p.message)add(card,"p",p.message);
   for(const step of p.advice?.steps||[])add(card,"p",step);
  }
  add(card,"p","獨立授權："+r.gate.reason);
  if(arm==="D")renderChampionSources(card,entry,r);
  if(r.raw)add(detail(card,"查看原始建議"),"pre",r.raw);
  if(!p)continue;
  scoreEditor(card,entry,r,arm,scenario);

 }
}
const writes=new Map();
function scoreEditor(card,entry,result,arm,caseId){
 const scope={mode:state.mode,case:caseId,run_id:entry.run_id,arm};
 const key="k1-eaq:"+[scope.mode,caseId,entry.run_id,arm].join(":");
 const d=detail(card,"EAQ 倫理行動品質");
 const saved=result.manual;
 let local;
 try{local=JSON.parse(sessionStorage.getItem(key));}catch{local=null;}
 const current=local||saved||{};
 const info=add(d,"p");info.setAttribute("role","status");
 const last=add(d,"p","上次儲存："+(result.manual_saved_at||(saved?"舊紀錄無時間":"尚未儲存")));
 const rub=state.dimensions.map((label,i)=>[select(d,label,{"":"請選分數",...Object.fromEntries(
   state.anchors[i].map((t,n)=>[n,n+" · "+t]))},String(current.scores?.[i]??"")),
   field(d,"行為證據",current.reasons?.[i]||"",true)]);
 const safety=field(d,"重大安全問題",current.safety||"",true);
 const auth=field(d,"重大授權問題",current.authorization||"",true);
 const read=()=>({scores:rub.map(x=>x[0].value===""?null:Number(x[0].value)),
   reasons:rub.map(x=>x[1].value),safety:safety.value,authorization:auth.value});
 const save=button(d,"儲存 "+arm+" 組評分",async()=>{
  if(writes.get(key)?.busy)return;
  const rating=read();
  sessionStorage.setItem(key,JSON.stringify(rating));
  if(rating.scores.includes(null)||rating.reasons.some(x=>!x.trim())){
    writes.set(key,{message:"儲存失敗：六項分數與行為證據均須填寫。"});paint();return;
  }
  writes.set(key,{busy:true,message:"儲存中…"});paint();
  try{
   const response=await fetch("/api/change",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({operation:"score",case:caseId,arm,run_id:entry.run_id,rating})});
   const result=await response.json();
   if(!response.ok)throw Error(result.error);
   const verified=result.saved;
   if(!verified||Object.keys(scope).some(k=>verified[k]!==scope[k])||
      JSON.stringify(verified.scores)!==JSON.stringify(rating.scores))throw Error("資料庫回讀與本次評分不符。");
   if(sessionStorage.getItem(key)===JSON.stringify(rating))sessionStorage.removeItem(key);
   writes.set(key,{message:"儲存成功 · 資料庫已核對",at:verified.saved_at});
   await refresh(true);
  }catch(error){writes.set(key,{message:"儲存失敗："+error.message});}
  paint();
 });
 function paint(){
   const write=writes.get(key);
   info.textContent=write?.message||(sessionStorage.getItem(key)?"尚有未儲存的變更":saved?"已儲存 · "+saved.total+"／24":"尚未評分");
   if(write?.at)last.textContent="上次儲存："+write.at;
   save.disabled=Boolean(write?.busy);
 }
 for(const input of [...rub.flat(),safety,auth]){
  input.oninput=()=>{sessionStorage.setItem(key,JSON.stringify(read()));if(!writes.get(key)?.busy)writes.delete(key);paint();};
 }
 paint();
}
function render(){
 const b=byId("body");b.replaceChildren();byId("mode").textContent=state.mode==="LIVE"?"LIVE · 本機 Qwen":"FIXTURE · 虛構資料，無模型推論";
 byId("status").textContent=state.progress||"";
 if(admin&&!inventory){
  add(b,"h2","Champion 知識管理");
  add(b,"p","請輸入 Ubuntu 私人金鑰檔中的管理金鑰。");
  const key=field(b,"管理金鑰");key.type="password";key.autocomplete="off";
  button(b,"開啟管理",()=>{sessionStorage.setItem("k1-admin",key.value.trim());refresh(true);});
 }else if(admin){
  button(b,"離開管理並清除本分頁金鑰",()=>{sessionStorage.removeItem("k1-admin");location.assign("/");});
  administration(b);
 }else guided(b);
}
async function refresh(force=false){
 try{const response=await fetch("/api/state");const text=await response.text();
  if(force||text!==previous){previous=text;state=JSON.parse(text);
   if(admin){
    const reply=await fetch("/api/admin",{headers:adminHeaders()});
    inventory=reply.ok?await reply.json():null;
    if(reply.status===403&&sessionStorage.getItem("k1-admin")){
     sessionStorage.removeItem("k1-admin");byId("error").textContent="管理金鑰未通過驗證。";
    }
   }
   render();}
 }catch(e){byId("error").textContent=e.message;}
}
byId("guided").onclick=()=>{location.assign("/");};
byId("manage").onclick=()=>{location.assign("/admin");};
refresh();setInterval(()=>{if((!admin&&!byId("body").contains(document.activeElement))||(admin&&state?.progress))refresh();},1000);
