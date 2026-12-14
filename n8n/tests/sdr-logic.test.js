const w=require("../ai-sdr.json");
const code=n=>w.nodes.find(x=>x.name===n).parameters.jsCode;
const cfg={sdrMailbox:"sdr@co.com",webhookToken:"tok",senderName:"Alex",companyName:"Co",productPitch:"Pitch.",bookingLink:"http://b",followUpDays:"3,7,15,28",maxFollowUps:"12",maxPerRun:"50"};
let sd={}; const DAY=86400000; let NOW=Date.now();
const realNow=Date.now; Date.now=()=>NOW;
function run(name,{input=[],refs={},each=false,json={}}={}){
  const $=(n)=>({first:()=>({json:n==="Config"?cfg:refs[n][0].json}),all:()=>refs[n],item:refs[n]&&refs[n][0]});
  const f=new Function("$","$input","$json","$getWorkflowStaticData",code(name));
  return f($,{all:()=>input},json,()=>sd);
}
const assert=require("assert");
// 1) batch of 3 emails (one bad email, one array form)
const split=run("Split and clean",{input:[{json:{headers:{"x-webhook-token":"tok"},body:{emails:[{email:"A@x.com",name:"Ann Lee",subject:"Hi",body:"hello"},{email:"bad"},{email:"b@x.com"}]}}}]});
assert.equal(split.length,2); assert.equal(split[0].json.email,"a@x.com"); assert.equal(split[0].json.lastName,"Lee");
assert.equal(run("Split and clean",{input:[{json:{headers:{"x-webhook-token":"nope"},body:{email:"a@x.com"}}}]}).length,0);

// 1b) Gmail source + safety filters
const g=(addr,extra={})=>({json:{id:"m1",threadId:"t1",from:{value:[{address:addr,name:"Bo Chan"}]},subject:"Pricing?",text:"how much",headers:{},...extra}});
const gm=run("Split and clean",{input:[g("Bo@Client.com"),g("sdr@co.com"),g("no-reply@x.com"),g("news@x.com",{headers:{"List-Unsubscribe":"<x>"}}),g("ooo@x.com",{headers:{"Auto-Submitted":"auto-replied"}}),g("mailer-daemon@googlemail.com")]});
assert.equal(gm.length,1); assert.equal(gm[0].json.email,"bo@client.com"); assert.equal(gm[0].json.gmailMessageId,"m1"); assert.equal(gm[0].json.source,"gmail");
const gr=run("Record inbound",{input:[{json:{contact:{id:"cg"}}}],refs:{"Split and clean":gm}});
assert.equal(gr[0].json.gmailMessageId,"m1"); assert.equal(sd.leads["bo@client.com"].gmailMessageId,"m1");
// webhook leads have no Gmail thread, so they are sent through GHL
assert.equal(split[0].json.gmailMessageId,"");
// 2) record inbound: first time, one CRM failure skipped
let ups=[{json:{contact:{id:"c1"}}},{json:{error:"boom"}}];
let rec=run("Record inbound",{input:ups,refs:{"Split and clean":split}});
assert.equal(rec.length,1); assert.equal(rec[0].json.firstTime,true); assert.equal(sd.leads["a@x.com"].pendingReply,true);
// 3) returning contact
rec=run("Record inbound",{input:[{json:{contact:{id:"c1"}}}],refs:{"Split and clean":[split[0]]}});
assert.equal(rec[0].json.firstTime,false);
// 4) unsubscribe
const un=run("Record inbound",{input:[{json:{contact:{id:"c9"}}}],refs:{"Split and clean":[{json:{email:"u@x.com",name:"",subject:"Please unsubscribe",message:""}}]}});
assert.equal(un[0].json.unsubscribed,true); assert.equal(sd.leads["u@x.com"].status,"unsubscribed");
// 5) parse + record sent
const q={json:{kind:"reply",email:"a@x.com",subject:"Hi",contactId:"c1",name:"Ann"}};
const parsed=run("Parse draft",{refs:{"Queue for AI draft":[q]},json:{content:[{text:'```json\n{"subject":"S","body":"<p>Hello</p>","intent":"interested"}\n```'}]}});
assert.equal(parsed.json.ok,true); assert.equal(parsed.json.subject,"Re: Hi"); assert.ok(parsed.json.html.includes("stop"));
assert.equal(run("Parse draft",{refs:{"Queue for AI draft":[q]},json:{content:[{text:"sorry I cannot"}]}}).json.ok,false);
const sent=run("Record sent",{refs:{"Parse draft":[parsed]}});
assert.equal(sd.leads["a@x.com"].pendingReply,false);
// 6) follow-up ladder: nothing due at day 2; due at day 3; then 7; 15; 28; 28...
const gaps=[3,7,15,28,28,28]; let sentCount=0;
for(const g of gaps){
  NOW+=g*DAY-DAY; assert.equal(run("Find due follow-ups").filter(x=>x.json.email==="a@x.com").length,0,"too early before "+g);
  NOW+=DAY; const due=run("Find due follow-ups").filter(x=>x.json.email==="a@x.com");
  assert.equal(due.length,1,"due at "+g); assert.equal(due[0].json.followUpNumber,++sentCount);
  const p={json:{...due[0].json,ok:true,html:"<p>nudge</p>",intent:"other"}};
  run("Record sent",{refs:{"Parse draft":[p]}});
}
// 7) reply resets ladder
run("Record inbound",{input:[{json:{contact:{id:"c1"}}}],refs:{"Split and clean":[split[0]]}});
assert.equal(sd.leads["a@x.com"].followUpsSent,0);
// 8) pending reply blocks follow-up; unsubscribed never followed up; cap
NOW+=100*DAY; assert.equal(run("Find due follow-ups").filter(x=>x.json.email==="a@x.com").length,0);
sd.leads["a@x.com"].pendingReply=false; sd.leads["a@x.com"].followUpsSent=12;
assert.equal(run("Find due follow-ups").filter(x=>x.json.email==="a@x.com").length,0); assert.equal(sd.leads["a@x.com"].status,"done");
assert.equal(run("Find due follow-ups").filter(x=>x.json.email==="u@x.com").length,0);
console.log("ALL LOGIC CHECKS PASSED");

// follow-ups to Gmail leads reply in their thread
NOW+=3*DAY; sd.leads["bo@client.com"].lastOutboundAt=NOW-4*DAY; sd.leads["bo@client.com"].pendingReply=false;
const gdue=run("Find due follow-ups").filter(x=>x.json.email==="bo@client.com");
assert.equal(gdue.length,1); assert.equal(gdue[0].json.gmailMessageId,"m1");
console.log("GMAIL CHECKS PASSED");

// ---------- booking ----------
cfg.bookingProvider="ghl"; cfg.timezone="Asia/Manila"; cfg.tzOffset="+08:00"; cfg.workStart="9"; cfg.workEnd="17"; cfg.slotMinutes="30"; cfg.slotsToOffer="3"; cfg.daysAhead="7"; cfg.googleCalendarId="primary";
NOW=Date.parse("2026-12-14T00:00:00+08:00");   // Monday 00:00 Manila
const bq={json:{kind:"reply",email:"bo@client.com",prompt:"P",system:"S",prevOffered:[]}};
const d=(day,h)=>`2026-12-${day}T${h}:00:00+08:00`;
// GHL: picks one mid-day slot per day, ignores traceId and past slots
const ghlRes={"2026-12-14":{slots:[d(14,"01")]},"2026-12-15":{slots:[d(15,"09"),d(15,"10"),d(15,"11")]},"2026-12-16":{slots:[d(16,"13")]},"2026-12-17":{slots:[d(17,"09"),d(17,"15")]},"2026-12-18":{slots:[d(18,"09")]},traceId:"abc"};
let bs=run("Build slot offers",{refs:{"Queue for AI draft":[bq]},json:ghlRes}).json;
assert.equal(bs.slots.length,3); assert.ok(!bs.slots.includes(d(14,"01")),"too-soon slot offered");
assert.deepEqual(bs.slots,[d(15,"10"),d(16,"13"),d(17,"15")]);
assert.ok(bs.prompt.includes("Available times")&&bs.system.includes("book_slot"));
// GHL failure -> no times offered (falls back to booking link)
assert.deepEqual(run("Build slot offers",{refs:{"Queue for AI draft":[bq]},json:{error:"401"}}).json.slots,[]);
// Google: computes weekday working-hour slots and removes busy times
cfg.bookingProvider="google";
const busy={calendars:{primary:{busy:[{start:"2026-12-14T09:00:00+08:00",end:"2026-12-14T17:00:00+08:00"},{start:"2026-12-15T09:00:00+08:00",end:"2026-12-15T13:00:00+08:00"}]}}};
bs=run("Build slot offers",{refs:{"Queue for AI draft":[bq]},json:busy}).json;
assert.equal(bs.slots.length,3);
for(const sl of bs.slots){ const t=Date.parse(sl); const day=new Date(t+8*3600000).getUTCDay(); assert.ok(day>=1&&day<=5,"weekend "+sl); const h=new Date(t+8*3600000).getUTCHours(); assert.ok(h>=9&&h<17,"outside hours "+sl); assert.ok(!sl.startsWith("2026-12-14"),"busy day offered"); }
assert.ok(bs.slots[0].startsWith("2026-12-15")&&Date.parse(bs.slots[0])>=Date.parse("2026-12-15T13:00:00+08:00"),"busy morning offered");
// Google failure -> never offers (must not treat a failed call as 'all free')
assert.deepEqual(run("Build slot offers",{refs:{"Queue for AI draft":[bq]},json:{error:{message:"401"}}}).json.slots,[]);
// weekend rollover: Friday evening -> next offers are Monday+
NOW=Date.parse("2026-12-18T20:00:00+08:00");
assert.ok(run("Build slot offers",{refs:{"Queue for AI draft":[bq]},json:{calendars:{primary:{busy:[]}}}}).json.slots.every(x=>!/^2026-12-(19|20)/.test(x)));

// Parse draft: invented times are dropped, accepted time is validated, follow-ups cannot book
const pq=(o)=>({json:{kind:"reply",email:"bo@client.com",subject:"Re",contactId:"c",slots:[d(15,"10"),d(16,"13")],prevOffered:[d(17,"15")],...o}});
const ans=(o)=>({content:[{text:JSON.stringify({subject:"S",body:"<p>x</p>",intent:"meeting_request",...o})}]});
let pr=run("Parse draft",{refs:{"Queue for AI draft":[pq()]},json:ans({offered_slots:[d(15,"10"),"2026-12-30T10:00:00+08:00"],book_slot:null})}).json;
assert.deepEqual(pr.offeredSlots,[d(15,"10")]); assert.equal(pr.bookSlot,null);
pr=run("Parse draft",{refs:{"Queue for AI draft":[pq()]},json:ans({book_slot:d(17,"15")})}).json; assert.equal(pr.bookSlot,d(17,"15"));
pr=run("Parse draft",{refs:{"Queue for AI draft":[pq()]},json:ans({book_slot:"2026-12-30T10:00:00+08:00"})}).json; assert.equal(pr.bookSlot,null);
pr=run("Parse draft",{refs:{"Queue for AI draft":[pq({kind:"followup"})]},json:ans({book_slot:d(17,"15")})}).json; assert.equal(pr.bookSlot,null);

// Record sent: offered slots are remembered; booking ends the follow-up ladder
sd.leads["bo@client.com"].pendingReply=true;
run("Record sent",{refs:{"Parse draft":[{json:{kind:"reply",email:"bo@client.com",html:"<p>x</p>",intent:"meeting_request",offeredSlots:[d(17,"15")],bookSlot:null}}]}});
assert.deepEqual(sd.leads["bo@client.com"].offeredSlots,[d(17,"15")]);
const again=run("Record inbound",{input:[{json:{contact:{id:"cg"}}}],refs:{"Split and clean":gm}});
assert.deepEqual(again[0].json.prevOffered,[d(17,"15")]);
run("Record sent",{refs:{"Parse draft":[{json:{kind:"reply",email:"bo@client.com",html:"<p>x</p>",intent:"meeting_request",offeredSlots:[],bookSlot:d(17,"15")}}]}});
assert.equal(sd.leads["bo@client.com"].status,"booked");
NOW+=60*DAY; assert.equal(run("Find due follow-ups").filter(x=>x.json.email==="bo@client.com").length,0);
console.log("BOOKING CHECKS PASSED");
