// Time-based script. This module has no model, network, rendering or chat dependency.
export const cues=[
 {at:0,role:null,gesture:"idle"},
 {at:700,role:"elder",gesture:"wave"},
 {at:4800,role:"wife",gesture:"nod"},
 {at:8900,role:"receptionist",gesture:"talk"},
 {at:14300,role:"table",gesture:"idle"},
];
export const duration=17000;

export function createPlay({render,narrate,stopNarration,finish,state,
 now=()=>performance.now(),schedule=setTimeout,cancel=clearTimeout}){
 let elapsed=0, started=0,index=-1,timer,mode="ready",muted=false;
 function dispatch(speak){
  if(index<0)return;
  const cue=cues[index];
  render(cue);
  if(speak&&cue.role&&cue.role!=="table"&&!muted)narrate(cue);
 }
 function clear(){cancel(timer);stopNarration();}
 function tick(){
  if(mode!=="playing")return;
  elapsed=now()-started;
  if(elapsed>=duration){complete();return;}
  const next=cues.findLastIndex(cue=>cue.at<=elapsed);
  if(next!==index){clear();index=next;dispatch(true);}
  timer=schedule(tick,(cues[index+1]?.at??duration)-elapsed);
 }
 function complete(){
  clear();mode="complete";state(mode);
  index=cues.length-1;dispatch(false);finish();
 }
 function play(){
  clear();elapsed=0;index=-1;started=now();mode="playing";state(mode);tick();
 }
 function pause(){
  if(mode!=="playing")return;
  elapsed=now()-started;clear();mode="paused";state(mode);
 }
 function resume(){
  if(mode!=="paused")return;
  started=now()-elapsed;mode="playing";state(mode);dispatch(true);tick();
 }
 return {play,pause,resume,skip:complete,stop(){
  clear();mode="ready";state(mode);
 },mute(value){
  muted=value;
  if(muted)stopNarration();
  else if(mode==="playing")dispatch(true);
 },get mode(){return mode;}};
}
