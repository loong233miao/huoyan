import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_assets import CSS, JS
from scripts.prepare_agentarts_preview import prepare


class AgentArtsPreviewTest(unittest.TestCase):
    def test_preview_build_does_not_replace_current_app_assets_or_database(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / 'data' / 'runtime'
            runtime.mkdir(parents=True)
            with closing(sqlite3.connect(runtime / 'reports.db')) as source, source:
                source.execute('CREATE TABLE sample (name TEXT)')
                source.execute("INSERT INTO sample VALUES ('Original')")
            web = root / 'web'
            web.mkdir()
            for ext, names in [('css', CSS), ('js', JS)]:
                for name in names:
                    (web / f'{name}.{ext}').write_text(f'/* {name} */', encoding='utf-8')
            original_index = '<head>\n  <script defer src="/static/assets/old.js"></script>\n</head>'
            (web / 'index.html').write_text(original_index, encoding='utf-8')
            for name in ('favicon.svg', 'research-landscape.svg', 'statistics-cloud.ply'):
                (web / name).touch()

            target = runtime / 'agentarts-preview-8767'
            prepare(target, root=root)
            self.assertTrue((target / 'web' / 'research-landscape.svg').is_file())
            self.assertEqual((web / 'index.html').read_text(encoding='utf-8'), original_index)
            self.assertRegex((target / 'web' / 'index.html').read_text(encoding='utf-8'), r'/static/assets/app\.[a-f0-9]+\.js')
            self.assertEqual(len(list((target / 'web' / 'assets').glob('app.*'))), 2)
            with closing(sqlite3.connect(target / 'reports.db')) as preview, preview:
                self.assertEqual(preview.execute('SELECT name FROM sample').fetchone(), ('Original',))
                preview.execute("UPDATE sample SET name='Preview only'")
            prepare(target, root=root)
            with closing(sqlite3.connect(target / 'reports.db')) as preview:
                self.assertEqual(preview.execute('SELECT name FROM sample').fetchone(), ('Preview only',))
            with closing(sqlite3.connect(runtime / 'reports.db')) as source:
                self.assertEqual(source.execute('SELECT name FROM sample').fetchone(), ('Original',))
