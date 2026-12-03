"""PostgreSQL control plane. Immutable plan versions and replayable event IDs."""
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def database_url():
    return os.getenv('FLOWGUARD_DATABASE_URL', 'postgresql://flowguard@127.0.0.1:55432/flowguard')


def artifact_root():
    return Path(os.getenv('FLOWGUARD_ARTIFACT_DIR', 'artifacts/console')).resolve()


def connect():
    return psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=5)


def setup():
    with connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS fg_tasks (
          id TEXT PRIMARY KEY, run_id TEXT UNIQUE NOT NULL, prompt TEXT NOT NULL,
          provider TEXT NOT NULL, scenario TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT',
          verdict TEXT, plan_version INTEGER NOT NULL DEFAULT 1, confirmed_version INTEGER,
          cancel_requested BOOLEAN NOT NULL DEFAULT FALSE, resume_selection TEXT,
          human JSONB, report JSONB, heartbeat TIMESTAMPTZ,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
        db.execute('''CREATE TABLE IF NOT EXISTS fg_plans (
          task_id TEXT REFERENCES fg_tasks(id), version INTEGER, body JSONB NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(task_id,version))''')
        db.execute('''CREATE TABLE IF NOT EXISTS fg_events (
          id BIGSERIAL PRIMARY KEY, task_id TEXT REFERENCES fg_tasks(id), kind TEXT NOT NULL,
          data JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())''')
        db.execute('CREATE INDEX IF NOT EXISTS fg_events_replay ON fg_events(task_id,id)')


def event(task_id, kind, data, db=None):
    if db is not None:
        db.execute('INSERT INTO fg_events(task_id,kind,data) VALUES (%s,%s,%s)', (task_id, kind, Jsonb(data)))
    else:
        with connect() as conn:
            event(task_id, kind, data, conn)


def get_task(task_id, db=None):
    if db is None:
        with connect() as conn:
            return get_task(task_id, conn)
    task = db.execute('SELECT * FROM fg_tasks WHERE id=%s', (task_id,)).fetchone()
    if task:
        task['plan'] = db.execute('SELECT body FROM fg_plans WHERE task_id=%s AND version=%s', (task_id, task['plan_version'])).fetchone()['body']
    return task


def events(task_id, after=0):
    with connect() as db:
        return db.execute('SELECT * FROM fg_events WHERE task_id=%s AND id>%s ORDER BY id LIMIT 300', (task_id, after)).fetchall()
