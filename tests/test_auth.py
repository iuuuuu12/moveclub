import unittest, subprocess, tempfile, os, sys, time, json, urllib.request, urllib.error, socket, sqlite3, hashlib
from pathlib import Path
from contextlib import contextmanager
ROOT=Path(__file__).resolve().parents[1]
class Accounts(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  with socket.socket() as s:s.bind(('127.0.0.1',0));cls.port=s.getsockname()[1]
  cls.env={**os.environ,'FIT_DATA':cls.tmp.name,'PORT':str(cls.port),'FIT_INVITE':'test-circle','FIT_ALLOW_LEGACY_LOGIN':'0'}
  cls.proc=subprocess.Popen([sys.executable,str(ROOT/'server/app.py')],env=cls.env,stdout=subprocess.DEVNULL)
  for _ in range(100):
   try:
    if cls.req('/health')[0]==200:return
   except Exception:time.sleep(.05)
  raise RuntimeError('服务未启动')
 @classmethod
 def tearDownClass(cls):cls.proc.terminate();cls.proc.wait();cls.tmp.cleanup()
 @classmethod
 def req(cls,path,body=None,token='',headers=None):
  h={'Content-Type':'application/json','Authorization':'Bearer '+token,**(headers or {})};req=urllib.request.Request(f'http://localhost:{cls.port}/api'+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
  try:r=urllib.request.urlopen(req,timeout=8)
  except urllib.error.HTTPError as e:r=e
  with r:return r.code,json.loads(r.read()),r.headers
 def register(self,name):
  status,payload,_=self.req('/auth/register',{'username':name,'name':'账号测试','password':'Test-Strong-Passphrase-2026','invite':'test-circle','client':'mini','role':'admin'})
  self.assertEqual(status,201,payload);return payload
 def login(self,name,password='Test-Strong-Passphrase-2026',client='mini'):
  return self.req('/auth/login',{'username':name,'password':password,'client':client})
 @contextmanager
 def connection(self):
  c=sqlite3.connect(Path(self.tmp.name)/'fitness.db')
  try:
   with c:yield c
  finally:c.close()
 def test_credentials_sessions_reset(self):
  a=self.register('auth_alpha');token=a['token'];uid=a['user']['id'];code=a['recoveryCode']
  self.assertEqual(a['user']['role'],'user')
  self.assertEqual(self.req('/me',token=token)[1]['username'],'auth_alpha')
  self.assertEqual(self.login('AUTH_ALPHA')[0],200)
  self.assertEqual(self.login('auth_alpha','incorrect')[0],401)
  self.assertEqual(self.login('unknown_alpha','incorrect')[1],self.login('auth_alpha','incorrect')[1])
  with self.connection() as c:
   password,recovery=c.execute('SELECT password_hash,recovery_hash FROM users WHERE id=?',(uid,)).fetchone();stored=c.execute('SELECT token_hash FROM auth_sessions WHERE user_id=?',(uid,)).fetchall()
  self.assertTrue(password.startswith('scrypt$'));self.assertNotIn('Test-Strong',password);self.assertNotEqual(code,recovery);self.assertTrue(all(x[0]!=token for x in stored))
  self.assertEqual(self.req('/auth/logout',{},token)[0],200);self.assertEqual(self.req('/me',token=token)[0],401)
  _,new,_=self.login('auth_alpha');token=new['token']
  self.assertEqual(self.req('/auth/recover',{'username':'auth_alpha','recoveryCode':'wrong','password':'New-Strong-Passphrase-2026'})[0],400)
  status,reset,_=self.req('/auth/recover',{'username':'auth_alpha','recoveryCode':code,'password':'New-Strong-Passphrase-2026'});self.assertEqual(status,200)
  self.assertNotEqual(code,reset['recoveryCode']);self.assertEqual(self.req('/me',token=token)[0],401);self.assertEqual(self.login('auth_alpha')[0],401)
  self.assertEqual(self.login('auth_alpha','New-Strong-Passphrase-2026')[0],200)
  self.assertEqual(self.req('/auth/recover',{'username':'auth_alpha','recoveryCode':code,'password':'Other-Strong-Passphrase-2026'})[0],400)
 def test_password_change_and_expiry(self):
  a=self.register('auth_bravo');t=a['token'];_,second,_=self.login('auth_bravo')
  self.assertEqual(self.req('/auth/password',{'currentPassword':'wrong','password':'New-Strong-Passphrase-2026','client':'mini'},t)[0],400)
  status,changed,_=self.req('/auth/password',{'currentPassword':'Test-Strong-Passphrase-2026','password':'New-Strong-Passphrase-2026','client':'mini'},t);self.assertEqual(status,200)
  self.assertEqual(self.req('/me',token=t)[0],401);self.assertEqual(self.req('/me',token=second['token'])[0],401);self.assertEqual(self.req('/me',token=changed['token'])[0],200)
  status,new,_=self.req('/auth/recovery/rotate',{'currentPassword':'New-Strong-Passphrase-2026'},changed['token']);self.assertEqual(status,200)
  self.assertEqual(self.req('/auth/recover',{'username':'auth_bravo','recoveryCode':a['recoveryCode'],'password':'Other-Strong-Passphrase-2026'})[0],400)
  with self.connection() as c:c.execute('UPDATE auth_sessions SET expires=0 WHERE token_hash=?',(hashlib.sha256(changed['token'].encode()).hexdigest(),))
  self.assertEqual(self.req('/me',token=changed['token'])[0],401)
 def test_browser_idle_session_refresh(self):
  self.register('auth_idle');status,payload,headers=self.login('auth_idle',client='web')
  self.assertEqual(status,200);self.assertIn('Max-Age=259200',headers['Set-Cookie'])
  cookie=headers['Set-Cookie'].split(';')[0];token=cookie.split('=',1)[1];hashed=hashlib.sha256(token.encode()).hexdigest()
  with self.connection() as c:c.execute('UPDATE auth_sessions SET expires=? WHERE token_hash=?',(int(time.time())+60,hashed))
  status,_,headers=self.req('/auth/session',headers={'Cookie':cookie})
  self.assertEqual(status,200);self.assertIn('Max-Age=259200',headers['Set-Cookie'])
  with self.connection() as c:
   expiry=c.execute('SELECT expires FROM auth_sessions WHERE token_hash=?',(hashed,)).fetchone()[0]
   self.assertAlmostEqual(expiry,int(time.time())+259200,delta=3)
   c.execute('UPDATE auth_sessions SET expires=? WHERE token_hash=?',(int(time.time())-1,hashed))
  self.assertEqual(self.req('/auth/session',headers={'Cookie':cookie})[0],401)
 def test_browser_cookie_and_origin(self):
  self.register('auth_cookie');status,payload,headers=self.login('auth_cookie',client='web');self.assertEqual(status,200);self.assertNotIn('token',payload)
  cookie=headers['Set-Cookie'];self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=Lax',cookie);h={'Cookie':cookie.split(';')[0]}
  self.assertEqual(self.req('/auth/session',headers=h)[0],200)
  self.assertEqual(self.req('/profile',{'name':'越过来源检查'},headers=h)[0],403)
  self.assertEqual(self.req('/profile',{'name':'cookie 测试'},headers={**h,'X-Fit-Client':'web','Origin':'https://evil.example'})[0],403)
  self.assertEqual(self.req('/profile',{'name':'cookie 测试'},headers={**h,'X-Fit-Client':'web'})[0],200)
  self.assertEqual(self.req('/auth/logout',{},headers={**h,'X-Fit-Client':'web'})[0],200);self.assertEqual(self.req('/auth/session',headers=h)[0],401)
 def test_validation_and_limits(self):
  self.assertEqual(self.req('/login',{'name':'old','invite':'test-circle','secret':'z'*32})[0],410)
  self.assertEqual(self.req('/auth/register',{'username':'bad-name','name':'测试','password':'Strong-Password-2026','invite':'test-circle'})[0],400)
  self.assertEqual(self.req('/auth/register',{'username':'too_short','name':'测试','password':'short','invite':'test-circle'})[0],400)
  self.assertEqual(self.req('/auth/register',{'username':'no_invite','name':'测试','password':'Strong-Password-2026','invite':'wrong'})[0],403)
  self.register('auth_duplicate');self.assertEqual(self.req('/auth/register',{'username':'AUTH_DUPLICATE','name':'测试','password':'Strong-Password-2026','invite':'test-circle'})[0],409)
  for _ in range(15):self.req('/auth/login',{'username':'rate_limit','password':'incorrect'})
  self.assertEqual(self.req('/auth/login',{'username':'rate_limit','password':'incorrect'})[0],429)
 def test_admin_role_and_feedback(self):
  a=self.register('auth_admin');b=self.register('auth_member');t=a['token'];member=b['token']
  self.assertEqual(self.req('/admin/users',token=member)[0],403)
  self.req('/profile',{'role':'admin'},member);self.assertEqual(self.req('/auth/session',token=member)[1]['user']['role'],'user')
  with self.connection() as c:c.execute("UPDATE users SET role='admin' WHERE id=?",(a['user']['id'],))
  status,users,_=self.req('/admin/users',token=t);self.assertEqual(status,200);self.assertNotIn('password_hash',users[0]);self.assertNotIn('secret',users[0]);self.assertNotIn('recovery_hash',users[0])
  status,_,_=self.req('/feedback',{'text':'希望按钮更明显'},member);self.assertEqual(status,201)
  _,feedback,_=self.req('/admin/feedback',token=t);fid=feedback[0]['id']
  self.assertEqual(self.req('/admin/feedback/status',{'id':fid,'status':'resolved','currentPassword':'wrong'},t)[0],400)
  self.assertEqual(self.req('/admin/feedback/status',{'id':fid,'status':'resolved','currentPassword':'Test-Strong-Passphrase-2026'},t)[0],200)
  action={'userId':b['user']['id'],'status':'disabled','currentPassword':'Test-Strong-Passphrase-2026'}
  self.assertEqual(self.req('/admin/users/status',action,t)[0],200)
  self.assertEqual(self.req('/me',token=member)[0],401);self.assertEqual(self.login('auth_member')[0],401)
  self.assertEqual(self.req('/admin/users/status',{**action,'status':'active'},t)[0],200);self.assertEqual(self.login('auth_member')[0],200)
  self.assertEqual(self.req('/admin/users/status',{**action,'userId':a['user']['id']},t)[0],400)
  audit=self.req('/admin/audit',token=t)[1];self.assertTrue(any(x['action']=='admin.user.disabled' for x in audit))
if __name__=='__main__':unittest.main(verbosity=2)
