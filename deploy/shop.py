from pathlib import Path
from flowguard.shop import initialize, create_app

path = Path('/data/standalone-shop.sqlite3')
if not path.exists():
    initialize(path)
app = create_app(path, 'healthy')
