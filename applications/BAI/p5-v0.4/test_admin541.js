"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"),vm=require("node:vm");

(async()=>{
 const nodes=new Map();
 const node=()=>({textContent:"",disabled:false,children:[],append(x){this.children.push(x)},replaceChildren(){this.children=[]}});
 const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)};
 let poll, release, requests=0;
 const running={authenticated:true,mission:{},enabled:true,startup_ready:true,state:"RUNNING",elapsed_seconds:12,
                job:{job_id:"one",stage:"theology",updated_at:"time-1"},session_seconds:100};
 const stopped={...running,state:"STOP_REQUESTED",enabled:false,job:{...running.job,updated_at:"time-2"}};
 let snapshot=running;
 const fetch=async(path,options)=>{
  if(path==="/stop"){snapshot=stopped;return {ok:true};}
  if(path==="/job-view")return {ok:true};
  ++requests;
  if(requests===2){
   const copy=snapshot;
   return await new Promise(resolve=>{release=()=>resolve({ok:true,json:async()=>copy});});
  }
  return {ok:true,json:async()=>snapshot};
 };
 vm.runInNewContext(fs.readFileSync("admin541.js","utf8"),{document:{getElementById:get,createElement:node},
  setInterval(fn){poll=fn;},fetch,AbortSignal});
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(get("state").textContent,/RUNNING/);
 const stale=poll();
 await poll();
 assert.equal(requests,2);
 await get("stop").onclick();
 release();
 await stale;
 await poll();
 assert.match(get("state").textContent,/STOP_REQUESTED/);
 snapshot={...stopped,state:"STOPPED",job:{...stopped.job,updated_at:"time-3"}};
 await poll();
 assert.match(get("state").textContent,/STOPPED/);
 console.log("Serialized polling, stale response rejection, and STOP display passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
