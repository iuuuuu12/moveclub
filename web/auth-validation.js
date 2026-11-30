// Keep these format rules aligned with server/auth.py. Do not trim passwords.
function validateAuthInput(mode,values){
 const issue=(field,message)=>({field,message});
 const length=value=>Array.from(value).length;
 if(!values.username)return issue('accountInput','请填写用户名');
 if(mode!=='login'){
  if(length(values.username)<3||length(values.username)>32)return issue('accountInput','用户名需为 3–32 个字符');
  if(!/^[A-Za-z0-9_]+$/.test(values.username))return issue('accountInput','用户名只能使用英文字母、数字或下划线，不能包含空格或中文');
  if(mode==='register'){
   if(!values.name.trim())return issue('nickname','请填写昵称');
   if(length(values.name.trim())>16)return issue('nickname','昵称不能超过 16 个字符');
  }
 }
 if(!values.password)return issue('passwordInput','请填写密码');
 if(mode!=='login'){
  if(length(values.password)<8||length(values.password)>128)return issue('passwordInput','密码需为 8–128 个字符');
  if(new TextEncoder().encode(values.password).length>512)return issue('passwordInput','密码内容过长，请减少字符');
  if(!values.confirm)return issue('confirmPasswordInput','请再次输入密码');
  if(values.password!==values.confirm)return issue('confirmPasswordInput','两次输入的密码不一致');
  if(mode==='recover'&&!values.recovery.trim())return issue('recoveryInput','请填写恢复码');
 }
 return null;
}
if(typeof module!=='undefined')module.exports={validateAuthInput};

function clearAuthFieldError(field){
 const input=document.getElementById(field),error=document.getElementById(field+'Error');
 if(error){error.hidden=true;error.textContent=''}
 if(input){input.removeAttribute('aria-invalid');input.removeAttribute('aria-describedby')}
}
function clearAuthFieldErrors(){for(const field of ['accountInput','nickname','invite','passwordInput','confirmPasswordInput','recoveryInput'])clearAuthFieldError(field)}
function showAuthFieldError(field,message){
 const input=document.getElementById(field),error=document.getElementById(field+'Error');
 if(!input||!error)return;
 error.textContent=tr(message);error.hidden=false;input.setAttribute('aria-invalid','true');input.setAttribute('aria-describedby',error.id);
 input.closest('label').scrollIntoView({block:'nearest',behavior:'smooth'});
}
