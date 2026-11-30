"""Threaded loopback-only preview; credentials stay in the protected runtime file."""
import os,json,sys,argparse
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server,WSGIServer,WSGIRequestHandler
parser=argparse.ArgumentParser();parser.add_argument('--runtime-config',type=Path,required=True);args=parser.parse_args()
import certifi
os.environ.update(json.loads(args.runtime_config.read_text()))
os.environ.update(SSL_CERT_FILE=certifi.where(),FIT_ORIGIN='http://127.0.0.1:8790',FIT_SECURE_COOKIE='0')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from wsgi import application
class Threaded(ThreadingMixIn,WSGIServer):daemon_threads=True
class Quiet(WSGIRequestHandler):
 def log_message(self,*args):pass
with make_server('127.0.0.1',8790,application,server_class=Threaded,handler_class=Quiet) as server:
 print('Local preview: http://127.0.0.1:8790/ (cloud data; loopback only)',flush=True)
 server.serve_forever()
