import unittest

from app.public_company import profile_from_public


class PublicCompanyTest(unittest.TestCase):
    def test_code_and_exchange_match_and_competitive_claims_are_attributed(self):
        row = {'SECUCODE': '002783.SZ', 'SECURITY_CODE': '002783', 'INDUSTRYCSRC1': '制造业-化学制品',
               'ORG_PROFILE': '已有多年发展。公司生产经营业务主要有五大板块:民爆器材、化工产品、矿业产品、工程服务和物流。公司具备完整产业链，已形成生产和服务一体化的模式。',
               'BUSINESS_SCOPE': '这是注册经营范围，不能当主营业务。'}
        data = {'jbzl': [row]}
        self.assertEqual(profile_from_public(data, 'SH002783'), {})
        self.assertEqual(profile_from_public(data, 'SZ000001'), {})
        fields = profile_from_public(data, 'SZ002783')
        self.assertEqual(set(fields), {'industry', 'business', 'competition'})
        self.assertIn('物流', fields['business']['value'])
        self.assertNotIn('注册经营范围', fields['business']['value'])
        self.assertIn('资料转述', fields['competition']['source_label'])
        self.assertNotIn('page', fields['industry'])
