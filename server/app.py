import os, json, sqlite3, secrets, base64, re, hashlib
import auth
import meals
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT=Path(__file__).resolve().parents[1]
DATA=Path(os.environ.get('FIT_DATA', ROOT/'server/data')); DATA.mkdir(parents=True,exist_ok=True)
TZ=timezone(timedelta(hours=8))
@contextmanager
def db():
 c=sqlite3.connect(DATA/'fitness.db',timeout=10);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
 try:
  with c:yield c
 finally:c.close()
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,secret TEXT UNIQUE NOT NULL);
 CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id));
 CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),mime TEXT,data BLOB);
 CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY,user_id TEXT REFERENCES users(id),kind TEXT,minutes INTEGER,note TEXT,photo TEXT REFERENCES photos(id),created TEXT,day TEXT,UNIQUE(user_id,day));
 CREATE TABLE IF NOT EXISTS likes(post_id INTEGER REFERENCES posts(id),user_id TEXT REFERENCES users(id),PRIMARY KEY(post_id,user_id));
 CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY,post_id INTEGER REFERENCES posts(id),user_id TEXT REFERENCES users(id),text TEXT,created TEXT);
 CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,user_id TEXT REFERENCES users(id),text TEXT,created TEXT);''')
with db() as c:
 columns={x['name'] for x in c.execute('PRAGMA table_info(users)')}
 for column,definition in [('avatar',"TEXT DEFAULT ''"),('theme',"TEXT DEFAULT 'light'"),('language',"TEXT DEFAULT 'zh'")]:
  if column not in columns:c.execute(f'ALTER TABLE users ADD COLUMN {column} {definition}')
 if 'guide_pending' not in columns:
  c.execute('ALTER TABLE users ADD COLUMN guide_pending INTEGER NOT NULL DEFAULT 1')
  c.execute('UPDATE users SET guide_pending=0')
 c.execute('CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY,user_id TEXT REFERENCES users(id),day TEXT,kind TEXT,minutes INTEGER,note TEXT,done INTEGER DEFAULT 0)')
 c.execute('CREATE INDEX IF NOT EXISTS plans_owner_day ON plans(user_id,day)')
 c.execute('CREATE TABLE IF NOT EXISTS meals(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id) ON DELETE CASCADE,day TEXT,slot INTEGER,items TEXT,photo TEXT,created INTEGER)')
 c.execute('CREATE INDEX IF NOT EXISTS meals_owner_day ON meals(user_id,day)')
auth.initialize(db)
def now(): return datetime.now(TZ).isoformat(timespec='seconds')
def clean(v,n):
 if not isinstance(v,str) or not v.strip() or len(v.strip())>n: raise ValueError('内容为空或超过长度限制')
 return v.strip()
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def send(self,status,obj=None,mime='application/json; charset=utf-8',extra=None):
  raw=json.dumps(obj,ensure_ascii=False).encode() if mime.startswith('application/json') else obj
  self.send_response(status)
  for key,value in extra or []:self.send_header(key,value)
  self.send_header('Cache-Control','no-store' if self.path.startswith('/api/') else 'no-cache')
  self.send_header('Referrer-Policy','no-referrer')
  self.send_header('X-Frame-Options','DENY')
  self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
  self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(raw))); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
 def do_GET(self): self.handle_request('GET')
 def do_POST(self): self.handle_request('POST')
 def handle_request(self,method):
  path=urlparse(self.path).path
  try:
   if not path.startswith('/api/'):
    files={'/meals.js':'meals.js','/meals.css':'meals.css','/':'index.html','/admin':'admin.html','/admin/':'admin.html','/admin.css':'admin.css','/admin.js':'admin.js','/style.css':'style.css','/app.js':'app.js','/auth-validation.js':'auth-validation.js','/account.js':'account.js','/circles.js':'circles.js','/moments.js':'moments.js','/messenger.js':'messenger.js','/experience.js':'experience.js','/community.js':'community.js'}
    if re.fullmatch(r'/assets/(?:icons|rewards)/[a-z0-9-]+\.svg',path):
     asset=ROOT/'web'/path.lstrip('/')
     return self.send(200,asset.read_bytes(),'image/svg+xml') if asset.is_file() else self.send(404,{'error':'图标不存在'})
    if path not in files:return self.send(404,{'error':'页面不存在'})
    f=ROOT/'web'/files[path]; return self.send(200,f.read_bytes(),{'html':'text/html; charset=utf-8','css':'text/css','js':'text/javascript'}[f.suffix[1:]])
   body={}
   if method=='POST':
    size=int(self.headers.get('Content-Length','0'))
    if size<0:return self.send(400,{'error':'请求格式错误'})
    if size>8*1024*1024:return self.send(413,{'error':'图片过大，请选择小于 5MB 的图片'})
    body=json.loads(self.rfile.read(size) or '{}')
    if not isinstance(body,dict):raise ValueError('请求格式错误')
   if method=='POST':
    origin=self.headers.get('Origin')
    expected=os.environ.get('FIT_ORIGIN') or ('https' if os.environ.get('FIT_SECURE_COOKIE')=='1' else 'http')+'://'+self.headers.get('Host','')
    if origin and origin!=expected:return self.send(403,{'error':'请求来源无效'})
    _,source=auth.session_token(self.headers)
    if source=='cookie' and self.headers.get('X-Fit-Client')!='web':return self.send(403,{'error':'请求来源无效'})
   with db() as c:
    auth_result=auth.routes(c,path,method,body,self.headers,self.client_address[0])
    if auth_result:
     status,payload,extra=auth_result;return self.send(status,payload,extra=extra)
    if path=='/api/health':return self.send(200,{'ok':True})
    if path=='/api/login' and method=='POST':
     if os.environ.get('FIT_ALLOW_LEGACY_LOGIN')!='1':return self.send(410,{'error':'设备登录已停用，请使用用户名密码登录'})
     invite=os.environ.get('FIT_INVITE','friends2026')
     if body.get('invite')!=invite:return self.send(403,{'error':'邀请码不正确'})
     name=clean(body.get('name'),16); secret=body.get('secret','')
     if not re.fullmatch(r'[A-Za-z0-9_-]{24,100}',secret):raise ValueError('设备凭证无效')
     digest=hashlib.sha256(secret.encode()).hexdigest(); u=c.execute('SELECT * FROM users WHERE secret=?',(digest,)).fetchone()
     if u and (u['username'] or u['status']!='active'):return self.send(403,{'error':'请使用用户名密码登录'})
     uid=u['id'] if u else secrets.token_hex(12)
     if not u:c.execute('INSERT INTO users(id,name,secret) VALUES(?,?,?)',(uid,name,digest))
     token=secrets.token_urlsafe(32);stamp=int(auth.time.time());c.execute('INSERT INTO auth_sessions VALUES(?,?,?,?,?)',(auth.digest(token),uid,stamp,stamp+auth.TTL,'legacy'));c.commit()
     return self.send(200,{'token':token,'user':{'id':uid,'name':u['name'] if u else name}})
    u=auth.current(c,self.headers)
    if not u:return self.send(401,{'error':'请先登录'})
    uid=u['id']
    if path=='/api/guide/claim' and method=='POST':
     claimed=body.get('account')==uid and c.execute('UPDATE users SET guide_pending=0 WHERE id=? AND guide_pending=1',(uid,)).rowcount
     return self.send(200,{'show':bool(claimed)})
    if path.startswith('/api/meals'):
     return self.send(*meals.route(uid,self.path,method,body,db=c))
    if path.startswith('/api/photos/') and method=='GET':
     p=c.execute('SELECT * FROM photos WHERE id=?',(path.split('/')[-1],)).fetchone()
     return self.send(200,bytes(p['data']),p['mime']) if p else self.send(404,{'error':'照片不存在'})
    if path=='/api/photos' and method=='POST':
     raw=base64.b64decode(body.get('data',''),validate=True)
     if not 0<len(raw)<=5*1024*1024:raise ValueError('图片需小于 5MB')
     mime='image/jpeg' if raw.startswith(b'\xff\xd8\xff') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else None
     if not mime:raise ValueError('请使用 JPG 或 PNG 图片')
     pid=secrets.token_hex(16);c.execute('INSERT INTO photos VALUES(?,?,?,?)',(pid,uid,mime,raw));c.commit();return self.send(201,{'id':pid})
    if path=='/api/profile' and method=='POST':
     name=clean(body.get('name',u['name']),16);theme=body.get('theme',u['theme']);language=body.get('language',u['language']);avatar=body.get('avatar',u['avatar'])
     if theme not in ['light','dark'] or language not in ['zh','en']:raise ValueError('设置无效')
     if avatar and not c.execute('SELECT 1 FROM photos WHERE id=? AND user_id=?',(avatar,uid)).fetchone():raise ValueError('头像无效')
     c.execute('UPDATE users SET name=?,avatar=?,theme=?,language=? WHERE id=?',(name,avatar,theme,language,uid));c.commit()
     return self.send(200,{'id':uid,'name':name,'avatar':avatar,'theme':theme,'language':language})
    if path=='/api/circle/today' and method=='GET':
     day=datetime.now(TZ).date().isoformat()
     posts=[dict(row) for row in c.execute('SELECT p.*,u.name,u.avatar FROM posts p JOIN users u ON p.user_id=u.id WHERE p.day=? ORDER BY p.id DESC',(day,))]
     return self.send(200,{'day':day,'count':len(posts),'checkedIn':any(p['user_id']==uid for p in posts),'posts':posts})
    if path=='/api/rankings' and method=='GET':
     today=datetime.now(TZ).date();board=[]
     for person in c.execute('SELECT id,name,avatar FROM users'):
      rows=c.execute('SELECT day,minutes FROM posts WHERE user_id=? ORDER BY day',(person['id'],)).fetchall();days={r['day'] for r in rows}
      cursor=today if today.isoformat() in days else today-timedelta(days=1);streak=0
      while cursor.isoformat() in days:streak+=1;cursor-=timedelta(days=1)
      longest=run=0;previous=None
      for row in rows:
       day=datetime.fromisoformat(row['day']).date();run=run+1 if previous and day-previous==timedelta(days=1) else 1;longest=max(longest,run);previous=day
      minutes=sum(row['minutes'] for row in rows if row['day']==today.isoformat())
      board.append({**dict(person),'streak':streak,'longest':longest,'minutes':minutes})
     return self.send(200,{'day':today.isoformat(),'streak':sorted([x for x in board if x['longest']>0],key=lambda x:(-x['longest'],x['id'])),'today':sorted([x for x in board if x['minutes']>0],key=lambda x:(-x['minutes'],x['id']))})
    if path=='/api/plans' and method=='GET':
     month=parse_qs(urlparse(self.path).query).get('month',[datetime.now(TZ).strftime('%Y-%m')])[0]
     if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise ValueError('月份无效')
     return self.send(200,[dict(x) for x in c.execute('SELECT id,day,kind,minutes,note,done FROM plans WHERE user_id=? AND day LIKE ? ORDER BY day,id',(uid,month+'-%'))])
    if path=='/api/plans' and method=='POST':
     plan_id=body.get('id')
     if plan_id is not None:
      if type(plan_id)!=int:raise ValueError('计划无效')
      if not c.execute('SELECT 1 FROM plans WHERE id=? AND user_id=?',(plan_id,uid)).fetchone():return self.send(404,{'error':'计划不存在'})
      if body.get('action')=='delete':
       c.execute('DELETE FROM plans WHERE id=? AND user_id=?',(plan_id,uid));c.commit();return self.send(200,{'ok':True})
     day=clean(body.get('day'),10)
     if datetime.strptime(day,'%Y-%m-%d').strftime('%Y-%m-%d')!=day:raise ValueError('日期无效')
     kind=clean(body.get('kind'),20);minutes=body.get('minutes');note=body.get('note','');done=body.get('done',0)
     if kind not in ['力量训练','跑步','骑行','瑜伽','其他运动'] or type(minutes)!=int or not 1<=minutes<=600 or not isinstance(note,str) or len(note)>300 or type(done)!=int or done not in [0,1]:raise ValueError('计划内容无效')
     if plan_id is None:
      cur=c.execute('INSERT INTO plans(user_id,day,kind,minutes,note,done) VALUES(?,?,?,?,?,?)',(uid,day,kind,minutes,note,done));plan_id=cur.lastrowid
     else:c.execute('UPDATE plans SET day=?,kind=?,minutes=?,note=?,done=? WHERE id=? AND user_id=?',(day,kind,minutes,note,done,plan_id,uid))
     c.commit();return self.send(200,{'id':plan_id,'ok':True})
    if path=='/api/posts' and method=='GET':
     posts=[]
     for row in c.execute('SELECT p.*,u.name FROM posts p JOIN users u ON p.user_id=u.id ORDER BY p.id DESC LIMIT 100'):
      p=dict(row);p['likes']=c.execute('SELECT count(*) FROM likes WHERE post_id=?',(p['id'],)).fetchone()[0];p['liked']=bool(c.execute('SELECT 1 FROM likes WHERE post_id=? AND user_id=?',(p['id'],uid)).fetchone())
      p['comments']=[dict(x) for x in c.execute('SELECT c.*,u.name FROM comments c JOIN users u ON c.user_id=u.id WHERE post_id=? ORDER BY c.id',(p['id'],))];posts.append(p)
     return self.send(200,posts)
    if path=='/api/posts' and method=='POST':
     kind=clean(body.get('kind'),20)
     if kind not in ['力量训练','跑步','骑行','瑜伽','其他运动']:raise ValueError('请选择运动类型')
     minutes=body.get('minutes')
     if type(minutes)!=int or not 1<=minutes<=600:raise ValueError('运动时长应为 1–600 分钟')
     note=body.get('note','')
     if not isinstance(note,str) or len(note)>300:raise ValueError('感想最多 300 字')
     photo=body.get('photo')
     if not c.execute('SELECT 1 FROM photos WHERE id=? AND user_id=?',(photo,uid)).fetchone():raise ValueError('请先上传自己的训练照片')
     c.execute('INSERT INTO posts(user_id,kind,minutes,note,photo,created,day) VALUES(?,?,?,?,?,?,?)',(uid,kind,minutes,note,photo,now(),datetime.now(TZ).date().isoformat()));c.commit();return self.send(201,{'ok':True})
    match=re.fullmatch(r'/api/posts/(\d+)/(like|comments)',path)
    if match and method=='POST':
     pid=int(match[1])
     if not c.execute('SELECT 1 FROM posts WHERE id=?',(pid,)).fetchone():return self.send(404,{'error':'打卡不存在'})
     if match[2]=='like':
      if c.execute('SELECT 1 FROM likes WHERE post_id=? AND user_id=?',(pid,uid)).fetchone():c.execute('DELETE FROM likes WHERE post_id=? AND user_id=?',(pid,uid))
      else:c.execute('INSERT INTO likes VALUES(?,?)',(pid,uid))
     else:c.execute('INSERT INTO comments(post_id,user_id,text,created) VALUES(?,?,?,?)',(pid,uid,clean(body.get('text'),200),now()))
     c.commit();return self.send(200,{'ok':True})
    if path=='/api/messages':
     if method=='POST':c.execute('INSERT INTO messages(user_id,text,created) VALUES(?,?,?)',(uid,clean(body.get('text'),500),now()));c.commit();return self.send(201,{'ok':True})
     return self.send(200,[dict(x) for x in c.execute('SELECT m.*,u.name FROM (SELECT * FROM messages ORDER BY id DESC LIMIT 100) m JOIN users u ON m.user_id=u.id ORDER BY m.id')])
    if path=='/api/me' and method=='GET':
     rows=[dict(x) for x in c.execute('SELECT day,minutes,kind FROM posts WHERE user_id=? ORDER BY day DESC',(uid,))]
     days={x['day'] for x in rows};today=datetime.now(TZ).date(); cursor=today if today.isoformat() in days else today-timedelta(days=1);streak=0
     while cursor.isoformat() in days:streak+=1;cursor-=timedelta(days=1)
     return self.send(200,{'id':uid,'name':u['name'],'days':len(rows),'minutes':sum(x['minutes'] for x in rows),'streak':streak,'avatar':u['avatar'],'theme':u['theme'],'language':u['language'],'username':u['username'],'role':u['role'],'today':today.isoformat() in days,'records':rows})
    return self.send(404,{'error':'接口不存在'})
  except sqlite3.IntegrityError:return self.send(409,{'error':'该用户名暂不可用，请更换' if path in ['/api/auth/register','/api/auth/bind'] else '今天已经打卡，明天继续加油！'})
  except ValueError as e:return self.send(400,{'error':str(e) if path.startswith('/api/auth/') else '输入无效，请检查内容、图片与时长'})
  except (TypeError,KeyError):return self.send(400,{'error':'输入无效，请检查内容、图片与时长'})
  except Exception:return self.send(500,{'error':'服务暂时不可用，请重试'})
if __name__=='__main__':
 host=os.environ.get('FIT_HOST','127.0.0.1');port=int(os.environ.get('PORT','8787'))
 print(f'今天你练了嘛 → http://{host}:{port}',flush=True);ThreadingHTTPServer((host,port),Handler).serve_forever()
