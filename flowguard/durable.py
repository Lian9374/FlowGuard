"""Crash-durable intent journal; deliberately separate from graph checkpoints."""
import json
import os
import sqlite3
from contextlib import contextmanager


class Journal:
    def __init__(self, path, run_id):
        self.path, self.run_id = path, run_id
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS intents (operation TEXT PRIMARY KEY, run_id TEXT NOT NULL, sku TEXT NOT NULL, desired TEXT NOT NULL, status TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, event TEXT NOT NULL, data TEXT NOT NULL)')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    def event(self, event, **data):
        with self.connect() as db:
            db.execute('INSERT INTO events(event,data) VALUES (?,?)', (event, json.dumps(data, ensure_ascii=False)))

    def prepare(self, operation, sku, desired):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT sku,desired FROM intents WHERE operation=?', (operation,)).fetchone()
            encoded = json.dumps(desired, sort_keys=True, ensure_ascii=False)
            if old and old != (sku, encoded):
                raise ValueError('Intent conflict: target or fields changed')
            if not old:
                db.execute('INSERT INTO intents VALUES (?,?,?,?,?)', (operation, self.run_id, sku, encoded, 'prepared'))
            db.execute('INSERT INTO events(event,data) VALUES (?,?)', ('intent_prepared', json.dumps({'operation': operation, 'run_id': self.run_id, 'sku': sku, 'desired': desired}, ensure_ascii=False)))

    def mark(self, operation, status):
        with self.connect() as db:
            if db.execute('UPDATE intents SET status=? WHERE operation=?', (status, operation)).rowcount != 1:
                raise ValueError('Missing operation intent')
            db.execute('INSERT INTO events(event,data) VALUES (?,?)', ('intent_' + status, json.dumps({'operation': operation, 'run_id': self.run_id})))

    def intents(self):
        with self.connect() as db:
            return [dict(operation=r[0], run_id=r[1], sku=r[2], desired=json.loads(r[3]), status=r[4]) for r in db.execute('SELECT * FROM intents ORDER BY rowid')]


def read_business(database, sku):
    """The recovery path reads business fields only, never audit/fault configuration."""
    from contextlib import closing
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute('SELECT sku,name,price,stock FROM products WHERE sku=?', (sku,))]


def reconcile_intent(intent, rows):
    if len(rows) == 1 and rows[0] == intent['desired']:
        return 'confirmed'
    # Even an absent row cannot establish that an in-flight write won't commit later.
    return 'uncertain'


@contextmanager
def run_lock(path):
    """OS lock releases after a hard crash; prevents simultaneous resume writers."""
    with open(path, 'a+b') as handle:
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('This run is already active; concurrent resume refused') from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
