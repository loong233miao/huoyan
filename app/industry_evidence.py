"""Quarter-specific industrial utilization and matched public peer breadth."""

import re
from datetime import datetime
from functools import lru_cache
from html import unescape
from statistics import median

from app.market import MarketUnavailable, fetch


RELEASES = {
    '2023Q1': '20230418_1938713', '2023Q2': '20230715_1941275', '2023Q3': '20231018_1943652',
    '2023Q4': '20240116_1946617', '2024Q1': '20240416_1948583', '2024Q2': '20240715_1955616',
    '2024Q3': '20241018_1957036', '2024Q4': '20250117_1958324', '2025Q1': '20250416_1959314',
    '2025Q2': '20250715_1960404', '2025Q3': '20251020_1961598', '2025Q4': '20260119_1962320',
    '2026Q1': '20260416_1963322', '2026Q2': '20260715_1964130', '2026Q3': '20261019_1965611',
}
SECTORS = {
    '化学原料和化学制品制造业': '农化制品 化学原料 化学制品 电子化学品Ⅱ',
    '化学纤维制造业': '化学纤维', '医药制造业': '中药Ⅱ 化学制药 生物制品',
    '非金属矿物制品业': '水泥 玻璃玻纤', '黑色金属冶炼和压延加工业': '普钢 特钢Ⅱ',
    '石油和天然气开采业': '油气开采Ⅱ', '煤炭开采和洗选业': '煤炭开采',
    '通用设备制造业': '通用设备', '专用设备制造业': '专用设备 工程机械',
    '食品制造业': '调味发酵品Ⅱ 休闲食品 饮料乳品', '纺织业': '纺织制造',
    '汽车制造业': '乘用车 商用车 汽车零部件',
    '电气机械和器材制造业': '电机Ⅱ 电池 电网设备 白色家电 小家电 厨卫电器',
    '计算机、通信和其他电子设备制造业': '半导体 元件 通信设备 消费电子 计算机设备 光学光电子 其他电子Ⅱ',
    '电力、热力、燃气及水生产和供应业': '电力 燃气Ⅱ',
}


def peer_breadth(row, rows):
    peers = [other for other in rows if row['industry'] and other['industry'] == row['industry']
             and other['code'] != row['code'] and other['yoy']['revenue'] is not None]
    gaps = [other['rates']['inventory'] - other['rates']['revenue'] for other in peers
            if row['industrial'] and None not in (other['rates']['inventory'], other['rates']['revenue'])]
    return dict(count=len(peers), growing=sum(other['yoy']['revenue'] > 0 for other in peers),
                inventory_count=len(gaps), inventory_gap=median(gaps) if len(gaps) >= 3 else None)


def parse_capacity(raw, period):
    def clean(cell):
        return re.sub(r'\s+', '', unescape(re.sub('<[^>]*>', '', cell))).replace('−', '-')

    quarter = '一二三四'[int(period[-1]) - 1] + '季度'
    title = re.search(r'<title[^>]*>(.*?)</title>', raw, re.I | re.S)
    if not title or not re.match(period[:4] + '年' + quarter + '全国(?:规模以上)?工业产能利用率', clean(title[1])):
        raise ValueError('统计表报告期不符')
    values = {}
    for table in re.findall(r'<table\b[^>]*>(.*?)</table>', raw, re.I | re.S):
        rows = [[clean(cell) for cell in re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>', line, re.I | re.S)]
                for line in re.findall(r'<tr\b[^>]*>(.*?)</tr>', table, re.I | re.S)]
        if (len(rows) < 3 or rows[0][:2] != ['行业', quarter] or len(rows[1]) < 2
                or '产能利用率' not in rows[1][0] or '上年同期' not in rows[1][1] or '百分点' not in rows[1][1]):
            continue
        for cells in rows[2:]:
            if len(cells) < 3:
                continue
            name = cells[0].removeprefix('其中：')
            if name not in SECTORS or not all(re.fullmatch(r'[+-]?\d{1,3}(?:\.\d+)?', value) for value in cells[1:3]):
                continue
            rate, delta = map(float, cells[1:3])
            if not (0 <= rate <= 100 and 0 <= rate - delta <= 100):
                continue
            if name in values and values[name] != (rate, delta):
                raise ValueError('统计表重复值冲突')
            values[name] = rate, delta
    if not values:
        raise ValueError('未确认单季列')
    return values


@lru_cache(maxsize=32)
def capacity_table(url, period):
    return parse_capacity(fetch(url, 1_500_000).decode('utf-8'), period)


def capacity(period, industry, cutoff):
    sector = next((name for name, members in SECTORS.items() if industry in members.split()), None)
    if not sector:
        return dict(status='unmapped')
    release = RELEASES.get(period)
    if not release:
        return dict(status='missing')
    published = datetime.strptime(release[:8], '%Y%m%d').date().isoformat()
    if published > cutoff:
        return dict(status='later')
    url = f'https://www.stats.gov.cn/sj/zxfb/{release[:6]}/t{release}.html'
    try:
        rate, delta = capacity_table(url, period)[sector]
    except (MarketUnavailable, KeyError, ValueError):
        return dict(status='missing', url=url)
    return dict(status='matched', sector=sector, published=published, period=period, rate=rate, delta=delta, url=url)


def capacity_trend(period, industry, cutoff):
    current = capacity(period, industry, cutoff)
    if current['status'] != 'matched':
        return current
    position = int(period[:4]) * 4 + int(period[-1]) - 1
    history = []
    for number in range(position - 3, position):
        key = f'{number // 4}Q{number % 4 + 1}'
        history.append(dict(period=key) | capacity(key, industry, cutoff))
    history.append(current)
    deltas = [item.get('delta') for item in history]
    phase = '历史缺口，暂不判断持续性'
    if None not in deltas:
        if all(value > 0 for value in deltas):
            phase = '连续四季利用率同比上行，核对增产是否压低售价'
        elif all(value < 0 for value in deltas):
            phase = '连续四季利用率同比下行，核对低价竞争与扩产压力'
        elif deltas[-1] > 0 >= deltas[-2]:
            phase = '利用率同比刚转正，需订单和销量确认'
        elif deltas[-1] < 0 <= deltas[-2]:
            phase = '利用率同比刚转负，核查新增供给和去库存'
        else:
            phase = '利用率同比方向不连续，不能据此判定周期拐点'
    return current | dict(history=history, phase=phase)
