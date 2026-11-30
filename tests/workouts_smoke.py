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
 suffix=secrets.token_hex(5);a,b,c=client(),client(),client();password=secrets.token_urlsafe(18)
 def reg(cl,label):
  u=call(cl,'/auth/register',dict(username='work_'+suffix+label,password=password,name='动态验收'+label),201)['user'];users.append(u['id']);return u
 ua,ub,uc=[reg(cl,label) for cl,label in [(a,'a'),(b,'b'),(c,'c')]]
 def group(cl,label):
  g=call(cl,'/circles/create',dict(name='动态验收'+suffix+label,description='',discoverable=True),201)['circle_id'];groups.append(g);return g
 g,h,k=group(a,'甲'),group(a,'乙'),group(c,'外圈')
 for x in [g,h]:call(b,'/circles/join',{'circleId':x})
 image=base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode()
 def photo():return call(a,'/photos',{'data':image},201)['id']
 shared_photo,private_photo=photo(),photo()
 def publish(scope,ids,ph,minutes=20,status=201):return call(a,'/posts',dict(scopeMode=scope,circleIds=ids,photo=ph,kind='多圈训练',minutes=minutes,note='发布范围验收'),status)
 first=publish('selected',[g,h,g],shared_photo)['postId']
 assert len(call(a,'/workouts')['posts'])==1 and call(a,'/me')['checkins']==1 and call(a,'/me')['minutes']==20
 assert call(b,'/posts',circle=g)[0]['id']==first==call(b,'/posts',circle=h)[0]['id']
 assert call(c,'/posts',circle=k)==[]
 private=publish('private',[],private_photo,30)['postId'];assert len(call(a,'/workouts')['posts'])==2
 assert call(a,'/me')['checkins']==2 and call(a,'/me')['minutes']==50
 assert len(call(b,'/posts',circle=g))==1 and call(b,'/workouts')['posts']==[]
 call(b,'/workouts/'+str(first),{'action':'delete'},404)
 call(b,'/posts/'+str(first)+'/comments',{'text':'互动验收'},circle=g);call(b,'/posts/'+str(first)+'/like',{},circle=g)
 admin=call(a,'/circles/'+g+'/manage');assert admin['likes'] and admin['comments'] and len(admin['posts'])==1
 call(b,'/circles/'+g+'/manage',status=403)
 call(a,'/workouts/'+str(first),{'action':'hide'})
 assert call(b,'/posts',circle=g)==[] and call(b,'/posts',circle=h)==[]
 assert call(b,'/people/'+ua['id'])['posts']==[] and call(a,'/me')['minutes']==50
 assert next(p for p in call(a,'/workouts')['posts'] if p['id']==first)['owner_hidden']
 call(b,'/posts/'+str(first)+'/like',{},404,g)
 assert call(a,'/inbox')['notifications']==[]
 try:
  b.open(BASE+'/api/photos/'+shared_photo,timeout=30);raise AssertionError('hidden photo leaked')
 except urllib.error.HTTPError as e:assert e.code==403
 call(a,'/workouts/'+str(private),{'action':'delete'})
 assert call(a,'/me')['checkins']==1 and call(a,'/me')['minutes']==20
 assert call(a,'/workouts?trash=1')['posts'][0]['id']==private
 call(a,'/workouts/'+str(private),{'action':'restore'});assert call(a,'/me')['minutes']==50
 call(a,'/workouts/'+str(first),{'action':'delete'});assert call(a,'/me')['minutes']==30
 call(a,'/workouts/'+str(first),{'action':'restore'});assert call(b,'/posts',circle=g)==[]
 call(a,'/workouts/'+str(first),{'action':'show'});assert call(b,'/posts',circle=g)[0]['id']==first
 before=call(a,'/me')['checkins'];publish('selected',[g,k],shared_photo,status=403);assert call(a,'/me')['checkins']==before
 store.patch('circles',{'status':'frozen'},id='eq.'+h)
 publish('selected',[g,h],shared_photo,status=409);assert call(a,'/me')['checkins']==before
 all_result=publish('all',[],shared_photo);assert set(all_result['circleIds'])=={g}
 store.patch('circles',{'status':'active'},id='eq.'+h)
 assert call(a,'/me')['checkins']==before+1
 # Restoring an author-hidden post never overrides a moderator's hidden circle link.
 call(a,'/circles/'+g+'/moderate',{'kind':'posts','id':first,'hidden':True})
 call(a,'/workouts/'+str(first),{'action':'hide'});call(a,'/workouts/'+str(first),{'action':'show'})
 assert not any(p['id']==first for p in call(b,'/posts',circle=g)) and any(p['id']==first for p in call(b,'/posts',circle=h))
 print('PASS: multi-circle atomic publish; private/all/selected scopes; deduplicated statistics; own timeline; reversible hide/delete; photo/profile/inbox permissions; moderation retained.')
finally:
 for group in groups:
  for table in ['likes','comments','messages','post_circles','memberships']:store.delete(table,circle_id='eq.'+group)
  store.delete('circles',id='eq.'+group)
 for uid in users:
  for table in ['direct_messages','friend_requests']:store.delete(table,**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'})
  store.delete('friendships',**{'or':f'(user_low.eq.{uid},user_high.eq.{uid})'})
  for table in ['memberships','likes','comments','messages','plans','feedback','sessions','posts','photos']:store.delete(table,user_id='eq.'+uid)
  store.delete('audit',actor_id='eq.'+uid);store.delete('users',id='eq.'+uid)
