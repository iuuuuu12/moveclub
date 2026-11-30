"""Friend requests, mutually accepted friendships and private text conversations."""
import re,secrets
from urllib.parse import urlparse,parse_qs

def db():
 import cloud_app
 return cloud_app

def peer(user,ident,require_friend=False):
 s=db()
 if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{24}',ident) or ident==user['id']:raise s.Failure(400,'好友用户无效')
 person=s.one('users',id='eq.'+ident,status='eq.active',select='id,name,username,avatar,status')
 if not person:raise s.Failure(404,'对方账号暂不可用')
 if require_friend and not friendship(user['id'],ident):raise s.Failure(403,'请先成为好友再私聊')
 return person

def friendship(a,b):
 low,high=sorted([a,b]);return db().one('friendships',user_low='eq.'+low,user_high='eq.'+high)

def action(user,operation,values):
 s=db();result=s.rpc('friend_action',dict(p_actor=user['id'],p_action=operation,p=values))
 if not result or result.get('error'):raise s.Failure((result or {}).get('status',400),(result or {}).get('error','好友操作失败'))
 return result

def roster(user):
 s=db();uid=user['id'];links=s.rows('friendships',**{'or':f'(user_low.eq.{uid},user_high.eq.{uid})'},limit=200)
 ids=[r['user_high'] if r['user_low']==uid else r['user_low'] for r in links]
 friends=s.rows('users',id='in.('+','.join(ids)+')',select='id,name,username,avatar,status',order='name',limit=200) if ids else []
 pending=s.rows('friend_requests',**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'},status='eq.pending',order='created.desc',limit=200)
 pending_ids={r['sender_id'] if r['recipient_id']==uid else r['recipient_id'] for r in pending}
 people={u['id']:u for u in s.rows('users',id='in.('+','.join(pending_ids)+')',select='id,name,username,avatar,status',limit=200)} if pending_ids else {}
 incoming=[];outgoing=[]
 for r in pending:
  person=people.get(r['sender_id'] if r['recipient_id']==uid else r['recipient_id'])
  if not person:continue
  value=dict(r,person=person)
  (incoming if r['recipient_id']==uid else outgoing).append(value)
 recent=s.rows('friend_requests',**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'},status='neq.pending',order='updated.desc',limit=30)
 ids={r['sender_id'] if r['recipient_id']==uid else r['recipient_id'] for r in recent}
 names={p['id']:p for p in s.rows('users',id='in.('+','.join(ids)+')',select='id,name,avatar',limit=60)} if ids else {}
 for r in recent:r['person']=names.get(r['sender_id'] if r['recipient_id']==uid else r['recipient_id'],{'name':'用户','avatar':''})
 return dict(friends=friends,incoming=incoming,outgoing=outgoing,recent=recent)

def conversation_filter(uid,ident):return f'(and(sender_id.eq.{uid},recipient_id.eq.{ident}),and(sender_id.eq.{ident},recipient_id.eq.{uid}))'

def person_page(user,ident):
 s=db()
 if not re.fullmatch(r'[a-f0-9]{24}',ident):raise s.Failure(404,'用户不存在')
 person=s.one('users',id='eq.'+ident,status='eq.active',select='id,name,username,avatar,appearance')
 if not person:raise s.Failure(404,'用户不存在或暂不可用')
 relation='self' if ident==user['id'] else 'friend' if friendship(user['id'],ident) else 'none'
 request=None
 if relation=='none':
  pending=s.rows('friend_requests',**{'or':conversation_filter(user['id'],ident)},status='eq.pending',limit=1)
  if pending:relation='outgoing' if pending[0]['sender_id']==user['id'] else 'incoming';request=pending[0]['id']
 # A friendship does not grant access to another circle or to private check-ins.
 candidates=s.rows('posts',user_id='eq.'+ident,deleted_at='is.null',order='id.desc',limit=10000,select='id,user_id,day,kind,minutes,note,photo,created,owner_hidden')
 if relation=='self':visible=candidates
 else:
  memberships=s.rows('memberships',user_id='eq.'+user['id'],status='eq.active',select='circle_id',limit=50)
  circles=[m['circle_id'] for m in memberships]
  links=s.rows('post_circles',circle_id='in.('+','.join(circles)+')',hidden='eq.false',select='post_id',limit=100000) if circles else []
  allowed={r['post_id'] for r in links};visible=[p for p in candidates if p['id'] in allowed and not p['owner_hidden']]
 person['appearance']={'profile':(person.get('appearance') or {}).get('profile',{'preset':0})}
 return dict(user=person,relationship=relation,requestId=request,days=len({p['day'] for p in visible}),minutes=sum(p['minutes'] for p in visible),checkins=len(visible),posts=visible[:20],hasMore=len(visible)>20)

def route(user,fullpath,method,body,headers):
 s=db();url=urlparse(fullpath);path=url.path;uid=user['id']
 match=re.fullmatch(r'/api/people/([a-f0-9]{24})',path)
 if match and method=='GET':return 200,person_page(user,match[1])
 if path=='/api/friends' and method=='GET':return 200,roster(user)
 if path=='/api/friends/search' and method=='GET':
  args=parse_qs(url.query)
  if args.get('type',['username'])[0]!='username':raise s.Failure(400,'手机号搜索将在完成验证绑定后开放')
  username=s.auth.username(args.get('q',[''])[0].strip());s.limited('friend-search',uid,60,900)
  person=s.one('users',username='eq.'+username,status='eq.active',select='id,name,username,avatar,status')
  if not person or person['id']==uid:return 200,{'user':None}
  person['relationship']='friend' if friendship(uid,person['id']) else 'none'
  requests=s.rows('friend_requests',**{'or':conversation_filter(uid,person['id'])},status='eq.pending',limit=1)
  if requests:person['relationship']='outgoing' if requests[0]['sender_id']==uid else 'incoming'
  return 200,{'user':person}
 if path in ['/api/friends/request','/api/friends/respond','/api/friends/remove'] and method=='POST':
  s.limited('friend-action',uid,60,900)
  if path.endswith('/request'):
   person=peer(user,body.get('userId'));return 200,action(user,'request',dict(user_id=person['id'],id=secrets.token_hex(16)))
  if path.endswith('/remove'):
   ident=body.get('userId')
   if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{24}',ident):raise s.Failure(400,'好友用户无效')
   return 200,action(user,'remove',dict(user_id=ident))
  operation=body.get('action');ident=body.get('requestId')
  if operation not in ['accept','decline','cancel'] or not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):raise s.Failure(400,'好友申请无效')
  return 200,action(user,operation,dict(request_id=ident))
 if path=='/api/chats' and method=='GET':
  data=roster(user);friends=data['friends'];messages=s.rows('direct_messages',**{'or':f'(sender_id.eq.{uid},recipient_id.eq.{uid})'},order='id.desc',limit=1000) if friends else []
  for person in friends:
   last=next((m for m in messages if person['id'] in [m['sender_id'],m['recipient_id']]),None)
   person['lastMessage']=last['text'] if last else '';person['lastAt']=last['created'] if last else ''
  from cloud_circles import list_circles
  circles=list_circles(user)
  memberships=s.rows('memberships',user_id='eq.'+uid,status='eq.active',select='circle_id,joined_message_id',limit=50)
  boundary={r['circle_id']:r['joined_message_id'] for r in memberships}
  group_messages=s.rows('messages',circle_id='in.('+','.join(c['id'] for c in circles)+')',hidden='eq.false',order='id.desc',limit=1000) if circles else []
  for circle in circles:
   last=next((m for m in group_messages if m['circle_id']==circle['id'] and m['id']>boundary.get(circle['id'],0)),None)
   circle['lastMessage']=last['text'] if last else '';circle['lastAt']=last['created'] if last else ''
  return 200,dict(friends=friends,circles=circles,incomingCount=len(data['incoming']))
 match=re.fullmatch(r'/api/dm/([a-f0-9]{24})',path)
 if not match:return None
 person=peer(user,match[1],require_friend=True)
 if method=='POST':
  s.limited('direct-messages',uid,60,60);result=action(user,'message',dict(user_id=person['id'],text=s.clean(body.get('text'),1000)))
  return 201,result
 records=s.rows('direct_messages',**{'or':conversation_filter(uid,person['id'])},order='id.desc',limit=100)
 for record in records:
  author=user if record['sender_id']==uid else person
  record.update(user_id=record['sender_id'],name=author['name'],username=author['username'],avatar=author['avatar'])
 return 200,list(reversed(records))
