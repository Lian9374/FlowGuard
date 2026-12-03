"""Verify site selection is bound to a confirmed plan and Worker checkpoint."""
import argparse
import json
import uuid
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

parser=argparse.ArgumentParser()
parser.add_argument('--url',default='http://localhost:18100')
args=parser.parse_args()
root=Path('artifacts')/('shop-console-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True)
rows=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch();context=browser.new_context(viewport={'width':1500,'height':1100})
    context.tracing.start(screenshots=True,snapshots=True,sources=True)
    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    try:
        for shop,scenario,expected in [('harbor','healthy','PASS'),('harbor','wrong-stock-display','FAIL'),('harbor','create-response-timeout','PASS'),('classic','healthy','PASS')]:
            page.goto(args.url);page.get_by_label('测试商城',exact=True).select_option(shop);page.get_by_label('测试场景',exact=True).select_option(scenario)
            with page.expect_response(lambda r:r.url.endswith('/api/tasks') and r.request.method=='POST') as response:
                page.get_by_role('button',name='生成测试计划',exact=True).click()
            task=response.value.json();assert task['plan']['shop']==shop
            expect(page.get_by_test_id('task-status')).to_have_text('DRAFT')
            attempted=context.request.put(args.url+'/api/tasks/'+task['id']+'/plan',data=dict(version=1,plan={**task['plan'],'shop':'classic' if shop=='harbor' else 'harbor'}))
            assert attempted.status==422,'Site must remain bound to task'
            page.get_by_role('button',name='确认此版本并入队',exact=True).click()
            expect(page.get_by_test_id('task-status')).to_have_text('COMPLETED',timeout=180000)
            expect(page.get_by_test_id('verdict')).to_have_text(expected)
            report=context.request.get(args.url+'/api/tasks/'+task['id']+'/report').json()
            assert report['report']['shop']==shop and report['report']['plan']['shop']==shop
            assert report['report']['integrity']['sku_rows']==report['report']['integrity']['create_requests']==1
            page.get_by_role('button',name='报告与产物',exact=True).click()
            page.screenshot(path=str(root/(shop+'-'+scenario+'.png')),full_page=True)
            (root/(shop+'-'+scenario+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            page.reload();expect(page.get_by_test_id('verdict')).to_have_text(expected)
            rows.append(dict(shop=shop,scenario=scenario,verdict=expected,run_id=task['run_id'],task_id=task['id'],integrity=report['report']['integrity']))
            (root/'summary.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
            print(shop+' '+scenario+': '+expected,flush=True)
        assert not errors,errors
    finally:
        context.tracing.stop(path=str(root/'trace.zip'));browser.close();print(root,flush=True)
