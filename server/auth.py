"""Account and session operations. Never log credentials or raw sessions."""
import os, json, time, secrets, hashlib, re, threading
from http.cookies import SimpleCookie

TTL=7*24*3600
WEB_TTL=3*24*3600
COOKIE='fit_session'
ADMIN_ACCOUNT_PATHS={
 '/api/auth/session','/api/auth/password','/api/auth/recovery/rotate','/api/auth/logout-all'
}
HASH_GATE=threading.BoundedSemaphore(2)

class ValidationError(ValueError):pass

def nickname(value):
 if not isinstance(value,str) or not value.strip():raise ValidationError('请填写昵称')
 if len(value.strip())>16:raise ValidationError('昵称不能超过 16 个字符')
 return value.strip()

def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def valid_password(value,username=''):
 if not isinstance(value,str) or not value:raise ValidationError('请填写密码')
 if not 8<=len(value)<=128:raise ValidationError('密码需为 8–128 个字符')
 if len(value.encode())>512:raise ValidationError('密码内容过长，请减少字符')
 return value

def hash_password(password):
 salt=secrets.token_bytes(16)
 with HASH_GATE:key=hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=3,maxmem=64*1024*1024,dklen=32)
 return 'scrypt$32768$8$3$'+salt.hex()+'$'+key.hex()

def verify_password(password,stored):
 if not isinstance(password,str) or len(password)>128 or len(password.encode())>512:return False
 try:
  _,n,r,p,salt,key=stored.split('$')
  with HASH_GATE:actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=int(n),r=int(r),p=int(p),maxmem=64*1024*1024,dklen=32)
  return secrets.compare_digest(actual.hex(),key)
 except (ValueError,AttributeError):return False

DUMMY=hash_password(secrets.token_urlsafe(32))

def initialize(db):
 with db() as c:
  columns={x['name'] for x in c.execute('PRAGMA table_info(users)')}
  for col,definition in [('username','TEXT'),('password_hash','TEXT'),('recovery_hash','TEXT'),('role',"TEXT NOT NULL DEFAULT 'user'"),('status',"TEXT NOT NULL DEFAULT 'active'"),('created_at','INTEGER NOT NULL DEFAULT 0')]:
   if col not in columns:c.execute(f'ALTER TABLE users ADD COLUMN {col} {definition}')
  c.executescript('''CREATE UNIQUE INDEX IF NOT EXISTS account_username ON users(username);
  CREATE TABLE IF NOT EXISTS auth_sessions(token_hash TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),created INTEGER,expires INTEGER,client TEXT);
  CREATE INDEX IF NOT EXISTS auth_session_user ON auth_sessions(user_id);
  CREATE TABLE IF NOT EXISTS auth_rate(bucket TEXT PRIMARY KEY,start INTEGER,count INTEGER);
  CREATE TABLE IF NOT EXISTS auth_migrations(name TEXT PRIMARY KEY);
  CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor_id TEXT,action TEXT,target_id TEXT,created INTEGER);
  CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY,user_id TEXT REFERENCES users(id),text TEXT,status TEXT DEFAULT 'open',created INTEGER);''')
  if not c.execute("SELECT 1 FROM auth_migrations WHERE name='legacy_sessions_v1'").fetchone():
   stamp=int(time.time())
   for row in c.execute('SELECT token,user_id FROM sessions'):
    c.execute('INSERT OR IGNORE INTO auth_sessions VALUES(?,?,?,?,?)',(digest(row['token']),row['user_id'],stamp,stamp+TTL,'legacy'))
   c.execute('DELETE FROM sessions');c.execute("INSERT INTO auth_migrations VALUES('legacy_sessions_v1')")

def username(value):
 if not isinstance(value,str) or not value:raise ValidationError('请填写用户名')
 if not 3<=len(value)<=32:raise ValidationError('用户名需为 3–32 个字符')
 if not re.fullmatch(r'[A-Za-z0-9_]+',value):raise ValidationError('用户名只能使用英文字母、数字或下划线，不能包含空格或中文')
 return value.lower()

def public(user):return {k:user[k] for k in ['id','name','username','avatar','theme','language','role','status']}

def session_token(headers):
 bearer=headers.get('Authorization','')
 if bearer.startswith('Bearer ') and bearer[7:] not in ['','cookie','null','undefined']:return bearer[7:],'bearer'
 try:
  cookie=SimpleCookie();cookie.load(headers.get('Cookie',''))
  return (cookie[COOKIE].value,'cookie') if COOKIE in cookie else ('','none')
 except Exception:return '','none'

def current(c,headers):
 token,_=session_token(headers)
 if not token:return None
 return c.execute('SELECT u.* FROM users u JOIN auth_sessions s ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.status=?',(digest(token),int(time.time()),'active')).fetchone()

def cookie(value,clear=False):
 return f'{COOKIE}={value}; Path=/; Max-Age={0 if clear else WEB_TTL}; HttpOnly; SameSite=Lax'+('; Secure' if os.environ.get('FIT_SECURE_COOKIE')=='1' else '')

def issue(c,user,body):
 stamp=int(time.time());token=secrets.token_urlsafe(32);client='mini' if body.get('client')=='mini' else 'web';ttl=TTL if client=='mini' else WEB_TTL
 c.execute('DELETE FROM auth_sessions WHERE expires<=?',(stamp,));c.execute('INSERT INTO auth_sessions VALUES(?,?,?,?,?)',(digest(token),user['id'],stamp,stamp+ttl,client))
 result={'user':public(user),'expiresAt':stamp+ttl}
 if client=='mini':result['token']=token
 return result,[] if client=='mini' else [('Set-Cookie',cookie(token))]

def limited(c,action,key,limit,seconds):
 bucket=digest(action+':'+str(key));stamp=int(time.time());row=c.execute('SELECT * FROM auth_rate WHERE bucket=?',(bucket,)).fetchone()
 if row and stamp-row['start']<seconds:
  if row['count']>=limit:return True
  c.execute('UPDATE auth_rate SET count=count+1 WHERE bucket=?',(bucket,))
 else:c.execute('INSERT OR REPLACE INTO auth_rate VALUES(?,?,?)',(bucket,stamp,1))
 c.execute('DELETE FROM auth_rate WHERE start<?',(stamp-86400,));c.commit();return False

def audit(c,actor,action,target=''):
 c.execute('INSERT INTO audit(actor_id,action,target_id,created) VALUES(?,?,?,?)',(actor,action,target,int(time.time())))

def routes(c,path,method,body,headers,ip):
 """Return (status, JSON, headers), or None when business routes should handle it."""
 def result(status,data,extra=None):return status,data,extra or []
 def fail(status,text):return result(status,{'error':text})
 user=current(c,headers)
 auth_posts={'/api/auth/register','/api/auth/login','/api/auth/admin-login','/api/auth/recover','/api/auth/bind','/api/auth/password','/api/auth/recovery/rotate'}
 if method=='POST' and path in auth_posts:
  action=path.rsplit('/',1)[-1]
  if action=='admin-login':action='login'
  if limited(c,action+':ip',ip,100 if action=='login' else 20,900):return fail(429,'操作过于频繁，请 15 分钟后再试')
  account=body.get('username','')
  if isinstance(account,str) and limited(c,action+':account',account.lower(),15 if action=='login' else 6,900):return fail(429,'操作过于频繁，请 15 分钟后再试')
 if path=='/api/auth/session' and method=='GET':
  if not user:return fail(401,'请先登录')
  token,source=session_token(headers);extra=[]
  if source=='cookie':
   stamp=int(time.time())
   renewed=c.execute('UPDATE auth_sessions SET expires=? WHERE token_hash=? AND user_id=? AND client=? AND expires>?',(stamp+WEB_TTL,digest(token),user['id'],'web',stamp))
   if not renewed.rowcount:return fail(401,'请先登录')
   c.commit();extra=[('Set-Cookie',cookie(token))]
  return result(200,{'user':public(user)},extra)
 if path in ['/api/auth/register','/api/auth/bind'] and method=='POST':
  binding=path.endswith('/bind')
  if binding:
   if not user:return fail(401,'请先登录')
   if user['username']:return fail(409,'当前身份已绑定账号')
  elif body.get('invite')!=os.environ.get('FIT_INVITE','friends2026'):return fail(403,'邀请码不正确')
  account=username(body.get('username'));password=valid_password(body.get('password'),account)
  name=user['name'] if binding else body.get('name','')
  name=nickname(name)
  if c.execute('SELECT 1 FROM users WHERE username=?',(account,)).fetchone():return fail(409,'该用户名暂不可用，请更换')
  encoded=hash_password(password);recovery=secrets.token_urlsafe(24);uid=user['id'] if binding else secrets.token_hex(12)
  if binding:
   c.execute('UPDATE users SET username=?,password_hash=?,recovery_hash=? WHERE id=?',(account,encoded,digest(recovery),uid));c.execute('DELETE FROM auth_sessions WHERE user_id=?',(uid,))
  else:
   c.execute('INSERT INTO users(id,name,secret,username,password_hash,recovery_hash,created_at) VALUES(?,?,?,?,?,?,?)',(uid,name.strip(),digest(secrets.token_urlsafe(32)),account,encoded,digest(recovery),int(time.time())))
  user=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone();payload,extra=issue(c,user,body);payload['recoveryCode']=recovery;audit(c,uid,'account.bind' if binding else 'account.register',uid);c.commit();return result(201,payload,extra)
 if path in ['/api/auth/login','/api/auth/admin-login'] and method=='POST':
  admin_login=path.endswith('/admin-login')
  try:account=username(body.get('username'))
  except ValidationError:return fail(401,'账号密码错误')
  candidate=c.execute('SELECT * FROM users WHERE username=?',(account,)).fetchone()
  good=verify_password(body.get('password'),candidate['password_hash'] if candidate and candidate['password_hash'] else DUMMY)
  if not candidate or not good or candidate['status']!='active' or (admin_login and candidate['role']!='admin'):
   return fail(401,'账号密码错误')
  if candidate['role']=='admin' and body.get('client')=='mini':return fail(403,'请在网页管理后台登录')
  payload,extra=issue(c,candidate,body);audit(c,candidate['id'],'account.login',candidate['id']);c.commit();return result(200,payload,extra)
 if path=='/api/auth/recover' and method=='POST':
  account=username(body.get('username'));password=valid_password(body.get('password'),account);code=body.get('recoveryCode','');candidate=c.execute('SELECT * FROM users WHERE username=?',(account,)).fetchone()
  if not isinstance(code,str) or len(code)>100:return fail(400,'账号或恢复码无效')
  recovery_hash=digest(code.strip())
  if not candidate or candidate['status']!='active' or not candidate['recovery_hash'] or not secrets.compare_digest(recovery_hash,candidate['recovery_hash']):return fail(400,'账号或恢复码无效')
  encoded=hash_password(password);new_code=secrets.token_urlsafe(24)
  cur=c.execute('UPDATE users SET password_hash=?,recovery_hash=? WHERE id=? AND recovery_hash=?',(encoded,digest(new_code),candidate['id'],recovery_hash))
  if cur.rowcount!=1:return fail(400,'账号或恢复码无效')
  c.execute('DELETE FROM auth_sessions WHERE user_id=?',(candidate['id'],));audit(c,candidate['id'],'account.recover',candidate['id']);c.commit();return result(200,{'ok':True,'recoveryCode':new_code},[('Set-Cookie',cookie('',True))])
 if path in ['/api/auth/logout','/api/auth/logout-all'] and method=='POST':
  token,_=session_token(headers)
  if path.endswith('logout-all'):
   if not user:return fail(401,'请先登录')
   c.execute('DELETE FROM auth_sessions WHERE user_id=?',(user['id'],));audit(c,user['id'],'account.logout-all',user['id'])
  else:c.execute('DELETE FROM auth_sessions WHERE token_hash=?',(digest(token),))
  c.commit();return result(200,{'ok':True},[('Set-Cookie',cookie('',True))])
 if path in ['/api/auth/password','/api/auth/recovery/rotate'] and method=='POST':
  if not user:return fail(401,'请先登录')
  if user['role']=='admin' and body.get('client')=='mini':return fail(403,'请在网页管理后台登录')
  if not user['username']:return fail(400,'请先为当前身份绑定账号')
  if not verify_password(body.get('currentPassword'),user['password_hash']):return fail(400,'当前密码不正确')
  if path.endswith('/password'):
   password=valid_password(body.get('password'),user['username']);encoded=hash_password(password)
   changed=c.execute('UPDATE users SET password_hash=? WHERE id=? AND password_hash=?',(encoded,user['id'],user['password_hash']))
   if changed.rowcount!=1:return fail(409,'账号已更新，请重新登录')
   c.execute('DELETE FROM auth_sessions WHERE user_id=?',(user['id'],));payload,extra=issue(c,user,body);audit(c,user['id'],'account.password',user['id']);c.commit();return result(200,payload,extra)
  code=secrets.token_urlsafe(24);c.execute('UPDATE users SET recovery_hash=? WHERE id=?',(digest(code),user['id']));audit(c,user['id'],'account.recovery.rotate',user['id']);c.commit();return result(200,{'recoveryCode':code})
 if user and user['role']=='admin' and path!='/api/health' and not path.startswith('/api/admin/'):
  return fail(403,'请在管理后台操作')
 if path=='/api/feedback' and method=='POST':
  if not user:return fail(401,'请先登录')
  text=body.get('text')
  if not isinstance(text,str) or not 1<=len(text.strip())<=1000:raise ValueError('反馈需为 1–1000 个字符')
  if limited(c,'feedback',user['id'],10,3600):return fail(429,'操作过于频繁，请稍后再试')
  c.execute('INSERT INTO feedback(user_id,text,created) VALUES(?,?,?)',(user['id'],text.strip(),int(time.time())));c.commit();return result(201,{'ok':True})
 if path.startswith('/api/admin/'):
  if not user:return fail(401,'请先登录')
  if user['role']!='admin':return fail(403,'无管理员权限')
  if path=='/api/admin/circles' and method=='GET':return result(200,{'circles':[],'supportsCircles':False})
  if path=='/api/admin/users' and method=='GET':
   return result(200,[{k:row[k] for k in ['id','name','username','avatar','role','status','created_at']} for row in c.execute('SELECT * FROM users ORDER BY created_at DESC,id LIMIT 500')])
  if path=='/api/admin/feedback' and method=='GET':return result(200,[dict(row) for row in c.execute('SELECT f.*,u.name FROM feedback f JOIN users u ON f.user_id=u.id ORDER BY f.id DESC LIMIT 200')])
  if path=='/api/admin/audit' and method=='GET':return result(200,[dict(row) for row in c.execute('SELECT id,actor_id,action,target_id,created FROM audit ORDER BY id DESC LIMIT 200')])
  if method=='POST':
   if limited(c,'admin-action',user['id'],30,900):return fail(429,'操作过于频繁，请稍后再试')
   if not verify_password(body.get('currentPassword'),user['password_hash']):return fail(400,'当前密码不正确')
   if path=='/api/admin/users/status':
    uid=body.get('userId');status=body.get('status')
    target=c.execute('SELECT id,role FROM users WHERE id=?',(uid,)).fetchone()
    if not target:return fail(404,'用户不存在')
    if target['role']=='admin' or uid==user['id']:return fail(400,'不能通过此入口停用管理员')
    if status not in ['active','disabled']:raise ValueError('状态无效')
    c.execute('UPDATE users SET status=? WHERE id=?',(status,uid))
    if status=='disabled':c.execute('DELETE FROM auth_sessions WHERE user_id=?',(uid,))
    audit(c,user['id'],'admin.user.'+status,uid);c.commit();return result(200,{'ok':True})
   if path=='/api/admin/feedback/status':
    status=body.get('status');fid=body.get('id')
    if status not in ['open','resolved'] or type(fid)!=int:raise ValueError('反馈无效')
    cur=c.execute('UPDATE feedback SET status=? WHERE id=?',(status,fid))
    if not cur.rowcount:return fail(404,'反馈不存在')
    audit(c,user['id'],'admin.feedback.'+status,str(fid));c.commit();return result(200,{'ok':True})
  return fail(404,'接口不存在')
 return None
