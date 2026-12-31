import {mountWelcome} from "./welcome.js";
import {createVoice} from "./voice.js";
const by=id=>document.getElementById(id);
const en={language:"Language",title:"Virtual Welcome Room",welcome:"Welcome. Bring your questions or curiosity about Christianity.",
 entrance:"Entrance",assistant:"BAI assistant",table:"Bible study table",quiet:"Quiet conversation area",
 navigation:"Click an object, drag to orbit, scroll to zoom, or use the arrow keys.",
 roomWelcome:"Explore at your own pace. You can leave whenever you wish.",
 chat:"Talk with BAI",identity:"I’m an AI sharing a Christian perspective. You can ask questions, disagree, or end the conversation.",
 scenarios:"Choose a topic to begin",own:"Ask my own question",jesus:"Why do Christians believe Jesus is God?",
 science:"I trust science. Why would I need religion?",explore:"How could I start learning about Christianity?",
 follow:"Try a follow-up question",question:"Your question",send:"Send question",end:"End and delete conversation",newSession:"Start new conversation",
 videoPlay:"Play silent background",videoPause:"Pause background",voice:"Read answers aloud",voiceStop:"Stop speaking",voiceReplay:"Replay answer",voiceChoice:"Voice",voiceTest:"Test voice",
 privacy:"This tab keeps the conversation for refresh. End conversation clears it.",stop:"Stop waiting",
 worker:"Want to speak with a church worker?",workerText:"If you wish, contact a local church you trust and ask if someone is available to listen. BAI will not contact anyone or collect contact details."};
const zh=Object.fromEntries(Array.from(document.querySelectorAll("[data-copy]"),node=>[node.dataset.copy,node.textContent]));
zh.videoPause="暫停背景影片";
const key="bai-seeker-tab-v611";
let saved={rows:[],session:null,language:"zh-Hant"};
try{saved={...saved,...JSON.parse(sessionStorage.getItem(key)||"{}")};}catch{}
let {session,rows}=saved;
let mode=null,busy=false,epoch=0,scene=null,requestID=null,examples={},pollTimer;
by("language").value=saved.language;
by("scenario").value=saved.scenario||"";
function persist(){
 try{sessionStorage.setItem(key,JSON.stringify({rows,session,language:by("language").value,scenario:by("scenario").value}));}
 catch{by("status").textContent=text("此分頁無法保存新紀錄，請保持頁面開啟。","This tab cannot save the latest transcript. Keep this page open.");}
}
const english=()=>by("language").value==="en";
const text=(traditional,englishText)=>english()?englishText:traditional;
let lastIssue=null;
const voice=createVoice(window.speechSynthesis,window.SpeechSynthesisUtterance,(state,detail,technical)=>{
 by("voice-stop").disabled=state!=="SPEAKING"&&detail!=="queued";
 if(state==="SPEAKING")scene?.pose("speaking");
 else if(detail!=="queued")scene?.pose("idle");
 const copy={
  voice_unsupported:["瀏覽器不支援朗讀。","Speech synthesis is unavailable in this browser."],
  voice_missing:["找不到此語言的本機語音。選用或安裝語音後請再按重聽。","No compatible local voice. Select or install one, then click Replay again."],
  voice_no_start:["朗讀未啟動。請再按重聽以允許播放。","Speech did not start. Click Replay again to allow playback."],
  voice_error:["此語音無法播放。您仍可閱讀。","Playback failed. You can still read the reply."],
  queued:["等待瀏覽器開始播放","Waiting for browser playback"]
 };
 by("voice-status").textContent=state+(copy[detail]?" · "+text(...copy[detail]):"")+(technical?" ("+technical+")":"");
 if(state==="ERROR"&&detail!==lastIssue){
  lastIssue=detail;post("/api/client-issue",{code:detail,session}).catch(()=>{});
 }else if(state==="SPEAKING")lastIssue=null;
});
const voiceKey="bai-seeker-preferred-voices";
let preferred={};
try{preferred=JSON.parse(localStorage.getItem(voiceKey)||"{}")||{};}catch{}
function listVoices(){
 const lang=by("language").value, select=by("voice-choice");
 select.replaceChildren();
 const automatic=new Option(text("自動選擇本機語音","Automatic local voice"),"");
 select.add(automatic);
 for(const item of voice.choices(lang)){
  const type=item.localService===false?text("可能使用瀏覽器提供者","may use browser provider"):text("本機","local");
  select.add(new Option(item.name+" · "+item.lang+" · "+type,item.voiceURI));
 }
 select.value=preferred[lang]||"";
 by("voice-status").textContent=voice.choices(lang).length?text("可測試或重聽語音。","Select a voice or replay an answer."):
  text("正在等待語音清單。若仍無中文語音，請到 Windows 設定 → 時間與語言 → 語音，新增中文語音，再重新開啟 Chrome。","Waiting for voices. If none appear, add a Chinese voice in Windows Settings → Time & language → Speech, then reopen Chrome.");
}
window.speechSynthesis?.addEventListener("voiceschanged",listVoices);
by("voice-choice").onchange=()=>{
 const lang=by("language").value, value=by("voice-choice").value;
 const chosen=voice.choices(lang).find(item=>item.voiceURI===value);
 if(chosen?.localService===false&&!window.confirm(text("此語音可能交由瀏覽器的語音服務處理文字。要使用嗎？","This voice may send text to the browser’s speech provider. Use it?"))){
  listVoices();return;
 }
 preferred[lang]=value;
 try{localStorage.setItem(voiceKey,JSON.stringify(preferred));}catch{}
};
by("voice-test").onclick=()=>{
 const lang=by("language").value;
 voice.speak(text("您好，歡迎來到 BAI。","Hello, and welcome to BAI."),lang,preferred[lang]);
};
const validated=row=>row?.reply.mode==="LIVE"&&row.reply.reviews?.theology==="PASS"&&row.reply.reviews?.governance==="PASS";
function readReply(row){
 if(validated(row)){const lang=row.language||by("language").value;voice.speak(row.reply.answer,lang,preferred[lang]);}
}
by("voice-enabled").onchange=()=>{if(!by("voice-enabled").checked)voice.stop();else voice.status(by("language").value);};
by("voice-stop").onclick=()=>voice.stop();
by("voice-replay").onclick=()=>readReply(rows.findLast(validated));
function setMode(){
 by("mode").textContent=mode==="FIXTURE"?text("FIXTURE — 編寫示範","FIXTURE — Authored demonstration"):
  mode==="LIVE"?text("LIVE — 本機 Qwen 推論","LIVE — Real Qwen inference"):
  mode==="ERROR"?text("LIVE 暫不可用","LIVE unavailable"):text("正在載入服務","Loading service");
 const fixture=mode==="FIXTURE";
 const scenario=by("scenario").value;
 by("question").readOnly=fixture;
 by("scenario").disabled=busy;
 by("send").disabled=busy||mode==="ERROR"||!mode||(fixture&&(!scenario||rows.length>=3));
 by("stop").hidden=!busy;
 by("voice-replay").disabled=!rows.some(validated);
 const replayAvailable=rows.some(row=>row.reply.mode==="LIVE");
 by("replay").hidden=!replayAvailable&&mode!=="ERROR";
 by("replay").disabled=!replayAvailable;
 by("replay").textContent=replayAvailable?text("REPLAY · 查看保存的回覆","REPLAY · View saved reply"):
  text("REPLAY · 此分頁尚無保存的回覆","REPLAY · No saved reply in this tab");
}
async function post(path,body){
 const generic=text("抱歉，BAI 暫時無法完成這個問題的回答。您可以稍後再試；如果希望深入討論，也歡迎與教會的牧長或同工交流。",
  "Sorry, BAI can’t complete an answer right now. You can try again later. If you’d like to discuss this further, you’re welcome to speak with a pastor or church worker.");
 let response,data;
 try{
  response=await fetch(path,{method:"POST",body:JSON.stringify(body),keepalive:path==="/api/end"});
  data=await response.json();
 }catch{
  if(path==="/api/ask")post("/api/client-issue",{code:"network",session,request:body.request}).catch(()=>{});
  throw Error(generic);
 }
 if(!response.ok){
  if(response.status!==422)throw Error(generic);
  const messages=String(data.error||"").split(" / ");
  throw Error(messages[+english()]||messages[0]||generic);
 }
 return data;
}
function stopWaiting(){
 voice.stop();
 if(!requestID)return;
 const id=requestID;
 requestID=null;epoch++;busy=false;
 clearTimeout(pollTimer);
 post("/api/cancel",{request:id}).catch(()=>{});
 scene?.pose("idle");
 by("status").textContent=text("已停止等候。正在執行的模型呼叫結束後會釋放資源。","Stopped waiting. An in-flight model call will release resources when it ends.");
 setMode();
}
function endSession(){
 stopWaiting();
 const previous=session;
 epoch++;session=null;rows=[];busy=false;
 by("messages").replaceChildren();by("replay-result").replaceChildren();by("next").hidden=true;by("question").value="";
 try{sessionStorage.removeItem(key);}catch{}
 setMode();
 if(previous)post("/api/end",{session:previous}).catch(()=>{});
}
function addTurn(kind,answer,data){
 const article=document.createElement("article");
 article.className=kind;
 const label=document.createElement("strong");
 label.textContent=kind==="visitor"?text("你","You"):data.mode==="FIXTURE"?text("BAI · 示範","BAI · fixture"):"BAI · "+data.mode;
 const paragraph=document.createElement("p");paragraph.textContent=answer;
 article.append(label,paragraph);
 if(data?.references?.length){
  const ref=document.createElement("small");
  ref.textContent=text("已核對的經文地址 · ","Verified Bible references · ")+data.references.join("、");
  article.append(ref);
 }
 if(data?.reading_references?.length&&!data.references?.length){
  const reading=document.createElement("small");
  reading.textContent=text("可閱讀的已核對經文 · ","Verified suggested reading · ")+data.reading_references.join("、");
  article.append(reading);
 }
 if(data?.context_sources?.length){
  const sources=document.createElement("small");
  sources.textContent=text("提供給模型的 K2 資料 · ","K2 context supplied · ")+
   data.context_sources.map(item=>`Champion ${item.volume}, PDF ${item.page} · ${item.title}`).join("、");
  article.append(sources);
 }
 (data?.mode==="REPLAY"?by("replay-result"):by("messages")).append(article);
}
const phases={loading:["載入資料","Loading"],generating:["產生回覆","Generating"],
 reviewing:["核對神學、治理與經文","Reviewing theology, governance and Scripture"],completed:["完成","Completed"]};
function paintProgress(stage,seconds){
 const pair=phases[stage]||phases.loading;
 by("status").textContent=text(...pair)+" · "+Number(seconds).toFixed(1)+" s";
}
by("chat-form").onsubmit=async event=>{
 event.preventDefault();
 if(busy||!["LIVE","FIXTURE"].includes(mode)||by("send").disabled)return;
 welcome.pause();
 const question=by("question").value, active=epoch, previous=session;
 const scenario=mode==="FIXTURE"?by("scenario").value:null;
 const id=crypto.randomUUID(),started=performance.now();
 requestID=id;busy=true;setMode();
 scene?.pose("thinking");
 paintProgress("loading",0);
 async function poll(){
  if(active!==epoch||!busy)return;
  try{
   const progress=await post("/api/progress",{request:id});
   if(active===epoch&&busy)paintProgress(progress.stage,(performance.now()-started)/1000);
  }catch{}
  if(active===epoch&&busy)pollTimer=setTimeout(poll,800);
 }
 pollTimer=setTimeout(poll,750);
 try{
  const reply=await post("/api/ask",{question,language:by("language").value,scenario,session,request:id});
  if(active!==epoch){if(!previous)post("/api/end",{session:reply.session}).catch(()=>{});return;}
  if(reply.mode!==mode)throw Error(text("回覆模式不符。","Reply mode mismatch."));
  session=reply.session;rows.push({question,reply,language:by("language").value});
  addTurn("visitor",question);addTurn("bai",reply.answer,reply);
  by("question").value="";
  by("next").hidden=!by("scenario").value||rows.length>=3;
  paintProgress("completed",reply.elapsed_seconds);
  scene?.pose("gesture");
  if(by("voice-enabled").checked)readReply(rows.at(-1));
  persist();
 }catch(error){
  if(active===epoch){
   by("status").textContent=error.message||text("LIVE 暫不可用。請查看保存的回覆。","LIVE unavailable. You may view a saved reply.");
   scene?.pose("idle");
  }
 }finally{
  if(active===epoch){busy=false;requestID=null;clearTimeout(pollTimer);setMode();}
 }
};
function fillExample(index){
 const scenario=by("scenario").value;
 by("question").value=examples[scenario]?.[index]?.[+english()]||"";
 by("question").focus();
}
by("scenario").onchange=()=>{
 if(mode==="FIXTURE")endSession();
 by("status").textContent="";
 if(by("scenario").value)fillExample(0);
 setMode();
};
by("next").onclick=()=>fillExample(rows.length);
by("stop").onclick=stopWaiting;
by("new-session").onclick=()=>{
 if(rows.length&&!window.confirm(text("開始新的對話會清除本分頁舊紀錄。要繼續嗎？","Starting over clears this tab’s old conversation. Continue?")))return;
 endSession();by("status").textContent=text("已開始新對話。","New conversation started.");
 by("question").focus();
};
by("end").onclick=()=>{endSession();by("status").textContent=text("對話已結束。","Conversation ended.");};
by("replay").onclick=()=>{
 const prior=rows.findLast(row=>row.reply.mode==="LIVE");
 if(!prior)return;
 const display=by("replay-result");display.replaceChildren();
 const question=document.createElement("p");question.textContent=prior.question;display.append(question);
 addTurn("bai",prior.reply.answer,{...prior.reply,mode:"REPLAY"});
};
function applyLanguage(){
 document.documentElement.lang=by("language").value;
 for(const node of document.querySelectorAll("[data-copy]"))node.textContent=(english()?en:zh)[node.dataset.copy];
 setMode();
}
window.addEventListener("pagehide",()=>{voice.stop();by("scene").querySelector("video")?.pause();});
by("language").onchange=()=>{
 applyLanguage();persist();listVoices();welcome.translate();
 if(mode==="FIXTURE")fillExample(rows.length);
};
applyLanguage();
for(const row of rows){addTurn("visitor",row.question);addTurn("bai",row.reply.answer,row.reply);}
function place(key){
 const notes={welcome:["你可以自由參觀，也可以隨時離開。","Explore at your own pace. You can leave whenever you wish."],
  talk:["BAI 歡迎你的問題。","BAI welcomes your questions."],
  bible:["選擇一個話題，回覆中的經文地址會在對話區顯示。","Choose a topic to see verified references alongside replies."],
  quiet:["你可以慢慢思考，也可以自行選擇是否和教會同工談談。","Take time to reflect. Speaking with a church worker is optional."]};
 by("place-note").textContent=text(...notes[key]);
 scene?.view(key);
 if(key==="talk")by("question").focus();
 if(key==="bible")by("scenario").focus();
 if(key==="quiet")by("church").querySelector("summary").focus();
}
for(const node of document.querySelectorAll("[data-place]"))node.onclick=()=>place(node.dataset.place);
async function setupRoom(welcomeConfig){
 const surface=by("scene");
 try{
  const config=welcomeConfig?null:await fetch("/api/appearance");
  if(!welcomeConfig&&welcomeSceneRequested)return;
  const settings=welcomeConfig?{
   background:welcomeConfig.assets.room?"glb":"3d",mediaUrl:"/api/welcome/assets/room",
   welcomeCast:Object.fromEntries(["elder","wife","receptionist"].map(role=>[role,
    welcomeConfig.assets[role]?"/api/welcome/assets/"+role:null]))
  }:config.ok?await config.json():{};
  if(welcomeConfig){
   scene?.dispose();scene=null;surface.querySelector("video")?.pause();surface.replaceChildren();
   surface.parentElement.querySelector(".avatar-portrait")?.remove();
   by("video-toggle").hidden=true;
  }
  if(welcomeConfig?.video){
   const media=document.createElement("video");
   media.src="/api/welcome/assets/video";
   surface.append(media);surface.hidden=false;
   by("plan").hidden=true;by("view-toggle").hidden=true;
   return media;
  }
  if(settings.avatar_source==="image"){
   const portrait=document.createElement("img");portrait.className="avatar-portrait";portrait.src="/api/avatar-media";
   portrait.alt=text("2D 接待員肖像","2D receptionist portrait");surface.parentElement.append(portrait);
  }
  if(settings.background==="image"||settings.background==="video"){
   const isImage=settings.background==="image";
   const media=document.createElement(isImage?"img":"video");
   media.src="/api/media";media.alt=text("接待室背景","Welcome room background");
   if(!isImage){
    media.defaultMuted=true;media.muted=true;media.volume=0;media.playsInline=true;
    media.onvolumechange=()=>{
     if(!media.muted)media.muted=true;
     if(media.volume!==0)media.volume=0;
    };
    media.disablePictureInPicture=true;
    const toggle=by("video-toggle");
    toggle.hidden=false;
    const update=()=>{
     toggle.dataset.copy=media.paused?"videoPlay":"videoPause";
     toggle.textContent=text(zh[toggle.dataset.copy],en[toggle.dataset.copy]);
    };
    media.onplay=media.onpause=update;
    toggle.onclick=()=>{if(media.paused)media.play().catch(()=>{by("place-note").textContent=text("影片無法播放。","Video playback failed.");});else media.pause();};
   }
   media.onerror=()=>{surface.hidden=true;by("plan").hidden=false;by("video-toggle").hidden=true;};
   surface.removeAttribute("tabindex");
   surface.append(media);surface.hidden=false;by("plan").hidden=true;
   by("room-help").textContent=text(isImage?"2D 圖片背景":"2D 影片背景",isImage?"2D image background":"2D video background");
   return;
  }
  surface.hidden=false;
  const module=await import("./scene.js");
  if(!welcomeConfig&&welcomeSceneRequested)return;
  const built=await module.buildScene(surface,place,{avatarUrl:"/api/avatar-media",mediaUrl:"/api/media",...settings});
  if(!welcomeConfig&&welcomeSceneRequested){built.dispose();return;}
  scene=built;
  by("plan").hidden=true;
  by("view-toggle").hidden=false;
  by("view-toggle").onclick=()=>{
   surface.hidden=!surface.hidden;by("plan").hidden=!surface.hidden;
   by("view-toggle").textContent=surface.hidden?"3D":"2D";
   if(!surface.hidden)scene.draw();
  };
  return scene;
 }catch(error){
  if(!welcomeConfig&&welcomeSceneRequested)return;
  surface.hidden=true;by("plan").hidden=false;
  if(welcomeConfig)throw error;
 }
}
async function init(){
 try{
  const [config,questions]=await Promise.all([fetch("/api/mode"),fetch("/api/examples")]);
  if(!config.ok||!questions.ok)throw Error();
  examples=await questions.json();
  mode=(await config.json()).mode;
  if(mode==="FIXTURE"&&by("scenario").value)fillExample(rows.length);
  by("next").hidden=!by("scenario").value||!rows.length||rows.length>=3;
 }catch{mode="ERROR";}
 setMode();
}
let welcomeSceneRequested=false;
const welcome=mountWelcome(by("welcome-play"),{
 language:()=>by("language").value,
 voiceChoice:lang=>preferred[lang],
 beforePlay(){voice.stop();if(!rows.length&&!busy)by("study-chat").hidden=true;},
 async getConfig(){
  const response=await fetch("/api/welcome");
  if(!response.ok)throw Error("Welcome configuration unavailable");
  return response.json();
 },
 prepare(config){welcomeSceneRequested=true;return setupRoom(config);},
 onComplete(){by("study-chat").hidden=false;},
 onStudy(){
  by("study-chat").hidden=false;
  scene?.view("bible");
  by("question").focus();
 }
});
init();
setupRoom();
listVoices();
