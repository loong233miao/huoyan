"""Local topic ranking for passages of the current filing only."""
import json
import math
import re
from functools import lru_cache
from pathlib import Path


MODEL = Path(__file__).resolve().parents[1] / 'data' / 'reading' / 'ranker.json'
TOPICS = {
    'cash': ('现金流量表补充资料 将净利润调节 经营性应收项目 经营性应付项目 经营活动产生的现金流量净额',
             '现金流|现金兑现|利润.*现金|赚.*钱.*到账|真金白银|钱.*去哪|账面.*钱'),
    'receivables': ('应收账款 按账龄披露 应收款项 坏账准备 信用减值损失',
                    '应收|回款|赊销|欠.*钱|客户.*拖|账龄|坏账|货款.*收回|收不回来'),
    'inventory': ('存货分类 存货跌价 库存商品 在产品 可变现净值 存货', '库存|存货|压货|积压|跌价|卖不动|仓库|滞销|备货'),
    'advance': ('合同负债 预收款项 预收货款 预收产品款', '合同负债|预收|客户.*先付|先收.*钱|收了钱.*没|预先收'),
    'payables': ('应付账款列示 应付账款 应付票据 应付货款', '应付账款|欠.*供应商|占用.*供应商|供应商.*账期|还没付.*货款'),
    'prepaid': ('预付款项按账龄 预付款项 预付账款 预付货款', '预付|提前付|先付.*供应商|付了钱.*货'),
    'margin': ('毛利率 营业成本 分产品 主营业务成本 营业收入和营业成本', '毛利|赚得少|增收不增利|售价|成本|产品结构'),
    'oneoff': ('非经常性损益 非流动性资产处置 政府补助 其他收益', '非经常|扣非|一次性|补助|补贴|卖资产|卖地|卖厂'),
    'debt': ('短期借款 一年内到期 受限货币资金 使用受限的 受限的货币资金', '短债|到期.*债|还债|偿债|借款|受限|钱.*不能用'),
    'research': ('资本化研发 研发投入 研发费用 开发支出', '研发|资本化|开发支出|研究投入'),
}
ANCHORS = {key: tuple(terms.split()) for key, (terms, _) in TOPICS.items()}
VOCAB = tuple(dict.fromkeys([term for terms in ANCHORS.values() for term in terms] + '''
    销售商品 收到的现金 资产减值准备 递延所得税 折旧 摊销 净利润 存货的减少 补充资料
    信用损失 计提比例 账龄 逾期 单项计提 组合计提 客户 回款 一年以内 1年以内 核销 欠款方
    转回或转销 原材料 在途物资 半成品 产成品 跌价准备 合同履约成本 周转率 账面价值
    履约义务 预收 销售合同 货款 预付 供应商 应付 材料款 工程款 合同资产 应交税费
    非流动负债 保证借款 质押 受限 保证金 利息费用 货币资金 银行存款 担保
    归属于 股东 净额 扣除 营业外收入 损益 公允价值 政府 处置 收益 本期发生额
    营业收入 分行业 分地区 销售量 单价 营业利润 销售费用 成本 费用化 人员薪酬 材料费
    账面余额 期末余额 年末余额 期初余额 上期金额 本期金额 项目 本期增加 本期减少 合计
    '''.split()))
TERM = re.compile('|'.join(map(re.escape, sorted(VOCAB, key=len, reverse=True))))
VERSION = 1


def features(text):
    return set(TERM.findall(text))


def topics_for(question):
    return [key for key, (_, pattern) in TOPICS.items() if re.search(pattern, question)]


def load_weights(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['version'] != VERSION or set(data['weights']) != set(TOPICS):
            return None
        for terms in data['weights'].values():
            if not isinstance(terms, dict) or not set(terms) <= set(VOCAB):
                return None
            if any(type(num) not in (int, float) or not math.isfinite(num) or not 0 < num <= 4 for num in terms.values()):
                return None
        return data['weights']
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        return None


@lru_cache(maxsize=1)
def _cached_weights(modified):
    return load_weights(MODEL)


def current_weights():
    try:
        return _cached_weights(MODEL.stat().st_mtime_ns)
    except OSError:
        return None


def passage_score(text, topics, weights):
    if not topics:
        return 0, 0
    terms = features(text)
    direct_score = trained_score = 0
    for key in topics:
        hits = [term for term in ANCHORS[key] if term in text]
        if not hits:
            continue
        direct = max(min(12, 2 * len(term)) for term in hits) + 2 * (len(hits) - 1)
        learned = sum(value for token, value in (weights or {}).get(key, {}).items() if token in terms)
        direct_score = max(direct_score, direct)
        trained_score = max(trained_score, direct + min(20, learned))
    return direct_score, trained_score
