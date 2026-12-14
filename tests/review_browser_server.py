"""Isolated browser fixture: SQLite backup and disabled provider networking."""
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ['HUOYAN_LLM_API_KEY'] = ''


def no_provider(*args, **kwargs):
    raise AssertionError('Provider networking is disabled in this fixture')


if __name__ == '__main__':
    target = ROOT / os.environ.get('HUOYAN_TEST_DB', 'test-results/review-browser.db')
    target.parent.mkdir(exist_ok=True)
    with sqlite3.connect(f'file:{(ROOT / "data/runtime/reports.db").as_posix()}?mode=ro', uri=True) as source:
        with sqlite3.connect(target) as dest:
            source.backup(dest)
    with patch('urllib.request.urlopen', side_effect=no_provider):
        from app.main import create_app
        import uvicorn
        uvicorn.run(create_app(target), host='127.0.0.1', port=int(os.environ.get('HUOYAN_TEST_PORT', '8767')))
