import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import sharp from "sharp";
import { run } from "../app/chilli/store.mjs";
import { validate, weather, assess } from "../app/chilli/inference.mjs";

const result = { state:"inspect", signs:["curl"], possibilities:[{
  cause:"mites", strength:"limited", support:["curl"], against:[], need:"back"
}], questions:["underside"], request:["back"], regions:[{photo:0,sign:"curl",box:[10,20,500,700]}] };

test("reject fabricated claims, bad boxes and contradictory evidence",()=>{
  assert.throws(()=>validate({...result,confidence:99},1));
  assert.throws(()=>validate({...result,signs:[]},1));
  assert.deepEqual(validate({...result},0).regions,[]);
  assert.deepEqual(validate({...result,state:"unrelated"},1).possibilities,[]);
  assert.deepEqual(validate({...result,state:"retake"},1).signs,[]);
});

test("pilot permissions, genuine request shape, revision history, blind review, withdrawal",async t=>{
  const folder = mkdtempSync(join(tmpdir(),"chilli-"));
  const old = global.fetch;
  t.after(()=>{global.fetch=old;rmSync(folder,{force:true,recursive:true});});
  process.env.CHILLI_DB=join(folder,"reports.db");
  delete process.env.GEMINI_API_KEY;
  process.env.GEMINI_MODEL="gemini-test";
  const farmer = {username:"farmer",role:"farmer"};
  const expert = {username:"centre",role:"centre"};
  const stranger = {username:"other",role:"farmer"};
  const data = (await sharp({create:{width:100,height:100,channels:3,background:"green"}}).jpeg().toBuffer()).toString("base64");
  const base = {id:crypto.randomUUID(),action:"analyse",revision:0,context:{district:"Anand"},answers:{},
    photos:[{view:"leaf",data}],gemini:true,process:true};
  let calls=0;
  global.fetch=async (url,options)=>{
    calls++;
    assert.match(url,/gemini-test:generateContent$/);
    const body = JSON.parse(options.body);
    assert.ok(body.contents[0].parts[1].inlineData.data);
    assert.ok(!options.body.includes("username"));
    return Response.json({candidates:[{finishReason:"STOP",content:{parts:[{text:JSON.stringify(result)}]}}]});
  };
  await assert.rejects(run(farmer,base),/GEMINI_API_KEY/);
  process.env.GEMINI_API_KEY="stub-only";
  await assert.rejects(run(farmer,{...base,gemini:false}),/permissions/);
  await assert.rejects(run(farmer,{...base,photos:[{view:"leaf",data:"abc"}]}),/Invalid photo/);
  assert.equal(calls,0);
  const first = await run(farmer,base);
  assert.equal(first.rounds.length,1);
  const get = {id:first.id,action:"get"};
  await assert.rejects(run(expert,get));
  await assert.rejects(run(stranger,get));
  await assert.rejects(run(farmer,{...base,revision:1,photos:[]}),/Add a new/);
  const second = await run(farmer,{...base,revision:1,photos:[],answers:{underside:"yes"}});
  assert.equal(second.rounds.length,2);
  assert.equal(calls,2);
  assert.deepEqual(second.rounds[1].result.questions,[]);
  await run(farmer,{...get,action:"permissions",revision:2,shared:true});
  const blind = await run(expert,get);
  assert.equal(blind.blind,true);
  assert.equal(blind.rounds,undefined);
  await assert.rejects(run(stranger,get));
  await assert.rejects(run(expert,{...get,action:"delete",revision:3}));
  const reviewed = await run(expert,{...get,action:"review",revision:3,method:"photo",note:"Check again",labels:["thrips"]});
  assert.equal(reviewed.rounds.length,2);
  const research = {action:"research"};
  await assert.rejects(run(farmer,research));
  assert.equal((await run(expert,research)).rows.length,0);
  await run(farmer,{...get,action:"permissions",revision:4,research:true,shared:true});
  assert.equal((await run(expert,research)).rows.length,1);
  await run(farmer,{...get,action:"permissions",revision:5,shared:false,research:false});
  await assert.rejects(run(expert,get));
  assert.equal((await run(expert,research)).rows.length,0);
  await run(farmer,{...get,action:"delete",revision:6});
  await assert.rejects(run(farmer,get));
  global.fetch=async()=>Response.json({});
  await assert.rejects(assess(base),/invalid evidence/);
  global.fetch=async()=>{throw Error("timeout");};
  await assert.rejects(assess(base),/time/);
  assert.equal(await weather({latitude:20,longitude:70}),null);
  global.fetch=async()=>new Response("",{status:429});
  await assert.rejects(assess(base),/quota/);
});

test("service validates the session and blocks cross-account requests",async t=>{
  const {POST}=await import("../app/chilli/service/route.js");
  const old=global.fetch;
  t.after(()=>{global.fetch=old;});
  process.env.LOCAL_API_URL="http://api:8000";
  process.env.CHILLI_DB=":memory:";
  delete process.env.GEMINI_API_KEY;
  global.fetch=async url=>{
    assert.equal(String(url),"http://api:8000/api/v1/me");
    return Response.json({username:"demo",role:"farmer",csrf_token:"correct"});
  };
  const request=token=>new Request("http://localhost/chilli/service",{method:"POST",
    headers:{"Content-Type":"application/json","X-CSRF-Token":token,cookie:"kshetra=test"},
    body:JSON.stringify({action:"list"})});
  assert.equal((await POST(request("incorrect"))).status,403);
  const response=await POST(request("correct"));
  assert.equal(response.status,200);
  assert.deepEqual(await response.json(),{rows:[],ready:false});
});
