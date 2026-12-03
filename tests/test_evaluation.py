import json
import argparse
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flowguard.evaluation.cli import DATA, fraction, metrics, usage, run
from flowguard.providers import task_for


class EvaluationTests(unittest.TestCase):
    def row(self,expected,actual,status='COMPLETED',recoverable=False,creates=1):
        return dict(expected_judgment=expected,actual_judgment=actual,run_status=status,recoverable=recoverable,sku_rows=1,create_requests=creates)

    def test_denominators_include_errors_and_timeouts(self):
        rows=[self.row('PASS','PASS',recoverable=True),self.row('PASS','INCONCLUSIVE','TIMEOUT',True),self.row('FAIL','FAIL'),self.row('FAIL','PASS'),self.row('FAIL','INCONCLUSIVE','ERROR')]
        score=metrics(rows)
        self.assertEqual(score['normal_pass_rate'],fraction(1,2))
        self.assertEqual(score['defect_detection_rate'],fraction(1,3))
        self.assertEqual(score['false_allow_rate'],fraction(1,3))
        self.assertEqual(score['inconclusive_rate'],fraction(2,5))
        self.assertEqual(score['recovery_success_rate'],fraction(1,2))

    def test_duplicate_creation_is_not_successful_recovery(self):
        score=metrics([self.row('PASS','PASS',recoverable=True,creates=2)])
        self.assertEqual(score['recovery_success_rate'],fraction(0,1))

    def test_empty_denominator_is_not_zero_percent(self):
        self.assertIsNone(metrics([])['defect_detection_rate']['rate'])

    def test_missing_usage_stays_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            (path/'model-usage.jsonl').write_text(json.dumps({'event':'request','call_id':1})+'\n'+json.dumps({'event':'response','call_id':1,'usage':None})+'\n',encoding='utf-8')
            result=usage(path,True)
            self.assertEqual(result['model_calls'],1)
            self.assertIsNone(result['total_tokens'])
            self.assertEqual(result['usage_status'],'unknown')

    def test_partial_usage_does_not_extrapolate(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            events=[dict(event='request',call_id=1),dict(event='request',call_id=2),dict(event='response',call_id=1,usage=dict(prompt_tokens=10,completion_tokens=2,total_tokens=12))]
            (path/'model-usage.jsonl').write_text('\n'.join(json.dumps(e) for e in events),encoding='utf-8')
            result=usage(path,True)
            self.assertEqual(result['usage_status'],'partial')
            self.assertIsNone(result['total_tokens'])
            self.assertEqual(result['observed_total_tokens'],12)

    def test_suites_are_disjoint_and_have_required_fields(self):
        dev=json.loads((DATA/'dev.json').read_text(encoding='utf-8'))['cases']
        fixed=json.loads((DATA/'eval.json').read_text(encoding='utf-8'))['cases']
        self.assertEqual((len(dev),len(fixed)),(10,20))
        self.assertFalse({c['id'] for c in dev}&{c['id'] for c in fixed})
        for case in dev+fixed:
            self.assertEqual(len(case['assertions']),7)
            self.assertTrue(case['initial_data'])
            task=task_for('create','SKU','http://127.0.0.1:1',case['task']['initial'],case['task']['target'])
            self.assertNotIn('private',task)
            self.assertNotIn('expected',task)
            self.assertNotIn('faults',task)

    def test_freeze_rejects_changed_source_before_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            args=argparse.Namespace(suite='dev',cases='d01',count=None,executors=['A'],provider='scripted',repeat=1,timeout=30,max_steps=50,max_calls=50,call_timeout=30,max_retries=2,action_timeout_ms=5000,seed=1,stage='formal',freeze_only=root/'freeze',frozen_config=None,output=root/'runs')
            run(args)
            args.freeze_only=None
            args.frozen_config=root/'freeze'/'freeze.json'
            with patch('flowguard.evaluation.cli.source_hashes',return_value={'changed':'sha'}):
                with self.assertRaisesRegex(ValueError,'Frozen'):
                    run(args)
            self.assertFalse((root/'runs').exists())
