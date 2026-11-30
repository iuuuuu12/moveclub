"""Run interactively on this machine; secrets never belong in chat or client files."""
import getpass,os,re,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 target=ROOT/'.env.local'
 if not target.exists():raise SystemExit('请先初始化本地后端配置。')
 appid=input('小程序 AppID：').strip()
 if not re.fullmatch(r'wx[0-9a-f]{16}',appid):raise SystemExit('AppID格式不正确，未修改配置。')
 secret=getpass.getpass('AppSecret（输入不会显示；不要粘贴到聊天）：').strip()
 if not re.fullmatch(r'[A-Za-z0-9]{16,128}',secret):raise SystemExit('密钥格式不正确，未修改配置。')
 values=dict(line.split('=',1) for line in target.read_text().splitlines() if line and not line.startswith('#'))
 values.update(FIT_WECHAT_APPID=appid,FIT_WECHAT_SECRET=secret,FIT_WECHAT_LOGIN_ENABLED='1')
 fd,name=tempfile.mkstemp(prefix='.wechat-config-',dir=ROOT)
 try:
  os.fchmod(fd,0o600)
  with os.fdopen(fd,'w') as out:out.write(''.join(k+'='+v+'\n' for k,v in values.items()))
  os.replace(name,target)
 finally:
  if Path(name).exists():Path(name).unlink()
 print('已保存到本机受保护配置文件。需重建app容器以载入，随后才能验证真实微信登录。')
if __name__=='__main__':main()
