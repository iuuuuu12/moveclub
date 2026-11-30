"""Real local DB: identical account IDs must not bridge test/live sessions."""
import os,sys,time,secrets,json
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'server')]
from local import config
os.environ.update(FIT_BACKEND='postgrest',FIT_POSTGREST_URL='http://127.0.0.1:18791',FIT_POSTGREST_TOKEN=config()['FIT_POSTGREST_TOKEN'])
import cloud_app as db
from wsgi import application
suffix=secrets.token_hex(8);uid='isolation_'+suffix;tokens={};old_prefix=db.TABLE_PREFIX

def request(path,token='',body=None):
 raw=json.dumps(body or {}).encode();env={'PATH_INFO':'/api'+path,'REQUEST_METHOD':'GET' if body is None else 'POST','REMOTE_ADDR':'namespace-'+suffix,'wsgi.input':BytesIO(raw),'CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':'application/json'}
 if token:env['HTTP_AUTHORIZATION']='Bearer '+token
 statuses=[];result=b''.join(application(env,lambda status,headers:statuses.append(int(status.split()[0]))))
 return statuses[0],json.loads(result)
try:
 for prefix in ['fitness_','moveclub_live_']:
  db.TABLE_PREFIX=prefix;token=secrets.token_urlsafe(32);tokens[prefix]=token
  db.insert('users',dict(id=uid,name=prefix,username='ns_'+suffix,password_hash='unusable',recovery_hash='unusable',created_at=int(time.time())))
  db.insert('sessions',dict(token_hash=db.auth.digest(token),user_id=uid,created=int(time.time()),expires=int(time.time())+600,client='mini'))
 for prefix,token in tokens.items():
  db.TABLE_PREFIX=prefix;assert request('/me',token)[1]['name']==prefix
  other=next(t for p,t in tokens.items() if p!=prefix);assert request('/me',other)[0]==401
 db.TABLE_PREFIX='moveclub_live_'
 with patch.dict(os.environ,{'FIT_REQUIRE_WECHAT':'1','FIT_WECHAT_APPID':'wx0123456789abcdef'}):
  token=tokens['moveclub_live_']
  assert request('/me',token)[0]==200
  assert request('/auth/session',token)[1]['wechatRequired'] is True
  assert request('/circles',token)[0]==403
  assert request('/posts',token,body={})[0]==403
  db.insert('wechat_identities',dict(appid='wx0123456789abcdef',openid='namespace_'+suffix,user_id=uid,created=int(time.time())))
  assert request('/auth/session',token)[1]['wechatRequired'] is False
  assert request('/circles',token)[0]==200
  db.delete('wechat_identities',user_id='eq.'+uid)
 with patch.dict(os.environ,{'FIT_BOOTSTRAP_PENDING':'1'}):
  assert request('/health')[0]==200
  assert request('/auth/options')[1]=={'wechat':False,'phone':False,'setupPending':True}
  assert request('/auth/register',body={})[0]==503
  assert request('/me',tokens['moveclub_live_'])[0]==503
 print('PASS: identical IDs remain isolated; cross-environment tokens fail; pending live service blocks login/registration and data.')
finally:
 for prefix in tokens:
  db.TABLE_PREFIX=prefix;db.delete('wechat_identities',user_id='eq.'+uid);db.delete('sessions',user_id='eq.'+uid);db.delete('users',id='eq.'+uid)
 db.TABLE_PREFIX=old_prefix
