"""Build public evidence packs for listing checks without changing a user's report library."""

import re
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlencode

from fastapi import HTTPException

from app.automatic import compact_with_positions
from app.catalog import INTERIM_TITLE
from app.filing_verification import identity
from app.listing_rules import annual_evidence, assess_rules
from app.market import ANNUAL, CHINA, MarketUnavailable, belongs, disclosure_row, download_annual, payload
from app.periodic import dec

OHLC_ENDPOINT = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
CAP_ENDPOINT = 'https://datacenter-web.eastmoney.com/api/data/v1/get'


def quote_day(now):
    now = now.astimezone(CHINA)
    return now.date() if now.time() >= time(15, 20) else now.date() - timedelta(days=1)


def tencent_rows(body, symbol, cutoff):
    if body.get('code') != 0 or not isinstance(series := body.get('data'), dict):
        return []
    series = series.get(symbol)
    if not isinstance(series, dict) or not isinstance(raw := series.get('day'), list):
        return []
    rows = []
    for row in raw:
        if not isinstance(row, list) or len(row) < 6:
            return []
        day, _, price, _, _, lots = row[:6]
        try:
            if date.fromisoformat(day) > cutoff:
                continue
        except (ValueError, TypeError):
            return []
        close, lots = dec(price), dec(lots)
        if lots == 0:
            continue  # All-day suspension does not count.
        if close is None or close <= 0 or lots is None or not 0 < lots <= 100_000_000_000:
            return []
        shares = lots * 100
        if shares != shares.to_integral_value():
            return []
        if rows and day <= rows[-1][0]:
            return []
        rows.append((day, close, int(shares)))
    return rows


def market_caps(body, code, cutoff):
    result = body.get('result')
    if body.get('success') is not True or not isinstance(result, dict) or not isinstance(rows := result.get('data'), list):
        return {}
    caps = {}
    for row in rows:
        if not isinstance(row, dict) or row.get('SECURITY_CODE') != code:
            return {}
        raw_date = row.get('TRADE_DATE')
        if not isinstance(raw_date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?: 00:00:00)?', raw_date):
            return {}
        day = raw_date[:10]
        try:
            if date.fromisoformat(day) > cutoff:
                continue
        except ValueError:
            return {}
        value = row.get('TOTAL_MARKET_CAP')
        cap = dec(str(value))
        if day in caps or cap is None or cap <= 0:
            return {}
        caps[day] = cap
    return caps


def closing_value(code, cutoff):
    fields = dict(reportName='RPT_VALUEANALYSIS_DET', columns='TRADE_DATE,SECURITY_CODE,TOTAL_MARKET_CAP',
                  filter=f'''(SECURITY_CODE="{code}")(TRADE_DATE<='{cutoff.isoformat()}')''',
                  sortColumns='TRADE_DATE', sortTypes=-1, pageSize=5, pageNumber=1)
    caps = market_caps(payload(f'{CAP_ENDPOINT}?{urlencode(fields)}'), code, cutoff)
    if not caps:
        return None
    day = max(caps)
    if cutoff - date.fromisoformat(day) > timedelta(days=10) or not 1_000_000 <= caps[day] <= 10**16:
        return None
    return {'date': day, 'yuan': str(caps[day])}


def trading_data(code, now):
    cutoff = quote_day(now)

    def get(symbol):
        try:
            return tencent_rows(payload(f'{OHLC_ENDPOINT}?param={symbol},day,,,160,'), symbol, cutoff)
        except MarketUnavailable:
            return []

    quotes, reference = get('sz' + code), get('sz399001')
    stale = not quotes or not reference or quotes[-1][0] != reference[-1][0] or cutoff - date.fromisoformat(reference[-1][0]) > timedelta(days=11)
    if not stale:
        # A missing day could be a suspension or a provider gap; don't silently fill it with older rows.
        overlap_start = max(quotes[0][0], reference[0][0])
        ref_dates = {q[0] for q in reference if q[0] >= overlap_start}
        if ref_dates != {q[0] for q in quotes if q[0] >= overlap_start}:
            stale = True
    caps = {}
    if not stale and len(quotes) >= 40:
        fields = dict(reportName='RPT_VALUEANALYSIS_DET', columns='TRADE_DATE,SECURITY_CODE,TOTAL_MARKET_CAP',
                      filter=f'(SECURITY_CODE="{code}")', sortColumns='TRADE_DATE', sortTypes=-1, pageSize=30, pageNumber=1)
        try:
            caps = market_caps(payload(f'{CAP_ENDPOINT}?{urlencode(fields)}'), code, cutoff)
        except MarketUnavailable:
            pass
    return quotes, stale, caps


def holders(report, code):
    disclosure = report.get('disclosure') or {}
    if disclosure.get('code') != code or not re.fullmatch(r'https://static\.cninfo\.com\.cn/finalpage/\d{4}-\d{2}-\d{2}/\d+\.[Pp][Dd][Ff]', disclosure.get('url', '')):
        return None
    for page in report.get('evidence', [])[:12]:
        if page.get('method') == 'ocr':
            continue
        text, _ = compact_with_positions(page['text'])
        if hit := re.search(r'报告期末普通股股东总数(\d{1,3}(?:,\d{3})+|\d{1,10})(?![\d,.])', text):
            return {'value': f'{int(hit[1].replace(",", "")):,}', 'label': '本报告期末普通股股东人数',
                    'page': page['page'], 'url': disclosure['url']}
    return None


class ListingScreen:
    def __init__(self, market, parse):
        self.market, self.parse = market, parse
        self.lock = Lock()
        self.slots = BoundedSemaphore(2)
        self.documents = OrderedDict()
        self.packs = OrderedDict()

    def cached(self, cache, key, ttl):
        with self.lock:
            item = cache.get(key)
            if item and monotonic() - item[0] < ttl:
                cache.move_to_end(key)
                return item[1]
        return None

    def save(self, cache, key, value):
        with self.lock:
            cache[key] = monotonic(), value
            cache.move_to_end(key)
            if len(cache) > 128:
                cache.popitem(last=False)

    def filings(self, stock, kind, start, today):
        rows, complete = self.market.query(stock, start.isoformat(), today.isoformat(), category=f'category_{"ndbg" if kind == "annual" else "bndbg"}_szsh;')
        by_year = {}
        for raw in rows:
            row = disclosure_row(raw)
            if not row or not belongs(raw, stock) or (when := date.fromisoformat(row['date'])) > today:
                continue
            title = row['title']
            match = ANNUAL.search(title) if kind == 'annual' else INTERIM_TITLE.search(title)
            if not match or kind == 'h1' and match[2] not in ('半年度报告', '半年报'):
                continue
            year = int(match[1])
            end = date(year, 12, 31) if kind == 'annual' else date(year, 6, 30)
            if when > end:
                by_year.setdefault(year, []).append(row | {'year': year})
        return {year: sorted(rows, key=lambda r: (r['date'], int(r['id']))) for year, rows in by_year.items()}, complete

    def public_pack(self, stock, now):
        today = now.date()
        due = today.year - (1 if today >= date(today.year, 5, 1) else 2)
        note = ''
        annual, h1, facts = None, None, {}
        try:
            by_year, complete = self.filings(stock, 'annual', date(due + 1, 1, 1), today)
            eligible = [year for year in by_year if due <= year < today.year]
            if not complete or not eligible:
                note = f'本次未能确认 {due} 年度或更新的官方年报；不以旧年报或季报代替。'
            else:
                annual = by_year[max(eligible)][-1]
                first_ann = by_year[due][0] if due in by_year else None
                key = stock['orgId'], annual['id'], stock['code']
                facts = self.cached(self.documents, key, 3600)
                if facts is None:
                    try:
                        parsed = self.parse(download_annual(annual), 'official-filing.pdf')
                        if identity(parsed) != (stock['code'], annual['year'], 'annual'):
                            raise MarketUnavailable('披露主体或期间不能验证')
                        facts = annual_evidence(parsed, annual)
                        self.save(self.documents, key, facts)
                    except (MarketUnavailable, HTTPException):
                        facts = {}
                if 'audit' not in facts:
                    # Until the audited annual scope is established, do not infer from issuer figures.
                    note = '已定位官方年报，但未核实审计意见，年度财务指标暂不作条款判断。'
                    facts = {}
                if first_ann and date.fromisoformat(first_ann['date']) <= date(due + 1, 4, 30):
                    facts = facts | {'annual_timely': first_ann}
        except MarketUnavailable:
            note = '官方年报查询暂不可用；不以当前报告或较早年报代替。'
        due_h1 = today.year - (today < date(today.year, 9, 1))
        try:
            records, _ = self.filings(stock, 'h1', date(due_h1, 7, 1), today)
            if due_h1 in records:
                h1 = records[due_h1][0]
        except MarketUnavailable:
            pass
        if h1 and date.fromisoformat(h1['date']) <= date(due_h1, 8, 31):
            facts = facts | {'h1_timely': h1}
        quotes, stale, caps = trading_data(stock['code'], now) if stock.get('a_only') is True else ([], True, {})
        return annual, facts, note, quotes, stale, caps

    def assess(self, stock, report, now=None):
        now = (now or datetime.now(CHINA)).astimezone(CHINA)
        key = stock['orgId'], stock['code'], stock.get('a_only'), now.date(), quote_day(now)
        pack = self.cached(self.packs, key, 300)
        if pack is None:
            if not self.slots.acquire(blocking=False):
                return {'status': 'busy', 'notice': '正在处理其他核查，请稍后重试。'}
            try:
                pack = self.public_pack(stock, now)
                self.save(self.packs, key, pack)
            finally:
                self.slots.release()
        annual, facts, note, quotes, stale, caps = pack
        valid = not stale and len(quotes) >= 40
        return assess_rules(stock, annual['year'] if annual else None, facts, quotes, quote_stale=not valid,
                            annual_note=note, interim_holders=holders(report, stock['code']), caps=caps,
                            min_quote_history=True) | {
            'status': 'checked', 'as_of': now.date().isoformat(), 'quote_as_of': quotes[-1][0] if valid else None,
            'annual': {k: annual[k] for k in ('date', 'year', 'url')} if annual else None,
        }
