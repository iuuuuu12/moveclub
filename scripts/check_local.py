"""Explicit disposable integration checks against localhost only."""
import os,runpy,sys,secrets,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));from local import config
cfg=config()
os.environ.update(FIT_BACKEND='postgrest',FIT_POSTGREST_URL='http://127.0.0.1:18791',FIT_POSTGREST_TOKEN=cfg['FIT_POSTGREST_TOKEN'],FIT_SMOKE_URL='http://127.0.0.1:8790')
for key in ['CLOUDBASE_APIKEY','FIT_CLOUDBASE_ENV']:os.environ.pop(key,None)
server=None
if '--isolated-http' in sys.argv:
 # Same WSGI application + real local DB, a dedicated test IP bucket per run.
 # This leaves the interactive server's rate counters and production limits intact.
 from wsgiref.simple_server import make_server,WSGIRequestHandler
 sys.path.insert(0,str(ROOT/'server'));from wsgi import application
 bucket='local-integration-'+secrets.token_hex(8)
 class QuietHandler(WSGIRequestHandler):
  def log_message(self,*args):pass
 def isolated(environ,start):
  environ['REMOTE_ADDR']=bucket
  return application(environ,start)
 server=make_server('127.0.0.1',0,isolated,handler_class=QuietHandler)
 base='http://127.0.0.1:'+str(server.server_port)
 os.environ.update(FIT_SMOKE_URL=base,FIT_ORIGIN=base)
 threading.Thread(target=server.serve_forever,daemon=True).start()
try:
 for name in ['circles_smoke.py','social_smoke.py','experience_smoke.py','workouts_smoke.py','details_smoke.py']:
  print('本地回归：'+name,flush=True);runpy.run_path(str(ROOT/'tests'/name),run_name='__main__')
finally:
 if server:server.shutdown();server.server_close()
