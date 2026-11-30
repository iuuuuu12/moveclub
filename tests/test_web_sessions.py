"""Sliding web sessions must renew only when explicitly restored, never after expiry."""
import sys,unittest,os,json
from pathlib import Path
from unittest.mock import patch
from io import BytesIO
from email.message import Message
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import auth,cloud_app
class WebSessions(unittest.TestCase):
 def setUp(self):
  self.user=dict(id='session-test',username='tester',name='测试',avatar='',theme='light',language='zh',role='user',status='active')
  self.headers={'Cookie':'fit_session=private-test-token'}
 def test_web_issue_three_days_and_mini_unchanged(self):
  with patch.object(cloud_app,'patch',return_value=[{}]) as update,patch.object(cloud_app.time,'time',return_value=1000),patch.dict(os.environ,{'FIT_REQUIRE_WECHAT':'0'}):
   result,headers=cloud_app.issued({'client':'web'},self.user,'private-test-token')
   self.assertEqual(result['expiresAt'],1000+3*86400)
   self.assertIn('Max-Age=259200',headers[0][1]);self.assertIn('HttpOnly',headers[0][1]);self.assertIn('SameSite=Lax',headers[0][1])
   self.assertNotIn('token',result);self.assertNotIn('wechatRequired',result)
   self.assertEqual(update.call_args.args[1],{'expires':1000+3*86400})
   update.reset_mock();result,_=cloud_app.issued({'client':'mini'},self.user,'mini-token');self.assertEqual(result['expiresAt'],1000+7*86400);update.assert_not_called()
 def request(self):
  h=cloud_app.Handler.__new__(cloud_app.Handler);h.path='/api/auth/session';h.headers=Message();h.headers['Cookie']=self.headers['Cookie'];h.rfile=BytesIO();h.client_address=('session-test',0)
  h.send=lambda status,obj=None,**kwargs:setattr(h,'result',(status,obj,kwargs.get('extra',[])))
  h.handle_request('GET');return h.result
 def test_restore_renews_valid_cookie_session(self):
  with patch.object(cloud_app,'current',return_value=self.user),patch.object(cloud_app,'patch',return_value=[{}]) as update,patch.object(cloud_app.time,'time',return_value=2000),patch.dict(os.environ,{'FIT_REQUIRE_WECHAT':'0','FIT_BOOTSTRAP_PENDING':'0'}):
   status,data,headers=self.request()
   self.assertEqual(status,200);self.assertFalse(data['wechatRequired']);self.assertIn('Max-Age=259200',headers[0][1])
   self.assertEqual(update.call_args.kwargs['expires'],'gt.2000');self.assertEqual(update.call_args.kwargs['client'],'eq.web')
 def test_expired_or_revoked_cannot_be_renewed(self):
  with patch.object(cloud_app,'current',return_value=None),patch.object(cloud_app,'patch') as update,patch.dict(os.environ,{'FIT_BOOTSTRAP_PENDING':'0'}):
   self.assertEqual(self.request()[0],401);update.assert_not_called()
  with patch.object(cloud_app,'current',return_value=self.user),patch.object(cloud_app,'patch',return_value=[]),patch.dict(os.environ,{'FIT_REQUIRE_WECHAT':'0','FIT_BOOTSTRAP_PENDING':'0'}):
   self.assertEqual(self.request()[0],401)
 def test_registered_unbound_allowed_only_when_switch_off(self):
  with patch.dict(os.environ,{'FIT_REQUIRE_WECHAT':'0'}),patch.object(cloud_app,'one',side_effect=AssertionError('no identity lookup needed')):
   self.assertFalse(cloud_app.binding_required(self.user))
