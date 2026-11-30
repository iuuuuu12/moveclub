"""Local operator commands. No default administrator and no password arguments."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import app

def main():
 parser=argparse.ArgumentParser(description='本机账号管理：先在页面注册自己的账号，再提升管理员角色。')
 sub=parser.add_subparsers(dest='command',required=True)
 for action in ['promote','demote']:
  command=sub.add_parser(action);command.add_argument('username')
 args=parser.parse_args()
 with app.db() as c:
  user=c.execute('SELECT id,role FROM users WHERE username=?',(args.username.lower(),)).fetchone()
  if not user:parser.error('用户名不存在，请先在页面注册账号')
  if args.command=='demote' and user['role']=='admin' and c.execute("SELECT count(*) FROM users WHERE role='admin' AND status='active'").fetchone()[0]<=1:parser.error('不可移除最后一个可用管理员')
  role='admin' if args.command=='promote' else 'user';c.execute('UPDATE users SET role=? WHERE id=?',(role,user['id']));c.execute('DELETE FROM auth_sessions WHERE user_id=?',(user['id'],));app.auth.audit(c,'local-operator','role.'+role,user['id'])
 print('角色已更新，请重新登录。')
if __name__=='__main__':main()
