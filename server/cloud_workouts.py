"""Author-controlled visibility and atomic one-workout/many-circle publication."""
import re
from urllib.parse import urlparse,parse_qs

def route(user,fullpath,method,body,headers):
 import cloud_app as s
 url=urlparse(fullpath);path=url.path;uid=user['id']
 if path=='/api/posts' and method=='POST' and ('circleIds' in body or 'scopeMode' in body):
  mode=body.get('scopeMode');ids=body.get('circleIds',[])
  if mode not in ['private','all','selected'] or not isinstance(ids,list) or len(ids)>50 or any(not isinstance(x,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',x) for x in ids):raise s.Failure(400,'发布范围无效')
  if mode=='private':ids=[]
  elif mode=='all':
   ids=[c['id'] for c in s.circles.list_circles(user) if c['status']=='active']
   if not ids:raise s.Failure(400,'暂无可发布圈子，请选择仅自己可见')
  elif not ids:raise s.Failure(400,'请至少选择一个圈子，或选择仅自己可见')
  values=s.validate_plan(dict(body,day=s.day(),done=0));values.pop('done');values['photo']=body.get('photo')
  s.limited('publish-workout',uid,60,3600)
  result=s.rpc('publish_workout',dict(p_actor=uid,p=values,p_circles=sorted(set(ids))))
  if result.get('error'):raise s.Failure(result.get('status',400),result['error'])
  return 201,result
 if path=='/api/workouts' and method=='GET':
  q=parse_qs(url.query);trash=q.get('trash',['0'])[0]=='1';before=q.get('before',[''])[0]
  if before and not before.isdigit():raise s.Failure(400,'分页参数无效')
  filters={'user_id':'eq.'+uid,'deleted_at':'not.is.null' if trash else 'is.null','order':'id.desc','limit':21}
  if before:filters['id']='lt.'+before
  records=s.rows('posts',**filters);more=len(records)>20;records=records[:20]
  ids=[str(r['id']) for r in records];links=s.rows('post_circles',post_id='in.('+','.join(ids)+')',select='post_id,circle_id,hidden',limit=1000) if ids else []
  cids={l['circle_id'] for l in links};circles={c['id']:c for c in s.rows('circles',id='in.('+','.join(cids)+')',select='id,name',limit=50)} if cids else {}
  for r in records:r['circles']=[dict(l,name=circles.get(l['circle_id'],{}).get('name','历史圈子')) for l in links if l['post_id']==r['id']]
  return 200,dict(posts=records,hasMore=more)
 match=re.fullmatch(r'/api/comments/(\d+)/withdraw',path)
 if match and method=='POST':
  result=s.rpc('withdraw_comment',dict(p_actor=uid,p_id=int(match[1])))
  if result.get('error'):raise s.Failure(result.get('status',400),result['error'])
  return 200,result
 match=re.fullmatch(r'/api/workouts/(\d+)',path)
 if match and method=='GET':return 200,detail(user,int(match[1]),headers.get('X-Fit-Circle'))
 match=re.fullmatch(r'/api/workouts/(\d+)/interact',path)
 if match and method=='POST':
  ident=int(match[1]);data=detail(user,ident,headers.get('X-Fit-Circle'));operation=body.get('kind');parent=body.get('parentId')
  if operation not in ['like','comment'] or (parent is not None and (type(parent)!=int or operation=='like')):raise s.Failure(400,'互动参数无效')
  cid=data['interactionCircle']
  if parent is not None:
   reply=next((c for c in data['comments'] if c['id']==parent),None)
   if not reply:raise s.Failure(404,'回复的评论不可见')
   cid=reply['circle_id']
  if not any(c['id']==cid and c['canWrite'] for c in data['circles']):raise s.Failure(409,'当前动态不可新增互动')
  s.limited('circle-interaction',uid,120,60)
  result=s.circles.action(user,operation,dict(circle_id=cid,post_id=ident,**({'text':s.clean(body.get('text'),200),'parent_id':parent} if operation=='comment' else {})))
  return 200,result
 match=re.fullmatch(r'/api/workouts/(\d+)',path)
 if match and method=='POST':
  action=body.get('action')
  if action not in ['hide','show','delete','restore']:raise s.Failure(400,'动态操作无效')
  result=s.rpc('workout_action',dict(p_actor=uid,p_id=int(match[1]),p_action=action))
  if result.get('error'):raise s.Failure(result.get('status',400),result['error'])
  return 200,result
 return None

def detail(user,ident,requested=None):
 import cloud_app as s
 uid=user['id'];post=s.one('posts',id='eq.'+str(ident))
 if not post:raise s.Failure(404,'动态不存在或不可见')
 owner=post['user_id']==uid
 if not owner and (post['owner_hidden'] or post['deleted_at']):raise s.Failure(404,'动态不存在或不可见')
 links=s.rows('post_circles',post_id='eq.'+str(ident),limit=50)
 memberships=s.rows('memberships',user_id='eq.'+uid,status='eq.active',select='circle_id',limit=50);joined={m['circle_id'] for m in memberships}
 ids=[l['circle_id'] for l in links];circles={c['id']:c for c in s.rows('circles',id='in.('+','.join(ids)+')',select='id,name,status',limit=50)} if ids else {}
 groups=[]
 for link in links:
  cid=link['circle_id'];c=circles.get(cid,{});can_read=cid in joined
  groups.append(dict(id=cid,name=c.get('name','历史圈子'),hidden=link['hidden'],canRead=can_read,canWrite=can_read and c.get('status')=='active' and not link['hidden'] and not post['owner_hidden'] and post['deleted_at'] is None))
 if not owner:
  available=[g for g in groups if g['canRead'] and not g['hidden']]
  chosen=next((g for g in available if g['id']==requested),None) if requested else next(iter(sorted(available,key=lambda g:g['id'])),None)
  if not chosen:raise s.Failure(404,'动态不存在或不可见')
  groups=[chosen]
 allowed=[g['id'] for g in groups if g['canRead']]
 filters=dict(post_id='eq.'+str(ident),circle_id='in.('+','.join(allowed)+')')
 likes=s.rows('likes',**filters,limit=10000) if allowed else []
 comments=s.rows('comments',**filters,hidden='eq.false',withdrawn_at='is.null',order='id',limit=10000) if allowed else []
 people_ids={r['user_id'] for r in likes+comments};people={p['id']:p for p in s.rows('users',id='in.('+','.join(people_ids)+')',select='id,name,avatar',limit=1000)} if people_ids else {}
 names={r['id']:people.get(r['user_id'],{}).get('name','用户') for r in comments}
 for item in likes+comments:
  person=people.get(item['user_id'],{});item.update(name=person.get('name','用户'),avatar=person.get('avatar',''))
 for item in comments:item['replyTo']=names.get(item.get('parent_id'),'已撤销或不可见的评论' if item.get('parent_id') else '')
 author=s.one('users',id='eq.'+post['user_id'],select='id,name,avatar') or dict(id=post['user_id'],name='用户',avatar='')
 writable=[g['id'] for g in groups if g['canWrite']];context=requested if requested in writable else next(iter(sorted(writable)),None)
 return dict(post=post,author=author,isOwner=owner,circles=groups,likes=likes,comments=comments,interactionCircle=context,viewCircle=(groups[0]['id'] if not owner else None),liked=any(l['user_id']==uid and l['circle_id']==context for l in likes))
