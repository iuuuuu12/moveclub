#!/usr/bin/env python3
"""Read-only mini-program release checks. Does not load or print credentials."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def check():
    blockers = []
    project = json.loads((ROOT / 'miniprogram/project.config.json').read_text())
    app = json.loads((ROOT / 'miniprogram/app.json').read_text())
    config = (ROOT / 'miniprogram/config.js').read_text()
    match = re.search(r"baseUrl\s*:\s*['\"]([^'\"]+)['\"]", config)
    url = urlsplit(match.group(1) if match else '')
    if not re.fullmatch(r'wx[0-9a-f]{16}', project.get('appid', '')):
        blockers.append('未配置真实 AppID')
    if url.scheme != 'https' or not url.hostname or url.hostname in ('localhost', '127.0.0.1', '::1') or url.username or url.password:
        blockers.append('后端仍是本地开发地址，需独立可达的 HTTPS 地址')
    if url.hostname and url.hostname.endswith(('.run.tcloudbase.com', '.app.tcloudbase.com', '.tcloudbaseapp.com')):
        blockers.append('当前使用 CloudBase 默认域名；正式发布前需配置自定义域名')
    if project.get('setting', {}).get('urlCheck') is not True:
        blockers.append('开发工具仍关闭服务器域名校验')
    for page in app.get('pages', []):
        for ext in ('js', 'json', 'wxml', 'wxss'):
            if not (ROOT / 'miniprogram' / f'{page}.{ext}').is_file():
                blockers.append(f'页面文件缺失：{page}.{ext}')
    print(f'已检查 {len(app.get("pages", []))} 个页面；未读取密钥或数据库。')
    for item in blockers:
        print('阻断：' + item)
    print('人工必验：实际功能与主体类目、备案状态、隐私说明、后台合法域名、真机登录及上传图片、正式数据与备份恢复。')
    print('本检查只检查代码配置，不能证明平台审核或外网部署已通过。')
    return 1 if blockers else 0


if __name__ == '__main__':
    raise SystemExit(check())
