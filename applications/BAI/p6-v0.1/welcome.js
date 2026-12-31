import {createPlay} from "./welcome-play.js";
import {createVoice} from "./voice.js";

const labels={
 "zh-Hant":{elder:"長者",wife:"妻子",receptionist:"接待員",enter:"歡迎來到查經室。",table:"請移步查經桌。",standIn:"暫用角色",
  play:"播放迎賓劇",pause:"暫停",resume:"繼續",skip:"略過迎賓劇",replay:"重播迎賓劇",mute:"迎賓靜音",unmute:"恢復迎賓聲音",start:"開始查經問答",
  loading:"正在載入迎賓劇…",unavailable:"暫時無法載入迎賓劇，仍可開始查經。",textOnly:"3D 未能載入；可繼續閱讀字幕。"},
 en:{elder:"Elder",wife:"Wife",receptionist:"Receptionist",enter:"Welcome to the Bible study room.",table:"Please join us at the study table.",standIn:"Temporary character",
  play:"Play welcome",pause:"Pause",resume:"Resume",skip:"Skip welcome",replay:"Replay welcome",mute:"Mute welcome",unmute:"Unmute welcome",start:"Start Bible study Q&A",
  loading:"Loading the welcome play…",unavailable:"The welcome play is unavailable. You can still start Bible study.",textOnly:"3D could not load. Captions are still available."}
};

const muteKey="bai-seeker-welcome-muted";

export function mountWelcome(host,{getConfig,prepare,language,voiceChoice=()=>undefined,onStudy=()=>{},beforePlay=()=>{},onComplete=()=>{}}){
 const by=id=>host.querySelector('[data-welcome="'+id+'"]');
 const copy=()=>labels[language()]||labels["zh-Hant"];
 let config,scene,video,videoMode="ready",preparing=false,muted=false,speakingRole=null,currentCue=null,epoch=0;
 const speech=createVoice(window.speechSynthesis,window.SpeechSynthesisUtterance,state=>{
  scene?.welcomeSpeech(speakingRole,state==="SPEAKING");
 });
 const caption=cue=>{
  const words=copy();
  if(!cue.role)return words.enter;
  if(cue.role==="table")return words.table;
  const standIn=!config?.assets[cue.role]||scene?.placeholders.includes(cue.role);
  return words[cue.role]+(standIn?" ("+words.standIn+")":"")+" · "+(config?.lines[language()]?.[cue.role]||"");
 };
 const mode=()=>video?videoMode:play.mode;
 function translate(){
  const words=copy();
  for(const key of ["play","skip","replay","start"])by(key).textContent=words[key];
  by("pause").textContent=mode()==="paused"?words.resume:words.pause;
  by("mute").textContent=muted?words.unmute:words.mute;
  by("mute").setAttribute("aria-pressed",String(muted));
  if(currentCue)by("caption").textContent=caption(currentCue);
 }
 const play=createPlay({
  render(cue){currentCue=cue;by("caption").textContent=caption(cue);scene?.welcomeCue(cue.role,cue.gesture);},
  narrate(cue){
   speech.stop();speakingRole=cue.role;
   const lang=language();
   const line=config?.lines[lang]?.[cue.role];
   if(line)speech.speak(line,lang,voiceChoice(lang));
  },
  stopNarration(){speech.stop();scene?.welcomeSpeech(null,false);},
  finish(){by("start").hidden=false;onComplete();},
  state:showState,
 });
 function showState(state){
  by("play").hidden=state!=="ready";
  by("pause").hidden=!["playing","paused"].includes(state);
  by("replay").hidden=state!=="complete";
  by("start").hidden=state!=="complete";
  scene?.pauseWelcome(state==="paused");
  translate();
 }
 function finishVideo(){
  if(videoMode==="complete")return;
  video.pause();videoMode="complete";showState(videoMode);
  onComplete();
 }
 function startVideo(media,request){
  video=media;
  scene=null;currentCue=null;
  by("caption").textContent="";
  video.playsInline=true;
  video.muted=muted;
  const failed=()=>{
   if(request!==epoch||videoMode==="complete")return;
   by("notice").textContent=copy().unavailable;
   finishVideo();
  };
  video.onended=()=>{if(request===epoch)finishVideo();};
  video.onerror=failed;
  videoMode="playing";showState(videoMode);
  video.play().catch(error=>{if(error.name!=="AbortError"||videoMode==="playing")failed();});
 }
 function pause(){
  if(!video)return play.pause();
  if(videoMode==="playing"){
   video.pause();videoMode="paused";showState(videoMode);
  }
 }
 function stop(){
  epoch++;
  if(video){video.pause();video=null;}
  play.stop();
 }
 async function start(){
  if(preparing)return;
  stop();
  const request=epoch;
  beforePlay();preparing=true;by("play").disabled=true;by("replay").disabled=true;
  try{
   by("notice").textContent=copy().loading;config=null;
   config=await getConfig();
   if(request!==epoch)return;
   const result=await prepare(config);
   if(request!==epoch){
    if(config.video)result.pause();
    else result?.welcomeCue("table","idle");
    return;
   }
   by("notice").textContent="";
   if(config.video){startVideo(result,request);return;}
   scene=result;play.play();
  }catch{
   if(request!==epoch)return;
   by("notice").textContent=config&&!config.video?copy().textOnly:copy().unavailable;
   if(config&&!config.video){scene=null;play.play();}
   else play.skip();
  }finally{preparing=false;by("play").disabled=false;by("replay").disabled=false;}
 }
 by("play").onclick=start;
 by("pause").onclick=()=>{
  if(mode()!=="paused")return pause();
  if(!video)return play.resume();
  videoMode="playing";showState(videoMode);
  const current=video;
  current.play().catch(()=>{if(video===current&&videoMode==="playing")current.onerror();});
 };
 by("skip").onclick=()=>{epoch++;by("notice").textContent="";if(video)finishVideo();else play.skip();};
 by("replay").onclick=start;
 function setMute(value){
  if(value===muted)return;
  muted=value;
  if(video)video.muted=muted;
  play.mute(muted);
  translate();
 }
 function restoreMute(){
  try{setMute(localStorage.getItem(muteKey)==="yes");}catch{}
 }
 restoreMute();
 window.addEventListener("storage",event=>{if(event.key===muteKey)restoreMute();});
 window.addEventListener("pageshow",restoreMute);
 window.addEventListener("pagehide",stop);
 by("mute").onclick=()=>{
  setMute(!muted);
  try{localStorage.setItem(muteKey,muted?"yes":"no");}catch{}
 };
 by("start").onclick=()=>onStudy();
 translate();
 return {translate,pause,stop};
}
