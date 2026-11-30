"""Local database transaction test only. No WeChat or real identity is contacted."""
import sys,os,secrets,concurrent.futures
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));from local import config
cfg=config();os.environ.update(FIT_BACKEND='postgrest',FIT_POSTGREST_URL='http://127.0.0.1:18791',FIT_POSTGREST_TOKEN=cfg['FIT_POSTGREST_TOKEN'])
sys.path.insert(0,str(ROOT/'server'));import cloud_app as db
prefix=secrets.token_hex(8);users=set();app='qa_'+prefix;hashes=[]
def attempt(openid,**changes):
 code=db.auth.digest(secrets.token_urlsafe(24));hashes.append(code)
 p=dict(appid=app,openid=openid,code_hash=code,id=secrets.token_hex(12),username='wxqa_'+secrets.token_hex(8),password_hash='!unusable',recovery_hash='!unusable',token_hash=db.auth.digest(secrets.token_urlsafe(32)))
 p.update(changes);result=db.rpc('wechat_login',{'p':p})
 if result.get('user_id'):users.add(result['user_id'])
 return result,p
try:
 a,p=attempt('identity_a');uid=a['user_id']
 b,_=attempt('identity_a');assert b['user_id']==uid
 replay=db.rpc('wechat_login',{'p':p});assert replay['status']==409
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:attempt('parallel_identity')[0],range(2)))
 assert results[0]['user_id']==results[1]['user_id']
 other,_=attempt('identity_b');otheruid=other['user_id']
 # Binding a conflicting identity cannot move either account or create a session.
 conflict,_=attempt('identity_a',bind_user=otheruid,existing_token_hash=db.one('sessions',user_id='eq.'+otheruid)['token_hash']);assert conflict['status']==409
 originalhash=db.one('sessions',user_id='eq.'+uid)['token_hash']
 conflict,_=attempt('identity_b',bind_user=uid,existing_token_hash=originalhash);assert conflict['status']==409
 denied,_=attempt('fresh',bind_user=uid,existing_token_hash='revoked');assert denied['status']==401
 # Unbound existing accounts keep the exact user ID after binding and login.
 legacy=secrets.token_hex(12);users.add(legacy)
 db.insert('users',dict(id=legacy,name='本地微信事务验收',username='wxqa_'+secrets.token_hex(8),password_hash='!unusable',recovery_hash='!unusable',created_at=1))
 tokenhash=db.auth.digest(secrets.token_urlsafe(32));db.insert('sessions',dict(token_hash=tokenhash,user_id=legacy,created=1,expires=4102444800,client='mini'))
 bound,_=attempt('fresh',bind_user=legacy,existing_token_hash=tokenhash);assert bound['user_id']==legacy
 assert attempt('fresh')[0]['user_id']==legacy
 assert db.one('users',id='eq.'+legacy)['name']=='本地微信事务验收'
 db.patch('users',{'status':'disabled'},id='eq.'+uid);assert attempt('identity_a')[0]['status']==403
 print('PASS: app-scoped identity, repeated login, replay rejection, concurrent first login, conflict rejection, revoked-session binding, legacy ID retention and disabled account.')
finally:
 db.delete('wechat_identities',appid='eq.'+app)
 for code in hashes:db.delete('wechat_codes',code_hash='eq.'+code)
 for uid in users:
  db.delete('sessions',user_id='eq.'+uid);db.delete('audit',actor_id='eq.'+uid);db.delete('users',id='eq.'+uid)
 print('Disposable WeChat transaction fixtures removed; no real WeChat requests.')
