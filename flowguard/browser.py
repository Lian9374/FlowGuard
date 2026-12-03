"""Reusable Playwright executor; agents may reuse observe() and checker.evaluate()."""
from playwright.sync_api import sync_playwright


def observe(page, url):
    observation = {'url': url}
    try:
        response = page.goto(url, wait_until='networkidle')
        observation['http_status'] = response.status if response else None
        observation['loaded'] = page.locator('#product').is_visible()
        if observation['loaded']:
            observation.update(sku=page.locator('#product').get_attribute('data-sku'), label_sku=page.locator('#sku').inner_text(), price=page.locator('#price').inner_text(), availability=page.locator('#availability').inner_text())
            buy = page.locator('#buy')
            observation['purchase_enabled'] = buy.is_visible() and buy.is_enabled() if buy.count() == 1 else None
    except Exception as exc:
        observation['error'] = str(exc)
    return observation


def execute(base_url, sku, artifacts, judge):
    steps = []
    result = {'status': 'INCONCLUSIVE', 'checks': [], 'steps': steps}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context()
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        page.set_default_timeout(10000)
        try:
            page.goto(base_url + '/login')
            page.get_by_label('账号').fill('tester')
            page.get_by_label('密码').fill('flowguard-demo')
            page.get_by_role('button', name='登录', exact=True).click()
            page.wait_for_url('**/admin')
            steps.append({'name': 'login', 'status': 'PASS'})
            page.get_by_role('link', name='创建商品').click()
            for label, value in [('SKU', sku), ('名称', 'FlowGuard 测试商品'), ('价格（元）', '99'), ('库存', '10')]:
                page.get_by_label(label, exact=True).fill(value)
            page.get_by_role('button', name='保存').click()
            page.get_by_text('保存成功', exact=True).wait_for()
            page.goto(base_url + '/admin')
            page.get_by_label('按 SKU 搜索').fill(sku)
            page.get_by_role('button', name='搜索', exact=True).click()
            row = page.locator('li').filter(has_text=sku)
            row.wait_for()
            if row.count() != 1 or row.get_attribute('data-sku') != sku or '99.00' not in row.inner_text() or '库存 10' not in row.inner_text():
                raise RuntimeError('Cannot confirm created product')
            steps.append({'name': 'create_and_confirm', 'status': 'PASS', 'sku': sku, 'price': '99.00', 'stock': 10, 'evidence': row.inner_text()})
            row.get_by_role('link', name='编辑', exact=True).click()
            page.get_by_label('库存', exact=True).fill('0')
            page.get_by_role('button', name='保存').click()
            page.get_by_text('保存成功', exact=True).wait_for()
            steps.append({'name': 'update_stock', 'status': 'PASS'})
            page.goto(base_url + '/admin?sku=' + sku)
            url = base_url + page.get_by_role('link', name='前台详情').get_attribute('href')
            observation = observe(page, url)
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
