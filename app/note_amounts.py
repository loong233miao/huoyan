"""Reconcile supported annual note tables before comparing their ratios."""

import re
from decimal import Decimal

from app.annual_comparison import AMOUNT, UNITS
from app.operations import compact


UNIT = re.compile(r'单位[：:](百万元|万元|千元|元)(?:币种[：:]人民币)?')
SCOPE = re.compile('不匹配|追溯|丧失.{0,30}控制权|合并范围.{0,12}变|口径.{0,10}变|不可比|重述|调整前')


def amounts(line, count, multiplier):
    columns = line.split()
    if len(columns) != count or not all(re.fullmatch(AMOUNT, item) for item in columns):
        return None
    return tuple(Decimal(item.replace(',', '')) * multiplier for item in columns)


def ratio(label, page, current, previous, issue=''):
    def period(values):
        part, total = values
        return dict(part=float(part), total=float(total), rate=round(float(part/total*100), 4))
    now, old = period(current), period(previous)
    return dict(label=label, page=page, current=now, prior=old, issue=issue,
                delta=None if issue else round(now['rate']-old['rate'], 4))


def aging_table(lines, page, scale, issue):
    buckets = {}
    expected = ('1年以内', '1至2年', '2至3年')
    for line in lines:
        match = re.fullmatch(r'(.+?)[ \t]+(' + AMOUNT + r'[ \t]+' + AMOUNT + r')', line.strip())
        if not match:
            continue
        label = compact(match[1]).replace('-', '至').replace('—', '至')
        if label in ('1年以内（含1年）','1年以内(含1年)','1年以内小计'):
            label = '1年以内'
        if label not in (*expected, '3年以上','3至4年','4至5年','5年以上','合计'):
            continue
        values = amounts(match[2], 2, scale)
        if not values or label in buckets and buckets[label] != values:
            return None
        buckets[label] = values
        if label == '合计':
            break
    keys = expected + (('3年以上',) if '3年以上' in buckets else ('3至4年','4至5年','5年以上'))
    if not all(key in buckets for key in (*keys, '合计')):
        return None
    pairs = []
    for index, total in enumerate(buckets['合计']):
        if total <= 0 or sum(buckets[key][index] for key in keys) != total:
            return None
        pairs.append((total-buckets['1年以内'][index], total))
    return ratio('超过一年应收账款占账面余额',page,*pairs,issue)


def inventory_table(lines, page, scale, issue, balance):
    for line in lines:
        match = re.fullmatch(r'合\s*计[ \t]+(.+)',line.strip())
        if not match:
            continue
        cells = amounts(match[1],6,scale)
        if not cells or balance is None or abs(cells[2]-Decimal(str(balance))) > 1:
            return None
        if any(cells[start] <= 0 or cells[start]-cells[start+1] != cells[start+2] for start in (0,3)):
            return None
        return ratio('存货跌价及履约成本减值准备占余额',page,(cells[1],cells[0]),(cells[4],cells[3]),issue)


def research_table(lines, page, scale):
    fields = ('本期费用化研发投入','本期资本化研发投入','研发投入合计')
    found = {}
    for line in lines:
        match = re.fullmatch(r'(.+?)[ \t]+(' + AMOUNT + r')',line.strip())
        if match and compact(match[1]) in fields:
            name = compact(match[1])
            if name in found:
                return None
            found[name] = Decimal(match[2].replace(',',''))*scale
    if len(found) != 3:
        return None
    expense, capital, total = (found[name] for name in fields)
    if total > 0 and expense + capital == total:
        return dict(label='研发投入资本化率',page=page,current=dict(part=float(capital),total=float(total),
                    rate=round(float(capital/total*100),4)),prior=None,delta=None,issue='本表只列本年，不补上年金额。')


def note_amounts(pages, inventory):
    found = {}
    for number, page in enumerate(pages,1):
        text = compact(page)
        if re.search('母公司财务报表主要项目注释|母公司会计报表主要项目|母公司财务报表项目附注',text[:180]) and '目录' not in text and number > 50:
            break
        if re.search('母公司|美元|港元|欧元',text):
            continue
        lines = page.splitlines()
        for index,line in enumerate(lines):
            heading = compact(line)
            if not any(term in heading for term in ('按账龄披露','存货分类','本期费用化研发投入')):
                continue
            block = lines[index:index+28]
            prefix = compact(''.join(lines[max(0,index-5):index]))
            section = compact(''.join(block))
            units = UNIT.findall(prefix[-75:]+section[:85])
            if not units or len(set(units)) != 1:
                continue
            scale = UNITS[units[0]]
            issue = '附近原文提示追溯、口径或合并变化，不判断趋势。' if SCOPE.search(section) else ''
            item = None
            if ('按账龄披露' in heading and re.search(r'(?<!其他)应收账款[（(1一）).、：:]*按账龄披露',prefix+heading)
                    and '账龄期末账面余额期初账面余额' in section[:110]):
                item = aging_table(block,number,scale,issue)
            elif '存货分类' in heading and re.search(r'期末余额期初余额账面余额存货跌价准备.{0,24}账面价值账面余额存货跌价准备.{0,24}账面价值',section[:200]):
                item = inventory_table(block,number,scale,issue,inventory)
            elif '本期费用化研发投入' in heading:
                item = research_table(block,number,scale)
            if item:
                label = item['label']
                found[label] = None if label in found else item
    return [item for item in found.values() if item]
