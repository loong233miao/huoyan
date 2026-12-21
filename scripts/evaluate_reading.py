"""Small fixed page-location check. Never train on the target filings."""
import argparse
import json
from pathlib import Path

from app.reading_ranker import MODEL, current_weights
from app.report_question import retrieve_question
from scripts.train_reading import json_lines


QUESTIONS = [
    ('付了钱还没拿到货，预付款挂了多久？', {'000761': 111, '001259': 154, '002570': 135}),
    ('仓库里的原材料和成品分别有多少？', {'000761': 117, '001259': 154, '002570': 135}),
    ('还欠供应商多少货款？', {'000761': 133, '001259': 163, '002570': 146}),
    ('客户先付的钱有多少还没确认收入？', {'000761': 133, '001259': 164}),
    ('利润和现金为什么对不上，调节表在哪？', {'000761': 152, '001259': 173}),
    ('按欠款方看，应收账款前五名都有哪些？', {'000761': 109, '002570': 131}),
    ('当年收到的补助有多少计入当期损益？', {'000761': 156}),
    ('研发投入中有多少做了资本化处理？', {'002570': 162}),
    ('合并口径下，客户欠的钱拖了多久？', {'000761': 106}),
]


def evaluate(directory):
    if not current_weights():
        raise ValueError('请先生成本地排序模型')
    reports = {}
    for doc in json_lines(directory / '评测留出.jsonl'):
        if doc['kind'] != 'annual':
            continue
        skip = set(doc['sparse_pages'] + doc['encoding_review_pages'] + doc['redacted_pages'])
        reports[doc['code']] = {'id': doc['id'], 'evidence': [dict(page, id=str(page['page']))
                               for page in doc['pages'] if page['page'] not in skip]}
    results = []
    modes = ('baseline', 'rules', 'trained')
    for question, expected in QUESTIONS:
        for code, page in expected.items():
            report = reports[code]
            if not any(item['page'] == page for item in report['evidence']):
                raise ValueError(f'评测页不可用：{code} / {page}')
            row = {'question': question, 'code': code, 'expected': page}
            for mode in modes:
                excerpts = retrieve_question(report, question, ranking=mode)
                pages = list(dict.fromkeys(item['page'] for item in excerpts))
                row[mode] = pages.index(page) + 1 if page in pages else None
            results.append(row)
    summary = {mode: {f'hit@{limit}': sum((row[mode] or 99) <= limit for row in results)
                      for limit in (1, 3, 5)} for mode in modes}
    payload = {'total': len(results), 'summary': summary, 'cases': results}
    (MODEL.parent / 'evaluation.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    print(len(results), summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--filings', type=Path, required=True)
    evaluate(parser.parse_args().filings)
