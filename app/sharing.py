"""Opt-in password gate for the temporary trusted-team demo; local development is unchanged."""

import base64
import binascii
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, PlainTextResponse, Response

from app.main import ROOT, create_app

GUEST_LIFETIME = 180 * 24 * 3600
GUEST_TOKEN = re.compile(r'([a-f0-9]{64})\.([0-9]{1,12})\.([a-f0-9]{64})')
LOOPBACK_HOSTS = {'127.0.0.1:8766', 'localhost:8766'}


def guest_signing_key(db_path):
    with closing(sqlite3.connect(db_path, timeout=15)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS guest_settings (name TEXT PRIMARY KEY, value BLOB NOT NULL)')
        db.execute('INSERT OR IGNORE INTO guest_settings VALUES (?, ?)', ('cookie-key-v1', secrets.token_bytes(32)))
        return db.execute("SELECT value FROM guest_settings WHERE name='cookie-key-v1'").fetchone()[0]


class ShareGate:
    def __init__(self, inner, config_path, signing_key):
        self.inner = inner
        self.config_path = Path(config_path)
        self.signing_key = signing_key

    def sign(self, payload):
        return hmac.digest(self.signing_key, payload.encode('ascii'), 'sha256').hex()

    def guest_owner(self, token):
        match = GUEST_TOKEN.fullmatch(token or '')
        if not match:
            return None
        owner, expires, signature = match.groups()
        if int(expires) > time.time() and hmac.compare_digest(self.sign(f'{owner}.{expires}'), signature):
            return owner
        return None

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
                return
            return await self.inner(scope, receive, send)
        headers = dict(scope['headers'])

        async def reject(code, message, challenge=False):
            extra = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
            if challenge:
                extra['WWW-Authenticate'] = 'Basic realm="Huoyan team demo", charset="UTF-8"'
            await PlainTextResponse(message, status_code=code, headers=extra)(scope, receive, send)

        try:
            cfg = json.loads(self.config_path.read_text(encoding='utf-8'))
            username, password = cfg['username'], cfg['password']
            hostname = cfg.get('hostname') or ''
            if not isinstance(password, str) or len(password) < 8 or not isinstance(username, str) or not username:
                raise ValueError('Invalid sharing credentials')
        except (OSError, ValueError, KeyError, TypeError):
            return await reject(503, 'Sharing is disabled: invalid or missing configuration.')
        host = headers.get(b'host', b'').decode('ascii', errors='replace').lower()
        local_host = host in LOOPBACK_HOSTS
        if not local_host and (not hostname or host != hostname):
            return await reject(400, 'Unrecognized sharing hostname.')
        credentials = headers.get(b'authorization', b'')
        try:
            scheme, encoded = credentials.split(b' ', 1)
            if scheme.lower() != b'basic':
                raise ValueError('Unsupported authentication')
            supplied = base64.b64decode(encoded, validate=True)
            expected = (username + ':' + password).encode('utf-8')
            valid = hmac.compare_digest(supplied, expected)
        except (ValueError, binascii.Error):
            valid = False
        if not valid:
            return await reject(401, 'Huoyan: sign in with the team username and password.', True)
        if scope['method'] not in ('GET', 'HEAD', 'OPTIONS'):
            origin = headers.get(b'origin', b'').decode('ascii', errors='replace')
            expected_origin = ('http://' if local_host else 'https://') + host
            if (origin and origin != expected_origin) or headers.get(b'sec-fetch-site') == b'cross-site':
                return await reject(403, 'Cross-origin writes are disabled.')
        try:
            if int(headers.get(b'content-length', b'0')) > 13 * 1024 * 1024:
                return await reject(413, 'Upload request exceeds 13 MB.')
        except ValueError:
            return await reject(400, 'Invalid request length.')

        name = 'huoyan_guest' if local_host else '__Host-huoyan_guest'
        owner = self.guest_owner(HTTPConnection(scope).cookies.get(name))
        cookie_header = []
        if not owner and scope['method'] == 'GET' and scope['path'] == '/api/reports':
            owner = secrets.token_hex(32)
            payload = f'{owner}.{int(time.time()) + GUEST_LIFETIME}'
            cookie = Response()
            cookie.set_cookie(name, f'{payload}.{self.sign(payload)}', max_age=GUEST_LIFETIME, secure=not local_host,
                              httponly=True, samesite='lax')
            cookie_header = [(k, v) for k, v in cookie.raw_headers if k == b'set-cookie']
        elif not owner and scope['method'] not in ('GET', 'HEAD', 'OPTIONS'):
            return await JSONResponse({'detail': '请刷新页面以启动个人工作台。'}, status_code=428,
                                      headers={'Cache-Control': 'no-store'})(scope, receive, send)

        # Only the authenticated gateway can bind an owner; client headers are never used as ownership claims.
        forwarded = dict(scope)
        forwarded['huoyan.guest_owner'] = owner
        forwarded['headers'] = [(k, v) for k, v in scope['headers'] if k not in
                                (b'host', b'origin', b'authorization', b'forwarded', b'x-forwarded-host', b'x-forwarded-proto')]
        forwarded['headers'].append((b'host', b'127.0.0.1:8766'))

        async def private_send(message):
            if message['type'] == 'http.response.start':
                message = dict(message)
                message['headers'] = [(k, v) for k, v in message.get('headers', []) if k.lower() != b'cache-control']
                message['headers'] += [(b'cache-control', b'no-store'), (b'x-frame-options', b'DENY'),
                                       (b'x-robots-tag', b'noindex, nofollow')]
                if 200 <= message['status'] < 300:
                    message['headers'] += cookie_header
            await send(message)
        await self.inner(forwarded, receive, private_send)


def create_shared_app(db_path, config_path):
    inner = create_app(db_path, guest_workspaces=True)
    return ShareGate(inner, config_path, guest_signing_key(db_path))


def shared_app():
    runtime = ROOT / 'data/runtime/sharing'
    return create_shared_app(runtime / 'guest-reports.db', runtime / 'config.json')
