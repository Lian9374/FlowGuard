import unittest

from flowguard.checker import evaluate


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.product = {'sku': 'X', 'price': 9900, 'stock': 0}
        self.observation = dict(http_status=200, loaded=True, sku='X', label_sku='X', price='99.00', availability='已售罄', purchase_enabled=False, url='/product/X')

    def test_healthy(self):
        self.assertEqual(evaluate('X', self.observation, self.product)['status'], 'PASS')

    def test_available_zero_stock(self):
        self.observation.update(purchase_enabled=True, availability='有货')
        result = evaluate('X', self.observation, self.product)
        self.assertEqual(result['status'], 'FAIL')
        self.assertEqual([c['name'] for c in result['checks'] if c['status'] == 'FAIL'], ['purchase_enabled', 'availability'])

    def test_unavailable_or_wrong_identity_never_fails(self):
        for patch in [dict(http_status=404), dict(loaded=False), dict(sku='Y'), dict(label_sku='Y'), dict(error='timeout', loaded=False)]:
            with self.subTest(patch=patch):
                observed = dict(self.observation, purchase_enabled=True, **patch)
                self.assertEqual(evaluate('X', observed, self.product)['status'], 'INCONCLUSIVE')
        self.assertEqual(evaluate('X', self.observation, None)['status'], 'INCONCLUSIVE')

    def test_missing_purchase_evidence(self):
        self.observation['purchase_enabled'] = None
        self.assertEqual(evaluate('X', self.observation, self.product)['status'], 'INCONCLUSIVE')


if __name__ == '__main__':
    unittest.main()
