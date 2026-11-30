"""Explicit integration test for multi-circle isolation against disposable data."""
import os,sys,json,secrets,base64,urllib.request,urllib.error,http.cookiejar
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import cloud_app as store
BASE=os.environ.get('FIT_SMOKE_URL','http://127.0.0.1:8790')
users=[];groups=[]
def client():return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(c,path,body=None,status=200,circle=None):
 headers={'Content-Type':'application/json','X-Fit-Client':'web','Origin':BASE}
 if circle:headers['X-Fit-Circle']=circle
 req=urllib.request.Request(BASE+'/api'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
 try:
  with c.open(req,timeout=40) as r:actual=r.status;raw=r.read();mime=r.headers.get('Content-Type','')
 except urllib.error.HTTPError as r:actual=r.code;raw=r.read();mime=r.headers.get('Content-Type','')
 value=json.loads(raw) if mime.startswith('application/json') else raw
 assert actual==status,(path,actual,value)
 return value
try:
 suffix=secrets.token_hex(4);password=secrets.token_urlsafe(20);a,b,c,d=[client() for _ in range(4)]
 def register(client,letter,invite=''):
  name='cg_'+suffix+letter
  result=call(client,'/auth/register',dict(username=name,password=password,name='圈子验收'+letter,invite=invite,role='admin'),201)
  users.append(result['user']['id']);assert result['user']['role']=='user';return result['user']
 ua=register(a,'a');ub=register(b,'b');uc=register(c,'c')
 assert call(a,'/circles')['circles']==[]
 assert call(a,'/posts')==[] and call(a,'/messages')==[]
 call(a,'/messages',{'text':'无圈子不得群聊'},400)
 group_a=call(a,'/circles/create',dict(name='验收私密'+suffix,description='测试圈',discoverable=False),201)['circle_id'];groups.append(group_a)
 group_b=call(b,'/circles/create',dict(name='验收公开'+suffix,description='',discoverable=True),201)['circle_id'];groups.append(group_b)
 code_a=call(a,'/circles/'+group_a)['invite_code'];ud=register(d,'d',code_a)
 assert any(x['id']==group_a for x in call(d,'/circles')['circles'])
 call(c,'/auth/register',dict(username='bad_'+suffix,password=password,name='无效邀请',invite='not_a_real_code'),400)
 assert not store.one('users',username='eq.bad_'+suffix,select='id')
 call(c,'/circles/join',{'circleId':group_a},403)
 assert all(x['id']!=group_a for x in call(c,'/circles/search?q='+suffix)['circles'])
 assert any(x['id']==group_b for x in call(c,'/circles/search?q='+suffix)['circles'])
 call(b,'/messages',{'text':'加入前的消息'},201,group_b)
 call(c,'/circles/join',{'circleId':group_b});assert call(c,'/messages',circle=group_b)==[]
 call(b,'/messages',{'text':'加入后的消息'},201,group_b)
 assert [x['text'] for x in call(c,'/messages',circle=group_b)]==['加入后的消息']
 members=call(c,'/circles/'+group_b+'/members')['members'];assert {x['id'] for x in members}=={ub['id'],uc['id']}
 code_new=call(a,'/circles/'+group_a+'/invite',{})['invite_code'];assert code_new!=code_a
 call(c,'/circles/join',{'invite':code_a},404);call(c,'/circles/join',{'invite':code_new})
 call(c,'/circles/'+group_a+'/invite',{},403)
 image=base64.b64encode((Path(__file__).parent/'fixtures/avatar.png').read_bytes()).decode()
 photo=call(a,'/photos',{'data':image},201)['id']
 call(a,'/posts',dict(kind='力量训练',minutes=30,note='先私有后分享',photo=photo),201)
 call(c,'/photos/'+photo,status=403,circle=group_a)
 assert call(c,'/posts',circle=group_a)==[]
 call(a,'/circles/share',{},circle=group_a);post=call(c,'/posts',circle=group_a)[0]
 call(c,'/photos/'+photo,circle=group_a)
 call(b,'/posts',status=403,circle=group_a)
 call(c,'/posts/'+str(post['id'])+'/comments',{'text':'不能串圈'},404,group_b)
 call(c,'/posts/'+str(post['id'])+'/like',{},404,group_b)
 call(c,'/posts/'+str(post['id'])+'/comments',{'text':'本圈回应'},200,group_a)
 call(c,'/posts/'+str(post['id'])+'/like',{},200,group_a)
 call(a,'/circles/join',{'circleId':group_b});call(a,'/circles/share',{},circle=group_b)
 viewed=call(b,'/posts',circle=group_b)[0];assert viewed['comments']==[] and viewed['likes']==0
 me=call(a,'/me');assert me['days']==1 and me['minutes']==30
 board=call(c,'/rankings',circle=group_a);assert next(r for r in board['today'] if r['id']==ua['id'])['minutes']==30
 call(a,'/circles/'+group_a+'/member',{'userId':uc['id'],'status':'removed'})
 call(c,'/messages',status=403,circle=group_a);call(c,'/circles/join',{'invite':code_new},403)
 call(a,'/messages',{'text':'移除期间不可追看'},201,group_a)
 call(a,'/circles/'+group_a+'/member',{'userId':uc['id'],'status':'active'});assert call(c,'/messages',circle=group_a)==[]
 call(a,'/circles/'+group_a+'/member',{'userId':ua['id'],'status':'removed'},400)
 call(c,'/admin/users',status=403)
 store.patch('users',{'role':'admin'},id='eq.'+ud['id'])
 assert call(d,'/admin/circles')['circles']
 assert all('password_hash' not in u and 'recovery_hash' not in u for u in call(d,'/admin/users'))
 admin_circle='/admin/circles/'+group_a
 call(c,admin_circle+'/manage',status=403)
 assert call(d,admin_circle+'/manage')['circle']['id']==group_a
 assert call(d,admin_circle+'/photos/'+photo).startswith(b'\x89PNG')
 call(d,'/photos/'+photo,status=403)
 call(d,'/posts',status=403,circle=group_a)
 call(d,'/messages',{'text':'管理员不能发言'},403,group_a)
 call(d,'/circles/'+group_a+'/status',{'status':'frozen','currentPassword':password},403)
 call(d,admin_circle+'/status',{'status':'frozen','currentPassword':password})
 call(a,'/messages',{'text':'冻结不能发言'},409,group_a)
 call(c,'/posts',circle=group_a)
 call(a,'/circles/'+group_a+'/status',{'status':'active','currentPassword':password},403)
 call(d,admin_circle+'/status',{'status':'active','currentPassword':password})
 call(a,'/circles/'+group_a+'/moderate',{'kind':'posts','id':post['id'],'hidden':True})
 assert call(c,'/posts',circle=group_a)==[];assert call(b,'/posts',circle=group_b)
 call(a,'/circles/share',{},403,group_a)
 call(a,'/circles/'+group_a+'/moderate',{'kind':'posts','id':post['id'],'hidden':False})
 assert call(c,'/posts',circle=group_a)
 print('PASS: optional invite registration; multiple/private circles; join/rotate/search; check-in/photo/comment/like isolation; membership removal; chat join boundary; owner/admin moderation; freeze/restore; personal totals preserved.')
finally:
 for group in groups:
  for table in ['likes','comments','messages','post_circles','memberships']:store.delete(table,circle_id='eq.'+group)
  store.delete('circles',id='eq.'+group)
 for uid in users:
  for table in ['memberships','likes','comments','messages','plans','feedback','sessions','posts','photos']:store.delete(table,user_id='eq.'+uid)
  store.delete('audit',actor_id='eq.'+uid);store.delete('users',id='eq.'+uid)
 print('Disposable circle test accounts and content removed.')
