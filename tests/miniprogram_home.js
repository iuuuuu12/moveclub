const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
let page,tick,time=100000,cleared=0;class TestDate extends Date{static now(){return time}}
vm.runInNewContext(fs.readFileSync('miniprogram/pages/home/home.js','utf8'),{require:p=>p.endsWith('/page')?c=>page=c:{},wx:{showToast:()=>{}},Date:TestDate,setInterval:fn=>{tick=fn;return 1},clearInterval:()=>cleared++});
page.setData=function(d){Object.assign(this.data,d)};page.setTabBarHidden=()=>{};
page.data.visiblePlans=[{id:1}];page.closeTimer();assert.equal(page.data.visiblePlans.length,1);
page.toggleTimer();assert.equal(page.data.timerRunning,true);page.onHide();assert.equal(page.data.timerRunning,true);assert.ok(cleared);
time+=61000;page.resumeTimer();tick();assert.equal(page.data.timerLabel,'00:00');assert.equal(page.data.timerRunning,false);
console.log('PASS: closing timer retains plans; switching away preserves deadline; returning uses elapsed wall time.');
