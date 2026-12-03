import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from flowguard.agent import in_scope, validate_action
from flowguard.providers import OpenAIProvider, parse_action


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.base = 'http://127.0.0.1:12345'
        self.summary = {'url': self.base + '/admin', 'elements': [
            {'id': 'fresh', 'tag': 'input', 'enabled': True, 'readonly': False},
            {'id': 'external', 'tag': 'a', 'enabled': True, 'href': 'https://example.com'}]}

    def test_schema(self):
        for raw in ['[]', '{"type":"exec"}', '{"type":"wait","code":"bad"}', '{"type":[]}', '{"type":"fill","element_id":"fresh","value":4}', '```json\n{}\n```']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_action(raw)

    def test_ids_and_scope(self):
        validate_action({'type': 'fill', 'element_id': 'fresh', 'value': 'x'}, self.summary, self.base)
        for action in [{'type': 'click', 'element_id': 'old'}, {'type': 'click', 'element_id': 'external'}, {'type': 'goto', 'url': 'http://127.0.0.1:12346/admin'}, {'type': 'goto', 'url': 'javascript:alert(1)'}]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                validate_action(action, self.summary, self.base)
        self.assertFalse(in_scope('http://user@127.0.0.1:12345/admin', self.base))
        self.summary['elements'][0]['readonly'] = True
        with self.assertRaises(ValueError):
            validate_action({'type': 'fill', 'element_id': 'fresh', 'value': 'x'}, self.summary, self.base)


class AdapterTests(unittest.TestCase):
    def test_call_deadline(self):
        def slow(*args, **kwargs):
            time.sleep(0.2)
            raise RuntimeError('late response')
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only', 'OPENAI_MODEL': 'mock'}), patch('urllib.request.urlopen', side_effect=slow):
            started = time.monotonic()
            with self.assertRaises(TimeoutError):
                OpenAIProvider().choose({}, {}, [], 0.02)
            self.assertLess(time.monotonic() - started, 0.15)

    def test_missing_config(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            OpenAIProvider()

    def test_http_adapter_contract_and_invalid_json(self):
        captured = []

        class Handler(BaseHTTPRequestHandler):
            content = '{"type":"wait"}'

            def do_POST(self):
                captured.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                body = json.dumps({'choices': [{'message': {'content': self.content}}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only', 'OPENAI_MODEL': 'mock-model', 'OPENAI_BASE_URL': f'http://127.0.0.1:{server.server_port}/v1', 'NO_PROXY': '127.0.0.1'}):
                policy = OpenAIProvider()
                self.assertEqual(policy.choose({}, {}, [], 2), {'type': 'wait'})
                self.assertEqual(captured[0][0], '/v1/chat/completions')
                self.assertEqual(captured[0][1]['response_format'], {'type': 'json_object'})
                Handler.content = 'not json'
                with self.assertRaises(RuntimeError):
                    policy.choose({}, {}, [], 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
