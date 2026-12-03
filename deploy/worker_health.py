"""Check that the singleton Worker holds its database advisory lock."""
from flowguard.console_store import connect

with connect() as db:
    acquired = db.execute('SELECT pg_try_advisory_lock(71942004) AS acquired').fetchone()['acquired']
    if acquired:
        db.execute('SELECT pg_advisory_unlock(71942004)')
        raise SystemExit(1)
