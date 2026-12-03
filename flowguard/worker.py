"""Single independent Worker; PostgreSQL advisory lock fences duplicate workers."""
import argparse
import json
import threading
import time
import uuid
from contextlib import contextmanager
from types import SimpleNamespace

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.types.json import Jsonb

from . import console_store as store
from .durable import run_lock
from .resilient import Runtime, run_locked, save_json
from .shop import initialize
from .adapters import get_adapter


class WebRuntime(Runtime):
    def record(self, event, **data):
        super().record(event, **data)
        store.event(self.manifest['task_id'], event, {'attempt': self.attempt, 'run_id': self.manifest['run_id'], **data})

    def budget(self):
        with store.connect() as db:
            task = db.execute('SELECT cancel_requested FROM fg_tasks WHERE id=%s', (self.manifest['task_id'],)).fetchone()
        if not task or task['cancel_requested']:
            raise RuntimeError('Task cancellation requested; no further browser actions')
        return super().budget()

    def report(self, state):
        result = super().report(state)
        result['result']['checkpoints'] = 'PostgreSQL thread_id=' + self.manifest['run_id']
        result['result']['plan_version'] = self.manifest['plan_version']
        result['result']['plan'] = self.manifest['plan']
        return result


@contextmanager
def postgres_saver():
    with PostgresSaver.from_conn_string(store.database_url()) as saver:
        saver.setup()
        yield saver


def claim():
    with store.connect() as db:
        task = db.execute("SELECT * FROM fg_tasks WHERE status IN ('QUEUED','RUNNING','CANCEL_REQUESTED') ORDER BY CASE WHEN status='RUNNING' THEN 0 ELSE 1 END,created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not task:
            return None
        if task['cancel_requested']:
            db.execute("UPDATE fg_tasks SET status='CANCELLED',verdict=NULL,updated_at=now() WHERE id=%s", (task['id'],))
            store.event(task['id'], 'cancelled', {'message': '取消完成；不会重发待确认写入'}, db)
            return None
        recovered = task['status'] == 'RUNNING'
        db.execute("UPDATE fg_tasks SET status='RUNNING',heartbeat=now(),updated_at=now() WHERE id=%s", (task['id'],))
        store.event(task['id'], 'worker_recovered' if recovered else 'worker_started', {'run_id': task['run_id'], 'message': 'Worker 重启，先核对未确认写入' if recovered else 'Worker 开始执行已确认计划', 'confirmed_version': task['confirmed_version']}, db)
        task['plan'] = db.execute('SELECT body FROM fg_plans WHERE task_id=%s AND version=%s', (task['id'], task['confirmed_version'])).fetchone()['body']
        return task


def execute(task):
    directory = store.artifact_root() / task['run_id']
    plan = task['plan']
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / 'run.json'
    if not manifest_path.exists():
        manifest = {'run_id': task['run_id'], 'task_id': task['id'], 'sku': plan['sku'],
                    'candidates': plan['candidates'] or [plan['sku']], 'plan': plan, 'plan_version': task['confirmed_version'],
                    'scenario': task['scenario'], 'shop': plan.get('shop','classic'), 'provider': task['provider'], 'max_steps': 60, 'max_calls': 60,
                    'timeout': 300, 'call_timeout': 30, 'max_retries': 2}
        # Create database before publishing manifest; never reinitialize an existing business DB.
        if not (directory / 'shop.sqlite3').exists():
            get_adapter(manifest['shop']).initialize(directory / 'shop.sqlite3')
        save_json(directory / 'report.json', {'status': 'INCONCLUSIVE', 'run_id': task['run_id'], 'reason': 'Initialized'})
        save_json(manifest_path, manifest)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest['plan'] != plan or manifest['plan_version'] != task['confirmed_version']:
        raise ValueError('Confirmed plan version differs from execution manifest')
    stopped = threading.Event()

    def heartbeat():
        while not stopped.wait(2):
            try:
                with store.connect() as db:
                    db.execute('UPDATE fg_tasks SET heartbeat=now() WHERE id=%s', (task['id'],))
            except Exception:
                pass

    beat = threading.Thread(target=heartbeat, daemon=True)
    beat.start()
    try:
        with run_lock(directory / 'run.lock'):
            run_locked(SimpleNamespace(confirm_sku=task['resume_selection']), directory, manifest, True, runtime_class=WebRuntime, saver_factory=postgres_saver)
        report = json.loads((directory / 'report.json').read_text(encoding='utf-8'))
        with store.connect() as db:
            current = db.execute('SELECT cancel_requested FROM fg_tasks WHERE id=%s FOR UPDATE', (task['id'],)).fetchone()
            if current['cancel_requested']:
                status, verdict, human = 'CANCELLED', None, None
            elif report.get('paused'):
                status, verdict, human = 'WAITING_HUMAN', None, report['human_confirmation']
            else:
                status = 'COMPLETED' if report['status'] in ('PASS', 'FAIL') else 'ERROR'
                verdict, human = report['status'], None
            payload = dict(report, plan_version=task['confirmed_version'], plan=plan)
            if verdict is None:
                payload.update(execution_status=report['status'], status=None, checks=[])
            db.execute('UPDATE fg_tasks SET status=%s,verdict=%s,human=%s,report=%s,resume_selection=NULL,updated_at=now() WHERE id=%s',
                       (status, verdict, Jsonb(human), Jsonb(payload), task['id']))
            store.event(task['id'], 'task_state', {'status': status, 'verdict': verdict, 'human': human, 'plan_version': task['confirmed_version']}, db)
    finally:
        stopped.set()
        beat.join(timeout=3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    store.setup()
    with store.connect() as lock:
        lock.autocommit = True
        acquired = lock.execute('SELECT pg_try_advisory_lock(71942004) AS acquired').fetchone()['acquired']
        if not acquired:
            print('A FlowGuard Worker is already active. Only one Worker is supported.', flush=True)
            return 2
        print('FlowGuard Worker ready (single worker, PostgreSQL checkpoints).', flush=True)
        while True:
            task = claim()
            if not task:
                if args.once:
                    return 0
                time.sleep(0.5)
                continue
            try:
                execute(task)
            except Exception as exc:
                with store.connect() as db:
                    db.execute("UPDATE fg_tasks SET status='ERROR',verdict='INCONCLUSIVE',updated_at=now() WHERE id=%s", (task['id'],))
                    store.event(task['id'], 'worker_error', {'error': str(exc)}, db)
            if args.once:
                return 0


if __name__ == '__main__':
    raise SystemExit(main())
