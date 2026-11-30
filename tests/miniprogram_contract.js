/* Native-client boundary checks. No network, accounts, or database writes. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../miniprogram');
const store=new Map([['token','session-a'],['circleId','circle-a']]);
let pending,download,navigation=0;
global.getApp=()=>({globalData:{baseUrl:'http://127.0.0.1:8790'}});
global.wx={getStorageSync:k=>store.get(k)||'',setStorageSync:(k,v)=>store.set(k,v),removeStorageSync:k=>store.delete(k),request:o=>pending=o,downloadFile:o=>download=o,reLaunch:()=>navigation++,navigateTo:()=>navigation++,showModal:()=>{},showToast:()=>{}};
const api=require('../miniprogram/utils/api');
(async()=>{
 let result=api.request('/posts');
 assert.equal(pending.url,'http://127.0.0.1:8790/api/posts');
 assert.equal(pending.header.Authorization,'Bearer session-a');
 assert.equal(pending.header['X-Fit-Circle'],'circle-a');
 pending.success({statusCode:200,data:[]});await result;
 result=api.request('/workouts/1',undefined,{circleId:'entry-circle'});
 assert.equal(pending.header['X-Fit-Circle'],'entry-circle');pending.success({statusCode:200,data:{}});await result;
 assert.equal(store.get('circleId'),'circle-a');
 result=api.request('/me');pending.success({statusCode:401,data:{error:'请先登录'}});await assert.rejects(result,/请先登录/);
 assert.equal(store.has('token'),false);assert.equal(store.has('circleId'),false);assert.equal(navigation,0);
 const beforeGuest=pending;result=api.request('/workouts');await assert.rejects(result,/请先登录/);assert.equal(pending,beforeGuest);
 result=api.request('/auth/login',{client:'mini'});assert.equal(pending.header.Authorization,undefined);pending.success({statusCode:401,data:{error:'密码错误'}});await assert.rejects(result,/密码错误/);
 store.set('token','session-b');result=api.request('/me');store.set('token','session-c');pending.success({statusCode:401,data:{error:'旧请求'}});await assert.rejects(result,/账号已切换/);assert.equal(store.get('token'),'session-c');
 store.set('circleId','global-circle');result=api.photo('photo-id',{circleId:'entry-circle'});assert.equal(download.header['X-Fit-Circle'],'entry-circle');download.success({statusCode:403});await assert.rejects(result,/无法加载/);
 const manifest=JSON.parse(fs.readFileSync(path.join(root,'app.json')));
 assert.deepEqual(manifest.tabBar.list.map(t=>t.text),['首页','练迹','消息','搭子','我的']);
 for(const page of manifest.pages){
  for(const ext of ['js','json','wxml','wxss'])assert.ok(fs.existsSync(path.join(root,page+'.'+ext)),page+'.'+ext);
  let config;global.Page=c=>config=c;
  const source=fs.readFileSync(path.join(root,page+'.js'),'utf8');
  vm.runInNewContext(source,{require:name=>name.endsWith('/page')?require('../miniprogram/utils/page'):name.endsWith('/api')?api:name.endsWith('/appearance')?require('../miniprogram/utils/appearance'):name.endsWith('/people')?require('../miniprogram/utils/people'):{},wx,Date,Page:c=>config=c,setInterval,clearInterval});
  assert.ok(config,page);
  const wxml=fs.readFileSync(path.join(root,page+'.wxml'),'utf8');
  for(const asset of wxml.replace(/src="[^"]*\{\{[^"]*"/g,'').matchAll(/src="(\/assets\/[^"]+)"/g))assert.ok(fs.existsSync(path.join(root,asset[1].slice(1))),page+': '+asset[1]);
  for(const expression of wxml.matchAll(/\{\{([\s\S]*?)\}\}/g))assert.ok(!/&(amp|lt|gt);/.test(expression[1]),page+' expressions must use WXML operators rather than HTML entities');
  for(const match of wxml.matchAll(/(?:bind|catch)(?::)?(?:tap|input|change|confirm|keyboardheightchange|blur)="([\w]+)"/g))assert.equal(typeof config[match[1]],'function',page+': '+match[1]);
  assert.equal((wxml.match(/\{\{/g)||[]).length,(wxml.match(/\}\}/g)||[]).length,page+' template braces');
 }
 for(const icon of ['shoe','kettlebell','dumbbell'])assert.ok(fs.existsSync(path.join(root,'assets/mascots/'+icon+'.png')));
 for(const item of manifest.tabBar.list){assert.ok(manifest.pages.includes(item.pagePath));for(const key of ['iconPath','selectedIconPath'])assert.ok(fs.existsSync(path.join(root,item[key])))}
 console.log('PASS: native request/session/circle/photo boundaries; five tabs; registered files, event handlers, template braces. Not a WeChat compilation or device test.');
})().catch(e=>{console.error(e);process.exitCode=1});
