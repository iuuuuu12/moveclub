"""Local empty live namespace: initial admin only; refuse a second initialization."""
from pathlib import Path
import sys,secrets
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts')]
import local
from initialize_live_admin import statement
assert local.sql('SELECT count(*) FROM moveclub_live_users;').strip()=='0','Only run against the empty local rehearsal namespace'
uid='bootstrap_test_'+secrets.token_hex(8)
try:
 local.sql(statement(uid,'not_a_password','not_a_recovery',0))
 assert local.sql("SELECT username||':'||role FROM moveclub_live_users WHERE id="+local.literal(uid)+';').strip()=='huohuo:admin'
 try:local.sql(statement('must_not_exist','x','x',0))
 except RuntimeError:pass
 else:raise AssertionError('Repeated initialization must fail')
 assert local.sql('SELECT count(*) FROM moveclub_live_users;').strip()=='1'
 print('PASS: creates only huohuo admin in empty namespace; rejects repeated initialization without changing the first account.')
finally:
 local.sql('DELETE FROM moveclub_live_users WHERE id='+local.literal(uid)+';')
