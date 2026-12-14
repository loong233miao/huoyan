"""Build a local preview without replacing the normal site's assets or database."""
import argparse
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from scripts.build_assets import CSS, JS, ROOT, build


def prepare(target, *, root=ROOT):
    runtime, source_web = root / 'data' / 'runtime', root / 'web'
    target = target.resolve()
    if target.parent != runtime.resolve() or not target.name.startswith('agentarts-preview-'):
        raise ValueError('Preview must be a dedicated directory under data/runtime.')
    web = target / 'web'
    web.mkdir(parents=True, exist_ok=True)
    files = ['index.html', 'favicon.svg', 'research-landscape.svg', 'statistics-cloud.ply']
    files += [f'{name}.{ext}' for ext, names in [('css', CSS), ('js', JS)] for name in names]
    for name in files:
        shutil.copyfile(source_web / name, web / name)
    build(web)
    for name in ('reports.db', 'catalog.db'):
        initial, snapshot = runtime / name, target / name
        if not initial.is_file() or snapshot.exists():
            continue
        # SQLite's backup API includes committed WAL data while the original app stays online.
        temp = target / f'{name}.{uuid4().hex}.tmp'
        try:
            with closing(sqlite3.connect(initial.as_uri() + '?mode=ro', uri=True)) as src, \
                    closing(sqlite3.connect(temp)) as dest:
                src.backup(dest)
            temp.rename(snapshot)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path)
    prepare(parser.parse_args().target)
