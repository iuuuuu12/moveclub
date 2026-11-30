"""Explicit disposable 008 integration: inbox boundaries, cursors and cover ownership."""
import os,sys,json,secrets,base64,urllib.request,urllib.error,http.cookiejar
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import cloud_app as store
BASE=os.environ.get('FIT_SMOKE_URL','http://127.0.0.1:8790');users=[];groups=[]
def client():return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(c,path,body=None,status=200,circle=None):
 h={'Content-Type':'application/json','X-Fit-Client':'web','Origin':BASE}
 if circle:h['X-Fit-Circle']=circle
 req=urllib.request.Request(BASE+'/api'+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
 try:
  with c.open(req,timeout=45) as r:actual=r.status;data=json.loads(r.read())
 except urllib.error.HTTPError as r:actual=r.code;data=json.loads(r.read())
 assert actual==status,(path,actual,data)
 return data
try:
 suffix=secrets.token_hex(5);a,b,c=client(),client(),client();password=secrets.token_urlsafe(16)
 def register(cl,label):
  username='exp_'+suffix+label;u=call(cl,'/auth/register',dict(username=username,password=password,name='体验验收'+label),201)['user'];users.append(u['id']);return u,username
 (ua,an),(ub,bn),(uc,cn)=[register(cl,label) for cl,label in [(a,'a'),(b,'b'),(c,'c')]]
 g=call(a,'/circles/create',dict(name='体验验收'+suffix,description='',discoverable=True),201)['circle_id'];groups.append(g)
 call(a,'/messages',{'text':'入圈前'},201,g);call(b,'/circles/join',{'circleId':g})
 assert next(x for x in call(b,'/inbox')['chats'] if x['scope']=='circle:'+g)['unread']==0
 call(a,'/messages',{'text':'入圈后'},201,g);entry=next(x for x in call(b,'/inbox')['chats'] if x['scope']=='circle:'+g);assert entry['unread']==1
 call(b,'/inbox/read',{'scope':'circle:'+g,'id':entry['ceiling']});assert next(x for x in call(b,'/inbox')['chats'] if x['scope']=='circle:'+g)['unread']==0
 call(c,'/inbox/read',{'scope':'circle:'+g,'id':entry['ceiling']},403)
 call(b,'/inbox/read',{'scope':'circle:'+g,'id':entry['ceiling']+1000},403)
 image=base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode();photo=call(a,'/photos',{'data':image},201)['id']
 call(a,'/appearance',{'slot':'profile','value':{'photo':photo,'x':22,'y':78,'zoom':1.6}});call(a,'/appearance',{'slot':'timeline','value':{'color':'#dcebdc'}})
 saved=call(a,'/appearance');assert saved['profile']=={'photo':photo,'x':22,'y':78,'zoom':1.6} and saved['timeline']['color']=='#dcebdc'
 for value in [{'x':-1},{'y':101},{'zoom':4},{'x':True}]:call(a,'/appearance',{'slot':'profile','value':{'photo':photo,**value}},400)
 assert call(c,'/people/'+ua['id'])['user']['appearance']['profile']['photo']==photo
 def photo_status(cl):
  try:
   with cl.open(BASE+'/api/photos/'+photo,timeout=30) as r:return r.status
  except urllib.error.HTTPError as r:return r.code
 assert photo_status(c)==200
 call(b,'/appearance',{'slot':'profile','value':{'photo':photo}},403)
 call(b,'/appearance',{'slot':'other','value':{'color':'#dcebdc'}},400)
 call(a,'/posts',{'kind':'跑步','minutes':20,'note':'验收','photo':photo},201,g);p=call(b,'/posts',circle=g)[0]
 call(b,'/posts/'+str(p['id'])+'/like',{},circle=g);call(b,'/posts/'+str(p['id'])+'/comments',{'text':'加油'},circle=g)
 call(b,'/posts/'+str(p['id'])+'/like',{},circle=g);call(b,'/posts/'+str(p['id'])+'/like',{},circle=g)
 inbox=call(a,'/inbox');assert inbox['interactionUnread']==2 and {n['kind'] for n in inbox['notifications']}=={'like','comment'}
 assert call(b,'/inbox')['interactionUnread']==0 and call(c,'/inbox')['notifications']==[]
 notice=inbox['notifications'][0];call(c,'/notification-target/'+str(notice['id']),status=404)
 call(a,'/inbox/read',{'scope':'notifications','id':max(n['id'] for n in inbox['notifications']),'ids':[n['id'] for n in inbox['notifications']]});assert call(a,'/inbox')['interactionUnread']==0
 # More than one batch: mark only the displayed 100, retain the older five.
 store.insert('notifications',[dict(recipient_id=ua['id'],actor_id=ub['id'],circle_id=g,post_id=p['id'],kind='comment') for _ in range(105)])
 batch=call(a,'/inbox');assert batch['interactionUnread']==105 and len(batch['notifications'])==100
 call(a,'/inbox/read',{'scope':'notifications','id':max(n['id'] for n in batch['notifications']),'ids':[n['id'] for n in batch['notifications']]})
 remainder=call(a,'/inbox');assert remainder['interactionUnread']==5 and sum(n['unread'] for n in remainder['notifications'])==5
 call(a,'/inbox/read',{'scope':'notifications','id':max(n['id'] for n in remainder['notifications']),'ids':[n['id'] for n in remainder['notifications']]})
 assert call(a,'/inbox')['interactionUnread']==0
 request=call(a,'/friends/request',{'userId':ub['id']})['request_id'];assert call(b,'/inbox')['incomingCount']==1
 call(b,'/friends/respond',{'requestId':request,'action':'accept'});assert call(b,'/inbox')['incomingCount']==0
 call(a,'/dm/'+ub['id'],{'text':'未读验收'},201);entry=next(x for x in call(b,'/inbox')['chats'] if x['scope']=='dm:'+ua['id']);assert entry['unread']==1
 b2=client();call(b2,'/auth/login',dict(username=bn,password=password));call(b2,'/inbox/read',{'scope':entry['scope'],'id':entry['ceiling']});assert next(x for x in call(b,'/inbox')['chats'] if x['scope']==entry['scope'])['unread']==0
 call(b,'/friends/remove',{'userId':ua['id']});assert not any(x['scope']=='dm:'+ua['id'] for x in call(b,'/inbox')['chats'])
 call(a,'/circles/'+g+'/moderate',{'kind':'posts','id':p['id'],'hidden':True});assert call(a,'/inbox')['notifications']==[]
 call(a,'/notification-target/'+str(notice['id']),status=404)
 call(a,'/circles/'+g+'/moderate',{'kind':'posts','id':p['id'],'hidden':False})
 call(a,'/circles/'+g+'/member',{'userId':ub['id'],'status':'removed'});assert not any(x['scope']=='circle:'+g for x in call(b,'/inbox')['chats'])
 print('008背景归属、通知隔离、未读、跨设备已读、移除与隐藏回归通过')
finally:
 for group in groups:
  for table in ['likes','comments','messages','post_circles','memberships']:store.delete(table,circle_id='eq.'+group)
  store.delete('circles',id='eq.'+group)
 for uid in users:
  for table in ['direct_messages','friend_requests']:store.delete(table,**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'})
  store.delete('friendships',**{'or':f'(user_low.eq.{uid},user_high.eq.{uid})'})
  for table in ['memberships','likes','comments','messages','plans','feedback','sessions','posts','photos']:store.delete(table,user_id='eq.'+uid)
  store.delete('audit',actor_id='eq.'+uid);store.delete('users',id='eq.'+uid)
