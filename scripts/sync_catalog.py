"""Refresh the catalog without downloading PDFs or calling any models."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from time import sleep

from app.catalog import KINDS, Catalog, calendar_windows, scan_window, stock_directory
from app.market import CHINA


def reusable_window(finished, end, today):
    return bool(finished and end < today and end < datetime.fromisoformat(finished).date())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=KINDS, action="append", help="Repeat to sync selected kinds only")
    parser.add_argument('--month', action='append', help='Only scan the specified disclosure months (YYYY-MM)')
    parser.add_argument("--force", action="store_true", help="Rescan previously verified windows")
    args = parser.parse_args()
    kinds = args.kind or tuple(KINDS)
    path = Path(__file__).resolve().parents[1] / "data/runtime/catalog.db"
    catalog = Catalog(path)
    today = datetime.now(CHINA).date()
    completed = {kind: catalog.windows(kind) for kind in kinds}
    stocks = stock_directory()

    def sync(kind, start, end):
        key = f"{start}~{end}"
        if not args.force and reusable_window(completed[kind].get(key), end, today):
            return kind, key, None
        for delay in (0, 2, 5):
            sleep(delay)
            try:
                try:
                    rows = scan_window(start, end, kind=kind)
                except RuntimeError:
                    rows = [row for board in ("sh", "sz", "bj") for row in scan_window(start, end, board, kind=kind)]
                return kind, key, catalog.save(key, rows, stocks, kind=kind)
            except (RuntimeError, ValueError, OSError):
                if delay == 5:
                    raise

    peak = {"annual": 4, "q1": 4, "h1": 8, "q3": 10}
    windows = sorted(((kind, *window) for kind in kinds for window in calendar_windows(today, kind)
                      if not args.month or window[0].strftime('%Y-%m') in args.month),
                     key=lambda w: (-w[1].year, w[1].month != peak[w[0]], -w[1].month))
    failures = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        work = {pool.submit(sync, *window): window for window in windows}
        for future in as_completed(work):
            try:
                kind, key, count = future.result()
                print(kind, key, count if count is not None else "already verified", flush=True)
            except Exception as exc:
                failures += 1
                print(work[future], type(exc).__name__, str(exc), flush=True)
    for kind in kinds:
        result = catalog.list("", None, "", 1, 1, kind=kind)
        print("Indexed", kind, result["counts"], "complete", result["complete"], flush=True)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
