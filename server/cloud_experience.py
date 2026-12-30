"""Account appearance and permission-filtered station inbox. No client database access."""
import re,math
from urllib.parse import urlparse
COLORS=['#f4efdf','#e5e7eb','#d9edfa','#dcebdc','#f5dce3','#243b64']
def route(user,path,method,body,headers):
 import cloud_app as s
 path=urlparse(path).path;uid=user['id']
 if path=='/api/guide/claim' and method=='POST':
  # Only one tab/device can win this conditional update.
  if not user.get('guide_pending') or body.get('account')!=uid:
   return 200,{'show':False}
  claimed=s.patch('users',{'guide_pending':False},id='eq.'+uid,guide_pending='eq.true',select='id')
  return 200,{'show':bool(claimed)}
 if path=='/api/appearance':
  if method=='GET':return 200,user.get('appearance') or {}
  if method!='POST':raise s.Failure(405,'请求方法不支持')
  slot=body.get('slot');value=body.get('value')
  if slot not in ['profile','timeline'] or not isinstance(value,dict):raise s.Failure(400,'背景设置无效')
  if value.get('color') in COLORS:value={'color':value['color']}
  elif value.get('preset') in range(8):value={'preset':value['preset']}
  elif isinstance(value.get('photo'),str) and re.fullmatch('[a-f0-9]{32}',value['photo']):
   if not s.one('photos',id='eq.'+value['photo'],user_id='eq.'+uid,select='id'):raise s.Failure(403,'只能使用自己的背景照片')
   coords={k:value.get(k,default) for k,default in [('x',50),('y',50),('zoom',1)]}
   if any(type(v) not in [int,float] or not math.isfinite(v) for v in coords.values()) or not 0<=coords['x']<=100 or not 0<=coords['y']<=100 or not 1<=coords['zoom']<=3:raise s.Failure(400,'照片位置或缩放无效')
   value={'photo':value['photo'],**coords}
  else:raise s.Failure(400,'请选择背景颜色或照片')
  # A single JSON path update prevents independent slots overwriting each other.
  result=s.rpc('save_appearance',dict(p_actor=uid,p_slot=slot,p_value=value))
  return 200,result
 if path=='/api/inbox' and method=='GET':return 200,s.rpc('inbox',{'p_actor':uid})
 if path=='/api/inbox/read' and method=='POST':
  scope=body.get('scope');ident=body.get('id')
  if not isinstance(scope,str) or type(ident)!=int or ident<0:raise s.Failure(400,'已读位置无效')
  inbox=s.rpc('inbox',{'p_actor':uid})
  ceilings={x['scope']:x['ceiling'] for x in inbox['chats']}
  ceilings['notifications']=max([n['id'] for n in inbox['notifications']]+[0])
  if scope not in ceilings or ident>ceilings[scope]:raise s.Failure(403,'无权更新此会话')
  if scope=='notifications':
   ids=body.get('ids',[])
   if not isinstance(ids,list) or len(ids)>100 or any(type(x)!=int for x in ids):raise s.Failure(400,'通知列表无效')
   allowed={n['id'] for n in inbox['notifications']}
   if any(x not in allowed for x in ids):raise s.Failure(403,'通知已变化，请刷新')
   return 200,s.rpc('read_notifications',dict(p_actor=uid,p_ids=ids))
  return 200,s.rpc('mark_read',dict(p_actor=uid,p_scope=scope,p_id=ident))
 if path.startswith('/api/notification-target/') and method=='GET':
  try:ident=int(path.rsplit('/',1)[-1])
  except ValueError:raise s.Failure(404,'内容已不可查看')
  notices=s.rpc('inbox',{'p_actor':uid})['notifications'];notice=next((n for n in notices if n['id']==ident),None)
  if not notice:raise s.Failure(404,'内容已不可查看')
  return 200,notice
 return None
