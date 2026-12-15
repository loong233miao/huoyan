"""Find local research leads for human review, separate from ranking and evidence."""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from scripts.train_reading import PROMO, json_lines, normalized, unique_rows, zhihu_rows


LENSES = {
    '结算与现金': ('经营现金|经营性现金|经营活动|现金流|回款', '应付|供应商|账期|预收|应收'),
    '毛利与费用': ('毛利|净利率|利润率|扣非', '销售费用|期间费用|费用率|管理费用|研发费用'),
    '周转与回款': ('存货|应收|库存|赊销', '周转|期后回款|账龄|跌价|减值|坏账'),
    '股东回报': ('净资产收益率|ROE|杜邦|权益报酬率', '杠杆|权益乘数|周转|净利率|销售净利|利润率'),
    '投入与产出': ('资本开支|资本支出|购建固定资产|资本性支出|扩产', '现金|折旧|回报|收益|利润|产能利用'),
}
PATTERNS = {key: [re.compile(pattern, re.I) for pattern in pair] for key, pair in LENSES.items()}
RELATION = re.compile('导致|由于|因为|因此|但是|解释|说明|如果|意味着|不能|不代表|对比|比较|判断|分解|合理性|核查|匹配|影响|验证|不一定|是否|乘以|×')


def locate(body):
    found = {}
    for number, line in enumerate(body.splitlines(), 1):
        text = normalized(line)
        if len(text) < 16 or PROMO.search(text):
            continue
        for start in range(0, len(text), 120):
            part = text[start:start + 220]
            if not RELATION.search(part):
                continue
            for name, patterns in PATTERNS.items():
                if name not in found and all(pattern.search(part) for pattern in patterns):
                    found[name] = f'正文行{number}，去空白后第{start+1}字起'
    return found


def classify(row, held_names):
    if row['split'] != 'train':
        return '评测留出', {}
    if row.get('decision') == '重复' or any('转载' in note for note in row.get('review', [])):
        return '重复或转载', {}
    if 'pages' in row:
        skip = {page for key in ('sparse_pages', 'encoding_review_pages', 'redacted_pages') for page in row.get(key, [])}
        hits = {}
        for page in row['pages']:
            if page['page'] not in skip:
                for name in locate(normalized(page['text'])):
                    hits.setdefault(name, f'页{page["page"]}')
    else:
        if any(name in row['title'] + row['body'] for name in held_names):
            return '提及留出公司', {}
        hits = locate(row['body'])
    return ('方法候选' if hits else '未命中局部论证'), hits


def build(zhihu, filings, output):
    rows = list(zhihu_rows(zhihu))
    questions = {row['qid'] for row in rows if row['kind'] == 'answer' and row['split'] == 'eval'}
    for row in rows:
        if row.get('qid') in questions:
            row['split'] = 'eval'
    list(unique_rows(rows))
    held = list(json_lines(filings / '评测留出.jsonl'))
    training = list(json_lines(filings / '训练候选.jsonl'))
    if {row['code'] for row in held} & {row['code'] for row in training}:
        raise ValueError('披露公司存在跨区重复')
    names = {row[key] for row in held for key in ('code', 'name') if len(row[key]) >= 3}
    rows.extend(row | {'split': 'eval'} for row in held)
    rows.extend(row | {'split': 'train'} for row in training)
    index, counts, themes = [], defaultdict(Counter), defaultdict(Counter)
    for row in rows:
        decision, matches = classify(row, names)
        kind = row['kind']
        counts[kind][decision] += 1
        themes[kind].update(matches.keys())
        index.append(dict(kind=kind, source=row.get('id') or row['url'].split('/')[-1], decision=decision,
                          author=row.get('author') if kind == 'article' else None, matches=matches))
    result = dict(counts=counts, themes=themes, index=index)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zhihu', required=True, type=Path)
    parser.add_argument('--filings', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.zhihu, args.filings, Path('data/reading/method-index.json')), ensure_ascii=False))
