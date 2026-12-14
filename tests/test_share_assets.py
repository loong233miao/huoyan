"""Exercise real HTTP concurrency; in-process clients cannot catch uvicorn's cap."""
import asyncio
import json
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parent.parent


class ShareAssetsTest(unittest.TestCase):
    def test_parallel_page_assets_all_load(self):
        script = (ROOT / 'start-share.ps1').read_text(encoding='utf-8-sig')
        limit = int(re.search(r'--limit-concurrency (\d+)', script).group(1))
        html = (ROOT / 'web/index.html').read_text(encoding='utf-8-sig')
        assets = re.findall(r'(?:href|src)="(/static/[^" ]+\.(?:js|css)(?:\?[^" ]*)?)"', html)
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.json'
            config.write_text(json.dumps({'username': 'test', 'password': 'assets-test-password',
                                          'hostname': ''}), encoding='utf-8')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            code = (
                'import uvicorn; from app.sharing import create_shared_app; '
                f'uvicorn.run(create_shared_app({str(Path(directory) / "reports.db")!r}, '
                f'{str(config)!r}), host="127.0.0.1", port={port}, '
                f'limit_concurrency={limit}, log_level="error")'
            )
            process = subprocess.Popen([sys.executable, '-c', code], cwd=ROOT,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:
                        with socket.create_connection(('127.0.0.1', port), timeout=.1):
                            break
                    except OSError:
                        time.sleep(.05)
                else:
                    self.fail('Sharing fixture did not start')

                async def load():
                    async with httpx.AsyncClient(
                        base_url=f'http://127.0.0.1:{port}', timeout=15, trust_env=False,
                        headers={'Host': '127.0.0.1:8766'},
                        auth=('test', 'assets-test-password'),
                        limits=httpx.Limits(max_connections=60, max_keepalive_connections=60),
                    ) as client:
                        # Three teammates load a cold page at the same time.
                        paths = assets * 3
                        responses = await asyncio.gather(*(client.get(path) for path in paths))
                        return [(path, response.status_code) for path, response in zip(paths, responses)]

                failures = [(path, status) for path, status in asyncio.run(load()) if status != 200]
                self.assertFalse(failures, f'Page resources rejected: {failures}')
            finally:
                process.terminate()
                process.wait(timeout=10)
