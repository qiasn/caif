import {test} from "node:test";
import assert from "node:assert/strict";
import {createPlay,duration} from "./welcome-play.js";

test("welcome follows the 17-second script, pausing narration and resuming at the same cue",()=>{
 let time=0, pending, completed=0;
 const cues=[], spoken=[], states=[];
 const play=createPlay({
  now:()=>time,schedule:(fn,ms)=>{pending={fn,at:time+ms};},
  cancel:()=>{pending=null;},render:cue=>cues.push(cue.role),narrate:cue=>spoken.push(cue.role),
  stopNarration:()=>{},finish:()=>completed++,state:mode=>states.push(mode)
 });
 function advance(ms){
  const end=time+ms;
  while(pending&&pending.at<=end){const next=pending;time=next.at;next.fn();}
  time=end;
 }
 play.play();advance(1000);play.pause();advance(9000);
 assert.deepEqual(cues,[null,"elder"]);
 play.resume();advance(3800);play.mute(true);advance(4100);
 assert.deepEqual(spoken,["elder","elder","wife"]);
 advance(duration-8900);
 assert.deepEqual(cues,[null,"elder","elder","wife","receptionist","table","table"]);
 assert.equal(completed,1);
 play.play();advance(100);play.skip();
 assert.equal(cues.at(-1),"table");
 assert.equal(completed,2);
 assert.deepEqual(states,["playing","paused","playing","complete","playing","complete"]);
 advance(duration);assert.equal(completed,2);
});

test("the bundled GLB can render all three stand-ins and animate the elder",async()=>{
 const T=await import("./vendor/three.module.min.js");
 const {createCast,clipsFor}=await import("./welcome-stage.js");
 const {GLTFLoader}=await import("./vendor/GLTFLoader.js");
 const {readFileSync}=await import("node:fs");
 const raw=readFileSync(new URL("./assets/receptionist.glb",import.meta.url));
 const loader={loadAsync:()=>new GLTFLoader().parseAsync(
  raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),"")};
 const world=new T.Scene();
 const cast=await createCast(world,loader,{},"fixture");
 assert.deepEqual(cast.placeholders,["elder","wife","receptionist"]);
 cast.cue("elder","wave");
 cast.speak("elder",true);
 cast.tick(125,.016,{position:new T.Vector3(1,3,5)},true);
 const elder=world.getObjectByName("elder");
 assert.ok(elder.getObjectByName("WaveArm").rotation.z>1);
 const mouth=elder.getObjectByName("Mouth");
 assert.ok(mouth.morphTargetInfluences[mouth.morphTargetDictionary.Open]>0);
 assert.ok(mouth.morphTargetInfluences[mouth.morphTargetDictionary.Smile]>0);
 assert.equal(clipsFor([{name:"Rig|Wave"},{name:"Talk"}]).wave.name,"Rig|Wave");
 cast.dispose();
});

test("a composed room removes bundled skinned actors and keeps static furniture",async()=>{
 const T=await import("./vendor/three.module.min.js");
 const {removeRoomCast}=await import("./scene.js");
 const room=new T.Group();
 const scenery=new T.Mesh();
 const cast=new T.Group();
 for(const role of ["elder","wife","receptionist"]){
  const actor=new T.SkinnedMesh();
  actor.name=role;
  cast.add(actor);
 }
 room.add(scenery,cast);
 removeRoomCast(room);
 assert.deepEqual(cast.children,[]);
 assert.ok(room.children.includes(scenery));
});

test("welcome mute persists on reload and synchronizes between browser tabs",async t=>{
 const {mountWelcome}=await import("./welcome.js");
 const storage=new Map(),events=new Map();
 const savedWindow=globalThis.window,savedStorage=globalThis.localStorage;
 globalThis.window={addEventListener(name,fn){events.set(name,fn);}};
 globalThis.localStorage={getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)};
 t.after(()=>{globalThis.window=savedWindow;globalThis.localStorage=savedStorage;});
 function mount(){
  const buttons={};
  const host={querySelector(selector){
   return buttons[selector]??={setAttribute(key,value){this[key]=value;}};
  }};
  mountWelcome(host,{language:()=>"zh-Hant"});
  return host.querySelector('[data-welcome="mute"]');
 }
 const first=mount();
 first.onclick();
 assert.equal(first["aria-pressed"],"true");
 const second=mount();
 assert.equal(second["aria-pressed"],"true");
 first.onclick();
 events.get("storage")({key:"bai-seeker-welcome-muted"});
 assert.equal(second["aria-pressed"],"false");
});

test("MP4 uses the actual end event and supports pause, mute, skip, replay and failure",async t=>{
 const {mountWelcome}=await import("./welcome.js");
 const original=globalThis.window;
 globalThis.window={addEventListener(){}};
 t.after(()=>{globalThis.window=original;});
 const nodes={};
 const host={querySelector(key){return nodes[key]??={setAttribute(){}};}};
 const control=key=>host.querySelector('[data-welcome="'+key+'"]');
 let completed=0,started=0;
 const video={async play(){started++;},pause(){this.paused=true;}};
 mountWelcome(host,{language:()=>"zh-Hant",getConfig:()=>({video:true}),prepare:()=>video,
  onComplete:()=>completed++});
 await control("play").onclick();
 assert.equal(started,1);
 assert.equal(completed,0);
 control("pause").onclick();
 assert.equal(video.paused,true);
 control("pause").onclick();
 assert.equal(started,2);
 control("mute").onclick();
 assert.equal(video.muted,true);
 video.onended();
 assert.equal(completed,1);
 assert.equal(control("start").hidden,false);
 await control("replay").onclick();
 control("skip").onclick();
 video.onended();
 assert.equal(completed,2);
 await control("replay").onclick();
 video.onerror();
 assert.equal(completed,3);
 assert.match(control("notice").textContent,/無法載入/);
});
