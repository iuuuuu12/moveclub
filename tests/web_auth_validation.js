const assert=require('node:assert/strict');
const {validateAuthInput:check}=require('../web/auth-validation');
const valid={username:'friend_01',name:'运动搭子',password:'abcdefgh',confirm:'abcdefgh',recovery:'saved-code'};
for(const [change,field,message] of [
 [{username:''},'accountInput','请填写用户名'],
 [{username:'ab'},'accountInput','用户名需为 3–32 个字符'],
 [{username:'朋友abc'},'accountInput','用户名只能使用英文字母、数字或下划线，不能包含空格或中文'],
 [{username:'abc def'},'accountInput','用户名只能使用英文字母、数字或下划线，不能包含空格或中文'],
 [{name:'   '},'nickname','请填写昵称'],
 [{name:'你'.repeat(17)},'nickname','昵称不能超过 16 个字符'],
 [{password:'short'},'passwordInput','密码需为 8–128 个字符'],
 [{confirm:'different'},'confirmPasswordInput','两次输入的密码不一致']
])assert.deepEqual(check('register',{...valid,...change}),{field,message});
assert.equal(check('register',valid),null);
assert.equal(check('register',{...valid,name:'🏃'.repeat(16)}),null);
assert.equal(check('login',{...valid,username:'不匹配的账号',password:'x'}),null,'login must let the server return a uniform credential error');
assert.equal(check('recover',{...valid,recovery:''}).field,'recoveryInput');
console.log('PASS: registration identifies the invalid field; login does not apply registration format rules.');
const vm=require('node:vm'),fs=require('node:fs');
(async()=>{
 const elements=Object.fromEntries(['loginForm','authSubmit','authError','accountInput','nickname','passwordInput','confirmPasswordInput','recoveryInput','invite'].map(id=>[id,{value:'',focus(){this.focused=true}}]));
 Object.assign(elements.accountInput,{value:'invalid name'});elements.nickname.value='搭子';elements.passwordInput.value=elements.confirmPasswordInput.value='abcdefgh';
 let calls=0,inline=null;const context={$:id=>elements[id],authMode:'register',validateAuthInput:check,clearAuthFieldErrors:()=>{inline=null},showAuthFieldError:(field,message)=>inline={field,message},tr:x=>x,api:async()=>{calls++;const error=Error('old server message');error.status=401;throw error}};
 vm.createContext(context);vm.runInContext(fs.readFileSync(require.resolve('../web/account.js'),'utf8').split('\n').find(line=>line.startsWith("$('loginForm').onsubmit=")),context);
 await elements.loginForm.onsubmit({preventDefault(){}});
 assert.equal(calls,0);assert.equal(elements.accountInput.focused,undefined);assert.equal(inline.field,'accountInput');assert.match(inline.message,/用户名只能/);assert.equal(elements.authSubmit.disabled,false);
 context.authMode='login';await elements.loginForm.onsubmit({preventDefault(){}});
 assert.equal(calls,1);assert.equal(elements.authError.textContent,'账号密码错误');
 console.log('PASS: submitting invalid registration makes no API request and displays an inline field error without focusing; login 401 shows the requested message.');
})().catch(error=>{console.error(error);process.exitCode=1});
{
 const vm=require('node:vm'),fs=require('node:fs');
 const attrs={};let scrolled=false;
 const error={id:'accountInputError',hidden:true,textContent:''};
 const input={setAttribute:(k,v)=>attrs[k]=v,removeAttribute:k=>delete attrs[k],closest:()=>({scrollIntoView:()=>scrolled=true})};
 const context={document:{getElementById:id=>id==='accountInput'?input:id==='accountInputError'?error:null},tr:x=>x};
 vm.createContext(context);vm.runInContext(fs.readFileSync(require.resolve('../web/auth-validation.js'),'utf8'),context);
 context.showAuthFieldError('accountInput','用户名不能包含空格');
 assert.equal(error.hidden,false);assert.equal(error.textContent,'用户名不能包含空格');assert.equal(attrs['aria-invalid'],'true');assert.equal(attrs['aria-describedby'],'accountInputError');assert.equal(scrolled,true);
 context.clearAuthFieldError('accountInput');assert.equal(error.hidden,true);assert.equal(attrs['aria-invalid'],undefined);
 console.log('PASS: inline error is visible, linked to the field for accessibility, and clears on correction.');
}
