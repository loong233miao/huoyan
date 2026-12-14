import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from deploy.ecs_config import initialize


class EcsConfigTests(unittest.TestCase):
    def test_creates_private_configuration_and_preserves_password(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sharing' / 'config.json'
            initialize(path, 'finance.example.com')
            first = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(first['username'], 'huoyan')
            self.assertGreaterEqual(len(first['password']), 24)
            self.assertEqual(first['hostname'], 'finance.example.com')
            if os.name != 'nt':
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

            initialize(path, 'finance.example.com')
            initialize(path, 'reports.example.com')
            second = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(second['password'], first['password'])
            self.assertEqual(second['hostname'], 'reports.example.com')

    def test_rejects_url_port_and_unknown_config_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sharing' / 'config.json'
            for host in ('', 'https://finance.example.com', 'finance.example.com:443', 'bad\n.example.com',
                         '127.0.0.1', 'bad-.example.com', 'example.com ', 'localhost:443'):
                with self.subTest(host=host), self.assertRaises(ValueError):
                    initialize(path, host)
            self.assertFalse(path.exists())

            path.parent.mkdir()
            path.write_text('{', encoding='utf-8')
            with self.assertRaises(ValueError):
                initialize(path, 'finance.example.com')
            self.assertEqual(path.read_text(encoding='utf-8'), '{')

    def test_allows_localhost_for_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sharing' / 'config.json'
            initialize(path, 'localhost')
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['hostname'], 'localhost')
