import unittest, subprocess, tempfile, os, sys, time, json, urllib.request, urllib.error, base64, socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Flow(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  with socket.socket() as s:s.bind(('127.0.0.1',0));cls.port=s.getsockname()[1]
  cls.env={**os.environ,'FIT_DATA':cls.tmp.name,'PORT':str(cls.port),'FIT_INVITE':'test-circle','FIT_ALLOW_LEGACY_LOGIN':'1'};cls.start()
 @classmethod
 def start(cls):
  cls.proc=subprocess.Popen([sys.executable,str(ROOT/'server/app.py')],env=cls.env,stdout=subprocess.DEVNULL)
  for _ in range(100):
   try:cls.req('/health');return
   except Exception:time.sleep(.03)
  raise RuntimeError('服务未启动')
 @classmethod
 def tearDownClass(cls):cls.proc.terminate();cls.proc.wait();cls.tmp.cleanup()
 @classmethod
 def req(cls,path,body=None,token=None):
  req=urllib.request.Request(f'http://localhost:{cls.port}/api'+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','Authorization':'Bearer '+(token or '')})
  try:
   with urllib.request.urlopen(req,timeout=3) as r:
    raw=r.read();return r.status,json.loads(raw) if 'json' in r.headers['Content-Type'] else raw
  except urllib.error.HTTPError as e:
   with e:return e.code,json.load(e)
 def test_full_flow(self):
  self.assertEqual(self.req('/posts')[0],401)
  self.assertEqual(self.req('/login',{'invite':'wrong','name':'甲','secret':'a'*32})[0],403)
  _,a=self.req('/login',{'invite':'test-circle','name':'甲','secret':'a'*32});ta=a['token']
  _,b=self.req('/login',{'invite':'test-circle','name':'乙','secret':'b'*32});tb=b['token']
  self.assertEqual(self.req('/photos',{'data':base64.b64encode(b'not-an-image').decode()},ta)[0],400)
  photo_bytes=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD1sAAAAASUVORK5CYII=')
  _,photo=self.req('/photos',{'data':base64.b64encode(photo_bytes).decode()},ta)
  p={'kind':'跑步','minutes':30,'note':'今天开始！','photo':photo['id']}
  self.assertEqual(self.req('/posts',p,tb)[0],400)
  self.assertEqual(self.req('/posts',{**p,'minutes':0},ta)[0],400)
  self.assertEqual(self.req('/posts',p,ta)[0],201)
  self.assertEqual(self.req('/posts',p,ta)[0],409)
  _,posts=self.req('/posts',token=tb);pid=posts[0]['id']
  self.assertEqual(self.req('/photos/'+photo['id'])[0],401)
  self.assertEqual(self.req('/photos/'+photo['id'],token=tb)[1],photo_bytes)
  self.req(f'/posts/{pid}/like',{},tb);self.req(f'/posts/{pid}/comments',{'text':'一起加油'},tb)
  _,posts=self.req('/posts',token=ta);self.assertEqual(posts[0]['likes'],1);self.assertEqual(posts[0]['comments'][0]['text'],'一起加油')
  self.req(f'/posts/{pid}/like',{},tb);self.assertEqual(self.req('/posts',token=ta)[1][0]['likes'],0)
  self.assertEqual(self.req('/messages',{'text':' '},ta)[0],400)
  self.req('/messages',{'text':'明天一起练吗？'},ta)
  self.assertEqual(self.req('/messages',token=tb)[1][0]['text'],'明天一起练吗？')
  _,me=self.req('/me',token=ta);self.assertEqual((me['days'],me['minutes'],me['streak'],me['today']),(1,30,1,True))
  self.proc.terminate();self.proc.wait();self.start()
  self.assertEqual(self.req('/me',token=ta)[1]['days'],1)
  self.assertEqual(len(self.req('/messages',token=tb)[1]),1)
  _,again=self.req('/login',{'invite':'test-circle','name':'新名字','secret':'a'*32});self.assertEqual(again['user']['id'],a['user']['id'])
  self.assertEqual(self.req('/posts/999/comments',{'text':'不存在'},ta)[0],404)
 def test_legacy_account_binding(self):
  _,old=self.req('/login',{'invite':'test-circle','name':'旧记录绑定测试','secret':'e'*32});token=old['token']
  self.req('/plans',{'day':'2026-11-01','kind':'跑步','minutes':20,'note':'旧身份保留','done':0},token)
  status,bound=self.req('/auth/bind',{'username':'bound_legacy','password':'Bound-Strong-Passphrase-2026','client':'mini'},token)
  self.assertEqual(status,201);self.assertEqual(bound['user']['id'],old['user']['id'])
  self.assertEqual(self.req('/me',token=token)[0],401)
  self.assertEqual(self.req('/plans?month=2026-11',token=bound['token'])[1][0]['note'],'旧身份保留')
  self.assertEqual(self.req('/login',{'invite':'test-circle','name':'旧记录绑定测试','secret':'e'*32})[0],403)
  self.assertEqual(self.req('/auth/bind',{'username':'rebind_legacy','password':'Bound-Strong-Passphrase-2026','client':'mini'},bound['token'])[0],409)
 def test_circle_today(self):
  from datetime import datetime,timedelta,timezone
  import sqlite3
  self.assertEqual(self.req('/circle/today')[0],401)
  _,account=self.req('/login',{'invite':'test-circle','name':'今日圈子测试','secret':'f'*32});token=account['token']
  before=self.req('/circle/today',token=token)[1];self.assertFalse(before['checkedIn'])
  png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD1sAAAAASUVORK5CYII='
  _,photo=self.req('/photos',{'data':png},token)
  self.assertEqual(self.req('/posts',{'kind':'力量训练','minutes':35,'note':'练完了！','photo':photo['id']},token)[0],201)
  after=self.req('/circle/today',token=token)[1];self.assertTrue(after['checkedIn']);self.assertEqual(after['count'],before['count']+1)
  own=next(p for p in after['posts'] if p['user_id']==account['user']['id']);self.assertEqual((own['minutes'],own['note'],own['photo']),(35,'练完了！',photo['id']))
  yesterday=(datetime.now(timezone(timedelta(hours=8))).date()-timedelta(days=1)).isoformat()
  with sqlite3.connect(os.path.join(self.tmp.name,'fitness.db')) as con:
   con.execute('INSERT INTO posts(user_id,kind,minutes,note,photo,created,day) VALUES(?,?,?,?,?,?,?)',(account['user']['id'],'跑步',25,'昨天记录',photo['id'],yesterday+'T12:00:00+08:00',yesterday))
  con.close()
  result=self.req('/circle/today',token=token)[1];self.assertEqual(result['count'],after['count']);self.assertTrue(all(p['day']==result['day'] for p in result['posts']))
  _,friend=self.req('/login',{'invite':'test-circle','name':'围观朋友','secret':'g'*32})
  viewed=self.req('/circle/today',token=friend['token'])[1];self.assertFalse(viewed['checkedIn']);self.assertTrue(any(p['id']==own['id'] for p in viewed['posts']))
 def test_profile_plans_and_rankings(self):
  import sqlite3
  from datetime import datetime,timedelta,timezone
  _,c=self.req('/login',{'invite':'test-circle','name':'日历测试','secret':'c'*32});tc=c['token']
  _,d=self.req('/login',{'invite':'test-circle','name':'隔离测试','secret':'d'*32});td=d['token']
  self.assertEqual(self.req('/profile',{'name':'新昵称','theme':'dark','language':'en'},tc)[0],200)
  me=self.req('/me',token=tc)[1];self.assertEqual((me['name'],me['theme'],me['language']),('新昵称','dark','en'))
  self.assertEqual(self.req('/profile',{'language':'invalid'},tc)[0],400)
  self.assertEqual(self.req('/profile',{'name':' '},tc)[0],400)
  png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD1sAAAAASUVORK5CYII='
  _,photo=self.req('/photos',{'data':png},tc)
  self.assertEqual(self.req('/profile',{'avatar':photo['id']},td)[0],400)
  self.assertEqual(self.req('/profile',{'avatar':photo['id']},tc)[0],200)
  self.assertEqual(self.req('/me',token=tc)[1]['avatar'],photo['id'])
  payload={'day':'2026-10-16','kind':'力量训练','minutes':45,'note':'自用的训练计划','done':0}
  _,plan=self.req('/plans',payload,tc);pid=plan['id']
  self.assertEqual(len(self.req('/plans?month=2026-10',token=tc)[1]),1)
  self.assertEqual(self.req('/plans?month=2026-10',token=td)[1],[])
  self.assertEqual(self.req('/plans',{**payload,'id':pid,'done':1},td)[0],404)
  self.assertEqual(self.req('/plans',{'id':pid,'action':'delete'},td)[0],404)
  self.assertEqual(self.req('/plans',{**payload,'id':pid,'done':1},tc)[0],200)
  self.assertEqual(self.req('/plans?month=2026-10',token=tc)[1][0]['done'],1)
  self.assertEqual(self.req('/plans',{**payload,'day':'2026-02-30'},tc)[0],400)
  self.assertEqual(self.req('/plans?month=2026-13',token=tc)[0],400)
  self.assertEqual(self.req('/me',token=tc)[1]['days'],0)
  self.proc.terminate();self.proc.wait();self.start()
  self.assertEqual(self.req('/me',token=tc)[1]['name'],'新昵称')
  self.assertEqual(self.req('/me',token=tc)[1]['avatar'],photo['id'])
  self.assertEqual(self.req('/plans?month=2026-10',token=tc)[1][0]['done'],1)
  today=datetime.now(timezone(timedelta(hours=8))).date()
  with sqlite3.connect(os.path.join(self.tmp.name,'fitness.db')) as con:
   for delta in [0,1,2,3,10]:
    day=(today-timedelta(days=delta)).isoformat()
    con.execute('INSERT INTO posts(user_id,kind,minutes,note,photo,created,day) VALUES(?,?,?,?,?,?,?)',(c['user']['id'],'跑步',45,'测试记录',photo['id'],day+'T12:00:00+08:00',day))
  con.close()
  board=self.req('/rankings',token=tc)[1]
  self.assertEqual(next(x for x in board['streak'] if x['id']==c['user']['id'])['longest'],4)
  self.assertEqual(next(x for x in board['today'] if x['id']==c['user']['id'])['minutes'],45)
  self.assertEqual(self.req('/plans',{'id':pid,'action':'delete'},tc)[0],200)
  self.assertEqual(self.req('/plans?month=2026-10',token=tc)[1],[])
  self.assertEqual(self.req('/plans')[0],401)
if __name__=='__main__':unittest.main(verbosity=2)
