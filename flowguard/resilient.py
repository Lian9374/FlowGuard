"""LangGraph orchestration with a durable write fence and read-only recovery."""
import json
import os
import re
import socket
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from typing import TypedDict
from urllib.parse import parse_qs, urlsplit

import uvicorn
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from playwright.sync_api import Error as BrowserError, sync_playwright

from .agent import in_scope, perform_action, summarize, validate_action
from .checker import evaluate
from .durable import Journal, reconcile_intent, run_lock
from .providers import provider_for, task_for
from .adapters import get_adapter


SCENARIOS = ['healthy', 'wrong-stock-display', 'button-change', 'create-response-timeout',
             'crash-after-create', 'target-ambiguous', 'read-glitch']


class State(TypedDict, total=False):
    sku: str | None
    phase: str
    after_login: str
    summary: dict
    action: dict | None
    operation: str | None
    route: str
    calls: int
    cycles: int
    retries: int
    history: list
    steps: list
    result: dict
    reason: str


def save_json(path, value):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def integrity(directory, sku, shop='classic'):
    """Test harness evidence only; checker never consumes this audit."""
    return get_adapter(shop).integrity(directory, sku)


class HarnessFaults:
    """Deterministic injection kept outside provider, recovery logic and checker."""
    def __init__(self, scenario, journal):
        self.scenario, self.journal = scenario, journal

    def once(self, name):
        with self.journal.connect() as db:
            exists = db.execute('SELECT 1 FROM events WHERE event=?', ('injected_' + name,)).fetchone()
        if exists:
            return False
        self.journal.event('injected_' + name)
        return True


class Runtime:
    def __init__(self, manifest, directory, base, page, context, log, attempt):
        self.manifest, self.directory, self.base = manifest, directory, base
        self.adapter = get_adapter(manifest.get('shop', 'classic'))
        self.page, self.context, self.log, self.attempt = page, context, log, attempt
        self.journal = Journal(directory / 'intent.sqlite3', manifest['run_id'])
        self.faults = HarnessFaults(manifest['scenario'], self.journal)
        self.deadline = time.monotonic() + manifest['timeout']
        self.handles, self.policy, self.active = {}, None, None
        self.blocked = False
        plan = manifest.get('plan', {})
        self.initial = plan.get('initial', {'name': 'FlowGuard 测试商品', 'price': 9900, 'stock': 10})
        self.target = plan.get('target', {**self.initial, 'stock': 0})
        self.operation = plan.get('operation', 'create')

    def record(self, event, **data):
        self.log.write(json.dumps({'event': event, 'time_utc': datetime.now(timezone.utc).isoformat(), 'attempt': self.attempt, 'run_id': self.manifest['run_id'], **data}, ensure_ascii=False) + '\n')
        self.log.flush()

    def budget(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('Resilient execution time limit reached')
        self.page.set_default_timeout(max(1, min(self.manifest.get('action_timeout', 5000), left * 1000)))
        return left

    def release(self):
        for handle in self.handles.values():
            try:
                handle.dispose()
            except BrowserError:
                pass
        self.handles = {}

    def fail(self, reason):
        self.record('inconclusive', reason=reason)
        return {'route': 'report', 'result': {'status': 'INCONCLUSIVE', 'checks': [dict(
            name='resilient_workflow', expected='verified workflow with unambiguous writes', actual=reason,
            status='INCONCLUSIVE', evidence=str(self.directory / 'resilient.jsonl'))]}, 'reason': reason}

    def retry(self, state, error, node='observe'):
        count = state.get('retries', 0) + 1
        self.record('retry', node=node, count=count, error=str(error), next='fresh_observation' if node == 'observe' else node)
        if count > self.manifest['max_retries']:
            return self.fail('Retry limit reached: ' + str(error))
        return {'route': node, 'retries': count, 'action': None}

    def bootstrap(self, state):
        return {'route': 'reconcile', 'action': None, 'summary': {}, 'operation': None}

    def reconcile(self, state):
        self.budget()
        sku = state.get('sku')
        if not sku:
            return {'route': 'human', 'reason': 'Target SKU is ambiguous; choose one candidate before any browser write'}
        try:
            rows = self.adapter.read_business(self.directory / 'shop.sqlite3', sku)
        except sqlite3.Error as exc:
            return self.retry(state, exc, 'reconcile')
        intents = {i['operation']: i for i in self.journal.intents() if i['operation'] in ('create', 'update')}
        for op in ('create', 'update'):
            intent = intents.get(op)
            if intent and intent['status'] != 'confirmed':
                verdict = reconcile_intent(intent, rows)
                self.record('reconciliation', operation=op, sku=sku, actual=rows, expected=intent['desired'], verdict=verdict, read_only=True)
                if verdict != 'confirmed':
                    return {'route': 'human', 'reason': f'{op} outcome remains uncertain; no write replay allowed'}
                self.journal.mark(op, 'confirmed')
                intent['status'] = 'confirmed'
        if not intents and rows:
            if self.operation in ('update', 'inspect') and len(rows) == 1 and rows[0] == {'sku': sku, **self.initial}:
                self.journal.prepare('adopt', sku, rows[0])
                self.journal.mark('adopt', 'confirmed')
                after = 'inspect' if self.operation == 'inspect' else 'confirm'
            else:
                return {'route': 'human', 'reason': 'Target exists without matching confirmed plan; cannot safely adopt it'}
        if intents:
            expected = self.target if 'update' in intents and intents['update']['status'] == 'confirmed' else self.initial
            if len(rows) != 1 or rows[0] != {'sku': sku, **expected}:
                return {'route': 'human', 'reason': 'Owned target fields cannot be confirmed'}
            if 'update' in intents and intents['update']['status'] == 'confirmed':
                if rows[0]['stock'] != self.target['stock']:
                    return {'route': 'human', 'reason': 'Confirmed update no longer matches business data'}
                after = 'inspect'
            elif rows[0]['stock'] == self.initial['stock']:
                after = 'confirm'
            else:
                return {'route': 'human', 'reason': 'Unexpected stock without confirmed update intent'}
        elif not rows:
            if self.operation != 'create':
                return {'route': 'human', 'reason': 'Confirmed existing target is missing; no implicit creation allowed'}
            after = 'create'
        # Login is a new UI session, never a replay of an old browser handle/cookie.
        self.page.goto(self.base + self.adapter.login, wait_until='networkidle')
        self.record('recovery_ready', sku=sku, next_phase=after, read_only_reconciliation=True)
        return {'phase': 'login', 'after_login': after, 'route': 'observe', 'retries': 0, 'action': None}

    def human(self, state):
        # This node has NO browser actions or business writes, including on resume.
        selection = interrupt({'reason': state.get('reason'), 'run_id': self.manifest['run_id'],
                               'sku': state.get('sku'), 'candidates': self.manifest['candidates'],
                               'instruction': 'resume --confirm-sku <exact candidate>; unresolved writes are read back again, never replayed'})
        candidates = self.manifest['candidates']
        if not isinstance(selection, str) or selection not in candidates or (state.get('sku') and selection != state['sku']):
            return self.fail('Human selection does not match the owned target')
        self.journal.event('human_selection', sku=selection)
        return {'sku': selection, 'route': 'reconcile', 'reason': ''}

    def observe_node(self, state):
        self.budget()
        self.release()
        if state.get('cycles', 0) >= self.manifest['max_steps']:
            return self.fail('Resilient step limit reached')
        try:
            if self.faults.scenario == 'read-glitch' and self.faults.once('read-glitch'):
                raise BrowserError('Injected temporary page read failure')
            if not in_scope(self.page.url, self.base):
                return self.fail('Page outside test site')
            phase, sku = state.get('phase', 'login'), state['sku']
            steps = list(state.get('steps', []))
            if phase == 'login' and self.adapter.is_catalog(self.page.url):
                phase = state.get('after_login', 'create')
                if phase in ('confirm', 'inspect'):
                    self.page.goto(self.base + self.adapter.search(sku), wait_until='networkidle')
            path = urlsplit(self.page.url).path
            row = self.adapter.row(self.page, sku)
            if phase == 'create' and path == self.adapter.catalog and row.count() == 1:
                phase = 'confirm'
            if phase == 'confirm' and path == self.adapter.catalog and self.adapter.searched(self.page.url, sku):
                if not self.adapter.row_matches(row, self.initial):
                    return self.fail('Cannot confirm creation by SKU search')
                steps.append({'name': 'create_and_confirm' if self.operation == 'create' else 'search_and_confirm', 'status': 'PASS', 'evidence': row.inner_text()})
                phase = 'inspect' if self.initial == self.target else 'zero'
            # Preserve stage-two fix: stock confirmation does not require a particular query string.
            if phase == 'zero' and path == self.adapter.catalog and self.adapter.row_matches(row, self.target) and any(i['operation']=='update' and i['status']=='confirmed' for i in self.journal.intents()):
                phase = 'inspect'
            summary, self.handles = summarize(self.page)
            self.record('page_summary', phase=phase, summary=summary)
            return {'phase': phase, 'steps': steps, 'summary': summary, 'route': 'decide', 'cycles': state.get('cycles', 0) + 1}
        except BrowserError as exc:
            return self.retry(state, exc)

    def decide(self, state):
        left = self.budget()
        if state.get('calls', 0) >= self.manifest['max_calls']:
            return self.fail('Resilient model call limit reached')
        if self.policy is None:
            self.policy = provider_for(self.manifest['provider'])
        call = state.get('calls', 0) + 1
        # Count the request durably before contacting the model, including crash windows.
        self.journal.event('provider_call', call=call)
        task = task_for(state['phase'], state['sku'], self.base, self.initial, self.target, self.operation, self.adapter)
        try:
            action = self.policy.choose(task, state['summary'], state.get('history', []), min(left, self.manifest['call_timeout']))
        except (RuntimeError, ValueError, TimeoutError) as exc:
            return {**self.fail(str(exc)), 'calls': call}
        self.record('model_action', call=call, action=action)
        return {'action': action, 'calls': call, 'route': 'validate'}

    def validate(self, state):
        self.budget()
        action, summary = state['action'], state['summary']
        try:
            validate_action(action, summary, self.base)
            kind = action['type']
            if kind == 'finish':
                if state['phase'] != 'inspect' or urlsplit(self.page.url).path != self.adapter.front(state['sku']):
                    return self.fail('Premature finish; workflow or target not confirmed')
                return {'route': 'check', 'operation': None}
            operation = None
            if kind in ('fill', 'click'):
                handle = self.handles[action['element_id']]
                if kind == 'click' and urlsplit(self.page.url).path == self.adapter.create and handle.evaluate("e => e.tagName === 'BUTTON'"):
                    if self.faults.scenario == 'button-change' and self.faults.once('button-change'):
                        handle.evaluate("e => {const n=e.cloneNode(true); n.textContent='提交商品'; e.replaceWith(n)}")
                        self.record('test_injection', kind='button-change', old_id=action['element_id'])
                        self.page.screenshot(path=str(self.directory / 'button-change.png'))
                if self.page.url != summary['url'] or not handle.evaluate('e => e.isConnected && e.ownerDocument === document') or not handle.is_visible():
                    return self.retry(state, 'Element detached; observe and decide again')
                if kind == 'click':
                    path = urlsplit(self.page.url).path
                    operation = self.adapter.form_operation(path, handle, state['sku'])
                    if operation:
                        values = self.page.locator(self.adapter.form_selector).evaluate('e => Object.fromEntries(new FormData(e))')
                        expected = {'sku': state['sku'], **(self.initial if operation == 'create' else self.target)}
                        if self.adapter.decode_write(values) != expected:
                            return self.fail('Write target or field values do not match task')
                        if operation == 'create' and state['phase'] != 'create':
                            return self.fail('Creation outside create phase refused')
                        if operation == 'update' and state['phase'] != 'zero':
                            return self.fail('Stock update outside zero phase refused')
                    elif handle.get_attribute('href') == self.adapter.create:
                        operation = 'open_create'
            return {'route': 'intent', 'operation': operation}
        except BrowserError as exc:
            return self.retry(state, exc)
        except (ValueError, KeyError) as exc:
            if 'element id' in str(exc).lower():
                return self.retry(state, exc)
            return self.fail(str(exc))

    def intent(self, state):
        self.budget()
        op = state.get('operation')
        if op:
            desired = {'sku': state['sku'], **(self.target if op == 'update' else self.initial)}
            old = next((i for i in self.journal.intents() if i['operation'] == op), None)
            if op in ('create', 'update') and old and old['status'] in ('sent', 'confirmed'):
                self.record('write_replay_blocked', operation=op)
                return {'route': 'reconcile'}
            self.journal.prepare(op, state['sku'], desired)
            self.record('intent_persisted', operation=op, sku=state['sku'], desired=desired)
        return {'route': 'execute'}

    def route_request(self, route):
        request = route.request
        if not in_scope(request.url, self.base):
            self.record('request_blocked', reason='outside test site')
            return route.abort()
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and urlsplit(request.url).path != self.adapter.login_api:
            op = 'create' if request.method == 'POST' else 'update'
            try:
                payload = request.post_data_json
                intent = next(i for i in self.journal.intents() if i['operation'] == op)
                desired = intent['desired']
                valid = self.active == op and urlsplit(request.url).path == self.adapter.api_path and request.method == ('POST' if op == 'create' else self.adapter.update_method) and self.adapter.decode_write(payload) == desired
            except Exception:
                valid = False
            if not valid:
                self.active = None
                self.blocked = True
                self.record('request_blocked', reason='no matching durable write authorization')
                return route.abort()
            # One approval permits one request, even if page JS submits twice.
            self.active = None
            self.journal.event('browser_write_request', operation=op, sku=desired['sku'])
            self.record('browser_write_request', operation=op, sku=desired['sku'])
        route.continue_()

    def execute(self, state):
        self.budget()
        op = state.get('operation')
        action = state['action']
        if action['type'] in ('fill', 'click'):
            try:
                handle = self.handles[action['element_id']]
                if self.page.url != state['summary']['url'] or not handle.evaluate('e => e.isConnected && e.ownerDocument === document') or not handle.is_visible():
                    return self.retry(state, 'Element changed before execution; observe and decide again')
            except (BrowserError, KeyError) as exc:
                return self.retry(state, exc)
        if op:
            self.journal.mark(op, 'sent')
        self.active = op if op in ('create', 'update') else None
        try:
            perform_action(self.page, self.handles, state['action'], state['summary'], self.base, self.adapter)
            if self.blocked:
                return self.fail('Unauthorized or duplicate write request blocked')
            if op == 'create' and self.faults.scenario == 'crash-after-create' and self.faults.once('crash-after-create'):
                # Real abrupt process exit AFTER SQLite commit, BEFORE intent confirmation.
                self.page.screenshot(path=str(self.directory / 'interrupted.png'))
                self.context.tracing.stop(path=str(self.directory / 'trace-interrupted.zip'))
                self.journal.event('process_exit_after_commit', exit_code=86)
                self.record('process_exit_after_commit', exit_code=86, sku=state['sku'])
                save_json(self.directory / 'report.json', {'status': 'INCONCLUSIVE', 'run_id': self.manifest['run_id'], 'sku': state['sku'], 'reason': 'Injected process interruption after committed creation', 'integrity': integrity(self.directory, state['sku'], self.adapter.name), 'trace': str(self.directory / 'trace-interrupted.zip')})
                os._exit(86)
            if op == 'open_create':
                self.journal.mark(op, 'confirmed')
            self.page.wait_for_load_state('networkidle')
            self.record('execution_result', action=state['action'], outcome='executed', url=self.page.url)
            history = (state.get('history', []) + [{'action': state['action'], 'outcome': 'executed', 'url': self.page.url}])[-6:]
            return {'route': 'reconcile' if op in ('create', 'update') else 'observe', 'retries': 0, 'history': history}
        except (BrowserError, ValueError) as exc:
            self.record('execution_result', outcome='timeout_or_browser_error', operation=op, error=str(exc))
            if op in ('create', 'update'):
                # No retries of mutations. Read back the exact SKU first.
                return {'route': 'reconcile', 'action': None}
            return self.retry(state, exc)
        finally:
            self.active = None
            self.release()

    def check(self, state):
        self.budget()
        observation = self.adapter.observe(self.page, self.page.url)
        if observation.get('error'):
            return self.retry(state, observation['error'])
        try:
            product = self.adapter.read_product(self.directory / 'shop.sqlite3', state['sku'])
        except sqlite3.Error as exc:
            return self.retry(state, exc, 'check')
        result = evaluate(state['sku'], observation, product, self.target['price'], self.target['stock'])
        result['observation'] = observation
        self.record('checker', **result)
        # A confirmed business FAIL is terminal; never retried away.
        return {'result': result, 'route': 'report'}

    def report(self, state):
        result = dict(state.get('result') or self.fail('Graph stopped without a verdict')['result'])
        result.update(run_id=self.manifest['run_id'], sku=state.get('sku'), engine='resilient',
                      provider=self.manifest['provider'], scenario=self.manifest['scenario'], shop=self.adapter.name,
                      calls=state.get('calls', 0), cycles=state.get('cycles', 0), steps=state.get('steps', []),
                      intent_journal=str(self.directory / 'intent.sqlite3'), checkpoints=str(self.directory / 'checkpoints.sqlite3'),
                      log=str(self.directory / 'resilient.jsonl'), integrity=integrity(self.directory, state.get('sku'), self.adapter.name))
        self.record('report', status=result['status'], integrity=result['integrity'])
        return {'result': result, 'route': 'end'}

    def graph(self, saver):
        graph = StateGraph(State)
        nodes = {'bootstrap': self.bootstrap, 'reconcile': self.reconcile, 'human': self.human,
                 'observe': self.observe_node, 'decide': self.decide, 'validate': self.validate,
                 'intent': self.intent, 'execute': self.execute, 'check': self.check, 'report': self.report}
        for name, node in nodes.items():
            graph.add_node(name, node)
        graph.add_edge(START, 'bootstrap')
        for name in nodes:
            graph.add_conditional_edges(name, lambda state: state['route'], {**{n: n for n in nodes}, 'end': END})
        return graph.compile(checkpointer=saver)


def run(args, resume=False):
    root = args.output.resolve()
    run_id = args.run_id or (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', run_id):
        raise ValueError('run_id must contain 1-100 letters, digits, _ or -')
    directory = root / run_id
    if not resume:
        directory.mkdir(parents=True, exist_ok=False)
        sku = 'FG-' + uuid.uuid4().hex
        manifest = {'run_id': run_id, 'sku': None if args.scenario == 'target-ambiguous' else sku,
                    'candidates': [sku, sku + '-B'] if args.scenario == 'target-ambiguous' else [sku],
                    'scenario': args.scenario, 'shop': getattr(args, 'shop', 'classic'), 'provider': args.provider, 'max_steps': args.max_steps,
                    'max_calls': args.max_calls, 'timeout': args.timeout, 'call_timeout': args.call_timeout,
                    'max_retries': args.max_retries}
        get_adapter(manifest['shop']).initialize(directory / 'shop.sqlite3')
        save_json(directory / 'run.json', manifest)
        save_json(directory / 'report.json', {'status': 'INCONCLUSIVE', 'run_id': run_id, 'sku': manifest['sku'], 'reason': 'Run initialized; no final business verdict yet'})
    else:
        manifest = json.loads((directory / 'run.json').read_text(encoding='utf-8'))
        if manifest['run_id'] != run_id:
            raise ValueError('Manifest run_id mismatch')
    with run_lock(directory / 'run.lock'):
        return run_locked(args, directory, manifest, resume)


def run_locked(args, directory, manifest, resume, runtime_class=Runtime, saver_factory=None):
    started = time.monotonic()
    previous = json.loads((directory / 'report.json').read_text(encoding='utf-8'))
    if resume and previous['status'] in ('PASS', 'FAIL'):
        print(json.dumps({'status': previous['status'], 'report': str(directory / 'report.json'), 'terminal_result_preserved': True}))
        return 0 if previous['status'] == 'PASS' else 1
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    server = uvicorn.Server(uvicorn.Config(get_adapter(manifest.get('shop','classic')).app(directory / 'shop.sqlite3', manifest['scenario']), log_level='warning'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    result = {'status': 'INCONCLUSIVE', 'run_id': manifest['run_id'], 'reason': 'Startup failed'}
    attempt = uuid.uuid4().hex[:8]
    print(json.dumps({'run_id': manifest['run_id'], 'artifacts': str(directory), 'resume': resume}), flush=True)
    try:
        for _ in range(100):
            connection = HTTPConnection('127.0.0.1', port, timeout=0.5)
            try:
                connection.request('GET', get_adapter(manifest.get('shop','classic')).login)
                if connection.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.1)
            finally:
                connection.close()
        else:
            raise RuntimeError('Server did not become ready')
        checkpoint_context = saver_factory() if saver_factory else SqliteSaver.from_conn_string(str(directory / 'checkpoints.sqlite3'))
        with (directory / 'resilient.jsonl').open('a', encoding='utf-8') as log, checkpoint_context as saver, sync_playwright() as pw:
            browser = pw.chromium.launch(timeout=manifest['timeout'] * 1000)
            try:
                context = browser.new_context(service_workers='block', extra_http_headers={'X-FlowGuard-Run': manifest['run_id']})
                context.tracing.start(screenshots=True, snapshots=True, sources=True)
                page = context.new_page()
                page.set_default_timeout(5000)
                runtime = runtime_class(manifest, directory, base, page, context, log, attempt)
                runtime.deadline = started + manifest['timeout']
                context.route('**/*', runtime.route_request)
                context.on('page', lambda popup: popup.close() if len(context.pages) > 1 else None)
                graph = runtime.graph(saver)
                config = {'configurable': {'thread_id': manifest['run_id']}, 'recursion_limit': manifest['max_steps'] * 10 + 100}
                snapshot = graph.get_state(config)
                try:
                    if snapshot.values.get('result', {}).get('status') in ('PASS', 'FAIL'):
                        output = {**snapshot.values, 'result': runtime.report(snapshot.values)['result']}
                        runtime.record('terminal_result_preserved', status=output['result']['status'])
                    elif resume and args.confirm_sku:
                        if not snapshot.tasks or not any(t.interrupts for t in snapshot.tasks):
                            raise ValueError('No pending human pause to confirm')
                        output = graph.invoke(Command(resume=args.confirm_sku), config)
                    else:
                        if snapshot.values:
                            # Reset execution to reconciliation; NEVER replay a saved write node.
                            with runtime.journal.connect() as db:
                                calls = db.execute("SELECT count(*) FROM events WHERE event='provider_call'").fetchone()[0]
                            graph.update_state(config, {'action': None, 'summary': {}, 'operation': None, 'route': 'reconcile', 'retries': 0, 'history': [], 'calls': calls}, as_node='bootstrap')
                            runtime.record('resume_reentry', next='reconcile', stale_actions_discarded=True)
                            output = graph.invoke(None, config)
                        else:
                            output = graph.invoke({'sku': manifest['sku'], 'phase': 'login', 'calls': 0, 'cycles': 0, 'retries': 0, 'steps': [], 'history': []}, config)
                    if output.get('__interrupt__'):
                        payload = output['__interrupt__'][0].value
                        result = {'status': 'INCONCLUSIVE', 'paused': True, 'human_confirmation': payload,
                                  'run_id': manifest['run_id'], 'sku': output.get('sku'), 'integrity': integrity(directory, output.get('sku'))}
                        runtime.record('human_pause', payload=payload, browser_write_in_pause_node=False)
                    else:
                        result = output['result']
                except Exception as exc:
                    result = {**runtime.fail(str(exc))['result'], 'run_id': manifest['run_id'], 'sku': graph.get_state(config).values.get('sku'), 'error': str(exc)}
                finally:
                    runtime.release()
                    if result['status'] != 'PASS':
                        try:
                            path = directory / f'failure-{attempt}.png'
                            page.screenshot(path=str(path), full_page=True, timeout=5000)
                            result['screenshot'] = str(path)
                        except BrowserError as exc:
                            result['screenshot_error'] = str(exc)
                    trace = directory / f'trace-{attempt}.zip'
                    context.tracing.stop(path=str(trace))
                    result['trace'] = str(trace)
                    result['attempt'] = attempt
                    result['intents'] = runtime.journal.intents()
            finally:
                browser.close()
    except Exception as exc:
        result['error'] = str(exc)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        result.update(run_id=manifest['run_id'], shop=manifest.get('shop','classic'), engine='resilient', provider=manifest['provider'], scenario=manifest['scenario'], artifacts=str(directory))
        save_json(directory / f'report-{attempt}.json', result)
        save_json(directory / 'report.json', result)
    print(json.dumps({'status': result['status'], 'run_id': manifest['run_id'], 'report': str(directory / 'report.json'), 'paused': result.get('paused', False), 'human_confirmation': result.get('human_confirmation')}, ensure_ascii=False))
    return {'PASS': 0, 'FAIL': 1, 'INCONCLUSIVE': 2}[result['status']]
