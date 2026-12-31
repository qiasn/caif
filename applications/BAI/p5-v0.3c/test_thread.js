"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");

async function test(){
 const nodes=new Map(), calls=[];
 const node=()=>({value:"",textContent:"",children:[],append(child){this.children.push(child);},replaceChildren(){this.children=[];}});
 const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
 get("thread-mode").value="original";
 get("thread-post").value="post";
 const target={post_id:"post",mode:"original",comment_id:null};
 const candidate={id:"prepared",target,review:{status:"LOCAL_PASS",final:"Exact local candidate",versions:[]}};
 const state={thread:{id:"post",title:"Post",content:"Source",comments:{
  yes:{id:"yes",content:"@CAIF-BAI",author:"Peer",parent_id:null},
  no:{id:"no",content:"Unrelated",author:"Other",parent_id:null}
 }},target,directed_ids:["yes"],candidate:null,history:[],owner_controls:true,emergency_enabled:true,busy:false};
 let refresh;
 vm.runInNewContext(fs.readFileSync("thread.js","utf8"),{
  AbortSignal,document:{getElementById:get,createElement:node},setInterval(fn){refresh=fn;},
  fetch:async(path,options)=>{
   if(options?.method==="POST"){
    calls.push({path,body:JSON.parse(options.body)});
    if(path==="/thread-select"){
     state.target={...target,mode:"comment",comment_id:"yes"};
     state.candidate=null;state.authorized_candidate=null;
    }
   }
   return {ok:true,json:async()=>JSON.parse(JSON.stringify(state))};
  }
 });
 await refresh();
 assert(!get("thread-step").disabled);
 assert.match(get("publisher-help").textContent,/先準備/);
 assert.deepEqual(get("thread-comment").children.map(n=>n.value),["","yes"]);
 state.busy=true;state.stage="theology";state.elapsed_seconds=12;
 await refresh();
 assert.equal(get("thread-progress").hidden,false);
 assert.match(get("thread-stage").textContent,/神學.*12 秒/);
 assert.match(get("thread-readiness").textContent,/BUSY/);
 assert.match(get("prepare-help").textContent,/稍候/);
 state.busy=false;state.candidate=candidate;
 await refresh();
 assert.match(get("publisher-help").textContent,/解鎖詞/);
 get("publisher-secret").value="test phrase";
 get("publisher-secret").oninput();
 assert(!get("publisher-enable").disabled);
 state.authorized_candidate=candidate.id;
 await refresh();
 assert(!get("publisher-send").disabled);
 assert.match(get("publisher-status").textContent,/AUTHORIZED_TO_PUBLISH/);
 get("thread-mode").value="comment";
 get("thread-comment").value="yes";
 get("thread-mode").onchange();
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls.at(-1).path,"/thread-select");
 assert(get("publisher-send").disabled);
 assert.match(get("publisher-help").textContent,/先準備/);
 state.candidate={...candidate,target:state.target,review:{status:"SKIPPED",reason:"review_blocked",versions:[]}};
 await refresh();
 assert.match(get("publisher-help").textContent,/未通過/);
 state.owner_controls=false;
 await refresh();
 assert.match(get("publisher-help").textContent,/Publisher DISABLED/);
 state.prepare_status="failed";
 state.error="Fixture failure";
 await refresh();
 assert.equal(get("thread-progress").hidden,true);
 assert.match(get("thread-message").textContent,/無須繼續等待.*Fixture failure/);
 console.log("Thread GUI transitions passed");
}
test().catch(error=>{console.error(error);process.exitCode=1;});
