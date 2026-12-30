#!/bin/zsh
set -eu
cd -- "$(dirname "$0")/.."
python3 - <<'PY'
import getpass, os, re, json, tempfile
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,'scripts')
from local import compose

env = Path('.env.local')
if not env.is_file():
    raise SystemExit('未找到本地开发配置。')
key = getpass.getpass('请粘贴 DeepSeek API Key，输入不可见，按回车确认：').strip()
if not re.fullmatch(r'[a-zA-Z0-9_-]{16,256}',key):
    raise SystemExit('密钥格式不正确，未保存。')
try:
    # Pass the key on stdin, never on the process command line.
    res = subprocess.run(['/usr/bin/curl','-q','-fsS','--max-time','15','--header','@-',
                          'https://api.deepseek.com/models'],
                         input='Authorization: Bearer '+key+'\n',text=True,capture_output=True)
    if res.returncode:
        raise SystemExit('DeepSeek 验证失败，请检查密钥和网络，未保存。')
    models = json.loads(res.stdout)['data']
    if not any(m['id']=='deepseek-flash' for m in models):
        raise SystemExit('账号暂未返回 deepseek-flash，未保存。')
except Exception:
    raise SystemExit('无法连接 DeepSeek，未保存。')
lines = [s for s in env.read_text().splitlines() if not s.startswith('DEEPSEEK_API_KEY=')]
with tempfile.NamedTemporaryFile('w',dir=env.parent,prefix='.env.local.',delete=False) as tmp:
    tmp.write('\n'.join(lines+['DEEPSEEK_API_KEY='+key])+'\n')
os.replace(tmp.name,env)
try:
    compose('up','-d','--no-deps','app')
except Exception:
    raise SystemExit('密钥已保存，Docker 应用启动失败。请确认 Docker 已启动后重试。')
print('已验证模型、保存本地密钥并更新应用，请刷新网页。')
PY
