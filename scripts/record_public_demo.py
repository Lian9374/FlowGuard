"""Record three real scripted tasks on an independently started demo instance."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument('--url', default='http://localhost:18090')
parser.add_argument('--browser-channel', default=None)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
proof = root / 'artifacts/public-demo-recording'
proof.mkdir(parents=True, exist_ok=True)
images = root / 'docs/images'
images.mkdir(parents=True, exist_ok=True)
rows = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(slow_mo=160, channel=args.browser_channel)
    context = browser.new_context(viewport={'width': 1440, 'height': 1000},
                                  record_video_dir=str(proof), record_video_size={'width': 1440, 'height': 1000})
    page = context.new_page()
    video = page.video
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    try:
        for scenario, expected in [('healthy', 'PASS'), ('wrong-stock-display', 'FAIL'), ('create-response-timeout', 'PASS')]:
            page.goto(args.url)
            expect(page.get_by_role('heading', name='新建验证任务', exact=True)).to_be_visible()
            if scenario == 'healthy':
                page.screenshot(path=str(images / 'workspace.png'), full_page=True)
                page.wait_for_timeout(4000)
            page.get_by_label('执行 Provider', exact=True).select_option('scripted')
            page.get_by_label('测试场景', exact=True).select_option(scenario)
            page.wait_for_timeout(2000)
            with page.expect_response(lambda r: r.url.endswith('/api/tasks') and r.request.method == 'POST') as response:
                page.get_by_role('button', name='生成测试计划', exact=True).click()
            task = response.value.json()
            expect(page.get_by_test_id('task-status')).to_have_text('DRAFT')
            page.wait_for_timeout(3000)
            page.get_by_role('button', name='确认此版本并入队', exact=True).click()
            expect(page.get_by_test_id('task-status')).to_have_text('COMPLETED', timeout=180000)
            expect(page.get_by_test_id('verdict')).to_have_text(expected)
            page.wait_for_timeout(2000)
            page.get_by_role('button', name='报告与产物', exact=True).click()
            data = context.request.get(args.url + '/api/tasks/' + task['id'] + '/report').json()
            assert data['report']['integrity']['sku_rows'] == data['report']['integrity']['create_requests'] == 1
            page.screenshot(path=str(images / (scenario + '.png')), full_page=True)
            rows.append({'scenario': scenario, 'status': data['task_status'], 'verdict': data['verdict'],
                         'task_id': task['id'], 'run_id': task['run_id'], 'integrity': data['report']['integrity']})
            (proof / (scenario + '.json')).write_text(json.dumps(data, indent=2), encoding='utf-8')
            if scenario == 'create-response-timeout':
                events = context.request.get(args.url + '/api/tasks/' + task['id'] + '/timeline').json()
                assert 'timeout_or_browser_error' in json.dumps(events)
                assert 'reconciliation' in json.dumps(events)
                (proof / 'timeout-events.json').write_text(json.dumps(events, indent=2), encoding='utf-8')
            page.wait_for_timeout(10000)
            print(scenario + ': ' + expected, flush=True)
        page.reload()
        expect(page.get_by_test_id('verdict')).to_have_text('PASS')
        page.goto(args.url)
        expect(page.locator('.issue-row').first).to_be_visible()
        page.screenshot(path=str(images / 'workspace.png'), full_page=True)
        page.wait_for_timeout(3000)
        assert not errors, errors
    finally:
        context.close()
        video.save_as(str(proof / 'demo.webm'))
        browser.close()
        (proof / 'summary.json').write_text(json.dumps({'scenarios': rows, 'page_errors': errors}, indent=2), encoding='utf-8')
        print(proof, flush=True)
