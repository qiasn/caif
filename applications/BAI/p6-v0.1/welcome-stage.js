// Browser-only role rendering. Custom clips are selected by their names, not filenames.
import * as T from "./vendor/three.module.min.js";
export const roles=["elder","wife","receptionist"];
const positions=[-2.65,-1.1,.62];
const alias={idle:["idle","breath"],wave:["wave","greet"],talk:["talk","speak","speakloop"],nod:["nod","yes"]};
export function clipsFor(clips){
 const clean=name=>name.toLowerCase().replace(/[^a-z]/g,"");
 return Object.fromEntries(Object.entries(alias).map(([cue,names])=>[cue,clips.find(clip=>
  names.some(name=>clean(clip.name)===name||clean(clip.name).endsWith(name)))]));
}
export async function createCast(scene,loader,urls,placeholder){
 const actors=await Promise.all(roles.map(async(role,i)=>{
  let loaded,standIn=!urls[role];
  if(!standIn){
   try{loaded=await loader.loadAsync(urls[role]);}
   catch{standIn=true;}
  }
  if(standIn)loaded=await loader.loadAsync(placeholder);
  const root=new T.Group(),model=loaded.scene;
  let bounds=new T.Box3().setFromObject(model),height=bounds.getSize(new T.Vector3()).y;
  if(!Number.isFinite(height)||height<.001){
   standIn=true;loaded=await loader.loadAsync(placeholder);
   bounds=new T.Box3().setFromObject(loaded.scene);height=bounds.getSize(new T.Vector3()).y;
  }
  const geometry=loaded.scene;
  root.name=role;root.position.set(positions[i],0,-1.15);
  const factor=2.25/height;
  geometry.scale.multiplyScalar(factor);
  geometry.position.sub(bounds.getCenter(new T.Vector3()).multiplyScalar(factor));
  geometry.position.y+=1.125;
  root.add(geometry);scene.add(root);
  if(standIn)geometry.traverse(node=>{
   if(node.isMesh&&/^(Blouse|Sleeve|Hair)/.test(node.name)){
    node.material=node.material.clone();
    if(role==="elder")node.material.color.set(/^Hair/.test(node.name)?"#a9a099":"#475e73");
    if(role==="wife"&&!/^Hair/.test(node.name))node.material.color.set("#804c52");
   }
  });
  const mixer=new T.AnimationMixer(geometry),clips=clipsFor(loaded.animations);
  const wave=standIn?geometry.getObjectByName("WaveArm"):null;
  const head=standIn?geometry.getObjectByName("Head"):null;
  let mouth=null;
  geometry.traverse(node=>{
   if(!mouth&&node.morphTargetDictionary&&("Open" in node.morphTargetDictionary||"jawOpen" in node.morphTargetDictionary))mouth=node;
  });
  return {role,root,mixer,clips,wave,head,mouth,standIn,action:null,cue:"idle",speaking:false};
 }));
 function cue(role,gesture,animate=true){
  for(const actor of actors){
   const next=actor.role===role?gesture:"idle";
   if(actor.cue===next&&actor.action)continue;
   actor.cue=next;
   actor.action?.stop();
   actor.action=null;
   const clip=actor.clips[next]||actor.clips.idle;
   if(animate&&clip){
    actor.action=actor.mixer.clipAction(clip).reset();
    actor.action.setLoop(next==="wave"||next==="nod"?T.LoopOnce:T.LoopRepeat,next==="wave"||next==="nod"?1:Infinity);
    actor.action.clampWhenFinished=true;
    actor.action.play();
   }
  }
 }
 return {cue,placeholders:actors.filter(actor=>actor.standIn).map(actor=>actor.role),
  speak(role,active){for(const actor of actors)actor.speaking=actor.role===role&&active;},
  tick(now,delta,camera,moving){
   for(const actor of actors){
    actor.root.rotation.y=Math.atan2(camera.position.x-actor.root.position.x,camera.position.z-actor.root.position.z);
    if(moving)actor.mixer.update(delta);
    if(actor.wave)actor.wave.rotation.z=actor.cue==="wave"?1.74+(moving?Math.sin(now/85)*.36:0):0;
    if(actor.head)actor.head.rotation.x=actor.cue==="nod"?(moving?Math.sin(now/160)*.14:.08):0;
    if(actor.mouth){
     const {morphTargetDictionary:indices,morphTargetInfluences:weights}=actor.mouth;
     weights[indices.Open??indices.jawOpen]=actor.speaking&&moving?.12+.53*Math.abs(Math.sin(now/80)):0;
     if(actor.standIn&&indices.Smile!==undefined){
      weights[indices.Smile]=actor.cue==="wave"?.85:actor.speaking?.2:.5;
     }
    }
   }
  },
  dispose(){for(const actor of actors)actor.mixer.stopAllAction();}
 };
}
