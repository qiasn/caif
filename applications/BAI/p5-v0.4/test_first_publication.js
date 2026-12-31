"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");

test("busy page refreshes, click acknowledges once, and returned result is rendered",async()=>{
 const elements=new Map();
 const element=()=>({hidden:false,disabled:false,textContent:"",append(){},replaceChildren(){}});
 const by=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
 let timer,requests=[],statusCalls=0;
 const loaded={checklist:[],selected:{review:{versions:[{draft:"Exact saved draft"}]}},
  last_review_utc:"2026-12-19T04:00:00Z",review_marker:"prior"};
 const serverRunning={...loaded,retry_blocker:"Local work is active.",local_busy:true};
 const ready={...loaded,retry_blocker:null,local_busy:false};
 const completed={...loaded,retry_blocker:"No incomplete Theology review to retry.",local_busy:false};
 const results=[serverRunning,ready,completed];
 vm.runInNewContext(fs.readFileSync("first-publication.js","utf8"),{
  document:{getElementById:by,createElement:element},AbortSignal,window:{},
  setTimeout:callback=>{timer=callback;return 1;},clearTimeout:()=>{},
  fetch:async(path,options)=>{
   requests.push([path,JSON.parse(options.body)]);
   return {ok:true,json:async()=>path.endsWith("/status")?results[statusCalls++]:
    {attempt_id:"attempt",elapsed_seconds:0,status:"REVIEW_RUNNING"}};
  },
 });
 const flush=()=>new Promise(resolve=>setImmediate(resolve));
 await flush();
 assert.equal(by("complete-review").disabled,true);
 assert.equal(typeof timer,"function");
 await timer();
 await flush();
 assert.equal(by("complete-review").disabled,false);
 by("complete-review").onclick();
 by("complete-review").onclick();
 await flush();
 const retries=requests.filter(([path])=>path.endsWith("/retry-theology"));
 assert.deepEqual(retries,[["/pilot545/retry-theology",{review_marker:"prior"}]]);
 assert.equal(by("reply-text").textContent,"Exact saved draft");
 assert.match(by("review-timestamp").textContent,/2026-12-19/);
 assert.equal(by("complete-review").disabled,true);
});

test("completed publication displays public controls and hides the send workflow",async()=>{
 const elements=new Map();
 const element=()=>({hidden:false,disabled:false,textContent:"",children:[],
  append(child){this.children.push(child);},replaceChildren(){this.children=[];}});
 const by=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
 vm.runInNewContext(fs.readFileSync("first-publication.js","utf8"),{
  document:{getElementById:by,createElement:element},AbortSignal,window:{},
  setTimeout:()=>assert.fail("Published page must not poll"),clearTimeout:()=>{},
  fetch:async()=>({ok:true,json:async()=>({checklist:[],author:"codeofgrace",post_id:"post",
    publication:{status:"PUBLISHED",profile_url:"https://www.moltbook.com/u/caif-bai",
    text:"Published reply",scripture:[]}})}),
 });
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(by("publication-workflow").hidden,true);
 assert.equal(by("closed-publication").hidden,false);
 assert.equal(by("confirm-send").disabled,true);
 assert.equal(by("complete-review").disabled,true);
 assert(by("closed-publication").children.some(node=>node.textContent==="首次 Moltbook 留言已成功發布"));
});
