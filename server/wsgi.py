"""Production HTTP adapter; business routes remain shared with the local server."""
from email.message import Message
from io import BytesIO
import json
import os
if os.environ.get("FIT_BACKEND") in ("cloudbase","postgrest"):
 import cloud_app as app
else:
 import app

class Request(app.Handler):
 def send(self,status,obj=None,mime='application/json; charset=utf-8',extra=None):
  raw=json.dumps(obj,ensure_ascii=False).encode() if mime.startswith('application/json') else obj
  headers=list(extra or [])+[
   ('Content-Type',mime),('Content-Length',str(len(raw))),
   ('Cache-Control','no-store' if self.path.startswith('/api/') else 'no-cache'),
   ('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),
   ('X-Content-Type-Options','nosniff'),
   ('Content-Security-Policy',"default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")]
  self.result=(status,headers,raw)

def application(environ,start_response):
 request=Request.__new__(Request)
 request.path=environ.get('PATH_INFO','/')
 if environ.get('QUERY_STRING'):request.path+='?'+environ['QUERY_STRING']
 request.headers=Message()
 for key,value in environ.items():
  if key.startswith('HTTP_'):request.headers[key[5:].replace('_','-')]=value
 for key in ('CONTENT_TYPE','CONTENT_LENGTH'):
  if environ.get(key):request.headers[key.replace('_','-')]=environ[key]
 request.rfile=environ.get('wsgi.input',BytesIO())
 peer=environ.get('REMOTE_ADDR','unknown')
 # Only the local Nginx proxy may supply the actual peer for login limits.
 if peer=='127.0.0.1' and os.environ.get('FIT_LOCAL_PROXY')=='1':
  peer=environ.get('HTTP_X_REAL_IP') or peer
 request.client_address=(peer,0)
 method=environ.get('REQUEST_METHOD','GET')
 if method not in ('GET','POST'):
  request.send(405,{'error':'请求方法不支持'},extra=[('Allow','GET, POST')])
 else:request.handle_request(method)
 status,headers,body=request.result
 from http import HTTPStatus
 start_response(f'{status} {HTTPStatus(status).phrase}',headers)
 return [body]
