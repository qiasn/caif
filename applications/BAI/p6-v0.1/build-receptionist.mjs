// Original stylized character geometry. See README for the offline export command.
import * as T from "./vendor/three.module.min.js";
import {writeFileSync} from "node:fs";

const {GLTFExporter}=await import(process.argv[2]);
globalThis.FileReader=class{
 readAsArrayBuffer(blob){blob.arrayBuffer().then(data=>{this.result=data;this.onloadend();});}
};
const avatar=new T.Group();avatar.name="BAI_Receptionist";
const skin="#ba795b", warm="#cc8d6d", hair="#302522", outfit="#355d4b", skirt="#283e36";
const sphere=new T.SphereGeometry(1,24,16);
function ellipse(parent,name,x,y,z,scales,color,geometry=sphere){
 const mesh=new T.Mesh(geometry,new T.MeshStandardMaterial({color,roughness:.88}));
 mesh.name=name;mesh.position.set(x,y,z);mesh.scale.set(...scales);parent.add(mesh);return mesh;
}
function joint(parent,name,x,y,z){
 const group=new T.Group();group.name=name;group.position.set(x,y,z);parent.add(group);return group;
}
ellipse(avatar,"Skirt",0,.82,0,[.43,.62,.28],skirt);
ellipse(avatar,"Blouse",0,1.53,0,[.48,.60,.29],outfit);
ellipse(avatar,"Collar",0,1.98,.14,[.24,.10,.18],"#eadbc1");
ellipse(avatar,"Badge",.23,1.69,.268,[.073,.041,.025],"#edca77");
ellipse(avatar,"Neck",0,2.03,0,[.16,.22,.14],skin);
for(const side of [-1,1]){
 ellipse(avatar,"Shoe",side*.15,.16,.08,[.14,.11,.25],"#352923");
 const shoulder=joint(avatar,side>0?"WaveArm":"OtherArm",side*.40,1.79,0);
 ellipse(shoulder,"Sleeve",side*.09,-.25,0,[.14,.33,.14],outfit);
 ellipse(shoulder,"Hand",side*.115,-.58,.02,[.10,.14,.08],warm);
}
const head=joint(avatar,"Head",0,2.39,.015);
ellipse(head,"HairBack",0,.02,-.12,[.47,.60,.37],hair);
ellipse(head,"Face",0,0,.07,[.365,.44,.345],warm);
for(const side of [-1,1]){
 ellipse(head,"HairSide",side*.32,-.05,-.04,[.13,.43,.27],hair).rotation.z=side*.13;
 ellipse(head,"Ear",side*.347,-.04,.04,[.075,.11,.08],skin);
 const eye=joint(head,side>0?"RightEye":"LeftEye",side*.13,.043,.363);
 ellipse(eye,"EyeWhite",0,0,0,[.075,.039,.023],"#fff4e6");
 ellipse(eye,"Iris",.006,0,.019,[.030,.032,.018],"#392c25");
 ellipse(eye,"Glint",.014,.013,.033,[.010,.010,.009],"#fff7dc");
 ellipse(head,"Brow",side*.13,.125,.361,[.08,.016,.014],hair).rotation.z=side*-.11;
}
ellipse(head,"Fringe",-.118,.249,.235,[.295,.19,.185],hair).rotation.z=.30;
ellipse(head,"FringeSide",.21,.238,.228,[.179,.155,.175],hair).rotation.z=-.30;
ellipse(head,"Nose",0,-.039,.385,[.063,.084,.058],skin);
const mouth=sphere.clone();
const source=mouth.getAttribute("position");
const open=source.clone(),smile=source.clone();
for(let i=0;i<source.count;i++){
 const x=source.getX(i),y=source.getY(i),z=source.getZ(i);
 open.setXYZ(i,x*.86,y*2.8,z);
 smile.setXYZ(i,x,y+1.2*x*x,z);
}
mouth.morphAttributes.position=[open,smile];
const lips=ellipse(head,"Mouth",0,-.172,.369,[.103,.023,.025],"#6a352e",mouth);
lips.morphTargetDictionary={Open:0,Smile:1};
lips.morphTargetInfluences[1]=.83;
const buffer=await new GLTFExporter().parseAsync(avatar,{binary:true});
writeFileSync(new URL("./assets/receptionist.glb",import.meta.url),Buffer.from(buffer));
