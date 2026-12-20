"""Compare two growth screens using dated annual PDFs, never later market snapshots."""

import argparse
import json
import random
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from app.annual_comparison import Incomparable, annual_pairs, eligible, signals
from app.market import MarketUnavailable
from app.operations import public_pages, verified_year


SAMPLE = ('000333', '000651', '000858', '002415', '600309', '600690', '600887', '601088')


def extract(doc):
    pages, _ = public_pages(doc['url'], doc['document_id'], 32)
    if not verified_year(pages, doc):
        raise Incomparable('主体或年度未确认')
    return annual_pairs(pages, doc['year'])


def evaluate(documents, year, codes, reader=extract):
    skipped = {}
    frozen = {}

    def read(doc, stage):
        try:
            return reader(doc)
        except MarketUnavailable:
            reason = '原件读取失败'
        except Incomparable as error:
            reason = str(error)
        skipped[doc['code']] = stage + reason

    for code in codes:
        doc = documents.get((code, year))
        if not eligible(doc, year):
            skipped[code] = '起点缺失或非原期版本'
            continue
        sample = read(doc, '起点')
        if sample:
            values, page = sample
            frozen[code] = dict(prediction=signals(values), page=page, issuer=doc['issuer'],
                                document=doc['document_id'], inputs=values)
    cases = []
    for code, record in frozen.items():
        doc = documents.get((code, year+1))
        if not eligible(doc, year+1) or not record['issuer'] or doc['issuer'] != record['issuer']:
            skipped[code] = '后期缺失、版本或主体不可比'
            continue
        sample = read(doc, '后期')
        if not sample:
            continue
        values, page = sample
        if record['inputs']['core'][0] != values['core'][1]:
            skipped[code] = '后期扣非同期基数不一致'
            continue
        actual = values['core'][0] > values['core'][1]
        cases.append(dict(code=code, start=record['document'], page=record['page'], end=doc['document_id'],
                          outcome_page=page, inputs_yuan=record['inputs'], outcome_core_yuan=values['core'],
                          actual=actual, **record['prediction']))
    scores = {}
    for key in ('revenue', 'joint'):
        scores[key] = dict(correct=sum(case[key] == case['actual'] for case in cases),
                           false_positive=sum(case[key] and not case['actual'] for case in cases),
                           false_negative=sum(not case[key] and case['actual'] for case in cases))
    return dict(year=year, requested=len(codes), frozen=len(frozen), evaluated=len(cases),
                avoided_false_positives=[case['code'] for case in cases if case['revenue'] and not case['joint'] and not case['actual']],
                added_false_negatives=[case['code'] for case in cases if case['revenue'] and not case['joint'] and case['actual']],
                excluded=dict(Counter(skipped.values())), skipped=skipped, scores=scores, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year', type=int, default=2024)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--codes', nargs='+', default=SAMPLE)
    options.add_argument('--holdout', action='store_true', help='从起点目录抽取默认样本以外的 32 家公司')
    options.add_argument('--expanded', action='store_true', help='用同一个种子跳过前 32 家，再取 64 家')
    args = parser.parse_args()
    codes = tuple(dict.fromkeys(args.codes))
    if not 1 <= len(codes) <= 40 or not all(re.fullmatch('[0-9]{6}', code) for code in codes):
        parser.error('请指定 1 至 40 个六位证券代码')
    catalog = Path(__file__).resolve().parents[1] / 'data/runtime/catalog.db'
    with closing(sqlite3.connect(catalog.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        documents = {}
        for doc in db.execute('SELECT * FROM annual WHERE year IN (?,?)', (args.year, args.year+1)):
            key = doc['code'], doc['year']
            documents[key] = dict(doc) if key not in documents else None
    if args.holdout or args.expanded:
        pool = sorted(code for code, year in documents if year == args.year and code not in SAMPLE)
        if len(pool) < (96 if args.expanded else 32):
            parser.error('起点目录样本不足，请先同步年报目录')
        generator = random.Random(20241231)
        codes = generator.sample(pool, 32)
        if args.expanded:
            codes = generator.sample([code for code in pool if code not in codes], 64)
    print(json.dumps(evaluate(documents, args.year, codes), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
