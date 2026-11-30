// Protect custom activities when editing an existing plan from another client.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
let page,saved;
const api={request:async(path,body)=>{if(body)saved=body;return []},error:e=>{throw e}};
vm.runInNewContext(fs.readFileSync('miniprogram/pages/calendar/calendar.js','utf8'),{require:path=>path.endsWith('/api')?api:config=>{page=config},wx:{getStorageSync:()=>true,showToast:()=>{}},Date});
page.data=JSON.parse(JSON.stringify(page.data));page.setData=function(d){Object.assign(this.data,d)};
page.allPlans=[{id:1,day:'2026-10-19',kind:'跳绳',minutes:15,note:'来自网页版',done:0}];
(async()=>{
page.edit({currentTarget:{dataset:{id:1}}});
assert.equal(page.data.customKind,'跳绳');assert.equal(page.data.kindIndex,0);
await page.save();assert.equal(saved.kind,'跳绳');assert.equal(saved.id,1);
page.newPlan();assert.equal(page.data.customKind,'');
page.data.busy=true;saved=null;await page.save();assert.equal(saved,null);
console.log('PASS: custom plan survives edit/save; new plan resets activity; busy save ignored.');
})().catch(e=>{console.error(e);process.exitCode=1});
