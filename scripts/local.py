"""Isolated local PostgreSQL lifecycle. Never reads cloud runtime credentials."""
import argparse,base64,hashlib,hmac,json,os,re,secrets,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];ENV=ROOT/'.env.local';STACK=ROOT/'compose.yaml';BACKUPS=ROOT/'.local/backups'
def config():
 if not ENV.exists():raise SystemExit('先运行 python3 scripts/local.py init')
 return dict(line.split('=',1) for line in ENV.read_text().splitlines() if line and not line.startswith('#'))
def compose(*args,input=None,binary=False):
 c=['docker','compose','--env-file',str(ENV),'-f',str(STACK),*args]
 r=subprocess.run(c,cwd=ROOT,input=input,capture_output=True,text=not binary)
 if r.returncode:
  # SQL and container diagnostics may include sensitive data; do not print raw output.
  raise RuntimeError('本地容器操作失败：'+str(args[0])+'. 原始输出未显示，避免泄露配置。')
 return r.stdout
def sql(statement):return compose('exec','-T','db','psql','-X','-qAt','-U','postgres','-d','moveclub','-v','ON_ERROR_STOP=1',input=statement)
def literal(value):return "'"+str(value).replace("'","''")+"'"
def init():
 if ENV.exists():print('沿用现有本地配置。');return
 key=secrets.token_urlsafe(48);enc=lambda b:base64.urlsafe_b64encode(b).decode().rstrip('=')
 head=enc(b'{"alg":"HS256","typ":"JWT"}');payload=enc(json.dumps({'role':'service_role','iat':int(time.time())}).encode());unsigned=head+'.'+payload
 values={'POSTGRES_PASSWORD':secrets.token_hex(24),'REST_DB_PASSWORD':secrets.token_hex(24),'REST_JWT_SECRET':key,'FIT_POSTGREST_TOKEN':unsigned+'.'+enc(hmac.new(key.encode(),unsigned.encode(),hashlib.sha256).digest())}
 fd=os.open(ENV,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
 with os.fdopen(fd,'w') as f:f.write(''.join(k+'='+v+'\n' for k,v in values.items()))
 print('已生成独立本地配置（未使用云端凭证）。')
def migrate():
 cfg=config();compose('up','-d','--wait','db')
 sql("""DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN;END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN;END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN BYPASSRLS;END IF;
 IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='authenticator') THEN CREATE ROLE authenticator LOGIN NOINHERIT;END IF;
 END $$;
 ALTER ROLE authenticator PASSWORD """+literal(cfg['REST_DB_PASSWORD'])+""";
 GRANT anon,service_role TO authenticator;
 GRANT USAGE ON SCHEMA public TO anon,service_role;
 CREATE TABLE IF NOT EXISTS public.moveclub_migrations(name text PRIMARY KEY,sha256 text NOT NULL);
 """)
 for p in sorted((ROOT/'cloudbase/migrations').glob('*.sql')):
  if p.name=='20260924150819_redeem_order_flow.sql':continue
  content=p.read_text();digest=hashlib.sha256(p.read_bytes()).hexdigest();old=sql('SELECT sha256 FROM moveclub_migrations WHERE name='+literal(p.name)+';').strip()
  if old:
   if old!=digest:raise RuntimeError('已应用迁移发生变化，请新增迁移而非重写：'+p.name)
   continue
  sql('BEGIN;\n'+content+'\nINSERT INTO moveclub_migrations VALUES('+literal(p.name)+','+literal(digest)+');COMMIT;');print('已应用迁移：'+p.name)
 compose('up','-d','rest');compose('restart','rest')
 print('本地数据库结构已就绪。')
def restore(path):
 # This command can only target this project's compose database, never a supplied URL.
 if path.read_bytes()[:5]==b'PGDMP':
  if sql('SELECT count(*) FROM fitness_users;').strip()!='0':raise RuntimeError('仅允许向空的本地用户库恢复，当前数据未改动。')
  compose('exec','-T','db','pg_restore','-U','postgres','-d','moveclub','--clean','--if-exists','--no-owner','--exit-on-error','--single-transaction',input=path.read_bytes(),binary=True)
  print('本地完整备份已恢复。');return
 data=json.loads(path.read_text());allowed=['users','photos','circles','memberships','posts','post_circles','likes','comments','messages','plans','friend_requests','friendships','direct_messages','notifications','read_cursors','notification_reads']
 if not isinstance(data,dict) or 'users' not in data:raise RuntimeError('备份格式不正确')
 if sql('SELECT count(*) FROM fitness_users;').strip()!='0':raise RuntimeError('仅允许导入空的本地数据库；现有数据未改动。')
 statements=['BEGIN;','SET LOCAL session_replication_role=replica;']
 # Drop only the empty migration seed circle; no existing user records are allowed.
 statements.append('DELETE FROM fitness_circles;')
 for table in allowed:
  rows=data.get(table,[])
  if not rows:continue
  columns=list(rows[0])
  if any(not re.fullmatch('[a-z_][a-z0-9_]*',c) for c in columns) or any(set(r)!=set(columns) for r in rows):raise RuntimeError('备份字段不一致')
  names=','.join('"'+c+'"' for c in columns);payload=literal(json.dumps(rows,ensure_ascii=False))
  statements.append(f'INSERT INTO public.fitness_{table} ({names}) OVERRIDING SYSTEM VALUE SELECT {names} FROM jsonb_populate_recordset(NULL::public.fitness_{table},{payload}::jsonb);')
 for table in allowed:
  seq=sql("SELECT pg_get_serial_sequence('fitness_"+table+"','id');").strip() if table not in ['likes','memberships','post_circles','friendships','read_cursors','notification_reads'] else ''
  if seq:statements.append(f"SELECT setval({literal(seq)},greatest(coalesce((SELECT max(id) FROM fitness_{table}),0),1),EXISTS(SELECT 1 FROM fitness_{table}));")
 statements.append('COMMIT;');sql('\n'.join(statements))
 print('备份副本已导入独立本地库；原文件未修改，旧会话未导入。')
def backup():
 BACKUPS.mkdir(parents=True,exist_ok=True);BACKUPS.chmod(0o700);path=BACKUPS/('moveclub-'+time.strftime('%Y%m%d-%H%M%S')+'.dump')
 raw=compose('exec','-T','db','pg_dump','-U','postgres','-d','moveclub','-Fc',binary=True);path.write_bytes(raw);path.chmod(0o600);print('本地完整备份：'+str(path))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--platform',action='store_true',help='仅在未来目标服务器上显式使用独立生产配置');parser.add_argument('command',choices=['init','migrate','restore','start','stop','backup','status']);parser.add_argument('--snapshot',type=Path);args=parser.parse_args()
 if args.platform:
  ENV=ROOT/'.env.platform';STACK=ROOT/'compose.platform.yaml';BACKUPS=ROOT/'.local/platform-backups'
 try:
  if args.command=='init':init()
  elif args.command=='migrate':migrate()
  elif args.command=='restore':
   if not args.snapshot:parser.error('restore需要--snapshot，支持既有JSON快照或本工具生成的.dump')
   restore(args.snapshot)
  elif args.command=='start':
   if args.platform and not os.environ.get('FIT_ORIGIN','').startswith('https://'):raise RuntimeError('平台模式需先设置FIT_ORIGIN为真实HTTPS域名')
   compose('up','-d','--build','app');print('服务已启动。'+('平台模式：请通过HTTPS反向代理访问。' if args.platform else '本地网站：http://127.0.0.1:8790/；只连接本地数据库。'))
  elif args.command=='stop':compose('stop');print('本地服务已停止，数据卷保留。')
  elif args.command=='backup':backup()
  else:print(compose('ps','--format','table {{.Service}}\t{{.State}}\t{{.Ports}}'))
 except (RuntimeError,ValueError) as e:raise SystemExit(str(e))
