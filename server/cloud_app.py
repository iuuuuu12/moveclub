"""Shared PostgreSQL business backend, using CloudBase or self-hosted PostgREST."""
import os,json,secrets,base64,re,time,hashlib
from http.server import BaseHTTPRequestHandler
from urllib.request import Request,urlopen
from urllib.parse import urlencode,urlparse,parse_qs
from urllib.error import HTTPError
from pathlib import Path
from datetime import datetime,timedelta,timezone
import auth
import meals
import wechat_login
import cloud_circles as circles
import cloud_social as social
import cloud_experience as experience
import cloud_workouts as workouts
ROOT=Path(__file__).resolve().parents[1]
TZ=timezone(timedelta(hours=8))
KINDS=['力量训练','跑步','骑行','瑜伽','其他运动']
TABLE_PREFIX=os.environ.get('FIT_TABLE_PREFIX','fitness_')
if TABLE_PREFIX not in ('fitness_','moveclub_live_'):raise RuntimeError('Invalid business table namespace')
PUBLIC=['id','name','username','avatar','theme','language','role','status']
class Failure(Exception):
 def __init__(self,status,message):self.status=status;self.message=message

def api(resource,method='GET',body=None,filters=None):
 if os.environ.get('FIT_BACKEND')=='postgrest':
  base=os.environ['FIT_POSTGREST_URL'].rstrip('/');key=os.environ['FIT_POSTGREST_TOKEN']
  if not base.startswith(('http://','https://')):raise RuntimeError('invalid database endpoint')
  url=base+'/'+resource
 else:
  env=os.environ['FIT_CLOUDBASE_ENV'];key=os.environ['CLOUDBASE_APIKEY']
  if not re.fullmatch(r'[a-z0-9-]+',env):raise RuntimeError('invalid environment')
  url=f'https://{env}.api.tcloudbasegateway.com/v1/rdb/rest/'+resource
 if filters:url+='?'+urlencode(filters)
 headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Prefer':'return=representation'}
 request=Request(url,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,headers=headers,method=method)
 try:
  with urlopen(request,timeout=20) as response:
   raw=response.read();return json.loads(raw) if raw else None
 except HTTPError as error:
  # Do not expose database errors, URLs, or credentials to clients.
  raw=error.read()
  try:code=json.loads(raw).get('code','')
  except Exception:code=''
  if code=='23505':raise Failure(409,'该记录已存在，请检查用户名或今日打卡')
  if code in ['23503','23514','22P02']:raise Failure(400,'输入或关联记录无效')
  raise RuntimeError('cloud database request failed') from None

def rows(table,**filters):
 limit=int(filters.pop('limit',1000));offset=int(filters.pop('offset',0));result=[]
 while len(result)<limit:
  size=min(500,limit-len(result));batch=api(TABLE_PREFIX+table,filters=dict(filters,limit=size,offset=offset+len(result))) or []
  result.extend(batch)
  if len(batch)<size:break
 return result
def one(table,**filters):return next(iter(rows(table,limit=1,**filters)),None)
def insert(table,body):return api(TABLE_PREFIX+table,'POST',body)
def patch(table,body,**filters):return api(TABLE_PREFIX+table,'PATCH',body,filters) or []
def delete(table,**filters):return api(TABLE_PREFIX+table,'DELETE',filters=filters)
def rpc(name,body):return api('rpc/'+TABLE_PREFIX+name,'POST',body)
def public(user):return {key:user[key] for key in PUBLIC}
def clean(value,limit):
 if not isinstance(value,str) or not 1<=len(value.strip())<=limit:raise Failure(400,'内容为空或超过长度限制')
 return value.strip()
def day():return datetime.now(TZ).date().isoformat()
def validate_plan(body):
 date=clean(body.get('day'),10)
 if datetime.strptime(date,'%Y-%m-%d').strftime('%Y-%m-%d')!=date:raise ValueError()
 if not isinstance(body.get('kind'),str) or not 1<=len(body['kind'].strip())<=32 or type(body.get('minutes'))!=int or not 1<=body['minutes']<=600:raise ValueError()
 note=body.get('note','');done=body.get('done',0)
 if not isinstance(note,str) or len(note)>300 or type(done)!=int or done not in [0,1]:raise ValueError()
 return dict(day=date,kind=body['kind'].strip(),minutes=body['minutes'],note=note,done=done)
def limited(action,key,limit,window):
 if rpc('rate_limit',dict(p_bucket=auth.digest(action+':'+str(key)),p_limit=limit,p_window=window)):
  raise Failure(429,'操作过于频繁，请稍后再试')
def current(headers):
 token,_=auth.session_token(headers)
 if not token:return None
 session=one('sessions',token_hash='eq.'+auth.digest(token),expires='gt.'+str(int(time.time())))
 return one('users',id='eq.'+session['user_id'],status='eq.active') if session else None
def audit(uid,action,target=''):
 insert('audit',dict(actor_id=uid,action=action,target_id=target,created=int(time.time())))
def credentials(body,user,create=False):
 token=secrets.token_urlsafe(32);client='mini' if body.get('client')=='mini' else 'web'
 return token,dict(id=user['id'],token_hash=auth.digest(token),client=client)
def binding_required(user):
 if user['role']=='admin' or os.environ.get('FIT_REQUIRE_WECHAT')!='1':return False
 appid=wechat_login.configuration()[0]
 return not (appid and one('wechat_identities',appid='eq.'+appid,user_id='eq.'+user['id'],select='user_id'))

def issued(body,user,token):
 ttl=auth.TTL if body.get('client')=='mini' else auth.WEB_TTL
 if body.get('client')!='mini':
  patch('sessions',{'expires':int(time.time())+ttl},token_hash='eq.'+auth.digest(token),client='eq.web',expires='gt.'+str(int(time.time())))
 payload=dict(user=public(user),expiresAt=int(time.time())+ttl)
 if binding_required(user):payload['wechatRequired']=True
 if body.get('client')=='mini':payload['token']=token;extra=[]
 else:extra=[('Set-Cookie',auth.cookie(token))]
 return payload,extra
def account_action(action,params):
 result=rpc('account_action',dict(p_action=action,p=params))
 if not result or result.get('error'):raise Failure(409,'账号已更新或验证无效，请重新登录')
def get_posts(circle_id,today=False):return circles.posts(circle_id,today)

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def handle_request(self,method):
  path=urlparse(self.path).path
  try:
   if not path.startswith('/api/'):
    files={'/meals.js':'meals.js','/meals.css':'meals.css','/auth-validation.js':'auth-validation.js','/':'index.html','/admin':'admin.html','/admin/':'admin.html','/admin.css':'admin.css','/admin.js':'admin.js','/style.css':'style.css','/app.js':'app.js','/account.js':'account.js','/moments.js':'moments.js','/messenger.js':'messenger.js','/experience.js':'experience.js','/community.js':'community.js','/circles.js':'circles.js','/upgrade.js':'upgrade.js','/workouts.js':'workouts.js','/details.js':'details.js','/guest.js':'guest.js'}
    if re.fullmatch(r'/assets/(?:icons|rewards)/[a-z0-9-]+\.svg',path):
     f=ROOT/'web'/path.lstrip('/')
     return self.send(200,f.read_bytes(),'image/svg+xml') if f.is_file() else self.send(404,{'error':'图标不存在'})
    if path not in files:raise Failure(404,'页面不存在')
    f=ROOT/'web'/files[path]
    raw=f.read_bytes()
    if path=='/' and os.environ.get('FIT_LOCAL_DEV')=='1':raw=raw.replace(b'<body>',b'<body><aside class="local-environment">'+ '本地开发 · 数据副本'.encode()+b'</aside>')
    return self.send(200,raw,{'html':'text/html; charset=utf-8','css':'text/css','js':'text/javascript'}[f.suffix[1:]])
   if path=='/api/health':
    rows('users',select='id',limit=1)
    return self.send(200,{'ok':True,'backend':os.environ.get('FIT_BACKEND','cloudbase'),'version':'1.1.0'})
   if os.environ.get('FIT_BOOTSTRAP_PENDING')=='1':
    if path=='/api/auth/options' and method=='GET':return self.send(200,{'wechat':False,'phone':False,'setupPending':True})
    raise Failure(503,'正式环境正在初始化，暂不开放登录或注册')
   body={}
   if method=='POST':
    size=int(self.headers.get('Content-Length','0'))
    if not 0<=size<=8*1024*1024:raise Failure(413,'请求或图片过大')
    body=json.loads(self.rfile.read(size) or '{}')
    if not isinstance(body,dict):raise ValueError()
    expected=os.environ.get('FIT_ORIGIN') or 'https://'+self.headers.get('Host','')
    if self.headers.get('Origin') and self.headers.get('Origin')!=expected:raise Failure(403,'请求来源无效')
    _,source=auth.session_token(self.headers)
    if source=='cookie' and self.headers.get('X-Fit-Client')!='web':raise Failure(403,'请求来源无效')
   if method=='POST' and path.startswith('/api/auth/'):
    action=path.rsplit('/',1)[-1]
    if action=='admin-login':action='login'
    limited(action+':ip',self.client_address[0],100 if action=='login' else 20,900)
    if isinstance(body.get('username'),str):limited(action+':account',body['username'].lower(),15 if action=='login' else 6,900)
   if path=='/api/auth/options' and method=='GET':
    return self.send(200,{'wechat':wechat_login.configuration()[2],'phone':False})
   if path in ['/api/auth/wechat','/api/auth/wechat/bind'] and method=='POST':
    if body.get('client')!='mini':raise Failure(400,'请从微信小程序登录')
    binding=path.endswith('/bind');existing_only=body.get('existingOnly') is True
    existing=current(self.headers) if binding or existing_only else None
    if existing and existing['role']=='admin':raise Failure(403,'请在网页管理后台登录')
    if existing_only and not existing:raise Failure(401,'请先登录原账号再验证微信')
    if binding and not existing:raise Failure(401,'请先登录原账号再绑定微信')
    try:appid,openid=wechat_login.exchange(body.get('code'))
    except wechat_login.WechatError as e:raise Failure(e.status,e.message) from None
    limited('wechat:identity',appid+':'+openid,30,900)
    identity=one('wechat_identities',appid='eq.'+appid,openid='eq.'+openid,select='user_id') if not binding or existing_only else None
    if existing_only and (not identity or identity['user_id']!=existing['id']):
     raise Failure(409,'当前微信与这个运动账号不匹配，请核对微信身份')
    if not binding and identity and one('users',id='eq.'+identity['user_id'],role='eq.admin',select='id'):
     raise Failure(403,'请在网页管理后台登录')
    token=secrets.token_urlsafe(32)
    params=dict(appid=appid,openid=openid,code_hash=auth.digest(appid+':'+body['code']),token_hash=auth.digest(token))
    if binding:
     old_token,_=auth.session_token(self.headers)
     params.update(bind_user=existing['id'],existing_token_hash=auth.digest(old_token))
    else:
     params.update(id=secrets.token_hex(12),username='wx_'+secrets.token_hex(12),password_hash=auth.hash_password(secrets.token_urlsafe(48)),recovery_hash=auth.digest(secrets.token_urlsafe(48)))
    result=rpc('wechat_login',{'p':params})
    if result.get('error'):raise Failure(result.get('status',409),result['error'])
    if binding:return self.send(200,{'ok':True,'wechatBound':True})
    user=one('users',id='eq.'+result['user_id'])
    if user['role']=='admin':
     delete('sessions',token_hash='eq.'+auth.digest(token))
     raise Failure(403,'请在网页管理后台登录')
    payload,extra=issued({'client':'mini'},user,token)
    return self.send(200,payload,extra=extra)
   if path=='/api/auth/register' and method=='POST':
    invite=body.get('invite','')
    if not isinstance(invite,str) or len(invite)>64:raise Failure(400,'圈子邀请码无效')
    name=auth.nickname(body.get('name'));username=auth.username(body.get('username'));password=auth.valid_password(body.get('password'),username)
    if one('users',username='eq.'+username):raise Failure(409,'该用户名暂不可用，请更换')
    uid=secrets.token_hex(12);recovery=secrets.token_urlsafe(24)
    user=dict(id=uid,name=name,username=username,avatar='',theme='light',language='zh',role='user',status='active')
    token,params=credentials(body,user)
    params.update(name=name,username=username,password_hash=auth.hash_password(password),recovery_hash=auth.digest(recovery))
    params['circle_invite']=invite.strip().lower()
    result=rpc('register_circle',{'p':params})
    if result.get('error'):raise Failure(result.get('status',400),result['error'])
    payload,extra=issued(body,user,token);payload['recoveryCode']=recovery
    return self.send(201,payload,extra=extra)
   if path in ['/api/auth/login','/api/auth/admin-login'] and method=='POST':
    admin_login=path.endswith('/admin-login')
    try:username=auth.username(body.get('username'))
    except auth.ValidationError:raise Failure(401,'账号密码错误')
    user=one('users',username='eq.'+username)
    good=auth.verify_password(body.get('password'),user['password_hash'] if user else auth.DUMMY)
    if not user or not good or user['status']!='active' or (admin_login and user['role']!='admin'):
     raise Failure(401,'账号密码错误')
    if user['role']=='admin' and body.get('client')=='mini':raise Failure(403,'请在网页管理后台登录')
    token,params=credentials(body,user);params['expected_hash']=user['password_hash'];account_action('login',params)
    payload,extra=issued(body,user,token);return self.send(200,payload,extra=extra)
   if path=='/api/auth/recover' and method=='POST':
    username=auth.username(body.get('username'));password=auth.valid_password(body.get('password'),username);code=clean(body.get('recoveryCode'),100)
    user=one('users',username='eq.'+username)
    if not user or user['status']!='active' or not secrets.compare_digest(user['recovery_hash'],auth.digest(code)):raise Failure(400,'账号或恢复码无效')
    recovery=secrets.token_urlsafe(24)
    account_action('recover',dict(id=user['id'],expected_hash=auth.digest(code),password_hash=auth.hash_password(password),recovery_hash=auth.digest(recovery)))
    return self.send(200,{'ok':True,'recoveryCode':recovery},extra=[('Set-Cookie',auth.cookie('',True))])
   if path=='/api/auth/logout' and method=='POST':
    token,_=auth.session_token(self.headers);delete('sessions',token_hash='eq.'+auth.digest(token))
    return self.send(200,{'ok':True},extra=[('Set-Cookie',auth.cookie('',True))])
   user=current(self.headers)
   if not user:raise Failure(401,'请先登录')
   uid=user['id']
   if path.startswith('/api/admin/'):
    if user['role']!='admin':raise Failure(403,'无管理员权限')
   elif user['role']=='admin':
    if auth.session_token(self.headers)[1]=='bearer' or body.get('client')=='mini':
     raise Failure(401,'请在网页管理后台登录')
    if path not in auth.ADMIN_ACCOUNT_PATHS:raise Failure(403,'请在管理后台操作')
   if binding_required(user) and not (path.startswith('/api/auth/') or path in ['/api/me','/api/profile','/api/feedback']):
    raise Failure(403,'请先在小程序个人设置中绑定微信，再使用运动和社交功能')
   if path.startswith('/api/meals'):
    import sys
    return self.send(*meals.route(uid,self.path,method,body,cloud=sys.modules[__name__]))
   workout_result=workouts.route(user,self.path,method,body,self.headers)
   if workout_result:return self.send(*workout_result)
   experience_result=experience.route(user,self.path,method,body,self.headers)
   if experience_result:return self.send(*experience_result)
   social_result=social.route(user,self.path,method,body,self.headers)
   if social_result:return self.send(*social_result)
   circle_result=circles.route(user,self.path,method,body,self.headers)
   if circle_result:return self.send(*circle_result)
   scoped=path in ['/api/posts','/api/messages','/api/circle/today','/api/rankings'] or bool(re.fullmatch(r'/api/posts/\d+/(like|comments)',path))
   active_circle=circles.selected(user,self.headers) if scoped else None
   if path=='/api/auth/wechat/status' and method=='GET':
    appid=wechat_login.configuration()[0]
    bound=bool(appid and one('wechat_identities',appid='eq.'+appid,user_id='eq.'+uid,select='user_id'))
    return self.send(200,{'bound':bound})
   if path=='/api/auth/session':
    extra=[];token,source=auth.session_token(self.headers)
    if source=='cookie':
     stamp=int(time.time())
     renewed=patch('sessions',{'expires':stamp+auth.WEB_TTL},token_hash='eq.'+auth.digest(token),user_id='eq.'+uid,client='eq.web',expires='gt.'+str(stamp))
     if not renewed:raise Failure(401,'请先登录')
     extra=[('Set-Cookie',auth.cookie(token))]
    return self.send(200,{'user':public(user),'wechatRequired':binding_required(user)},extra=extra)
   if path=='/api/auth/logout-all' and method=='POST':
    delete('sessions',user_id='eq.'+uid);audit(uid,'account.logout-all',uid)
    return self.send(200,{'ok':True},extra=[('Set-Cookie',auth.cookie('',True))])
   if path in ['/api/auth/password','/api/auth/recovery/rotate'] and method=='POST':
    if not auth.verify_password(body.get('currentPassword'),user['password_hash']):raise Failure(400,'当前密码不正确')
    if path.endswith('/password'):
     password=auth.valid_password(body.get('password'),user['username']);token,params=credentials(body,user)
     params.update(expected_hash=user['password_hash'],password_hash=auth.hash_password(password));account_action('password',params)
     payload,extra=issued(body,user,token);return self.send(200,payload,extra=extra)
    recovery=secrets.token_urlsafe(24)
    account_action('rotate',dict(id=uid,expected_hash=user['password_hash'],recovery_hash=auth.digest(recovery)))
    return self.send(200,{'recoveryCode':recovery})
   if path=='/api/auth/bind':raise Failure(409,'当前账号已完成注册')
   if path=='/api/profile' and method=='POST':
    values={k:body.get(k,user[k]) for k in ['name','avatar','theme','language']};values['name']=clean(values['name'],16)
    if values['theme'] not in ['light','dark'] or values['language'] not in ['zh','en']:raise ValueError()
    if values['avatar'] and not one('photos',id='eq.'+values['avatar'],user_id='eq.'+uid,select='id'):raise Failure(400,'头像无效')
    patch('users',values,id='eq.'+uid);return self.send(200,dict(id=uid,**values))
   if path=='/api/photos' and method=='POST':
    limited('photo-upload',uid,30,3600)
    raw=base64.b64decode(body.get('data',''),validate=True)
    if not 0<len(raw)<=5*1024*1024:raise Failure(400,'图片需小于 5MB')
    mime='image/jpeg' if raw.startswith(b'\xff\xd8\xff') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else None
    if not mime:raise Failure(400,'请使用 JPG 或 PNG 图片')
    pid=secrets.token_hex(16)
    insert('photos',dict(id=pid,user_id=uid,mime=mime,storage_key='fitness/'+pid,size=len(raw),created=int(time.time()),data=base64.b64encode(raw).decode()))
    return self.send(201,{'id':pid})
   if path.startswith('/api/photos/') and method=='GET':
    photo=one('photos',id='eq.'+path.split('/')[-1])
    if not photo:raise Failure(404,'照片不存在')
    if not circles.can_photo(user,photo,self.headers):raise Failure(403,'无权查看此照片')
    return self.send(200,base64.b64decode(photo['data']),photo['mime'])
   if path=='/api/plans':
    if method=='GET':
     month=parse_qs(urlparse(self.path).query).get('month',[day()[:7]])[0]
     if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise ValueError()
     start=datetime.strptime(month,'%Y-%m');end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
     return self.send(200,rows('plans',select='id,day,kind,minutes,note,done',user_id='eq.'+uid,**{'and':f'(day.gte.{month}-01,day.lt.{end.date().isoformat()})'},order='day,id'))
    ident=body.get('id')
    if ident is not None:
     if type(ident)!=int or not one('plans',id='eq.'+str(ident),user_id='eq.'+uid):raise Failure(404,'计划不存在')
     if body.get('action')=='delete':delete('plans',id='eq.'+str(ident),user_id='eq.'+uid);return self.send(200,{'ok':True})
    values=validate_plan(body)
    if ident is None:ident=insert('plans',dict(user_id=uid,**values))[0]['id']
    else:patch('plans',values,id='eq.'+str(ident),user_id='eq.'+uid)
    return self.send(200,{'ok':True,'id':ident})
   if path=='/api/circle/today':
    posts=get_posts(active_circle['id'],True) if active_circle else []
    personal=one('posts',user_id='eq.'+uid,day='eq.'+day(),deleted_at='is.null',select='id')
    return self.send(200,dict(day=day(),count=len({p['user_id'] for p in posts}),workouts=len(posts),checkedIn=any(p['user_id']==uid for p in posts),personalCheckedIn=bool(personal),posts=posts))
   if path=='/api/posts':
    if method=='POST':
     values=validate_plan(dict(body,day=day(),done=0));photo=body.get('photo')
     if not isinstance(photo,str) or not one('photos',id='eq.'+photo,user_id='eq.'+uid,select='id'):raise Failure(400,'请先上传自己的训练照片')
     values.pop('done');params=dict(photo=photo,**values)
     if active_circle:params['circle_id']=active_circle['id']
     circles.action(user,'post' if active_circle else 'private_post',params)
     return self.send(201,{'ok':True})
    args=parse_qs(urlparse(self.path).query);limit=max(1,min(100,int(args.get('limit',['100'])[0])));before=args.get('before',[None])[0]
    if before is not None and not before.isdigit():raise Failure(400,'分页参数无效')
    posts=circles.posts(active_circle['id'],limit=limit,before=before) if active_circle else [];people={u['id']:u for u in rows('users',select='id,name,username,avatar',limit=1000)}
    if posts:
     ids='in.('+','.join(str(p['id']) for p in posts)+')'
     likes=rows('likes',post_id=ids,circle_id='eq.'+active_circle['id'],limit=10000);comments=rows('comments',post_id=ids,circle_id='eq.'+active_circle['id'],hidden='eq.false',withdrawn_at='is.null',order='id',limit=10000)
     for p in posts:
      p['likes']=sum(l['post_id']==p['id'] for l in likes);p['liked']=any(l['post_id']==p['id'] and l['user_id']==uid for l in likes)
      p['comments']=[dict(c,name=people.get(c['user_id'],{}).get('name','用户'),username=people.get(c['user_id'],{}).get('username',''),avatar=people.get(c['user_id'],{}).get('avatar','')) for c in comments if c['post_id']==p['id']]
      names={c['id']:c['name'] for c in p['comments']}
      for c in p['comments']:c['replyTo']=names.get(c.get('parent_id'),'已撤销或不可见的评论' if c.get('parent_id') else '')
    return self.send(200,posts)
   match=re.fullmatch(r'/api/posts/(\d+)/(like|comments)',path)
   if match and method=='POST':
    ident=int(match[1])
    if not active_circle:raise Failure(400,'请先选择圈子')
    limited('circle-interaction',uid,120,60)
    parent=body.get('parentId')
    if parent is not None and type(parent)!=int:raise Failure(400,'回复对象无效')
    result=circles.action(user,'like' if match[2]=='like' else 'comment',dict(circle_id=active_circle['id'],post_id=ident,**({'text':clean(body.get('text'),200),'parent_id':parent} if match[2]=='comments' else {})))
    if 'comment' in result:result['comment'].update(name=user['name'],username=user['username'],avatar=user['avatar'])
    return self.send(200,result)
   if path=='/api/messages':
    if method=='POST':
     if not active_circle:raise Failure(400,'请先加入或创建圈子')
     limited('messages',uid,60,60);circles.action(user,'message',dict(circle_id=active_circle['id'],text=clean(body.get('text'),500)));return self.send(201,{'ok':True})
    records=rows('messages',circle_id='eq.'+active_circle['id'],id='gt.'+str(active_circle['_message_boundary']),hidden='eq.false',order='id.desc',limit=100) if active_circle else [];people={u['id']:u for u in rows('users',select='id,name,username,avatar',limit=1000)}
    return self.send(200,[dict(r,name=people.get(r['user_id'],{}).get('name','用户'),username=people.get(r['user_id'],{}).get('username',''),avatar=people.get(r['user_id'],{}).get('avatar','')) for r in reversed(records)])
   if path=='/api/me':
    records=rows('posts',select='id,day,minutes,kind,note,created',user_id='eq.'+uid,deleted_at='is.null',order='id.desc',limit=10000);days={r['day'] for r in records}
    cursor=datetime.now(TZ).date() if day() in days else datetime.now(TZ).date()-timedelta(days=1);streak=0
    while cursor.isoformat() in days:streak+=1;cursor-=timedelta(days=1)
    return self.send(200,dict(public(user),days=len(days),checkins=len(records),minutes=sum(r['minutes'] for r in records),streak=streak,today=day() in days,records=records))
   if path=='/api/rankings':
    board=[];records=[];members=[]
    if active_circle:
     linked=rows('post_circles',circle_id='eq.'+active_circle['id'],hidden='eq.false',select='fitness_posts:'+TABLE_PREFIX+'posts!inner(user_id,day,minutes)',**{'fitness_posts.deleted_at':'is.null','fitness_posts.owner_hidden':'eq.false'},limit=100000)
     records=sorted([r['fitness_posts'] for r in linked],key=lambda r:r['day'])
     members=rows('memberships',circle_id='eq.'+active_circle['id'],status='eq.active',select='user_id',limit=200)
    people=rows('users',id='in.('+','.join(m['user_id'] for m in members)+')',select='id,name,avatar',limit=200) if members else []
    for person in people:
     own=[r for r in records if r['user_id']==person['id']];dates={r['day'] for r in own};longest=run=0;previous=None
     for value in sorted(dates):
      date=datetime.fromisoformat(value).date();run=run+1 if previous and date-previous==timedelta(days=1) else 1;longest=max(longest,run);previous=date
     cursor=datetime.now(TZ).date() if day() in dates else datetime.now(TZ).date()-timedelta(days=1);streak=0
     while cursor.isoformat() in dates:streak+=1;cursor-=timedelta(days=1)
     board.append(dict(person,longest=longest,streak=streak,minutes=sum(r['minutes'] for r in own if r['day']==day())))
    return self.send(200,dict(day=day(),streak=sorted([p for p in board if p['longest']],key=lambda p:(-p['longest'],p['id'])),today=sorted([p for p in board if p['minutes']],key=lambda p:(-p['minutes'],p['id']))))
   if path=='/api/feedback' and method=='POST':
    limited('feedback',uid,10,3600);insert('feedback',dict(user_id=uid,text=clean(body.get('text'),1000),created=int(time.time())));return self.send(201,{'ok':True})
   if path.startswith('/api/admin/'):
    if method=='GET':
     if path=='/api/admin/users':return self.send(200,rows('users',select='id,name,username,avatar,role,status,created_at',order='created_at.desc,id',limit=500))
     if path=='/api/admin/audit':return self.send(200,rows('audit',order='id.desc',limit=200))
     if path=='/api/admin/feedback':
      records=rows('feedback',order='id.desc',limit=200);people={p['id']:p['name'] for p in rows('users',select='id,name',limit=1000)}
      return self.send(200,[dict(r,name=people.get(r['user_id'],'用户')) for r in records])
    if method=='POST':
     limited('admin-action',uid,30,900)
     if not auth.verify_password(body.get('currentPassword'),user['password_hash']):raise Failure(400,'当前密码不正确')
     if path=='/api/admin/users/status':
      account_action('admin_status',dict(id=uid,expected_hash=user['password_hash'],target_id=body.get('userId'),status=body.get('status')));return self.send(200,{'ok':True})
     if path=='/api/admin/feedback/status':
      if type(body.get('id'))!=int or body.get('status') not in ['open','resolved']:raise ValueError()
      if not patch('feedback',dict(status=body['status']),id='eq.'+str(body['id'])):raise Failure(404,'反馈不存在')
      audit(uid,'admin.feedback.'+body['status'],str(body['id']));return self.send(200,{'ok':True})
   raise Failure(404,'接口不存在')
  except auth.ValidationError as error:self.send(400,{'error':str(error)})
  except Failure as error:self.send(error.status,{'error':error.message})
  except (ValueError,TypeError,KeyError):self.send(400,{'error':'输入无效，请检查内容、图片与时长'})
  except Exception:self.send(503,{'error':'云端服务暂时不可用，请稍后重试'})
