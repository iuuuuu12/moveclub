import sys,json,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import wechat_login as w
class WechatVerification(unittest.TestCase):
 def setUp(self):
  self.env=patch.dict(w.os.environ,{'FIT_WECHAT_LOGIN_ENABLED':'1','FIT_WECHAT_APPID':'wx0123456789abcdef','FIT_WECHAT_SECRET':'test-server-secret'},clear=False);self.env.start();self.addCleanup(self.env.stop)
 def response(self,payload):
  opener=MagicMock();opener.open.return_value.__enter__.return_value.read.return_value=json.dumps(payload).encode();return opener
 def test_success_does_not_return_session_key(self):
  with patch.object(w,'build_opener',return_value=self.response({'openid':'verified_openid','session_key':'private-session'})):
   self.assertEqual(w.exchange('one_time_code'),('wx0123456789abcdef','verified_openid'))
 def test_client_cannot_supply_openid(self):
  with patch.object(w,'build_opener') as network:
   with self.assertRaises(w.WechatError):w.exchange({'openid':'forged'})
   network.assert_not_called()
 def test_disabled_never_contacts_wechat(self):
  with patch.dict(w.os.environ,{'FIT_WECHAT_LOGIN_ENABLED':'0'}),patch.object(w,'build_opener') as network:
   with self.assertRaises(w.WechatError) as e:w.exchange('code')
   self.assertEqual(e.exception.status,503);network.assert_not_called()
 def test_upstream_errors_are_sanitized(self):
  with patch.object(w,'build_opener',side_effect=RuntimeError('secret-url-and-code')):
   with self.assertRaises(w.WechatError) as e:w.exchange('code')
   self.assertNotIn('secret',str(e.exception));self.assertEqual(e.exception.status,502)
 def test_expired_and_malformed_response(self):
  for payload,status in [({'errcode':40029,'errmsg':'raw-secret'},400),({'openid':'forged'},502),([],502)]:
   with patch.object(w,'build_opener',return_value=self.response(payload)):
    with self.assertRaises(w.WechatError) as e:w.exchange('code')
    self.assertEqual(e.exception.status,status);self.assertNotIn('raw-secret',str(e.exception))
if __name__=='__main__':unittest.main()
