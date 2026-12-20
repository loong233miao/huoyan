"""Sync public quarterly summaries without downloading PDFs or touching personal reports."""

from argparse import ArgumentParser
from pathlib import Path

from app.catalog import Catalog
from app.market import MarketUnavailable
from app.market_facts import KINDS, VERSION, prepare, refresh


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--year', type=int, action='append')
    parser.add_argument('--kind', choices=KINDS, action='append')
    parser.add_argument('--force', action='store_true', help='Refresh already synced periods too')
    args = parser.parse_args()
    catalog = Catalog(Path(__file__).resolve().parents[1] / 'data/runtime/catalog.db')
    prepare(catalog)
    with catalog.connection() as db:
        periods = {(row[0], row[1]) for row in db.execute('SELECT DISTINCT year,kind FROM periodic_disclosures')}
        done = {(row[0], row[1]) for row in db.execute('SELECT year,kind FROM market_batches WHERE version=?', (VERSION,))}
    failures = 0
    for year, kind in sorted(periods, key=lambda pair: (pair[0], KINDS.index(pair[1])), reverse=True):
        if (args.year and year not in args.year) or (args.kind and kind not in args.kind):
            continue
        if (year, kind) in done and not args.force:
            continue
        try:
            matched, total = refresh(catalog, year, kind)
            print(year, kind, f'{matched}/{total}', flush=True)
        except (ValueError, KeyError, TypeError, MarketUnavailable) as error:
            print(year, kind, type(error).__name__, error, flush=True)
            failures += 1
            if failures >= 3:
                break
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
