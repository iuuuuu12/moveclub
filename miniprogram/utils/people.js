const api=require('./api');
function time(value){const stamp=new Date(value).getTime();return Number.isFinite(stamp)?new Date(stamp+8*3600000).toISOString().slice(5,16).replace('T',' '):''}
async function decorate(rows,cache,options={}){return Promise.all(rows.map(async p=>{let avatarUrl='';if(p.avatar){if(!cache[p.avatar])cache[p.avatar]=api.photo(p.avatar,options).catch(()=>'');avatarUrl=await cache[p.avatar]}return {...p,initial:(p.name||'人').slice(0,1),avatarUrl,timeLabel:time(p.lastAt||p.created)}}))}
module.exports={decorate,time};
