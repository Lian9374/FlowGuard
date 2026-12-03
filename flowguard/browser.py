"""Reusable Playwright executor; agents may reuse observe() and checker.evaluate()."""
from playwright.sync_api import sync_playwright


def observe(page, url, shop='classic'):
    from .adapters import get_adapter
    return get_adapter(shop).observe(page, url)


def execute(base_url, sku, artifacts, judge, shop='classic'):
    from .adapters import get_adapter
    adapter = get_adapter(shop)
    labels = adapter.labels
    steps = []
    result = {'status': 'INCONCLUSIVE', 'checks': [], 'steps': steps}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context()
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        page.set_default_timeout(10000)
        try:
            page.goto(base_url + adapter.login)
            page.get_by_label(labels['user']).fill(adapter.username)
            page.get_by_label(labels['password']).fill(adapter.password)
            page.get_by_role('button', name=labels['login'], exact=True).click()
            page.wait_for_url(base_url + adapter.catalog)
            steps.append({'name': 'login', 'status': 'PASS'})
            page.get_by_role('link', name=labels['create']).click()
            for label, value in [(labels['sku'], sku), (labels['name'], 'FlowGuard 测试商品'), (labels['price'], '99'), (labels['stock'], '10')]:
                page.get_by_label(label, exact=True).fill(value)
            page.get_by_role('button', name=labels['save_create']).click()
            page.get_by_text(adapter.saved, exact=True).wait_for()
            page.goto(base_url + adapter.catalog)
            page.get_by_label(labels['search']).fill(sku)
            page.get_by_role('button', name=labels['find'], exact=True).click()
            row = adapter.row(page, sku)
            row.wait_for()
            if row.count() != 1 or row.get_attribute(adapter.identity_attr) != sku or not adapter.row_matches(row, {'price':9900,'stock':10}):
                raise RuntimeError('Cannot confirm created product')
            steps.append({'name': 'create_and_confirm', 'status': 'PASS', 'sku': sku, 'price': '99.00', 'stock': 10, 'evidence': row.inner_text()})
            row.get_by_role('link', name=labels['edit'], exact=True).click()
            page.get_by_label(labels['stock'], exact=True).fill('0')
            page.get_by_role('button', name=labels['save_update']).click()
            page.get_by_text(adapter.saved, exact=True).wait_for()
            steps.append({'name': 'update_stock', 'status': 'PASS'})
            page.goto(base_url + adapter.search(sku))
            url = base_url + page.get_by_role('link', name=labels['front']).get_attribute('href')
            observation = adapter.observe(page, url)
            result.update(judge(observation))
            result['observation'] = observation
        except Exception as exc:
            result.update(status='INCONCLUSIVE', error=str(exc))
            result['checks'].append({'name': 'workflow_completed', 'expected': 'create, confirm, update, observe same SKU', 'actual': str(exc), 'status': 'INCONCLUSIVE', 'evidence': {'url': page.url, 'completed_steps': list(steps)}})
        finally:
            if result['status'] != 'PASS':
                try:
                    page.screenshot(path=str(artifacts / 'failure.png'), full_page=True)
                    result['screenshot'] = str(artifacts / 'failure.png')
                except Exception as exc:
                    result['screenshot_error'] = str(exc)
            context.tracing.stop(path=str(artifacts / 'trace.zip'))
            browser.close()
    return result
