"""Public issuer profile fallback. Do not treat a business license as a revenue breakdown."""
import re

from app.market import payload, plain

BASE = 'https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey'
BUSINESS = re.compile(r'主营业务(?:为|是|包括|[:：])|(?:生产经营|经营)?业务主要(?:有|包括|分为|涵盖)')
ADVANTAGE = re.compile(r'完整产业链|一体化|核心竞争力(?:在于|包括)|自主研发能力|专利技术|规模优势|品牌优势|研发平台')


def profile_from_public(body, symbol):
    rows = body.get('jbzl')
    if not re.fullmatch(r'(?:SZ|SH|BJ)\d{6}', symbol) or not isinstance(rows, list) or len(rows) != 1:
        return {}
    row = rows[0]
    code = symbol[2:]
    if not isinstance(row, dict) or row.get('SECUCODE') != f'{code}.{symbol[:2]}' or row.get('SECURITY_CODE') != code:
        return {}
    url = f'{BASE}/Index?type=web&code={symbol}'
    summary = plain(row.get('ORG_PROFILE'))[:12000] if isinstance(row.get('ORG_PROFILE'), str) else ''
    sentences = [s.strip() for s in re.split(r'[。；\n]', summary) if 6 <= len(s.strip()) <= 250]
    fields = {}

    def add(key, text, label):
        if text and re.search(r'[\u4e00-\u9fff]', text):
            fields[key] = {'value': text, 'url': url, 'source_label': label, 'origin': 'public_profile'}

    industry = row.get('EM2016') or row.get('INDUSTRYCSRC1')
    if isinstance(industry, str):
        add('industry', plain(industry)[:90].replace('-', ' · '), '东方财富 F10 · 行业分类')
    add('business', next((s for s in sentences if BUSINESS.search(s)), ''), '东方财富 F10 · 公司概况')
    add('competition', next((s for s in sentences if ADVANTAGE.search(s)), ''), '东方财富 F10 · 资料转述，非同业验证')
    return fields


def lookup_public_profile(code):
    if not re.fullmatch(r'(?:00|30|60|68|43|83|87|88|92)\d{4}', code):
        return {}
    market = 'SH' if code.startswith('6') else 'SZ' if code.startswith(('00', '30')) else 'BJ'
    symbol = market + code
    return profile_from_public(payload(f'{BASE}/PageAjax?code={symbol}'), symbol)
