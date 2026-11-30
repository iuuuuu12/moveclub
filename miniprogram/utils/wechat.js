// A fresh one-time code is requested for every attempt; it is never stored.
function loginCode(){return new Promise((resolve,reject)=>wx.login({timeout:10000,success:r=>r.code?resolve(r.code):reject(Error('未能取得微信登录凭证，请重试')),fail:()=>reject(Error('微信登录暂时不可用，请重试'))}))}
module.exports={loginCode};
