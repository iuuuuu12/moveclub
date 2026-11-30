"""Server-only WeChat code verification. Never returns the upstream session key."""
import json,os,re
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler

class WechatError(Exception):
 def __init__(self,status,message):self.status=status;self.message=message
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

def configuration():
 appid=os.environ.get('FIT_WECHAT_APPID','').strip()
 secret=os.environ.get('FIT_WECHAT_SECRET','').strip()
 enabled=os.environ.get('FIT_WECHAT_LOGIN_ENABLED')=='1'
 return appid,secret,enabled and bool(re.fullmatch(r'wx[0-9a-f]{16}',appid)) and bool(secret)

def exchange(code):
 appid,secret,ready=configuration()
 if not ready:raise WechatError(503,'微信登录尚未配置，请稍后再试')
 if not isinstance(code,str) or not 1<=len(code)<=256 or not re.fullmatch(r'[A-Za-z0-9_-]+',code):
  raise WechatError(400,'微信登录凭证无效，请重新点击登录')
 query=urlencode(dict(appid=appid,secret=secret,js_code=code,grant_type='authorization_code'))
 try:
  req=Request('https://api.weixin.qq.com/sns/jscode2session?'+query,headers={'Accept':'application/json'})
  with build_opener(NoRedirect()).open(req,timeout=10) as response:
   data=json.loads(response.read(16385))
 except Exception:
  # Exceptions can contain a URL with the secret; never log or propagate them.
  raise WechatError(502,'暂时无法验证微信身份，请稍后重试') from None
 if not isinstance(data,dict):raise WechatError(502,'微信身份验证暂不可用')
 if data.get('errcode'):
  if data['errcode'] in (40029,40163):raise WechatError(400,'微信登录凭证已失效，请重新点击登录')
  if data['errcode']==45011:raise WechatError(429,'微信登录过于频繁，请稍后再试')
  raise WechatError(502,'微信身份验证暂不可用')
 openid=data.get('openid')
 if not isinstance(openid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',openid) or not data.get('session_key'):
  raise WechatError(502,'微信身份验证结果无效')
 return appid,openid
