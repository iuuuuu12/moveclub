"""Human-operated first admin setup. No password arguments or default password."""
import getpass,json,os,secrets,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'server'),str(ROOT/'scripts')]
from deploy_cloudbase import call,ENV
import auth

def literal(value):return "'"+str(value).replace("'","''")+"'"

def statement(uid,password_hash,recovery_hash,stamp):
 values=[uid,'huohuo','huohuo',password_hash,recovery_hash]
 return """BEGIN;
 LOCK TABLE public.moveclub_live_users IN EXCLUSIVE MODE;
 DO $bootstrap$ BEGIN
 IF EXISTS(SELECT 1 FROM public.moveclub_live_users) THEN
 RAISE EXCEPTION 'live account database is not empty; initialization refused'; END IF;
 INSERT INTO public.moveclub_live_users(id,name,username,password_hash,recovery_hash,role,status,created_at)
 VALUES("""+','.join(map(literal,values))+",'admin','active',"+str(stamp)+");\n END $bootstrap$;\nCOMMIT;"

def main():
 print('初始化独立正式业务库；用户名固定为 huohuo。不会修改旧测试账号。')
 first=getpass.getpass('设置正式管理员密码（不会显示）：')
 second=getpass.getpass('再输入一次：')
 if first!=second:raise ValueError('两次输入的密码不一致，未写入。')
 auth.valid_password(first,'huohuo');password_hash=auth.hash_password(first)
 first=second=None
 recovery=secrets.token_urlsafe(24);uid=secrets.token_hex(12);stamp=int(time.time())
 # Store the recovery code before the network write, so an uncertain response cannot lose it.
 vault=Path.home()/'.moveclub-private';vault.mkdir(parents=True,exist_ok=True)
 recovery_path=vault/('live-admin-recovery-'+str(stamp)+'.txt')
 fd=os.open(recovery_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'w') as f:f.write('正式管理员 huohuo\n恢复码：'+recovery+'\n仅初始化成功后有效，请私下保管。\n')
 sql=statement(uid,password_hash,auth.digest(recovery),stamp)
 try:call('tcb','ExecutePGSql',{'EnvId':ENV,'Sql':sql,'Role':'cloudbase_postgres'})
 except Exception:raise RuntimeError('初始化未确认成功，未打印数据库原始错误；请核对状态后再操作，勿重复覆盖。') from None
 print('正式管理员 huohuo 已创建。密码没有写入配置、命令行参数或日志。')
 print('恢复码已私下保存：'+str(recovery_path))
 print('请告知“管理员已初始化”；服务仍保持待开放状态。')
if __name__=='__main__':
 try:main()
 except (ValueError,RuntimeError) as e:print(str(e));sys.exit(1)
