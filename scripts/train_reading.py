"""Offline concept-only learning. Run with python -m scripts.train_reading."""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from app.reading_ranker import ANCHORS, MODEL, VERSION, features


ARTICLE = re.compile(r'^## (.+?)\n+[^\n]*?\(https://zhuanlan.zhihu.com/p/(\d+)\)[^\n]*\n', re.M)
METRICS = re.compile(r'财报|三张表|年报|资产负债表|利润表|现金流|经营现金|应收|坏账|存货|跌价准备|合同负债|预收|预付|应付|毛利率|净利率|营业收入|营收|净利润|政府补助|扣非|非经常|折旧|资本开支|净资产收益率|负债率|商誉|减值|净资产|周转率|营业成本|研发费用|审计意见|自由现金|财务报表|ROE|ROIC', re.I)
MARKET = re.compile(r'涨停|跌停|大盘|均线|K线|短线|波段|支撑位|盘中|主力资金|盘面|上证指数|龙头股|止盈|止损|复盘|股价|炒股|板块|股市|牛市|熊市|股票|估值|市盈率|投资|基金|债券|证券|期权|交易日|技术分析', re.I)
PROMO = re.compile(r'加(?:我|入)?(?:的)?(?:微信|微[信x]群|VX|QQ群)|扫码(?:关注|加入|领取)|付费群|私信(?:我)?领取|本文转载自|转载自[:：]|进群领取|领取资料', re.I)
REASON = re.compile(r'对比|比较|说明|为什么|因为|占比|增长|下降|原因|影响|高于|低于|判断|同比|环比|计提|核对|回款|分析|确认|变化|报表|增加|减少|周转|风险')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def normalized(text):
    return re.sub(r'\s+', '', text)


def assess(title, body):
    text = normalized(body)
    metrics = METRICS.findall(text)
    variety = len(set(metrics))
    market = len(MARKET.findall(title + text))
    if len(text) < 120:
        return '内容过短', variety
    if PROMO.search(text):
        return '推广或转载', variety
    if market >= 4 and market > len(metrics) * 2:
        return '行情或交易', variety
    if variety >= 3 and len(metrics) >= 6 and REASON.search(text) and features(text):
        return '研读', variety
    return ('金融但缺少报表依据' if metrics or market else '无关'), variety


def json_lines(path):
    with path.open(encoding='utf-8-sig') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def zhihu_rows(root):
    files = list(sorted(root.rglob('*.md')))
    for path in sorted(root.glob('*.zip')):
        with ZipFile(path) as archive:
            for entry in archive.namelist():
                if not any(file.read_bytes() == archive.read(entry) for file in root.rglob(Path(entry).name)):
                    raise ValueError('存在未解压或版本不同的语料，请先单独核对：' + entry)
    for path in files:
        text = path.read_text(encoding='utf-8-sig')
        profile = re.search(r'zhihu.com/people/([\w-]+)', text[:400])
        if not profile:
            continue
        author = profile[1]
        split = 'eval' if int(digest(author), 16) % 5 == 0 else 'train'
        matches = list(ARTICLE.finditer(text))
        if matches and len(matches) != text.count('\n## '):
            raise ValueError('文章分段不完整：' + path.name)
        for index, match in enumerate(matches):
            end = matches[index+1].start() if index+1 < len(matches) else len(text)
            yield dict(kind='article', author=author, title=match[1], body=text[match.end():end],
                       url='https://zhuanlan.zhihu.com/p/' + match[2], split=split)
        if not matches:
            entry = re.search(r'zhihu.com/p/(\d+)\)', text[:400])
            if entry:
                yield dict(kind='article', author=author, title=text.splitlines()[0].lstrip('# '),
                           body=text[entry.end():], url='https://zhuanlan.zhihu.com/p/' + entry[1], split=split)
    for split, file in [('train', '训练候选'), ('eval', '评测留出')]:
        for row in json_lines(root / '火眼研读语料' / (file + '.jsonl')):
            yield dict(row, kind='answer', split=split)


def unique_rows(rows):
    parents = list(range(len(rows)))
    seen = {}
    samples = defaultdict(list)

    def root(index):
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for index, row in enumerate(rows):
        text = re.sub(r'[^\w]', '', row['body']).lower()
        fingerprint = digest(text)
        keys = {row['url'], fingerprint}
        for key in keys:
            parents[root(index)] = root(seen.setdefault(key, index))
        if len(text) >= 350:
            shingles = {hashlib.blake2s(text[index:index+16].encode(), digest_size=8).digest()
                        for index in range(len(text)-15)}
            signature = set(sorted(shingles)[:96])
            near = Counter(candidate for key in signature for candidate in samples[key])
            for candidate, count in near.items():
                if count >= len(signature) * .85:
                    parents[root(index)] = root(candidate)
            for key in signature:
                samples[key].append(index)
        row['sha256'] = fingerprint
    emitted = set()
    for index in sorted(range(len(rows)), key=lambda pos: (rows[pos]['split'] != 'eval', -len(rows[pos]['body']))):
        row = rows[index]
        if root(index) in emitted:
            row['decision'] = '重复'
        else:
            emitted.add(root(index))
            yield row


def examples(row):
    if row['split'] != 'train' or row['decision'] != '研读':
        return
    if 'pages' in row:
        skip = set(row['sparse_pages'] + row['encoding_review_pages'] + row['redacted_pages'])
        parts = (page['text'] for page in row['pages'] if page['page'] not in skip)
    else:
        parts = [row['body']]
    counts = Counter()
    for part in parts:
        text = normalized(part)
        for offset in range(0, len(text), 300):
            chunk = text[offset:offset+320]
            if len(chunk) < 60 or PROMO.search(chunk):
                continue
            terms = features(chunk)
            if len(terms) < 3:
                continue
            for key, anchors in ANCHORS.items():
                if counts[key] < 4 and any(anchor in chunk for anchor in anchors):
                    counts[key] += 1
                    yield key, terms


def fit(groups):
    weights = {key: Counter() for key in ANCHORS}
    for group in groups.values():
        total = sum(len(items) for items in group.values())
        background = Counter(term for items in group.values() for terms in items for term in terms)
        for key, items in group.items():
            frequency = Counter(term for terms in items for term in terms)
            for term, hits in frequency.items():
                if hits < 3 or term in ANCHORS[key]:
                    continue
                positive = (hits + 1) / (len(items) + 2)
                negative = (background[term] - hits + 1) / (total - len(items) + 2)
                gain = math.log(positive / negative) * hits / (hits + 6)
                weights[key][term] += max(0, gain)
    return {key: {term: round(min(4, score), 4) for term, score in sorted(values.items()) if score > .25}
            for key, values in weights.items()}


def train(zhihu, filings, output):
    rows = list(zhihu_rows(zhihu))
    if not rows:
        raise ValueError('没有找到文章或回答')
    questions = {row['qid'] for row in rows if row['split'] == 'eval' and row['kind'] == 'answer'}
    for row in rows:
        if row.get('qid') in questions:
            row['split'] = 'eval'
    for row in unique_rows(rows):
        row['decision'], row['variety'] = assess(row['title'], row['body'])
        if any('转载' in note for note in row.get('review', [])):
            row['decision'] = '推广或转载'
    holdout = list(json_lines(filings / '评测留出.jsonl'))
    training = list(json_lines(filings / '训练候选.jsonl'))
    if {row['code'] for row in holdout} & {row['code'] for row in training}:
        raise ValueError('披露文件存在跨分区公司')
    held_names = {value for row in holdout for value in (row['code'], row['name']) if len(value) >= 3}
    for row in rows:
        if row['split'] == 'train' and row['decision'] == '研读' and any(name in row['body'] + row['title'] for name in held_names):
            row['decision'] = '提及留出公司'
    for split, docs in [('train', training), ('eval', holdout)]:
        for doc in docs:
            doc.update(split=split, author=doc['code'], sha256=doc['pdf_sha256'], decision='研读')
            rows.append(doc)
    groups = defaultdict(lambda: defaultdict(list))
    summary = defaultdict(Counter)
    for row in rows:
        kind = row['kind']
        samples = list(examples(row))
        row['windows'] = len(samples)
        decision = row['decision']
        if decision == '研读':
            decision = '评测留出' if row['split'] == 'eval' else '参与拟合' if samples else '缺乏局部证据'
        row['decision'] = decision
        summary[kind][decision] += 1
        for key, terms in samples:
            groups[kind if kind in ('article', 'answer') else 'filing'][key].append(terms)
    if any(not groups[name] for name in ['article', 'answer', 'filing']):
        raise ValueError('缺少某一来源的有效统计样本')
    output.mkdir(parents=True, exist_ok=True)
    columns = ['kind', 'author', 'title', 'url', 'split', 'decision', 'variety', 'windows', 'sha256']
    with (output / 'screening.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for row in rows:
            values = [str(row.get(column, '')) for column in columns]
            writer.writerow(["'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value for value in values])
    report = {'counts': summary, 'windows': {name: {key: len(items) for key, items in group.items()} for name, group in groups.items()}}
    (output / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    model = {'version': VERSION, 'weights': fit(groups)}
    temp = output / 'ranker.tmp'
    temp.write_text(json.dumps(model, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    temp.replace(output / 'ranker.json')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zhihu', type=Path, required=True)
    parser.add_argument('--filings', type=Path, required=True)
    train(**vars(parser.parse_args()), output=MODEL.parent)
