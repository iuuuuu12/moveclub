const api=require('./api');
const themes=[['#f7d6ba','#c8dfb5'],['#d5edf7','#a8d5ca'],['#e6dafa','#f3cdd2'],['#dcecc3','#eedda6'],['#cbdcf4','#c7b7e2'],['#f4d5de','#f6e4b6'],['#c4e3dc','#d2e0f7'],['#243b64','#6379a2']];
function dimensions(){const width=wx.getWindowInfo().windowWidth;return {width:width*(750-72)/750,height:width*400/750}}
async function render(value={preset:0},box=dimensions()){
 const colors=themes[value.preset]||themes[0];const result={coverStyle:value.color?'background:'+value.color:'background:linear-gradient(130deg,'+colors.join(',')+')',coverPhoto:'',coverImageStyle:'',coverDark:value.color==='#243b64'||value.preset===7};
 if(value.photo){const url=await api.photo(value.photo,{circleId:''});const info=await new Promise((resolve,reject)=>wx.getImageInfo({src:url,success:resolve,fail:reject}));const scale=Math.max(box.width/info.width,box.height/info.height)*(value.zoom||1);const width=info.width*scale,height=info.height*scale;result.coverPhoto=url;result.coverImageStyle=`width:${width}px;height:${height}px;left:${(box.width-width)*(value.x??50)/100}px;top:${(box.height-height)*(value.y??50)/100}px`;}
 return result;
}
function measure(selector,page){return new Promise(resolve=>wx.createSelectorQuery().in(page).select(selector).boundingClientRect(r=>resolve(r&&r.width&&r.height?{width:r.width,height:r.height}:dimensions())).exec())}
module.exports={themes,render,dimensions,measure};
