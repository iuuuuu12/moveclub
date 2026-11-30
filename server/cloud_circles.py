"""Multi-circle access and management for the CloudBase application backend."""
import base64,re,secrets
from urllib.parse import urlparse,parse_qs
FIELDS='id,name,description,owner_id,discoverable,status,created'
def db():
 import cloud_app
 return cloud_app

def action(user,operation,values):
 s=db();result=s.rpc('circle_action',dict(p_actor=user['id'],p_action=operation,p=values))
 if not result or result.get('error'):raise s.Failure((result or {}).get('status',400),(result or {}).get('error','圈子操作失败'))
 return result

def circle(user,cid,manager=False,write=False):
 s=db()
 if not isinstance(cid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',cid):raise s.Failure(400,'圈子无效')
 c=s.one('circles',id='eq.'+cid)
 if not c:raise s.Failure(404,'圈子不存在')
 membership=s.one('memberships',circle_id='eq.'+cid,user_id='eq.'+user['id'],status='eq.active')
 if manager:
  if c['owner_id']!=user['id'] and user['role']!='admin':raise s.Failure(403,'仅群主或平台管理员可管理此圈子')
 elif not membership:raise s.Failure(403,'你不在此圈子，请先加入')
 if write and c['status']!='active':raise s.Failure(409,'圈子已冻结，当前只可浏览')
 return c,membership

def selected(user,headers,write=False):
 cid=headers.get('X-Fit-Circle','')
 if not cid:return None
 c,member=circle(user,cid,write=write);c['_message_boundary']=member.get('joined_message_id',0)
 return c

def values(body):
 s=db();name=s.clean(body.get('name'),24);description=body.get('description','');discoverable=body.get('discoverable',True)
 if not isinstance(description,str) or len(description)>120 or type(discoverable)!=bool:raise s.Failure(400,'圈子资料无效')
 return dict(name=name,description=description.strip(),discoverable=discoverable)

def code():return ''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(8))

def list_circles(user,admin=False):
 s=db()
 memberships=s.rows('memberships',user_id='eq.'+user['id'],status='eq.active',limit=50)
 ids=[m['circle_id'] for m in memberships]
 records=s.rows('circles',select=FIELDS,order='created.desc',limit=500,**({} if admin else {'id':'in.('+','.join(ids)+')'})) if admin or ids else []
 if not records:return []
 all_members=s.rows('memberships',circle_id='in.('+','.join(c['id'] for c in records)+')',status='eq.active',select='circle_id,user_id',limit=100000)
 own={m['circle_id']:m for m in memberships}
 for c in records:
  c['memberCount']=sum(m['circle_id']==c['id'] for m in all_members)
  c['myRole']=own.get(c['id'],{}).get('role');c['canManage']=c['owner_id']==user['id'] or user['role']=='admin'
 return records

def posts(cid,today=False,manage=False,limit=100,before=None):
 s=db()
 links=s.rows('post_circles',circle_id='eq.'+cid,order='post_id.desc',limit=limit if not today else 1000,**({} if manage else {'hidden':'eq.false'}),**({'post_id':'lt.'+str(before)} if before is not None else {}))
 if not links:return []
 records=s.rows('posts',owner_hidden='eq.false',deleted_at='is.null',id='in.('+','.join(str(x['post_id']) for x in links)+')',order='id.desc',limit=1000,**({'day':'eq.'+s.day()} if today else {}))
 people={u['id']:u for u in s.rows('users',id='in.('+','.join(set(p['user_id'] for p in records))+')',select='id,name,username,avatar',limit=1000)} if records else {}
 hidden={l['post_id']:l['hidden'] for l in links}
 for p in records:p.update(name=people.get(p['user_id'],{}).get('name','用户'),avatar=people.get(p['user_id'],{}).get('avatar',''),username=people.get(p['user_id'],{}).get('username',''),hidden=hidden[p['id']])
 return records

def can_photo(user,photo,headers):
 s=db()
 if photo['user_id']==user['id']:return True
 if s.one('users',avatar='eq.'+photo['id'],select='id'):return True
 if s.one('users',**{'appearance->profile->>photo':'eq.'+photo['id']},status='eq.active',select='id'):return True
 records=s.rows('posts',owner_hidden='eq.false',deleted_at='is.null',photo='eq.'+photo['id'],select='id',limit=1000)
 if not records:return False
 memberships=s.rows('memberships',user_id='eq.'+user['id'],status='eq.active',select='circle_id',limit=50)
 ids=[m['circle_id'] for m in memberships]
 active=headers.get('X-Fit-Circle','')
 if active:ids=[active] if active in ids else []
 return bool(ids and s.one('post_circles',post_id='in.('+','.join(str(p['id']) for p in records)+')',circle_id='in.('+','.join(ids)+')',hidden='eq.false',select='post_id'))

def route(user,path,method,body,headers):
 s=db();url=urlparse(path);path=url.path
 if path=='/api/circles' and method=='GET':return 200,{'circles':list_circles(user),'supportsCircles':True}
 if path.startswith('/api/admin/circles'):
  if user['role']!='admin':raise s.Failure(403,'无管理员权限')
  if path=='/api/admin/circles' and method=='GET':
   return 200,{'circles':list_circles(user,True)}
  image=re.fullmatch(r'/api/admin/circles/([a-zA-Z0-9_-]{1,64})/photos/([a-f0-9]{32})',path)
  if image and method=='GET':
   cid,photo_id=image.groups()
   link=s.one('post_circles',circle_id='eq.'+cid,select='post_id,post:'+s.TABLE_PREFIX+'posts!inner(photo)',**{
    'post.photo':'eq.'+photo_id,'post.deleted_at':'is.null','post.owner_hidden':'eq.false'})
   photo=s.one('photos',id='eq.'+photo_id) if link else None
   if not photo:raise s.Failure(404,'圈子照片不存在')
   return 200,base64.b64decode(photo['data']),photo['mime']
  if not re.fullmatch(r'/api/admin/circles/[a-zA-Z0-9_-]{1,64}/(manage|update|invite|member|status|moderate)',path):
   raise s.Failure(404,'接口不存在')
  path=path.replace('/api/admin/','/api/',1)
 if path=='/api/circles/search' and method=='GET':
  q=parse_qs(url.query).get('q',[''])[0].strip()
  if len(q)>24:raise s.Failure(400,'搜索内容最多24字')
  s.limited('circle-search',user['id'],60,60)
  q=q.replace('\\','').replace('%','').replace('_','').replace('*','')
  records=s.rows('circles',select=FIELDS,status='eq.active',discoverable='eq.true',order='created.desc',limit=20,**({'name':'ilike.*'+q+'*'} if q else {}))
  mine={c['id'] for c in list_circles(user)}
  return 200,{'circles':[dict(c,joined=c['id'] in mine) for c in records]}
 if path=='/api/circles/create' and method=='POST':
  s.limited('circle-create',user['id'],10,3600)
  result=action(user,'create',dict(circle_id=secrets.token_hex(12),invite_code=code(),**values(body)))
  return 201,result
 if path=='/api/circles/join' and method=='POST':
  s.limited('circle-join',user['id'],20,900)
  invite=body.get('invite','')
  if not isinstance(invite,str) or len(invite)>64:raise s.Failure(400,'圈子邀请码无效')
  cid=body.get('circleId','')
  if not invite.strip() and (not isinstance(cid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',cid)):raise s.Failure(400,'请填写邀请码或选择圈子')
  return 200,action(user,'join',dict(circle_id=cid,invite=invite.strip().lower()))
 if path=='/api/circles/share' and method=='POST':
  c=selected(user,headers,write=True)
  if not c:raise s.Failure(400,'请先选择圈子')
  ident=body.get('postId')
  if ident is not None and type(ident)!=int:raise s.Failure(400,'打卡编号无效')
  own=s.one('posts',user_id='eq.'+user['id'],owner_hidden='eq.false',deleted_at='is.null',**({'id':'eq.'+str(ident)} if ident is not None else {'day':'eq.'+s.day()}),select='id',order='id.desc')
  if not own:raise s.Failure(404,'请先完成今天的个人打卡')
  return 200,action(user,'share',dict(circle_id=c['id'],post_id=own['id']))
 match=re.fullmatch(r'/api/circles/([a-zA-Z0-9_-]{1,64})(?:/(manage|members|update|invite|member|leave|status|moderate))?',path)
 if not match:return None
 cid,operation=match.groups();c,member=circle(user,cid,manager=operation not in [None,'leave','members'])
 if operation is None and method=='GET':
  result={k:c[k] for k in FIELDS.split(',')};result.update(myRole=(member or {}).get('role'),canManage=c['owner_id']==user['id'] or user['role']=='admin')
  if result['canManage']:result['invite_code']=c['invite_code']
  return 200,result
 if operation=='members' and method=='GET':
  records=s.rows('memberships',circle_id='eq.'+cid,status='eq.active',order='joined_at',limit=200)
  ids=[m['user_id'] for m in records]
  people={u['id']:u for u in s.rows('users',id='in.('+','.join(ids)+')',select='id,name,username,avatar',limit=200)} if ids else {}
  return 200,{'members':[dict(people[m['user_id']],role=m['role']) for m in records if m['user_id'] in people]}
 if operation=='manage' and method=='GET':
  members=s.rows('memberships',circle_id='eq.'+cid,order='joined_at',limit=500)
  ids={m['user_id'] for m in members}
  content={}
  content['posts']=posts(cid,manage=True)
  for kind in ['messages','comments','likes']:
   if kind=='messages':content[kind]=s.rows(kind,circle_id='eq.'+cid,order='id.desc',limit=100)
   else:
    content[kind]=s.rows(kind,circle_id='eq.'+cid,select='*,fitness_posts:'+s.TABLE_PREFIX+'posts!inner(id,kind,note)',**{'fitness_posts.deleted_at':'is.null','fitness_posts.owner_hidden':'eq.false'},**({'withdrawn_at':'is.null'} if kind=='comments' else {}),order='post_id.desc' if kind=='likes' else 'id.desc',limit=100)
  for records in content.values():ids.update(r['user_id'] for r in records)
  people={u['id']:u for u in s.rows('users',id='in.('+','.join(ids)+')',select='id,name,avatar,status',limit=1000)} if ids else {}
  for member in members:member.update(name=people.get(member['user_id'],{}).get('name','用户'),accountStatus=people.get(member['user_id'],{}).get('status','active'))
  for records in content.values():
   for record in records:record['name']=people.get(record['user_id'],{}).get('name','用户')
  return 200,{'circle':{k:c[k] for k in [*FIELDS.split(','),'invite_code']},'members':members,**content}
 if method!='POST':raise s.Failure(405,'请求方法不支持')
 s.limited('circle-manage',user['id'],60,900)
 params=dict(circle_id=cid)
 if operation=='leave':return 200,action(user,'leave',params)
 if operation=='update':params.update(values(body))
 elif operation=='invite':params['invite_code']=code()
 elif operation=='member':
  if body.get('status') not in ['active','removed'] or not isinstance(body.get('userId'),str):raise s.Failure(400,'成员状态无效')
  params.update(user_id=body['userId'],status=body['status'])
 elif operation=='status':
  if user['role']!='admin':raise s.Failure(403,'无平台管理权限')
  if body.get('status') not in ['active','frozen']:raise s.Failure(400,'圈子状态无效')
  if not s.auth.verify_password(body.get('currentPassword'),user['password_hash']):raise s.Failure(400,'当前密码不正确')
  params['status']=body['status']
 elif operation=='moderate':
  if body.get('kind') not in ['posts','messages','comments'] or type(body.get('id'))!=int or type(body.get('hidden'))!=bool:raise s.Failure(400,'内容无效')
  params.update(kind=body['kind'],id=body['id'],hidden=body['hidden'])
 else:raise s.Failure(404,'操作不存在')
 result=action(user,{'invite':'rotate','moderate':'moderate','member':'member'}.get(operation,operation),params)
 if operation=='invite':result['invite_code']=params['invite_code']
 return 200,result
