"""Local sharing state: team credentials and temporary public hostname."""

import json
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / 'data/runtime/sharing'


def prepare():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    config = RUNTIME / 'config.json'
    if not config.exists():
        config.write_text(json.dumps({'username': 'huoyan', 'password': secrets.token_urlsafe(24), 'hostname': ''}), encoding='utf-8')
    else:
        cfg = json.loads(config.read_text(encoding='utf-8'))
        cfg['hostname'] = ''
        config.write_text(json.dumps(cfg), encoding='utf-8')
    print('Team access configuration ready. Guest workspaces use a separate database.')


def publish(url):
    if not re.fullmatch(r'https://[a-z0-9-]+\.trycloudflare\.com', url):
        raise ValueError('Unexpected public tunnel URL')
    config = RUNTIME / 'config.json'
    cfg = json.loads(config.read_text(encoding='utf-8'))
    cfg['hostname'] = url.removeprefix('https://')
    tmp = config.with_suffix('.tmp')
    tmp.write_text(json.dumps(cfg), encoding='utf-8')
    tmp.replace(config)
    (RUNTIME / 'share-info.txt').write_text(
        f'Huoyan private team demo\nURL: {url}\nUsername: {cfg["username"]}\nPassword: {cfg["password"]}\n'
        'Private guest workspaces; keep this computer online. Stop with stop-share.ps1.\n', encoding='utf-8')
    print(url)


if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == 'prepare':
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == 'publish':
        publish(sys.argv[2])
    else:
        raise SystemExit('Usage: share_state.py prepare | publish <https-url>')
