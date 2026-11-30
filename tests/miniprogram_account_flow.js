/* Account/menu lifecycle and explicit binding safeguards; no actual credentials. */
const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const storage={token:'old-session',user:{id:'original-id',name:'原账号',username:'original'}};
let page,modal,navigated=[],calls=[],exchange=0,fail=false,clear=0;
const wx={getStorageSync:k=>storage[k],navigateTo:x=>navigated.push(x.url),switchTab:x=>navigated.push(x.url),showModal:x=>modal=x,showToast:()=>{}};
const api={request:async(path,body)=>{calls.push({path,body});if(fail)throw Error('请求失败');if(path==='/me')return storage.user;if(path==='/auth/options')return {wechat:true};if(path==='/auth/wechat/status')return {bound:false};return {}},clearSession:()=>clear++,error:()=>{}};
vm.runInNewContext(fs.readFileSync('miniprogram/utils/page.js','utf8'),{module:{exports:null},require:n=>n==='./api'?api:{zh:{}},wx,Page:c=>page=c});
const context={module:{exports:null},require:n=>n==='./api'?api:{zh:{}},wx,Page:c=>page=c};vm.runInNewContext(fs.readFileSync('miniprogram/utils/page.js','utf8'),context);context.module.exports({data:{}});page.setData=function(d){Object.assign(this.data,d)};
(async()=>{
 page.openAccount();assert.equal(page.data.accountMenuOpen,true);assert.equal(navigated.length,0);assert.equal(page.data.menuUser.username,'original');page.onHide();assert.equal(page.data.accountMenuOpen,false);
 await page.accountMenuSelect({detail:{action:'settings'}});assert.equal(navigated.pop(),'/pages/settings/settings');
 fail=true;await page.accountMenuSelect({detail:{action:'logout'}});assert.equal(clear,0);fail=false;
 vm.runInNewContext(fs.readFileSync('miniprogram/pages/wechat/wechat.js','utf8'),{require:n=>n.endsWith('/api')?api:n.endsWith('/page')?c=>page=c:{loginCode:async()=>{exchange++;return 'fresh-code'}},wx});page.setData=function(d){Object.assign(this.data,d)};
 await page.load();assert.equal(page.data.me.id,'original-id');assert.equal(page.data.bound,false);page.bind();assert.ok(modal.content.includes('@original'));assert.ok(modal.content.includes('原账号'));assert.equal(exchange,0);await modal.success({confirm:false});assert.equal(exchange,0);
 page.bind();storage.token='different-session';await modal.success({confirm:true});assert.equal(exchange,0);
 storage.token='old-session';page.bind();await modal.success({confirm:true});assert.equal(exchange,1);assert.equal(calls.filter(c=>c.path==='/auth/wechat/bind').length,1);assert.equal(calls.filter(c=>c.path==='/auth/wechat').length,0);
 page.data.bound=true;modal=null;page.bind();assert.equal(modal,null);
 assert.ok(!fs.readFileSync('miniprogram/pages/profile/profile.wxml','utf8').includes('账号与安全'));assert.ok(fs.readFileSync('miniprogram/pages/settings/settings.wxml','utf8').includes('账号与安全'));
 console.log('PASS: menu closes on leave; logout failure retains session; binding names original account, requires explicit confirmation and rejects session changes; security only in settings.');
})().catch(e=>{console.error(e);process.exitCode=1});
