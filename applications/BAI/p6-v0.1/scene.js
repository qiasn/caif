import * as T from "./vendor/three.module.min.js";
import { GLTFLoader } from "./vendor/GLTFLoader.js";
import { createCast } from "./welcome-stage.js";

// A welcome environment can include a precomposed cast. Its skinned
// characters are replaced by the independently assigned speaking roles.
export function removeRoomCast(room){
 const characters=[];
 room.traverse(node=>{if(node.isSkinnedMesh)characters.push(node);});
 for(const character of characters)character.removeFromParent();
}

export async function buildScene(surface,onPlace,settings={}){
 const loader=new GLTFLoader();
 const customAvatar=settings.avatar_source==="glb";
 const loaded=await loader.loadAsync(customAvatar?settings.avatarUrl:new URL("./assets/receptionist.glb",import.meta.url).href);
 const avatar=new T.Group();avatar.add(loaded.scene);
 const customRoom=settings.background==="glb" ? await loader.loadAsync(settings.mediaUrl) : null;
 const scene=new T.Scene();
 const quiet=settings.room==="quiet";
 scene.background=new T.Color(quiet?"#dbebdf":"#e3ddd0");
 const camera=new T.PerspectiveCamera(39,1,.1,55);
 const renderer=new T.WebGLRenderer({antialias:true,alpha:false});
 renderer.setPixelRatio(Math.min(devicePixelRatio,1.6));
 surface.append(renderer.domElement);
 const colors={wall:quiet?"#dfebdf":"#efe3ca",wood:quiet?"#8a7861":"#a3734d",floor:quiet?"#b6aba0":"#c7a080",green:"#456e56",
  cream:"#e5c790",trim:"#725840",light:"#f6e8bf",glass:"#aac8b7",dark:"#263e37"};
 const clickable=[];
 function box(x,y,z,w,h,d,color,key){
  const mesh=new T.Mesh(new T.BoxGeometry(w,h,d),new T.MeshStandardMaterial({color,roughness:.92}));
  mesh.position.set(x,y,z);scene.add(mesh);
  if(key){mesh.userData.place=key;clickable.push(mesh);}
  return mesh;
 }
 function sphere(x,y,z,r,color,key){
  const mesh=new T.Mesh(new T.SphereGeometry(r,18,12),new T.MeshStandardMaterial({color,roughness:.83}));
  mesh.position.set(x,y,z);scene.add(mesh);
  if(key){mesh.userData.place=key;clickable.push(mesh);}
  return mesh;
 }
 const roomStart=scene.children.length;
 scene.add(new T.HemisphereLight("#fff6dc","#a89476",2.15));
 const sun=new T.DirectionalLight(settings.lighting==="daylight"?"#fff8ec":"#fff0cf",2.5);
 sun.position.set(-4,9,5);scene.add(sun);
 box(0,-.33,0,10.45,.42,7.65,colors.trim);
 box(0,-.08,0,10.2,.16,7.4,colors.floor);
 for(let i=0;i<16;i++)box(i*.63-4.73,.011,0,.014,.01,7.35,"#aa896e");
 box(0,1.75,-3.7,10.2,3.5,.2,colors.wall);
 box(-5.1,1.75,0,.19,3.5,7.5,colors.wall);
 box(0,.12,-3.58,10.05,.23,.08,colors.trim);
 box(-4.96,.12,0,.08,.23,7.32,colors.trim);
 // Window, framed wall decoration, and a clearly delineated entrance.
 box(.1,2.22,-3.56,2.33,1.34,.13,colors.trim);
 box(.1,2.22,-3.48,2.16,1.17,.07,colors.glass);
 box(.1,2.22,-3.42,.065,1.18,.04,colors.light);
 box(.1,2.22,-3.42,2.15,.06,.04,colors.light);
 box(-3.75,1.22,-3.55,1.35,2.42,.14,colors.trim,"welcome");
 box(-3.75,1.18,-3.43,1.16,2.23,.12,colors.wood,"welcome");
 sphere(-3.33,1.12,-3.34,.055,colors.cream,"welcome");
 box(-3.7,.026,-2.35,1.7,.035,.9,colors.green,"welcome");
 // Reading table and bookshelf.
 box(3.7,1,-3.10,2.25,1.95,.8,colors.trim,"bible");
 for(let shelf=0;shelf<3;shelf++){
  const y=.25+shelf*.61;
  box(3.7,y,-2.65,2.1,.1,.16,colors.wood,"bible");
  for(let book=0;book<7;book++)box(2.83+book*.26,y+.28,-2.65,.17,.42-(book%3)*.06,.14,
   ["#c8875d","#d3ba81","#6d846d","#776955"][book%4],"bible");
 }
 box(2.8,.045,.33,2.75,.035,1.75,"#c4ad82","bible");
 function table(x,z,w,d,key){
  box(x,.79,z,w,.12,d,colors.wood,key);
  for(const i of [-1,1])for(const j of [-1,1])
   box(x+i*(w/2-.17),.36,z+j*(d/2-.17),.12,.72,.12,colors.trim,key);
 }
 table(2.8,.3,2.2,1.1,"bible");
 box(2.8,.88,.28,.62,.065,.47,colors.dark,"bible");
 box(2.8,.925,.28,.56,.035,.4,colors.light,"bible");
 box(2.8,.945,.28,.018,.014,.4,colors.trim,"bible");
 // Seating nook.
 box(-2.4,.03,1.16,3.35,.035,2.35,"#b79d73","quiet");
 function chair(x,z,color){
  box(x,.34,z,1.12,.42,.94,color,"quiet");
  box(x,.74,z-.39,1.12,.61,.21,color,"quiet");
  for(const side of [-1,1])box(x+side*.49,.55,z,.2,.30,.9,color,"quiet");
 }
 chair(-3.24,1.02,colors.green);chair(-1.55,1.02,"#73866f");
 box(-2.4,.26,2.07,.65,.1,.54,colors.wood,"quiet");
 box(-2.4,.14,2.07,.11,.24,.11,colors.trim,"quiet");
 // The built-in rig retains its bespoke controls; uploaded clips are used as authored.
 avatar.position.set(settings.position??.12,0,-.7);
 avatar.scale.setScalar(settings.scale??1.16);
 if(customAvatar){
  loaded.scene.updateMatrixWorld(true);
  const bounds=new T.Box3().setFromObject(loaded.scene),size=bounds.getSize(new T.Vector3());
  if(!Number.isFinite(size.y)||size.y<.001)throw Error("Invalid avatar bounds.");
  const factor=2.55/size.y;
  loaded.scene.scale.multiplyScalar(factor);
  loaded.scene.position.sub(bounds.getCenter(new T.Vector3()).multiplyScalar(factor));
  loaded.scene.position.y+=size.y*factor/2;
 }
 if(settings.avatar_source!=="image")scene.add(avatar);
 avatar.traverse(object=>{
  if(object.isMesh){object.userData.place="talk";clickable.push(object);
   if(!customAvatar&&settings.avatar==="plum"&&/^(Blouse|Sleeve)/.test(object.name)){
    object.material=object.material.clone();object.material.color.set("#684557");
   }}
 });
 const customMixer=customAvatar&&loaded.animations.length?new T.AnimationMixer(loaded.scene):null;
 if(customMixer)customMixer.clipAction(loaded.animations[0]).play();
 const head=customAvatar?null:avatar.getObjectByName("Head"),mouth=customAvatar?
  (()=>{let match=null;avatar.traverse(node=>{if(!match&&node.morphTargetDictionary&&
   ("Open" in node.morphTargetDictionary||"jawOpen" in node.morphTargetDictionary))match=node;});return match;})():avatar.getObjectByName("Mouth");
 const eyes=customAvatar?[]:["LeftEye","RightEye"].map(name=>avatar.getObjectByName(name));
 const arms=customAvatar?[]:["OtherArm","WaveArm"].map(name=>avatar.getObjectByName(name));
 if(customRoom){
  for(const child of scene.children.slice(roomStart+2))if(child!==avatar)scene.remove(child);
  for(let i=clickable.length-1;i>=0;i--)if(clickable[i].userData.place!=="talk")clickable.splice(i,1);
  if(settings.welcomeCast)removeRoomCast(customRoom.scene);
  const bounds=new T.Box3().setFromObject(customRoom.scene), size=bounds.getSize(new T.Vector3());
  const max=Math.max(size.x,size.y,size.z);
  if(!Number.isFinite(max)||max<.001)throw Error("Invalid room bounds.");
  const factor=10/max;
  customRoom.scene.scale.multiplyScalar(factor);
  customRoom.scene.position.sub(bounds.getCenter(new T.Vector3()).multiplyScalar(factor));
  customRoom.scene.position.y+=size.y*factor/2;
  scene.add(customRoom.scene);
 }
 const cast=settings.welcomeCast?await createCast(scene,loader,settings.welcomeCast,
  new URL("./assets/receptionist.glb",import.meta.url).href):null;
 if(cast){
  scene.remove(avatar);
  if(!customRoom){
   for(const x of [2.12,3.45]){box(x,.89,.1,.19,.16,.18,"#ead4a1","bible");}
   box(3.25,.885,.5,.41,.07,.28,"#8c633d","bible");
  }
 }
 let playPaused=false;
 const views={welcome:[0,0,0],talk:[.12,1.45,-.7],bible:[2.1,.35,-.38],quiet:[-1.5,.35,1]};
 const aim=new T.Vector3(),target=new T.Vector3();
 views.talk[0]=avatar.position.x;
 const reduced=matchMedia("(prefers-reduced-motion: reduce)");
 let angle=.55, frame=0, action="wave", began=performance.now(), lastWidth=0,lastHeight=0;
 let distance=12,targetDistance=12,elevation=9,targetElevation=9,lastFrame=performance.now();
 function animate(now){
  frame=0;
  const {width,height}=surface.getBoundingClientRect();
  if(!width||!height)return;
  aim.lerp(target,reduced.matches?1:.13);
  if(width!==lastWidth||height!==lastHeight){
   renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
   lastWidth=width;lastHeight=height;
  }
  distance=T.MathUtils.lerp(distance,targetDistance,reduced.matches?1:.13);
  elevation=T.MathUtils.lerp(elevation,targetElevation,reduced.matches?1:.13);
  camera.position.set(aim.x+Math.sin(angle)*distance,elevation,aim.z+Math.cos(angle)*distance);
  camera.lookAt(aim.x,aim.y+.58,aim.z);
  const seconds=(now-began)/1000, moving=!reduced.matches;
  const facing=action==="bible"?1.1:Math.atan2(camera.position.x-avatar.position.x,camera.position.z-avatar.position.z);
  avatar.rotation.y=T.MathUtils.lerp(avatar.rotation.y,facing,moving?.17:1);
  const delta=Math.min(.05,Math.max(0,(now-lastFrame)/1000));
  if(customMixer&&moving)customMixer.update(delta);
  lastFrame=now;
  if(head)head.rotation.x=action==="thinking"?.12:action==="speaking"&&moving?Math.sin(seconds*3)*.06:moving?Math.sin(now/1400)*.016:0;
  const blink=moving&&Math.floor(now)%4600<140?.12:1;
  for(const eye of eyes)eye.scale.y=blink;
  const speaking=action==="speaking"&&moving;
  const mouthOpen=speaking?.08+.75*Math.abs(Math.sin(seconds*13)*Math.cos(seconds*3.7)):0;
  if(mouth){
   const open=mouth.morphTargetDictionary.Open??mouth.morphTargetDictionary.jawOpen;
   if(open!==undefined)mouth.morphTargetInfluences[open]=mouthOpen;
   if(!customAvatar)mouth.morphTargetInfluences[mouth.morphTargetDictionary.Smile]=.82*(1-mouthOpen);
  }
  if(arms[0])arms[0].rotation.z=action==="gesture"||action==="speaking"?-.45:0;
  if(arms[1])arms[1].rotation.z=action==="wave"?1.9+(moving?Math.sin(seconds*11)*.26:0):
   action==="bible"?1.25:["gesture","speaking"].includes(action)?.72+(moving?Math.sin(seconds*5)*.17:0):0;
  if(cast)cast.tick(now,playPaused?0:delta,camera,moving&&!playPaused);
  renderer.render(scene,camera);
  if(moving&&(action==="wave"&&seconds>=2.4||action==="gesture"&&seconds>=2.1))action="idle";
  if(moving)draw();
 }
 function draw(){
  if(!frame)frame=requestAnimationFrame(animate);
 }
 function pose(next){
  action=next;began=performance.now();
  if(next==="speaking"){
   target.set(...views.talk);targetDistance=3.8;targetElevation=2.9;
  }
  draw();
 }
 let drag=null,moved=false;
 const canvas=renderer.domElement;
 canvas.addEventListener("pointerdown",event=>{drag=event.clientX;moved=false;canvas.setPointerCapture?.(event.pointerId);});
 canvas.addEventListener("pointermove",event=>{
  if(drag===null)return;
  const delta=event.clientX-drag;
  if(Math.abs(delta)<2)return;
  moved=true;drag=event.clientX;angle=T.MathUtils.clamp(angle-delta*.005,-.15,1.25);draw();
 });
 for(const event of ["pointerup","pointercancel"])canvas.addEventListener(event,()=>{drag=null;});
 canvas.addEventListener("wheel",event=>{
  event.preventDefault();
  targetDistance=T.MathUtils.clamp(targetDistance+Math.sign(event.deltaY)*.6,3.4,15);
  targetElevation=targetDistance<7?2.9:9;draw();
 },{passive:false});
 const ray=new T.Raycaster();
 renderer.domElement.addEventListener("click",event=>{
  if(moved)return;
  const b=renderer.domElement.getBoundingClientRect();
  ray.setFromCamera(new T.Vector2(2*(event.clientX-b.left)/b.width-1,1-2*(event.clientY-b.top)/b.height),camera);
  const hit=ray.intersectObjects(clickable)[0];
  if(hit)onPlace(hit.object.userData.place);
 });
 function onKey(event){
  if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(event.key))return;
  event.preventDefault();
  if(event.key==="ArrowLeft")angle=Math.max(.1,angle-.12);
  if(event.key==="ArrowRight")angle=Math.min(1,angle+.12);
  if(event.key==="ArrowUp")target.z=Math.max(-2.1,target.z-.35);
  if(event.key==="ArrowDown")target.z=Math.min(2.1,target.z+.35);
  draw();
 }
 surface.addEventListener("keydown",onKey);
 const resize=new ResizeObserver(draw);resize.observe(surface);
 renderer.domElement.addEventListener("webglcontextlost",event=>{
  event.preventDefault();surface.hidden=true;
  const plan=document.getElementById("plan"),toggle=document.getElementById("view-toggle");
  if(plan)plan.hidden=false;
  if(toggle)toggle.hidden=true;
 });
 draw();
 reduced.addEventListener("change",draw);
 function view(key){
  target.set(...views[key]);
  targetDistance=key==="talk"?3.8:12;targetElevation=key==="talk"?2.9:9;
  pose(key==="welcome"?"wave":key==="bible"?"bible":"idle");
 }
 if(settings.framing==="close")view("talk");
 function welcomeCue(role,gesture){
  if(!cast)return;
  if(role==="table"){cast.cue(null,"idle",!reduced.matches);view("bible");return;}
  if(!role){cast.cue(null,"idle",!reduced.matches);view("welcome");return;}
  const x={elder:-2.65,wife:-1.1,receptionist:.62}[role];
  target.set(x,1.12,-1.15);targetDistance=4.8;targetElevation=3.65;
  cast.cue(role,gesture,!reduced.matches);draw();
 }
 return {draw,pose,view,welcomeCue,placeholders:cast?.placeholders||[],
  welcomeSpeech(role,active){cast?.speak(role,active);draw();},
  pauseWelcome(paused){playPaused=paused;},
  dispose(){
  cast?.dispose();
  resize.disconnect();surface.removeEventListener("keydown",onKey);
  reduced.removeEventListener?.("change",draw);
  if(frame)cancelAnimationFrame(frame);
  renderer.dispose();
  renderer.domElement.remove();
 }};
}
