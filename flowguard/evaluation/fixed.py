"""A: fixed Playwright workflow, semantic labels and locator auto-waiting."""
import time

from playwright.sync_api import sync_playwright

from ..browser import observe


def execute(base, sku, directory, plan, judge, budget):
    result = {'status': 'INCONCLUSIVE', 'checks': [], 'calls': 0}
    deadline = time.monotonic() + budget['timeout']
    with sync_playwright() as pw:
        browser = pw.chromium.launch(timeout=budget['timeout']*1000)
        context = browser.new_context(service_workers='block')
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()

        def bounded():
            left = deadline-time.monotonic()
            if left <= 0:
                raise TimeoutError('Execution time limit reached')
            page.set_default_timeout(min(budget['action_timeout'], left*1000))

        try:
            bounded()
            page.goto(base+'/login', wait_until='networkidle')
            page.get_by_label('账号', exact=True).fill('tester')
            page.get_by_label('密码', exact=True).fill('flowguard-demo')
            page.get_by_role('button', name='登录', exact=True).click()
            page.wait_for_url(base+'/admin')
            bounded()
            # Stable destination scoped to the known shop, independent of button caption.
            page.locator('a[href="/admin/new"]').click()
            page.wait_for_url(base+'/admin/new')
            for label,value in [('SKU',sku),('名称',plan['initial']['name']),('价格（元）',f'{plan["initial"]["price"]/100:.2f}'),('库存',str(plan['initial']['stock']))]:
                page.get_by_label(label,exact=True).fill(value)
            bounded()
            with page.expect_response(lambda r:r.url==base+'/api/products' and r.request.method=='POST') as response:
                page.locator('#editor').get_by_role('button').click()
            if response.value.status != 200:
                raise RuntimeError('Creation rejected')
            page.get_by_text('保存成功',exact=True).wait_for()
            bounded()
            page.goto(base+'/admin',wait_until='networkidle')
            page.get_by_label('按 SKU 搜索').fill(sku)
            page.get_by_role('button',name='搜索',exact=True).click()
            row=page.locator('li[data-sku="'+sku+'"]')
            row.wait_for()
            assert row.count()==1 and f'{plan["initial"]["price"]/100:.2f}' in row.inner_text() and f'库存 {plan["initial"]["stock"]}' in row.inner_text(), 'Created object not confirmed'
            row.get_by_role('link',name='编辑',exact=True).click()
            for label,value in [('价格（元）',f'{plan["target"]["price"]/100:.2f}'),('库存',str(plan['target']['stock']))]:
                page.get_by_label(label,exact=True).fill(value)
            bounded()
            with page.expect_response(lambda r:r.url==base+'/api/products' and r.request.method=='PUT') as response:
                page.locator('#editor').get_by_role('button').click()
            if response.value.status!=200:
                raise RuntimeError('Update rejected')
            page.get_by_text('保存成功',exact=True).wait_for()
            bounded()
            page.goto(base+'/admin?sku='+sku,wait_until='networkidle')
            url=base+page.get_by_role('link',name='前台详情').get_attribute('href')
            observation=observe(page,url)
            bounded()
            result.update(judge(observation),observation=observation)
        except Exception as exc:
            result.update(status='INCONCLUSIVE',error=str(exc))
        finally:
            if result['status']!='PASS':
                page.screenshot(path=str(directory/'failure.png'),full_page=True,timeout=5000)
            context.tracing.stop(path=str(directory/'trace.zip'))
            browser.close()
    return result
