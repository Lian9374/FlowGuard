from pathlib import Path
from flowguard.adapters import get_adapter

adapter = get_adapter('harbor')
path = Path('/data/standalone-harbor.sqlite3')
if not path.exists():
    adapter.initialize(path)
app = adapter.app(path, 'healthy')
