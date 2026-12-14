"""Initialize a private ECS instance without importing local operator data."""

import ipaddress
import json
import os
import re
import secrets
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
HOSTNAME = re.compile(rf'{LABEL}(?:\.{LABEL})+')


def initialize(path: Path, host: str):
    if host != 'localhost':
        if len(host) > 253 or not HOSTNAME.fullmatch(host):
            raise ValueError('HUOYAN_DOMAIN must be a lowercase hostname without a URL scheme or port.')
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError('HUOYAN_DOMAIN must be a hostname, not an IP address.')

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        configuration = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        configuration = {'username': 'huoyan', 'password': secrets.token_urlsafe(24)}
    if (not isinstance(configuration, dict) or not isinstance(configuration.get('username'), str)
            or not configuration['username'] or not isinstance(configuration.get('password'), str)
            or len(configuration['password']) < 8):
        raise ValueError('Existing sharing credentials are invalid; refusing to overwrite them.')

    configuration['hostname'] = host
    with NamedTemporaryFile(mode='w', dir=path.parent, encoding='utf-8', delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(configuration, handle)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    try:
        initialize(Path('data/runtime/sharing/config.json'), os.environ.get('HUOYAN_DOMAIN', ''))
    except (OSError, ValueError) as error:
        raise SystemExit(f'Cannot start Huoyan: {error}') from None
    os.execv(sys.executable, [sys.executable, '-m', 'uvicorn', 'app.sharing:shared_app', '--factory',
                            '--host', '0.0.0.0', '--port', '8766', '--no-proxy-headers',
                            '--limit-concurrency', '32', '--backlog', '64', '--no-access-log'])


if __name__ == '__main__':
    main()
