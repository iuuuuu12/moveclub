"""Local WSGI contract test with in-process provider mock; no production bypass."""
import os,sys,json,secrets
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'));from local import config
cfg=config();os.environ.update(FIT_BACKEND='postgrest',FIT_POSTGREST_URL='http://127.0.0.1:18791',FIT_POSTGREST_TOKEN=cfg['FIT_POSTGREST_TOKEN'])
sys.path.insert(0,str(ROOT/'server'));import wsgi;import cloud_app as db
app='qa_http_'+secrets.token_hex(6);uid=None;code=secrets.token_hex(12)
def call(path,body=None,token=''):
 env=dict(PATH_INFO='/api'+path,REQUEST_METHOD='GET' if body is None else 'POST',REMOTE_ADDR='local-qa-'+app,wsgi_input=None)
 raw=json.dumps(body or {}).encode();env['wsgi.input']=BytesIO(raw);env['CONTENT_LENGTH']=str(len(raw));env['CONTENT_TYPE']='application/json'
 if token:env['HTTP_AUTHORIZATION']='Bearer '+token
 status=[];data=b''.join(wsgi.application(env,lambda s,h:status.append(int(s.split()[0]))));return status[0],json.loads(data)
try:
 assert call('/auth/wechat/status')[0]==401
 with patch.dict(os.environ,{'FIT_WECHAT_LOGIN_ENABLED':'0'}):
  assert call('/auth/options')[1]['wechat'] is False
  assert call('/auth/wechat',dict(code='unused',client='mini'))[0]==503
 with patch.object(db.wechat_login,'exchange',return_value=(app,'synthetic_identity')) as verify:
  assert call('/auth/wechat/bind',dict(code=code,client='mini'))[0]==401;verify.assert_not_called()
  assert call('/auth/wechat',dict(code=code,client='web'))[0]==400;verify.assert_not_called()
  status,result=call('/auth/wechat',dict(code=code,client='mini'));assert status==200
  uid=result['user']['id'];token=result['token'];assert len(token)>32
  assert not any(k in result for k in ['openid','session_key','recoveryCode','password_hash'])
  assert call('/auth/session',token=token)[1]['user']['id']==uid
  verify.reset_mock()
  assert call('/auth/wechat',dict(code=code+'anon',client='mini',existingOnly=True))[0]==401;verify.assert_not_called()
  status,checked=call('/auth/wechat',dict(code=code+'verify',client='mini',existingOnly=True),token);assert status==200 and checked['user']['id']==uid
  with patch.object(db.wechat_login,'exchange',return_value=(app,'unlinked_identity')):
   assert call('/auth/wechat',dict(code=code+'wrong',client='mini',existingOnly=True),token)[0]==409
   assert not db.one('wechat_identities',appid='eq.'+app,openid='eq.unlinked_identity')
  with patch.object(db.wechat_login,'configuration',return_value=(app,'',True)):
   status,binding=call('/auth/wechat/status',token=token);assert status==200 and binding=={'bound':True}
  with patch.object(db.wechat_login,'configuration',return_value=('other-app','',True)):
   assert call('/auth/wechat/status',token=token)[1]=={'bound':False}
  assert call('/auth/wechat',dict(code=code,client='mini'))[0]==409
 print('PASS: disabled configuration, mini-only route, authenticated binding, server session contract and replay rejection. Provider mocked only in test process.')
finally:
 db.delete('wechat_identities',appid='eq.'+app)
 for value in [code,code+'verify']:db.delete('wechat_codes',code_hash='eq.'+db.auth.digest(app+':'+value))
 if uid:
  db.delete('sessions',user_id='eq.'+uid);db.delete('audit',actor_id='eq.'+uid);db.delete('users',id='eq.'+uid)
