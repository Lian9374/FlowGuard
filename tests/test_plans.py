import unittest

from flowguard.plans import draft, normalize
from flowguard.checker import evaluate


class PlanTests(unittest.TestCase):
    def test_general_prices_and_quantities(self):
        plan = draft('创建售价149元、库存8的商品，把价格改为129元，库存改为3并检查前台。', 'scripted', 'FG-X', 'healthy')
        self.assertEqual(plan['initial']['price'], 14900)
        self.assertEqual(plan['target']['price'], 12900)
        self.assertEqual(plan['initial']['stock'], 8)
        self.assertEqual(plan['target']['stock'], 3)
        self.assertEqual(plan['questions'], [])

    def test_missing_quantities_are_not_silently_filled(self):
        plan = draft('创建一个商品并检查前台。', 'scripted', 'FG-X', 'healthy')
        self.assertIsNone(plan['initial']['price'])
        self.assertTrue(plan['questions'])

    def test_uncertain_target_requires_explicit_choice(self):
        plan = draft('把那个商品库存改为0。', 'scripted', 'FG-X', 'healthy')
        self.assertIsNone(plan['sku'])
        self.assertIn('SAMPLE', plan['candidates'])
        self.assertTrue(plan['questions'])
        plan['sku'] = 'SAMPLE'
        self.assertEqual(normalize(plan)['questions'], [])

    def test_inspect_never_changes_existing_product(self):
        plan = draft('搜索 SAMPLE 并检查前台。', 'scripted', 'FG-X', 'healthy')
        self.assertEqual(plan['operation'], 'inspect')
        self.assertEqual(plan['initial'], plan['target'])
        self.assertEqual(plan['initial']['stock'], 5)

    def test_unsupported_operations_and_invalid_values_rejected(self):
        with self.assertRaises(ValueError):
            draft('删除 SAMPLE 商品。', 'scripted', 'FG-X', 'healthy')
        plan = draft('创建99元库存10的商品。', 'scripted', 'FG-X', 'healthy')
        plan['target']['stock'] = -1
        with self.assertRaises(ValueError):
            normalize(plan)

    def test_checker_uses_confirmed_expectations(self):
        observation = dict(http_status=200, loaded=True, sku='X', label_sku='X', price='129.00', availability='有货', purchase_enabled=True)
        product = dict(sku='X', price=12900, stock=3)
        self.assertEqual(evaluate('X', observation, product, 12900, 3)['status'], 'PASS')
        self.assertEqual(evaluate('X', observation, product, 14900, 3)['status'], 'FAIL')
