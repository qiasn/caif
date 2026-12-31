"use strict";
const advancedAdministration=administration;
let advanced=false, selectedDocument="", uploadProgress="";
function rights(box,row){
 const status={pending:"待批准",approved:"已批准",rejected:"已拒絕",revoked:"已撤回"};
 add(box,"p",status[row.status]+" · "+(row.approved_at||"尚無批准時間"));
 if(row.review?.uses?.length)add(box,"p","已儲存的用途："+row.review.uses.join("、"));
 if(row.status==="revoked")return;
 if(row.review?.rights==="confirmed"&&row.status!=="approved")
  button(box,row.kind==="record"?"批准這項知識供 BAI 使用":"批准已儲存的用途",()=>send("decide",{id:row.id,decision:"approved"}));
 const d=detail(box,"檢查來源及使用權");
 const c=select(d,"材料",{A:"原創",B:"教學摘要",C:"詮釋",D:"短引文",E:"改編／重製",F:"不確定"},row.review?.category||"F");
 const expression={A:"original",B:"summary",C:"interpretation",D:"quotation",E:"adapted",F:"unknown"};
 const basis=field(d,"請記錄權利依據",row.review?.basis||"",true);
 const uses=Object.entries({local_ai_analysis:"批准本地分析",local_ai_retrieval:"允許本機 AI 檢索",
   local_ai_advisory_inference:"允許本機建議使用"}).map(([k,v])=>{
    const l=add(d,"label",v);const e=add(l,"input");e.type="checkbox";e.checked=(row.review?.uses||[]).includes(k);add(d,"br");return [k,e];
   });
 button(d,"儲存權利確認",()=>{
  if(c.value==="F"||!basis.value.trim()){byId("error").textContent="請先確認材料及權利依據。";return;}
  send("review",{id:row.id,review:{category:c.value,expression:expression[c.value],rights:"confirmed",
    scope:"local",basis:basis.value,notes:"逐項核准",uses:uses.filter(x=>x[1].checked).map(x=>x[0])}});
 });
 if(row.status==="approved")button(d,"撤銷批准",()=>{if(window.confirm("停止未來使用？"))send("decide",{id:row.id,decision:"revoked"});});
}
function fieldsForm(box,segment,initial={}){
 const labels={tags:"情境標籤",summary:"情境摘要",stakeholders:"利害關係人",principles:"PB-Core 關聯",
  references:"經文地址",tensions:"競合責任",actions:"可能的行動",limitations:"限制",uncertainty:"不確定性"};
 const fields={};
 for(const [key,label] of Object.entries(labels))fields[key]=field(box,label,Array.isArray(initial[key])?
  initial[key].join("\n"):initial[key]||"",true);
 button(box,"另存待審核草稿",()=>send("free_record",{id:segment,fields:Object.fromEntries(Object.entries(values(fields)).map(
  ([key,value])=>[key,["summary","limitations","uncertainty"].includes(key)?value:list(value)]))}));
}
function firstPassage(box,doc,info){
 const card=add(box,"section");add(card,"h2","2 · 查看首個候選選段");
 if(info.blocked){add(card,"p",info.blocked);return;}
 add(card,"h3",info.title);
 add(card,"p","完整文章：PDF 440–443。以下僅選 PDF 440 正文首段，已排除相鄰引文。");
 add(card,"pre",info.text);
 const auth=Object.entries(inventory.standing||{}).at(-1);
 if(auth){
  const [identifier,standing]=auth;
  add(card,"h3","查看已分析的內容");
  add(card,"p","本機研究授權："+(standing.status==="active"?"有效":"已撤回")+" · "+standing.date);
  const rows=inventory.rows.filter(r=>r.kind==="record"&&r.standing_authorization===identifier);
  const eligible=rows.filter(r=>r.retrieval_eligible).length;
  add(card,"p","已生成 "+rows.length+"；可供檢索 "+eligible+"；未作個別神學認可 "+rows.length+"。");
  if(standing.status==="active"){
   button(card,"撤回常設本機授權",()=>{if(window.confirm("停止此授權下的後續檢索？"))send("revoke_standing",{confirmed:true});});
   if(!rows.length&&state.mode==="LIVE"&&!state.progress)button(card,"分析首個選段",()=>send("research_draft"));
   const saved=Object.entries(state.results).find(([,r])=>r.research_run);
   if(saved)button(card,"查看已完成的 B / D LIVE 比較",()=>{sessionStorage.setItem("k1-case",saved[0]);location.assign("/");});
   else if(eligible&&!state.progress)button(card,"執行 B / D LIVE 比較",async()=>{
    await send("run_research");
    const trial=Object.entries(state.results).find(([,r])=>r.research_run);
    if(trial){sessionStorage.setItem("k1-case",trial[0]);location.assign("/");}
   });
  }
  for(const r of rows){
   const detailBox=detail(card,r.payload.summary+" · "+(r.retrieval_eligible?"技術可用":"不再使用"));
   add(detailBox,"p","這是機器整理的草稿，沒有個別人工神學認可。");
   add(detailBox,"pre",JSON.stringify(r.payload,null,2));
   if(r.status!=="revoked")button(detailBox,"撤回這筆紀錄",()=>{if(window.confirm("停止這筆紀錄的後續檢索？"))send("decide",{id:r.id,decision:"revoked"});});
   fieldsForm(detail(detailBox,"另存人工修訂草稿（保留審核）"),info.segment,r.payload);
  }
  const issues=detail(card,"查看需要特別審核的資料");
  add(issues,"p","相鄰經文引文與後續敘事未納入。選段出處與權利仍可覆核。");
  for(const r of inventory.validation||[]){
   if(r.error)add(issues,"p",r.error);
   for(const flag of r.flags||[])add(issues,"p",flag.field+" · 已排除無法核對的項目："+flag.excluded.join("、"));
  }
  return;
 }
 const rows=inventory.rows.filter(r=>r.kind==="record"&&r.payload.segments.includes(info.segment)&&r.status!=="revoked");
 if(!rows.length){
  const label=add(card,"label","我已核對選段及權利，確認可用於這一次本機 AI 分析。 ");
  const check=add(label,"input");check.type="checkbox";
  const draft=button(card,"產生一份待審核草稿",()=>send("first_draft",{confirmed:check.checked}));
  draft.disabled=true;check.onchange=()=>{draft.disabled=!check.checked||state.mode!=="LIVE"||!!state.progress;};
  if(state.mode!=="LIVE")add(card,"p","請重啟為 LIVE，才能進行本機分析。");
  if(state.draft_error)add(card,"p",state.draft_error);
  return;
 }
 const form=add(box,"section");add(form,"h2","3 · 審核草稿與三項批准");
 for(const row of rows){
  const block=detail(form,row.payload.summary);block.open=true;
  add(block,"pre",JSON.stringify(Object.fromEntries(Object.entries(row.payload).filter(([k])=>!["document","segments"].includes(k))),null,2));
  if(row.status==="approved"){
   add(block,"p","已批准："+row.id+" · "+row.approved_at);
   button(block,"執行真正的 Champion LIVE 比較",async()=>{
    await send("run_first",{id:row.id});sessionStorage.setItem("k1-case","job");location.assign("/");
   }).disabled=state.mode!=="LIVE"||!!state.progress;
   continue;
  }
  fieldsForm(detail(block,"修改草稿並另存待審核版本"),info.segment,row.payload);
  add(block,"p","文件：沿用本機分析、檢索、建議用途。選段：同意相同本機用途。倫理紀錄：批准這份草稿供檢索及建議。");
  const basis=field(block,"確認為可授權的原創評論，並填寫權利依據","",true);
  const label=add(block,"label","我已核對文件、原創選段和草稿，明確同意以上三項。 ");
  const check=add(label,"input");check.type="checkbox";
  const approve=button(block,"確認並批准本次選定內容",()=>send("approve_first",{
   id:row.id,basis:basis.value,confirmed:check.checked}));
  const valid=()=>{approve.disabled=!check.checked||!basis.value.trim()||!!state.progress;};
  check.onchange=valid;basis.oninput=valid;valid();
 }
}
administration=function(box){
 button(box,advanced?"回到簡易文件流程":"進階管理",()=>{advanced=!advanced;render();});
 if(advanced){advancedAdministration(box);return;}
 const stage=add(box,"section");add(stage,"h2","1 · 選擇現有 Champion 書籍");
 const upload=detail(stage,"從 Windows 上傳新文件");
 const file=add(upload,"input");file.type="file";file.accept=".pdf,.docx,.txt,.md";
 const progress=add(upload,"p",uploadProgress);progress.setAttribute("role","status");
 button(upload,"上傳到本機",()=>{
  const selected=file.files[0];if(!selected||selected.size>52428800){progress.textContent="請選 50 MiB 以內的文件。";return;}
  const request=new XMLHttpRequest();const data=new FormData();data.append("file",selected);
  request.open("POST","/api/upload");
  for(const [key,value] of Object.entries(adminHeaders()))request.setRequestHeader(key,value);
  request.responseType="json";
  request.upload.onprogress=e=>{if(e.lengthComputable)progress.textContent="已上傳 "+Math.round(e.loaded*100/e.total)+"%。";};
  request.onerror=()=>{progress.textContent="上傳連線失敗。";};
  request.onload=()=>{if(request.status===200){selectedDocument=request.response.id;uploadProgress="已上傳到私人目錄。";refresh(true);}
   else progress.textContent=request.response?.error||"上傳失敗。";};
  request.send(data);
 });
 for(const issue of inventory.discovery_errors||[]) add(stage,"p",issue.filename+" · "+issue.error);
 const docs=inventory.documents||[];
 for(const info of docs)button(stage,info.title||info.filename,()=>{selectedDocument=info.id;render();});
 const info=docs.find(x=>x.id===selectedDocument);if(!info)return;
 const review=add(box,"section");add(review,"h2","2 · 確認文件資料");add(review,"p",info.path);
 add(review,"p",info.size+" bytes · "+(info.pages?info.pages+" 頁":"文字文件")+" · "+info.sha256);
 for(const prop of ["date","modified","language"])if(info[prop])add(review,"p",info[prop]);
 if(info.toc?.length)add(review,"p",info.toc.join("、"));
 else if(info.headings?.length)add(review,"p",info.headings.join("、"));
 else add(review,"p","未檢出電子目錄或標題索引。");
 const doc=inventory.rows.find(r=>r.id===info.id);
 if(!doc){
  const title=field(review,"標題",info.title||info.filename),author=field(review,"作者",info.author||"");
  const edition=field(review,"版本",info.edition||"");
  button(review,"確認文件資料",()=>send("confirm",{id:info.id,title:title.value,author:author.value,edition:edition.value}));return;
 }
 add(review,"p",doc.payload.title+" · "+doc.payload.origin);
 if(inventory.first && info.filename==="paperback-Vol1.pdf"){
  firstPassage(box,doc,inventory.first);
  return;
 }
 rights(review,doc);
 const section=add(box,"section");add(section,"h2","3 · 查看候選段落");
 for(const item of info.candidates||[]){
  const candidate=detail(section,item.title+" · PDF "+item.start+"–"+item.end);
  add(candidate,"p",item.summary);
  add(candidate,"p",info.filename+" · 權利尚待逐段核對；可能含經文或第三方表達。");
  if(doc.status==="approved"&&doc.review.uses.includes("local_ai_analysis"))
   button(candidate,"選取起始頁供審核",()=>send("section",{id:doc.id,start:item.start,end:item.start}));
 }

 const first=field(section,"起始 PDF 頁","1"),last=field(section,"結束 PDF 頁","1");
 button(section,"選取少量段落",()=>send("section",{id:doc.id,start:Number(first.value),end:Number(last.value)}));
 const segments=inventory.rows.filter(r=>r.kind==="segment"&&r.payload.document===doc.id);
 for(const r of segments){
  const part=detail(section,r.payload.location||"已選段落");add(part,"pre",r.payload.text);
  rights(part,r);
  if(state.mode==="LIVE")button(part,"查看建議的倫理知識（本機草稿）",()=>send("draft",{id:r.id}));
  fieldsForm(detail(part,"手動整理待審核草稿"),r.id);
 }
 if(state.draft_error)add(section,"p",state.draft_error);
 const final=add(box,"section");add(final,"h2","4 · 審核並批准倫理知識");
 for(const item of inventory.rows.filter(r=>r.kind==="record"&&r.payload.document===doc.id)){
  const d=detail(final,item.payload.summary);add(d,"p",item.retrieval_eligible?"符合本模式檢索條件。":"未進入本模式檢索。");
  add(d,"p",item.generated_by||"人工整理草稿");rights(d,item);
  fieldsForm(detail(d,"修改內容並另存新版本"),item.payload.segments[0],item.payload);
 }
 button(final,state.mode==="LIVE"?"執行真正的 B / D 比較":"查看 FIXTURE 示範",()=>{location.assign("/");});
};
