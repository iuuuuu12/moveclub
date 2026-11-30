"""Explicit disposable integration coverage for replies, friends, DMs and custom training."""
import os,sys,json,secrets,string,base64,time,urllib.request,urllib.error,http.cookiejar
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import cloud_app as store
BASE=os.environ.get('FIT_SMOKE_URL','http://127.0.0.1:8790');users=[];groups=[]
def client():return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(c,path,body=None,status=200,circle=None):
 headers={'Content-Type':'application/json','X-Fit-Client':'web','Origin':BASE}
 if circle:headers['X-Fit-Circle']=circle
 req=urllib.request.Request(BASE+'/api'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
 try:
  with c.open(req,timeout=45) as r:actual=r.status;data=json.loads(r.read())
 except urllib.error.HTTPError as r:actual=r.code;data=json.loads(r.read())
 assert actual==status,(path,actual,data)
 return data
try:
 suffix=secrets.token_hex(4);a,b,c=client(),client(),client();password=''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(8))
 def register(client,label):
  name='soc_'+suffix+label;r=call(client,'/auth/register',dict(username=name,password=password,name='社交验收'+label),201);users.append(r['user']['id']);return r['user']
 ua=register(a,'a');ub=register(b,'b');uc=register(c,'c')
 g=call(a,'/circles/create',dict(name='社交验收'+suffix,description='',discoverable=True),201)['circle_id'];groups.append(g)
 other=call(c,'/circles/create',dict(name='另圈验收'+suffix,description='',discoverable=False),201)['circle_id'];groups.append(other)
 call(a,'/messages',{'text':'入圈之前不可见'},201,g);call(b,'/circles/join',{'circleId':g});assert call(b,'/messages',circle=g)==[]
 call(a,'/messages',{'text':'入圈之后可见'},201,g);msg=call(b,'/messages',circle=g)[0];assert msg['username']==ua['username'] and 'avatar' in msg
 image=base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode();photo=call(a,'/photos',{'data':image},201)['id']
 call(a,'/posts',dict(kind='有氧搏击',minutes=38,note='自由训练项目验收',photo=photo),201,g)
 p=call(b,'/posts?limit=2',circle=g)[0];assert p['kind']=='有氧搏击'
 start=time.monotonic();comment=call(b,'/posts/'+str(p['id'])+'/comments',{'text':'这条评论无需整页重载'},circle=g)['comment'];latency=time.monotonic()-start
 assert comment['name']==ub['name'] and comment['parent_id'] is None
 reply=call(a,'/posts/'+str(p['id'])+'/comments',{'text':'收到，一起练','parentId':comment['id']},circle=g)['comment'];assert reply['parent_id']==comment['id']
 comments=call(a,'/posts',circle=g)[0]['comments'];assert next(x for x in comments if x['id']==reply['id'])['replyTo']==ub['name']
 result=call(b,'/posts/'+str(p['id'])+'/like',{},circle=g);assert result['liked'] and result['likes']==1
 result=call(b,'/posts/'+str(p['id'])+'/like',{},circle=g);assert not result['liked'] and result['likes']==0
 code=call(c,'/circles/'+other)['invite_code'];call(a,'/circles/join',{'invite':code});call(b,'/circles/join',{'invite':code});call(a,'/circles/share',{},circle=other)
 call(b,'/posts/'+str(p['id'])+'/comments',{'text':'不能跨圈回复','parentId':comment['id']},404,other)
 assert call(a,'/posts',circle=other)[0]['comments']==[]
 plan=call(a,'/plans',dict(day=store.day(),kind='普拉提',minutes=25,note='从首页日期添加',done=0));assert any(x['kind']=='普拉提' for x in call(a,'/plans?month='+store.day()[:7]))
 person=call(a,'/friends/search?q='+ub['username'])['user'];assert person['id']==ub['id'] and person['relationship']=='none' and 'password_hash' not in person
 call(a,'/friends/search?q=13800138000&type=phone',status=400)
 call(a,'/dm/'+ub['id'],{'text':'未成为好友不能发'},403)
 request=call(a,'/friends/request',{'userId':ub['id']})['request_id'];assert call(a,'/friends/request',{'userId':ub['id']})['request_id']==request
 incoming=call(b,'/friends')['incoming'];assert any(r['id']==request for r in incoming)
 call(c,'/friends/respond',{'requestId':request,'action':'accept'},403)
 call(b,'/friends/respond',{'requestId':request,'action':'accept'});assert any(x['id']==ub['id'] for x in call(a,'/friends')['friends'])
 sent=call(a,'/dm/'+ub['id'],{'text':'只有两位好友能看到的验收消息'},201);assert sent['message']['sender_id']==ua['id']
 received=call(b,'/dm/'+ua['id']);assert received[0]['text']=='只有两位好友能看到的验收消息' and received[0]['username']==ua['username']
 call(c,'/dm/'+ua['id'],status=403)
 chats=call(a,'/chats')['friends'];assert next(x for x in chats if x['id']==ub['id'])['lastMessage']=='只有两位好友能看到的验收消息'
 call(b,'/friends/remove',{'userId':ua['id']});call(a,'/dm/'+ub['id'],{'text':'移除后不能继续发'},403);call(a,'/dm/'+ub['id'],status=403)
 assert store.one('direct_messages',sender_id='eq.'+ua['id'],recipient_id='eq.'+ub['id'])
 request=call(a,'/friends/request',{'userId':ub['id']})['request_id'];call(b,'/friends/respond',{'requestId':request,'action':'decline'})
 request=call(a,'/friends/request',{'userId':ub['id']})['request_id'];call(a,'/friends/respond',{'requestId':request,'action':'cancel'});assert not call(a,'/friends')['outgoing']
 assert call(a,'/me')['days']==1
 # Multiple workouts in one day count once; profile visibility cannot cross circle boundaries.
 call(a,'/posts',dict(kind='晚间拉伸',minutes=22,note='第二练',photo=photo),201,g)
 call(a,'/posts',dict(kind='私人练习',minutes=15,note='私人内容不可外泄',photo=photo),201)
 totals=call(a,'/me');assert totals['days']==1 and totals['checkins']==3 and totals['minutes']==75 and totals['streak']==1
 today=call(b,'/circle/today',circle=g);assert today['count']==1 and today['workouts']==2
 own_page=call(a,'/people/'+ua['id']);assert len(own_page['posts'])==3 and own_page['relationship']=='self'
 member_page=call(b,'/people/'+ua['id']);assert len(member_page['posts'])==2 and member_page['minutes']==60
 assert not any(x['note']=='私人内容不可外泄' for x in member_page['posts'])
 other_page=call(c,'/people/'+ua['id']);assert len(other_page['posts'])==1 # Same shared record is not duplicated.
 assert set(member_page['user'])=={'id','name','username','avatar','appearance'}
 assert set(member_page['user']['appearance'])=={'profile'}
 sessions=call(b,'/chats');assert next(x for x in sessions['circles'] if x['id']==g)['lastMessage']=='入圈之后可见'
 from datetime import datetime,timedelta
 yesterday=(datetime.now(store.TZ).date()-timedelta(days=1)).isoformat()
 store.patch('posts',{'day':yesterday},id='eq.'+str(p['id']))
 totals=call(a,'/me');assert totals['days']==2 and totals['checkins']==3 and totals['minutes']==75 and totals['streak']==2
 board=call(a,'/rankings',circle=g);assert next(x for x in board['streak'] if x['id']==ua['id'])['longest']==2
 assert next(x for x in board['today'] if x['id']==ua['id'])['minutes']==22
 print('PASS: multiple daily check-ins; distinct attendance/streak; cumulative minutes; conversation previews; profile public fields and per-circle/private visibility.')
 print('PASS: 8-character password; custom activity/plans; comment replies and cross-circle rejection; atomic like result; accepted friendship; DM participant checks; removal/reapply/cancel; chat avatar and username; join history boundary.')
 print('Single comment API latency:',round(latency,3),'seconds; no feed/photo reload required.')
finally:
 for group in groups:
  for table in ['likes','comments','messages','post_circles','memberships']:store.delete(table,circle_id='eq.'+group)
  store.delete('circles',id='eq.'+group)
 for uid in users:
  for table in ['direct_messages','friend_requests']:store.delete(table,**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'})
  store.delete('friendships',**{'or':f'(user_low.eq.{uid},user_high.eq.{uid})'})
  for table in ['memberships','likes','comments','messages','plans','feedback','sessions','posts','photos']:store.delete(table,user_id='eq.'+uid)
  store.delete('audit',actor_id='eq.'+uid);store.delete('users',id='eq.'+uid)
 print('Disposable social test accounts and content removed.')
