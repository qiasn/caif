import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {GLTFLoader} from "./vendor/GLTFLoader.js";
import {createVoice} from "./voice.js";

test("local glTF rig animates face, gesture, and camera with reduced-motion support",async()=>{
 const three=await import("./vendor/three.module.min.js");
 let rendered;
 const fakeRenderer={domElement:{addEventListener(){}},setPixelRatio(){},setSize(){},
  render(scene,camera){rendered={scene,camera};}};
 const raw=readFileSync(new URL("./assets/receptionist.glb",import.meta.url));
 const gltf=await new GLTFLoader().parseAsync(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),"");
 globalThis.baiSceneTest={...three,WebGLRenderer:class{constructor(){return fakeRenderer;}}};
 globalThis.baiLoaderTest=class{async loadAsync(){return gltf;}};
 const source=readFileSync(new URL("./scene.js",import.meta.url),"utf8")
  .replace('import * as T from "./vendor/three.module.min.js";','const T=globalThis.baiSceneTest;')
  .replace('import { GLTFLoader } from "./vendor/GLTFLoader.js";','const GLTFLoader=globalThis.baiLoaderTest;')
  .replace('"./welcome-stage.js"',JSON.stringify(new URL("./welcome-stage.js",import.meta.url).href))
  .replace('new URL("./assets/receptionist.glb",import.meta.url).href','"/fixture.glb"');
 const queue=[];
 let reduced=false;
 globalThis.requestAnimationFrame=fn=>{queue.push(fn);return queue.length;};
 globalThis.ResizeObserver=class{observe(){}};
 globalThis.devicePixelRatio=1;
 globalThis.matchMedia=()=>({get matches(){return reduced;},addEventListener(){}});
 const {buildScene}=await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
 const surface={append(){},addEventListener(){},getBoundingClientRect(){return {width:720,height:420};}};
 const room=await buildScene(surface,()=>{});
 const frame=ms=>queue.shift()(performance.now()+ms);
 frame(0);
 const arm=gltf.scene.getObjectByName("WaveArm"),mouth=gltf.scene.getObjectByName("Mouth");
 const initial=arm.rotation.z;
 frame(120);
 assert.notEqual(arm.rotation.z,initial);
 assert(mouth.morphTargetInfluences[mouth.morphTargetDictionary.Smile]>0);
 room.pose("thinking");frame(0);
 assert.equal(gltf.scene.getObjectByName("Head").rotation.x,.12);
 const before=rendered.camera.position.y;
 room.pose("speaking");frame(125);
 assert(rendered.camera.position.y<before&&rendered.camera.position.y>2.9);
 assert(mouth.morphTargetInfluences[mouth.morphTargetDictionary.Open]>0);
 room.view("bible");frame(0);
 assert.equal(arm.rotation.z,1.25);
 reduced=true;frame(0);
 assert.equal(queue.length,0);
 assert.equal(mouth.morphTargetInfluences[mouth.morphTargetDictionary.Open],0);
});

test("local speech starts, stops, replays, and refuses a remote-only voice",()=>{
 const spoken=[],states=[];
 let cancels=0;
 const synth={getVoices:()=>[{lang:"zh-TW",localService:true},{lang:"en-US",localService:true},
  {lang:"en-GB",localService:false}],speak(utterance){spoken.push(utterance);utterance.onstart();},
  cancel(){cancels++;}};
 class Utterance{constructor(text){this.text=text;}}
 const voice=createVoice(synth,Utterance,state=>states.push(state));
 assert(voice.speak("經過審查的文字","zh-Hant"));
 voice.stop();
 assert.equal(cancels,1);
 assert(voice.speak("Reviewed text","en"));
 spoken.at(-1).onend();
 assert.deepEqual(spoken.map(x=>x.lang),["zh-TW","en-US"]);
 assert.deepEqual(states,["READY","SPEAKING","READY","READY","SPEAKING","FINISHED"]);
 synth.getVoices=()=>[{lang:"en-GB",localService:false}];
 assert.equal(voice.speak("No network voice","en"),false);
 assert.equal(spoken.length,2);
});

test("Chinese discovery accepts alternate tags and plays explicitly selected provider voices",()=>{
 const played=[];
 const service={getVoices:()=>[
  {lang:"en-US",voiceURI:"english",localService:true},
  {lang:"cmn-Hans-CN",voiceURI:"mandarin",localService:false},
  {lang:"zh-HK",voiceURI:"hong-kong",localService:true}],
  cancel(){},speak(u){played.push(u.voice.voiceURI);u.onstart();u.onend();}};
 class Utterance{constructor(value){this.text=value;}}
 const voice=createVoice(service,Utterance,()=>{});
 assert.deepEqual(voice.choices("zh-Hant").map(row=>row.voiceURI),["hong-kong","mandarin"]);
 assert(voice.speak("測試","zh-Hant"));
 assert(voice.speak("測試","zh-Hant","mandarin"));
 assert.equal(voice.speak("測試","zh-Hant","english"),false);
 assert.deepEqual(played,["hong-kong","mandarin"]);
});

test("Mandarin speech expands Bible addresses only in the utterance",()=>{
 const heard=[];
 const synth={getVoices:()=>[{lang:"zh-TW",localService:true},{lang:"en-US",localService:true}],
  speak(u){heard.push(u.text);u.onstart();u.onend();},cancel(){}};
 const voice=createVoice(synth,class {constructor(value){this.text=value;}},()=>{});
 const answer="羅馬書6:23，約翰一書 1:9，馬太福音 5：3–5。時間 6:23，比例 1:9。";
 voice.speak(answer,"zh-Hant");
 voice.speak(answer,"en");
 assert.deepEqual(heard,["羅馬書6章23節，約翰一書1章9節，馬太福音5章3至5節。時間 6:23，比例 1:9。",answer]);
});
