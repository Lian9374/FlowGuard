"""Independent checker: receives observed UI and read-only business data, no scenario."""
import sqlite3
from contextlib import closing
from pathlib import Path


def read_product(database: Path, sku: str):
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT sku,price,stock FROM products WHERE sku=?', (sku,)).fetchone()
        return dict(row) if row else None


def evaluate(sku, observation, product, expected_price=9900, expected_stock=0):
    checks = []

    def add(name, expected, actual, status, evidence):
        checks.append(dict(name=name, expected=expected, actual=actual, status=status, evidence=evidence))

    loaded = observation.get('http_status') == 200 and observation.get('loaded') is True
    identity = loaded and observation.get('sku') == sku and observation.get('label_sku') == sku and product is not None and product['sku'] == sku
    add('page_loaded', 'HTTP 200 and visible product', observation, 'PASS' if loaded else 'INCONCLUSIVE', observation.get('url'))
    add('product_identity', sku, observation.get('sku'), 'PASS' if identity else 'INCONCLUSIVE', {'visible_sku': observation.get('label_sku'), 'business_product': product})
    if identity:
        for name, expected, actual in [('price_cents', expected_price, product['price']), ('stock', expected_stock, product['stock']), ('displayed_price', f'{expected_price/100:.2f}', observation.get('price')), ('purchase_enabled', product['stock'] > 0, observation.get('purchase_enabled')), ('availability', '有货' if product['stock'] > 0 else '已售罄', observation.get('availability'))]:
            status = 'INCONCLUSIVE' if actual is None else ('PASS' if actual == expected else 'FAIL')
            add(name, expected, actual, status, {'page': observation, 'business_product': product})
    else:
        for name, expected in [('price_cents', expected_price), ('stock', expected_stock), ('displayed_price', f'{expected_price/100:.2f}'), ('purchase_enabled', expected_stock > 0), ('availability', '有货' if expected_stock > 0 else '已售罄')]:
            add(name, expected, None, 'INCONCLUSIVE', 'Page or product identity could not be confirmed; no business verdict')
    status = 'INCONCLUSIVE' if not identity else ('FAIL' if any(c['status'] == 'FAIL' for c in checks) else ('INCONCLUSIVE' if any(c['status'] == 'INCONCLUSIVE' for c in checks) else 'PASS'))
    return {'status': status, 'checks': checks}
