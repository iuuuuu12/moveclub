"""Exercise the production HTTP error boundary without reading/writing business data."""
import sys,json,os,unittest
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import cloud_app
class AuthErrors(unittest.TestCase):
 def request(self,path,body):
  from email.message import Message
  raw=json.dumps(body).encode();handler=cloud_app.Handler.__new__(cloud_app.Handler)
  handler.path='/api/auth/'+path;handler.headers=Message();handler.headers['Content-Length']=str(len(raw))
  handler.rfile=BytesIO(raw);handler.client_address=('validation-test',0)
  handler.send=lambda status,obj=None,**kwargs:(setattr(handler,'result',(status,obj)))
  with patch.object(cloud_app,'limited'),patch.dict(os.environ,{'FIT_BOOTSTRAP_PENDING':'0'}):handler.handle_request('POST')
  return handler.result
 def test_registration_field_errors(self):
  valid={'name':'测试','username':'valid_user','password':'abcdefgh'}
  for values,message in [({'name':' '},'请填写昵称'),({'name':'长'*17},'昵称不能超过 16 个字符'),({'username':'ab'},'用户名需为 3–32 个字符'),({'username':'用户名'},'用户名只能使用英文字母、数字或下划线，不能包含空格或中文'),({'password':'short'},'密码需为 8–128 个字符')]:
   with self.subTest(values=values),patch.object(cloud_app,'api',side_effect=AssertionError('invalid input must not reach database')):
    self.assertEqual(self.request('register',{**valid,**values}),(400,{'error':message}))
 def test_login_uniform_errors(self):
  with patch.object(cloud_app,'one',return_value=None),patch.object(cloud_app.auth,'verify_password',return_value=False):
   for username in ['unknown_user','中文','ab','']:
    self.assertEqual(self.request('login',{'username':username,'password':'wrong'}),(401,{'error':'账号密码错误'}))
