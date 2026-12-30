import test from "node:test";
import assert from "node:assert/strict";
import { adjacent, assess, cueChecks } from "../src/cueChecks.ts";

function entry(index,source,translation,primary=translation) {
  return {index,cue:String(index+1),source,result:{translation,review:[],
    candidates:[{language:"English",source,translation:primary,eligible:true}]}};
}

test("checks the current saved translation without changing the original pick",()=>{
  const a=entry(24,"I live here.","Banoj këtu. Cila lagje?","Banoj këtu.");
  const b=entry(25,"Which neighborhood?","Cila lagje?");
  assert.match(cueChecks(a,undefined,b).join(" "),/also appears in #26/);
  assert.equal(cueChecks(a,undefined,{...b,cue:"30"}).length,0);
  assert.equal(adjacent(a,{...b,index:28}),false);
  a.result.translation="Banoj këtu.";
  assert.deepEqual(cueChecks(a,undefined,b),[]);
});

test("intentional repetition and interruptions need no extra-speaker warning",()=>{
  const a=entry(0,"Good morning!","Mirëmëngjes!","Tung!");
  const b=entry(1,"Good morning!","Mirëmëngjes!");
  assert.deepEqual(cueChecks(a,undefined,b),[]);
  assert.deepEqual(cueChecks(entry(0,"I-- I am here.","Unë - unë jam këtu.")),[]);
});

test("flags dialogue abbreviations and spelling without rewriting text",()=>{
  const a=entry(0,"- No.\n- Are you OK?","- Nr.\n- Je mire?");
  assert.equal(cueChecks(a).length,2);
  assert.equal(a.result.translation,"- Nr.\n- Je mire?");
  assert.deepEqual(cueChecks(entry(0,"No. 5","Nr. 5")),[]);
});

test("a continuation warning needs the actual following cue",()=>{
  const a=entry(1,"Are you coming","A po vjen me mua sonte?","A po vjen");
  const b=entry(2,"with me tonight?","me mua sonte?");
  assert.match(cueChecks(a,undefined,b).join(" "),/original continues/);
  assert.deepEqual(cueChecks(a),[]);
});

test("generic notes stay separate from concrete evidence",()=>{
  const e=entry(1,"Are you right?","Ke të drejtë?");
  e.result.review=[{type:"ambiguities",text:"Check the intended meaning of “right”."}];
  assert.equal(assess(e,[]).priority,"Hint");
  e.result.flagged=true;
  assert.equal(assess(e,[]).priority,"Check");
  e.result.diagnosis={verdict:"ok",reason:"Natural Albanian.",category:"None"};
  assert.equal(assess(e,[]).priority,"Looks OK");
  assert.equal(assess(e,["Check Albanian spelling · mire → mirë"]).priority,"Likely issue");
  e.result.reviewed=true;
  assert.equal(assess(e,[]).priority,"Reviewed");
});

test("flags changed digits and negative meaning corroborated by two sources",()=>{
  const e=entry(1,"She never lost 12 games.","Ajo humbi 15 ndeshje.","Ajo nuk humbi 12 ndeshje.");
  e.result.candidates.push({language:"Italian",eligible:true,translation:"Ajo kurrë nuk humbi 12 ndeshje."});
  const a=assess(e,[]);
  assert.equal(a.priority,"Likely issue");
  assert.deepEqual(a.categories,["Names or numbers","Meaning"]);
  assert.match(a.issues[0].detail,/12.*15/);
});

test("Albanian-specific spelling rules stay off for other languages",()=>{
  const row=entry(1,"One ticket.","Une place.");
  assert.deepEqual(cueChecks(row,undefined,undefined,"French"),[]);
  assert.ok(cueChecks(row).length>0);
});
