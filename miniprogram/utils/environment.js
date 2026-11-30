// Keep credentials and account context scoped to the selected backend.
const keys=['token','user','circleId','circleName','preferences'];
const legacyBase='http://127.0.0.1:8790';
function activate(base){
 const previous=wx.getStorageSync('backendOrigin')||legacyBase;
 if(previous!==base){
  const snapshots=wx.getStorageSync('backendSessions')||{};
  const current={};keys.forEach(k=>{const v=wx.getStorageSync(k);if(v!==undefined&&v!=='')current[k]=v});
  snapshots[previous]=current;
  keys.forEach(k=>wx.removeStorageSync(k));
  const saved=snapshots[base]||{};
  keys.forEach(k=>{if(Object.prototype.hasOwnProperty.call(saved,k))wx.setStorageSync(k,saved[k])});
  delete snapshots[base];
  wx.setStorageSync('backendSessions',snapshots);
 }
 wx.setStorageSync('backendOrigin',base);
}
module.exports={activate};
