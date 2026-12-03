import tempfile
import io
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from flowguard.durable import Journal, read_business, reconcile_intent, run_lock
from flowguard.shop import initialize
from flowguard.resilient import Runtime


class DurableTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.expected = dict(sku='FG-X', name='FlowGuard 测试商品', price=9900, stock=10)

    def test_reopened_journal_survives_unconfirmed_write(self):
        journal = Journal(self.root / 'intent.sqlite3', 'same-run')
        journal.prepare('create', 'FG-X', self.expected)
        journal.mark('create', 'sent')
        reopened = Journal(self.root / 'intent.sqlite3', 'same-run')
        intent = reopened.intents()[0]
        self.assertEqual(intent['run_id'], 'same-run')
        self.assertEqual(intent['status'], 'sent')
        self.assertEqual(reconcile_intent(intent, [self.expected]), 'confirmed')

    def test_missing_mismatched_or_multiple_results_are_uncertain(self):
        intent = {'desired': self.expected}
        for rows in [[], [dict(self.expected, stock=0)], [dict(self.expected, price=9800)], [dict(self.expected, sku='OTHER')], [self.expected, self.expected]]:
            with self.subTest(rows=rows):
                self.assertEqual(reconcile_intent(intent, rows), 'uncertain')

    def test_conflicting_intent_cannot_replace_target(self):
        journal = Journal(self.root / 'intent.sqlite3', 'run')
        journal.prepare('create', 'FG-X', self.expected)
        with self.assertRaises(ValueError):
            journal.prepare('create', 'FG-Y', dict(self.expected, sku='FG-Y'))
        self.assertEqual(journal.intents()[0]['sku'], 'FG-X')

    def test_business_read_is_read_only(self):
        database = self.root / 'shop.sqlite3'
        initialize(database)
        self.assertEqual(read_business(database, 'SAMPLE')[0]['stock'], 5)
        self.assertEqual(read_business(database, 'UNKNOWN'), [])

    def test_concurrent_resume_is_rejected(self):
        with run_lock(self.root / 'run.lock'):
            with self.assertRaises(RuntimeError):
                with run_lock(self.root / 'run.lock'):
                    self.fail('Concurrent lock acquired')

    def test_uncertain_write_pauses_without_browser_replay(self):
        initialize(self.root / 'shop.sqlite3')
        page = MagicMock()
        manifest = {'run_id': 'uncertain', 'scenario': 'healthy', 'timeout': 10, 'max_retries': 2}
        runtime = Runtime(manifest, self.root, 'http://127.0.0.1:1234', page, MagicMock(), io.StringIO(), 'attempt')
        runtime.journal.prepare('create', 'FG-X', self.expected)
        runtime.journal.mark('create', 'sent')
        result = runtime.reconcile({'sku': 'FG-X'})
        self.assertEqual(result['route'], 'human')
        self.assertEqual(runtime.journal.intents()[0]['status'], 'sent')
        page.goto.assert_not_called()
