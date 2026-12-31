import {mountWelcome} from "../ask/welcome.js";
const by=id=>document.getElementById(id);
const form=by("settings");
let records=[],scene=null,libraryScene=null,busy=false;
function show(message){by("admin-status").textContent=message;}
async function api(path,data){
 const response=await fetch(path,data===undefined?{}:{method:"POST",body:JSON.stringify(data)});
 if(response.status===403){
  by("login-link").hidden=false;by("admin-content").hidden=true;
  throw Error("請登入擁有者帳號，或在登入後重新整理。");
 }
 const result=await response.json();
 if(!response.ok)throw Error(result.error||"無法完成操作。");
 return result;
}
function fill(settings){
 for(const [key,value] of Object.entries(settings))form.elements[key].value=value;
}
async function readFile(file){
 if(!file)return undefined;
 if(file.size>16*1024*1024)throw Error("每個檔案最多 16 MiB。");
 return new Promise((resolve,reject)=>{
  const reader=new FileReader();
  reader.onload=()=>resolve(String(reader.result).split(",")[1]);
  reader.onerror=()=>reject(Error("無法讀取檔案。"));
  reader.readAsDataURL(file);
 });
}
const chosen={};
function submission(){
 const settings=Object.fromEntries(new FormData(form));
 settings.scale=Number(settings.scale);settings.position=Number(settings.position);
 const compatible=(slot,kind)=>{
  const selected=chosen[slot];
  if(!selected||["3d","built_in"].includes(kind))return undefined;
  if(selected.kind!==kind)throw Error("選擇的媒體與來源設定不符，請重新選擇。");
  return selected.id;
 };
 return {settings,media_id:compatible("media",settings.background),
  avatar_media_id:compatible("avatar_media",settings.avatar_source)};
}
function selectAsset(slot,kind,id,name){
 const mode=slot==="media"?"background":"avatar_source";
 chosen[slot]={id,kind,name};
 form.elements[mode].value=kind;
 by("selected-files").textContent=Object.entries(chosen)
  .map(([key,asset])=>(key==="media"?"背景：":"接待員：")+asset.name).join(" · ");
}
const uploadControls={
 "upload-avatar-image":["avatar_media","image"],"upload-avatar-glb":["avatar_media","glb"],
 "upload-background-image":["media","image"],"upload-background-video":["media","video"],
 "upload-background-glb":["media","glb"],"upload-welcome-glb":[null,"glb"],"upload-welcome-video":[null,"video"]
};
for(const [id,[slot,kind]] of Object.entries(uploadControls))by(id).onchange=async()=>{
 const input=by(id),file=input.files[0],status=by(slot?"upload-info":"welcome-upload-info");
 if(!file)return;
 if(busy){input.value="";show("請等待目前操作完成後再選檔。");return;}
 busy=true;
 status.textContent="正在讀取 "+file.name;
 try{
  if(id==="upload-welcome-video"&&!/\.mp4$/i.test(file.name))throw Error("請選擇 MP4 影片。");
  const {id:asset}=await upload("/api/library/upload",{name:file.name,media:await readFile(file),kind},status);
  if(slot)selectAsset(slot,kind,asset,file.name);
  status.textContent="已登錄 "+file.name+(kind==="glb"?"，可在迎賓劇設定中指派。":"。");
  show("已上傳 "+file.name+"，可預覽或套用。");
  if(by("media-library").open)await refreshLibrary();
  else fillWelcomeAssets((await api("/api/library")).assets);
  if(id==="upload-welcome-video")welcomeForm.elements.video.value=asset;
 }catch(error){
  const message="上傳失敗 · "+file.name+" · "+error.message;
  status.textContent=message;show(message);
 }
 finally{input.value="";busy=false;}
};

function libraryButton(label,action){
 const button=document.createElement("button");button.type="button";button.textContent=label;button.onclick=action;return button;
}
async function previewLibraryModel(asset){
 if(busy)return;
 busy=true;
 const container=by("library-preview");
 try{
  libraryScene?.dispose();libraryScene=null;
  container.replaceChildren();container.hidden=false;
  const module=await import("../ask/scene.js");
  libraryScene=await module.buildScene(container,key=>libraryScene?.view(key),
   {avatar_source:"glb",avatarUrl:"/api/library/"+asset.id,framing:"close"});
 }catch(error){container.textContent="無法預覽 3D 模型："+error.message;}
 finally{busy=false;}
}
async function refreshLibrary(){
 const host=by("library-items");
 try{
  const {assets}=await api("/api/library");
  fillWelcomeAssets(assets);
  host.replaceChildren();
  if(!assets.length)host.textContent="尚無已註冊的媒體。";
  for(const asset of assets){
   const card=document.createElement("article");
   const name=document.createElement("p");name.textContent=asset.name;card.append(name);
   const kind=asset.mime==="model/gltf-binary"?"glb":asset.mime.split("/")[0];
   if(kind!=="glb"){
    const thumbnail=document.createElement(kind==="image"?"img":"video");
    thumbnail.src="/api/library/"+asset.id;
    if(kind==="image"){thumbnail.alt=asset.name;thumbnail.loading="lazy";}
    else{thumbnail.muted=true;thumbnail.controls=true;thumbnail.preload="metadata";}
    thumbnail.onerror=()=>{thumbnail.remove();const message=document.createElement("p");
     message.textContent="無法載入此媒體。請確認伺服器檔案仍可讀取。";card.append(message);};
    card.append(thumbnail);
   }
   const pick=slot=>selectAsset(slot,kind,asset.id,asset.name);
   if(kind!=="video")card.append(libraryButton("選為接待員",()=>pick("avatar_media")));
   card.append(libraryButton("選為背景",()=>pick("media")));
   if(kind==="glb")card.append(libraryButton("預覽 3D 模型",()=>previewLibraryModel(asset)));
   host.append(card);
  }
 }catch(error){host.textContent=error.message;}
}
by("media-library").ontoggle=()=>{
 if(by("media-library").open)refreshLibrary();
 else{libraryScene?.dispose();libraryScene=null;by("library-preview").hidden=true;}
};
by("refresh-library").onclick=refreshLibrary;
by("import-library").onclick=async()=>{
 if(busy)return;
 busy=true;
 const box=by("import-result");
 box.textContent="正在檢查伺服器媒體目錄。";
 try{
  const result=await api("/api/library/import",{});
  box.textContent="已匯入 "+result.imported+"，已存在 "+result.duplicates+"，失敗 "+result.errors.length+"。";
  for(const e of result.errors){
   const error=document.createElement("p");error.textContent=e.name+" · "+e.error;box.append(error);
  }
  await refreshLibrary();
 }catch(error){box.textContent=error.message;}
 finally{busy=false;}
};
async function upload(path,data,status=by("upload-info")){
 return new Promise((resolve,reject)=>{
  const request=new XMLHttpRequest();
  request.open("POST",path);
  request.responseType="json";
  request.timeout=90000;
  request.upload.onprogress=event=>{
   if(event.lengthComputable)status.textContent="上傳 "+Math.round(event.loaded*100/event.total)+"%";
  };
  request.onload=()=>{
   if(request.status===403){
    by("login-link").hidden=false;by("admin-content").hidden=true;
    reject(Error("請重新登入擁有者帳號。"));return;
   }
   if(request.status!==200){reject(Error(request.response?.error||"伺服器拒絕上傳（HTTP "+request.status+"）。"));return;}
   status.textContent="檔案已驗證。";resolve(request.response);
  };
  request.onerror=request.ontimeout=()=>reject(Error("上傳中斷或逾時。"));
  request.setRequestHeader("Content-Type","application/json");
  request.send(JSON.stringify(data));
 });
}
function rows(errorsOnly=false){
 const query=by("filter").value.trim().toLowerCase(),host=by("diagnostics");
 host.replaceChildren();
 for(const record of records.filter(row=>(!errorsOnly||row.error)&&JSON.stringify(row).toLowerCase().includes(query)).reverse()){
  const item=document.createElement("details"),title=document.createElement("summary");
  title.textContent=[record.at,record.failed_stage||record.outcome,record.error?.category,record.recovery].filter(Boolean).join(" · ");
  const detail=document.createElement("pre");detail.textContent=JSON.stringify(record,null,2);
  item.append(title,detail);host.append(item);
 }
 if(!host.childNodes.length)host.textContent="沒有符合的紀錄。";
}
async function refresh(errorsOnly=false){
 try{records=(await api("/api/diagnostics")).reviews;rows(errorsOnly);}
 catch(error){show(error.message);}
}
async function change(action){
 if(busy)return;
 busy=true;
 try{
  const {settings,avatar_features:features}=await upload(action,action==="/api/default"?{}:await submission());
  if(action!=="/api/preview"){
   fill(settings);
   for(const key of Object.keys(chosen))delete chosen[key];
   by("selected-files").textContent="已套用目前設定。";
  }
  scene?.dispose();scene=null;
  const preview=by("preview-box");
  preview.replaceChildren();preview.hidden=false;
  const avatarUrl=action==="/api/preview"?"/api/preview-avatar":"/seeker/ask/api/avatar-media";
  const mediaUrl=action==="/api/preview"?"/api/preview-media":"/seeker/ask/api/media";
  by("asset-features").textContent=settings.avatar_source==="image"?"2D 肖像不能獨立做 3D 動畫。":
   features?"骨架："+features.skeletons+" · 動畫片段："+features.clips+" · 臉部／變形目標："+features.morph_targets+"（須由資產提供相容名稱）。":"內建 3D 接待員。";
  if(["3d","glb"].includes(settings.background)){
   try{
    const module=await import("../ask/scene.js");
    scene=await module.buildScene(preview,key=>scene.view(key),{...settings,avatarUrl,mediaUrl});
   }catch{preview.textContent="無法啟用 WebGL；設定仍可使用 2D 介面。";}
  }else{
   const node=document.createElement(settings.background==="image"?"img":"video");
   node.src=mediaUrl;
   node.controls=true;node.muted=true;node.alt="接待室背景預覽";
   preview.append(node);
  }
  if(settings.avatar_source==="image"){
   const portrait=document.createElement("img");portrait.className="avatar-portrait";portrait.src=avatarUrl;
   portrait.alt="2D 接待員肖像";preview.append(portrait);
  }
  show(action==="/api/preview"?"預覽尚未套用。":"設定已保存。");
 }catch(error){by("upload-info").textContent="操作失敗。";show(error.message);}
 finally{busy=false;}
}
by("preview-button").onclick=()=>change("/api/preview");
by("default-button").onclick=()=>change("/api/default");
form.onsubmit=event=>{event.preventDefault();change("/api/apply");};
by("filter").oninput=()=>rows();by("refresh").onclick=()=>refresh();
const welcomeForm=by("welcome-settings");
const roles=["elder","wife","receptionist"];
const slots=[...roles,"room"];
const languages=["zh-Hant","en"];
let previewScene;
function showWelcomeMode(){
 const video=welcomeForm.elements.mode.value==="video";
 by("welcome-video").hidden=!video;
 by("welcome-3d").hidden=video;
 for(const input of by("welcome-3d").querySelectorAll("input"))input.disabled=video;
}
welcomeForm.elements.mode.onchange=showWelcomeMode;
function fillWelcomeAssets(assets,selected=null){
 const video=welcomeForm.elements.video;
 const current=video.value;
 video.replaceChildren(new Option("使用目前已套用的 MP4 背景","background"));
 for(const asset of assets.filter(item=>item.mime==="video/mp4"))video.add(new Option(asset.name,asset.id));
 if(current)video.value=current;
 for(const slot of slots){
  const select=welcomeForm.elements[slot];
  const value=selected?selected[slot]:select.value;
  select.replaceChildren(new Option(slot==="room"?"內建迎賓房間":"暫用角色",""));
  for(const asset of assets.filter(item=>item.mime==="model/gltf-binary")){
   select.add(new Option(asset.name,asset.id));
  }
  if(value&&!Array.from(select.options).some(option=>option.value===value)){
   select.add(new Option("已指派的素材目前無法讀取",value));
  }
  select.value=value||"";
 }
}
async function fillWelcome(config){
 const {assets}=await api("/api/library");
 fillWelcomeAssets(assets,config.assets);
 welcomeForm.elements.mode.value=config.video?"video":"glb";
 welcomeForm.elements.video.value=config.video||"background";
 showWelcomeMode();
 for(const lang of languages)for(const role of roles){
  welcomeForm.elements[lang+"-"+role].value=config.lines[lang][role];
 }
}
function welcomeDraft(){
 return {
  video:welcomeForm.elements.mode.value==="video"?welcomeForm.elements.video.value:null,
  assets:Object.fromEntries(slots.map(slot=>[slot,welcomeForm.elements[slot].value||null])),
  lines:Object.fromEntries(languages.map(lang=>[lang,Object.fromEntries(
   roles.map(role=>[role,welcomeForm.elements[lang+"-"+role].value]))]))
 };
}
const welcomePreview=mountWelcome(by("admin-welcome"),{
 language:()=>by("welcome-language").value,
 getConfig:()=>{
  if(!welcomeForm.reportValidity())throw Error("請填寫迎賓劇台詞。");
  return welcomeDraft();
 },
 async prepare(config){
  const host=by("welcome-preview");
  previewScene?.dispose();previewScene=null;host.replaceChildren();host.hidden=false;
  if(config.video){
   const video=document.createElement("video");
   video.src=config.video==="background"?"/api/welcome/background":"/api/library/"+config.video;
   host.append(video);
   return video;
  }
  const {buildScene}=await import("../ask/scene.js");
  previewScene=await buildScene(host,()=>{},{
   background:config.assets.room?"glb":"3d",
   mediaUrl:config.assets.room?"/api/library/"+config.assets.room:null,
   welcomeCast:Object.fromEntries(roles.map(role=>[role,
    config.assets[role]?"/api/library/"+config.assets[role]:null]))
  });
  return previewScene;
 },
 onStudy:()=>{by("admin-welcome").querySelector('[data-welcome="notice"]').textContent="預覽結束。訪客會留在同一頁並進入查經問答。";}
});
by("welcome-language").onchange=welcomePreview.translate;
async function saveWelcome(reset){
 try{
  welcomePreview.stop();
  const config=await api(reset?"/api/welcome/default":"/api/welcome",reset?{}:welcomeDraft());
  await fillWelcome(config);
  show(reset?"已恢復迎賓劇預設。":"已套用迎賓劇。");
 }catch(error){show(error.message);}
}
welcomeForm.onsubmit=event=>{event.preventDefault();saveWelcome(false);};
by("welcome-default").onclick=()=>saveWelcome(true);
try{
 fill(await api("/api/settings"));
 by("admin-content").hidden=false;show("");await refresh(true);await fillWelcome(await api("/api/welcome"));
}catch(error){show(error.message);}
