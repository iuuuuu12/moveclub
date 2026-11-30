"""Explicit cloud smoke test. Uses disposable accounts and removes their data."""
import os,sys,json,secrets,base64,urllib.request,urllib.error,http.cookiejar
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import cloud_app
BASE=os.environ.get('FIT_SMOKE_URL','http://127.0.0.1:8790')
users=[]
def client():return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(c,path,body=None,status=200):
 req=urllib.request.Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','X-Fit-Client':'web','Origin':BASE})
 try:
  with c.open(req,timeout=40) as r:actual=r.status;raw=r.read();mime=r.headers.get('Content-Type','')
 except urllib.error.HTTPError as r:actual=r.code;raw=r.read();mime=r.headers.get('Content-Type','')
 data=json.loads(raw) if mime.startswith('application/json') else raw
 assert actual==status,(path,actual,data)
 return data
try:
 a=client();b=client();call(a,'/api/health')
 suffix=secrets.token_hex(5);password=secrets.token_urlsafe(20)
 for c,n in [(a,'a'),(b,'b')]:
  result=call(c,'/api/auth/register',dict(name='云端验收'+n,username='probe_'+suffix+n,password=password,invite=os.environ['FIT_INVITE']),201)
  users.append(result['user']['id'])
  if n=='a':recovery=result['recoveryCode'];username=result['user']['username']
 photo=call(a,'/api/photos',{'data':base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode()},201)['id']
 call(a,'/api/profile',dict(name='云端验收',avatar=photo,theme='dark',language='en'))
 call(a,'/api/posts',dict(kind='力量训练',minutes=30,note='云端自动验收临时记录',photo=photo),201)
 circle=call(b,'/api/circle/today');post=next(p for p in circle['posts'] if p['user_id']==users[0]);assert post['minutes']==30
 assert call(b,'/api/photos/'+photo)
 call(b,f"/api/posts/{post['id']}/like",{})
 call(b,f"/api/posts/{post['id']}/comments",{'text':'临时验收评论'})
 feed=call(a,'/api/posts');assert next(p for p in feed if p['id']==post['id'])['likes']==1
 call(a,'/api/messages',{'text':'临时验收消息'},201);assert any(m['user_id']==users[0] for m in call(b,'/api/messages'))
 date=cloud_app.day();plan=call(a,'/api/plans',dict(day=date,kind='跑步',minutes=20,note='私人计划'))
 assert any(p['id']==plan['id'] for p in call(a,'/api/plans?month='+date[:7]))
 call(b,'/api/plans',dict(id=plan['id'],action='delete'),404)
 call(a,'/api/feedback',{'text':'临时验收反馈'},201);call(a,'/api/admin/users',status=403)
 assert call(a,'/api/me')['days']==1
 assert any(p['id']==users[0] for p in call(a,'/api/rankings')['today'])
 call(a,'/api/auth/password',dict(currentPassword=password,password=password+'new'))
 call(a,'/api/auth/logout',{})
 call(a,'/api/auth/login',dict(username=username,password=password+'new'))
 call(b,'/api/auth/recover',dict(username=username,password=password+'reset',recoveryCode=recovery))
 call(a,'/api/me',status=401)
 call(a,'/api/auth/login',dict(username=username,password=password+'reset'))
 call(a,'/api/auth/logout-all',{});call(a,'/api/me',status=401)
 print('PASS: cloud registration, cookie login, profile, photo, check-in, circle, likes/comments, chat, private plans, rankings, feedback, password recovery and session revocation.')
finally:
 for uid in users:
  own_posts=cloud_app.rows('posts',user_id='eq.'+uid,select='id')
  for p in own_posts:
   cloud_app.delete('likes',post_id='eq.'+str(p['id']));cloud_app.delete('comments',post_id='eq.'+str(p['id']))
  for table in ['likes','comments','messages','plans','feedback','sessions','posts','photos']:
   cloud_app.delete(table,user_id='eq.'+uid)
  cloud_app.delete('audit',actor_id='eq.'+uid);cloud_app.delete('users',id='eq.'+uid)
 print('Disposable cloud test accounts and their content removed.')
