"use strict";
const $=id=>document.getElementById(id);
const target=document.getElementById("body");
let query="",matches=[];
function add(box,tag,text=""){const e=document.createElement(tag);e.textContent=text;box.append(e);return e;}
function button(box,label,action){const b=add(box,"button",label);b.type="button";b.onclick=action;return b;}
async function request(path,body){
 const options={headers:{"X-K1-Admin":sessionStorage.getItem("k1-admin")||""}};
 if(body){options.method="POST";options.headers["Content-Type"]="application/json";options.body=JSON.stringify(body);}
 const r=await fetch(path,options),data=await r.json();
 if(!r.ok)throw Error(data.error);return data;
}
async function act(body){
 try{
  const result=await request("/api/index",body);
  if(body.operation==="search")matches=result.saved;
  await refresh();
 }catch(e){$("status").textContent=e.message;}
}
async function refresh(){
 try{
  const data=await request("/api/admin");
  $("status").textContent=data.index_error|| (data.active?"常設授權有效":"常設授權不可用");
  target.replaceChildren();
  const tools=add(target,"section");
  add(tools,"h2","索引進度");
  for(const [volume,stage,name] of [[1,"A","第一冊試行"],[1,"B","第一冊完整索引"],[2,"C","第二冊完整索引"]]){
   const line=add(tools,"div");
   const job=data.jobs.find(row=>row.volume===volume&&row.stage===stage);
   add(line,"p",name+" · "+(job?job.status+" · "+job.cursor+"/"+job.discovered:"尚未啟動"));
   if(!data.active_job&&job?.status!=="complete")
    button(line,job?"繼續":"開始",()=>{if(stage==="A"||job||window.confirm("啟動本機全冊索引？"))act({operation:job?"resume":"start",volume,stage});});
   if(job?.status==="running"){button(line,"暫停",()=>act({operation:"pause",volume,stage}));button(line,"取消",()=>act({operation:"cancel",volume,stage}));}
  }
  const search=add(target,"section");add(search,"h2","搜尋已索引內容");
  const input=add(search,"input"); input.value=query;input.oninput=()=>{query=input.value;};
  input.setAttribute("aria-label","搜尋主題");
  button(search,"搜尋",()=>act({operation:"search",query}));
  for(const row of matches){
   add(search,"p",row.heading+" · 第 "+row.volume+" 冊 · PDF "+row.page+" · "+row.reason);
   add(search,"p",row.text);
   button(search,"撤回此段",()=>{if(window.confirm("阻止此段日後檢索？")){matches=matches.filter(x=>x.id!==row.id);act({operation:"revoke",id:row.id});}});
  }
  const report=add(target,"section");add(report,"h2","來源與索引稽核");
  for(const row of data.counts)add(report,"p","第 "+row.volume+" 冊 · 可檢索 "+row.eligible+"／"+row.total);
  add(report,"p","機器整理的候選倫理紀錄："+data.ethical_count+"。尚無個別神學認可。");
  for(const row of data.totals)add(report,"p","第 "+row.volume+" 冊 · "+row.reason+"："+row.count);
  const events=add(report,"details");add(events,"summary","最近處理紀錄");
  add(events,"pre",JSON.stringify(data.events,null,2));
 }catch(e){$("status").textContent=e.message;}
}
$("unlock").onclick=()=>{sessionStorage.setItem("k1-admin",$("key").value.trim());$("key").value="";refresh();};
if(sessionStorage.getItem("k1-admin"))refresh();
setInterval(()=>{if(sessionStorage.getItem("k1-admin") && document.activeElement?.tagName!=="INPUT")refresh();},3500);
