const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
(async()=>{
 let now=1000,calls=0,expired=0;const listeners={};
 const context={Date:{now:()=>now},user:{id:'user'},token:'cookie',accountEpoch:1,document:{visibilityState:'visible',addEventListener:(event,fn)=>listeners[event]=fn},api:async()=>{calls++},expireAccount:()=>expired++};
 vm.createContext(context);const source=fs.readFileSync(require.resolve('../web/account.js'),'utf8').split('// Renew only on foreground user activity;')[1].split('\n').slice(1).join('\n');vm.runInContext(source,context);
 now+=301000;assert.equal(calls,0,'idle/background time must not trigger renewal');await listeners.pointerdown();assert.equal(calls,1);await listeners.keydown();assert.equal(calls,1,'throttle repeat activity');
 now+=301000;context.document.visibilityState='hidden';await listeners.pointerdown();assert.equal(calls,1);context.document.visibilityState='visible';await listeners.pointerdown();assert.equal(calls,2);
 now+=301000;context.api=async()=>{const e=Error();e.status=401;throw e};await listeners.keydown();assert.equal(expired,1);
 console.log('PASS: foreground activity renews, hidden/idle polling cannot renew, expired sessions sign out.');
})().catch(e=>{console.error(e);process.exitCode=1});
