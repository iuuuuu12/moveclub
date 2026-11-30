"""Disposable shared-detail integration: circle privacy, author replies and whole-post deletion."""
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
  u=call(cl,'/auth/register',dict(username='detail_'+suffix+label,password=password,name='详情验收'+label),201)['user'];users.append(u['id']);return u
 ua,ub,uc=[reg(cl,label) for cl,label in [(a,'a'),(b,'b'),(c,'c')]]
 def group(label):
  gid=call(a,'/circles/create',dict(name='详情验收'+suffix+label,description='',discoverable=True),201)['circle_id'];groups.append(gid);return gid
 g,h=group('甲'),group('乙');call(b,'/circles/join',{'circleId':g});call(c,'/circles/join',{'circleId':h})
 image=base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode();photo=call(a,'/photos',{'data':image},201)['id']
 post=call(a,'/posts',dict(scopeMode='selected',circleIds=[g,h],photo=photo,kind='详情训练',minutes=25,note='详情完整信息'),201)['postId']
 bg=call(b,'/posts/'+str(post)+'/comments',{'text':'甲圈评论'},circle=g)['comment'];ch=call(c,'/posts/'+str(post)+'/comments',{'text':'乙圈评论'},circle=h)['comment'];ar=call(a,'/posts/'+str(post)+'/comments',{'text':'作者回复甲','parentId':bg['id']},circle=g)['comment']
 call(b,'/posts/'+str(post)+'/like',{},circle=g);call(c,'/posts/'+str(post)+'/like',{},circle=h)
 detail=call(a,'/workouts/'+str(post));assert len(detail['comments'])==3 and len(detail['likes'])==2 and len(detail['circles'])==2 and detail['post']['note']=='详情完整信息'
 db=call(b,'/workouts/'+str(post),circle=g);dc=call(c,'/workouts/'+str(post),circle=h)
 assert not db['isOwner'] and db['viewCircle']==g and len(db['comments'])==2 and len(db['likes'])==1
 assert dc['viewCircle']==h and len(dc['comments'])==1 and len(dc['likes'])==1
 call(b,'/workouts/'+str(post),status=404,circle=h)
 call(client(),'/workouts/'+str(post),status=401)
 # Joining both circles still exposes only the entry circle's reactions.
 call(c,'/circles/join',{'circleId':g})
 assert len(call(c,'/workouts/'+str(post),circle=g)['comments'])==2
 assert len(call(c,'/workouts/'+str(post),circle=h)['comments'])==1
 call(c,'/workouts/'+str(post)+'/interact',{'kind':'comment','text':'不能跨圈回复','parentId':ch['id']},404,g)
 # The author can answer a comment from h while the header still points at g.
 answer=call(a,'/workouts/'+str(post)+'/interact',{'kind':'comment','text':'作者回复乙','parentId':ch['id']},circle=g)['comment']
 assert answer['circle_id']==h
 assert not any(x['id']==answer['id'] for x in call(b,'/workouts/'+str(post),circle=g)['comments'])
 assert any(x['id']==answer['id'] for x in call(c,'/workouts/'+str(post),circle=h)['comments'])
 call(a,'/comments/'+str(answer['id'])+'/withdraw',{})
 call(c,'/workouts/'+str(post),{'action':'delete'},404)

 call(c,'/comments/'+str(bg['id'])+'/withdraw',{},404);call(b,'/comments/'+str(ar['id'])+'/withdraw',{},404)
 call(b,'/comments/'+str(bg['id'])+'/withdraw',{});call(b,'/comments/'+str(bg['id'])+'/withdraw',{})
 detail=call(a,'/workouts/'+str(post));assert len(detail['comments'])==2 and not any(x['id']==bg['id'] for x in detail['comments'])
 assert next(x for x in detail['comments'] if x['id']==ar['id'])['replyTo']=='已撤销或不可见的评论'
 assert not any(x['comment_id']==bg['id'] for x in call(a,'/inbox')['notifications'])
 comments=call(a,'/posts',circle=g)[0]['comments'];assert len(comments)==1 and comments[0]['id']==ar['id']
 call(a,'/posts/'+str(post)+'/comments',{'text':'撤销后不可继续回复','parentId':bg['id']},404,g)
 call(a,'/circles/'+g+'/moderate',{'kind':'comments','id':bg['id'],'hidden':False})
 assert not any(x['id']==bg['id'] for x in call(a,'/circles/'+g+'/manage')['comments'])
 store.patch('memberships',{'status':'removed'},circle_id='eq.'+h,user_id='eq.'+ua['id'])
 detail=call(a,'/workouts/'+str(post));assert all(x['circle_id']==g for x in detail['comments']+detail['likes']);assert not next(x for x in detail['circles'] if x['id']==h)['canRead']
 store.patch('memberships',{'status':'active'},circle_id='eq.'+h,user_id='eq.'+ua['id'])
 call(a,'/comments/'+str(ar['id'])+'/withdraw',{});assert len(call(a,'/workouts/'+str(post))['comments'])==1
 private=call(a,'/posts',dict(scopeMode='private',circleIds=[],photo=photo,kind='私人训练',minutes=10,note='私人详情'),201)['postId']
 detail=call(a,'/workouts/'+str(private));assert detail['circles']==[] and detail['comments']==[] and detail['likes']==[]
 call(b,'/workouts/'+str(private),status=404)
 call(a,'/workouts/'+str(post),{'action':'hide'});assert call(a,'/workouts/'+str(post))['comments']
 call(b,'/workouts/'+str(post),status=404,circle=g)
 call(a,'/workouts/'+str(post)+'/interact',{'kind':'comment','text':'隐藏后不可评论'},409,g)
 call(a,'/workouts/'+str(post),{'action':'show'})
 store.patch('circles',{'status':'frozen'},id='eq.'+h)
 assert call(c,'/workouts/'+str(post),circle=h)['interactionCircle'] is None
 call(c,'/workouts/'+str(post)+'/interact',{'kind':'like'},409,h)
 store.patch('circles',{'status':'active'},id='eq.'+h)
 store.patch('post_circles',{'hidden':True},circle_id='eq.'+h,post_id='eq.'+str(post))
 call(c,'/workouts/'+str(post),status=404,circle=h)
 store.patch('post_circles',{'hidden':False},circle_id='eq.'+h,post_id='eq.'+str(post))
 call(a,'/workouts/'+str(post),{'action':'delete'});assert call(a,'/workouts/'+str(post))['post']['deleted_at']
 assert call(a,'/me')['minutes']==10
 call(b,'/workouts/'+str(post),status=404,circle=g);call(c,'/workouts/'+str(post),status=404,circle=h)
 assert not any(p['id']==post for p in call(b,'/posts',circle=g))
 assert not any(p['id']==post for p in call(c,'/posts',circle=h))
 call(a,'/workouts/'+str(post),{'action':'restore'})
 assert call(b,'/workouts/'+str(post),circle=g)['post']['id']==post
 assert call(c,'/workouts/'+str(post),circle=h)['post']['id']==post
 store.patch('memberships',{'status':'removed'},circle_id='eq.'+g,user_id='eq.'+ub['id'])
 call(b,'/workouts/'+str(post),status=404,circle=g)
 call(b,'/workouts/'+str(post)+'/interact',{'kind':'comment','text':'移除后不可评论'},404,g)
 print('PASS: shared workout details; single-circle reader privacy including multi-circle members; author aggregation and automatically scoped replies; hidden/private/frozen/removed boundaries; author-only whole-post deletion and restore; comment withdrawal.')
finally:
 for group in groups:
  for table in ['likes','comments','messages','post_circles','memberships']:store.delete(table,circle_id='eq.'+group)
  store.delete('circles',id='eq.'+group)
 for uid in users:
  for table in ['direct_messages','friend_requests']:store.delete(table,**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'})
  store.delete('friendships',**{'or':f'(user_low.eq.{uid},user_high.eq.{uid})'})
  for table in ['memberships','likes','comments','messages','plans','feedback','sessions','posts','photos']:store.delete(table,user_id='eq.'+uid)
  store.delete('audit',actor_id='eq.'+uid);store.delete('users',id='eq.'+uid)
