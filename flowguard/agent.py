"""Constrained browser Agent. The harness owns milestones and final judgement."""
import json
import time
import uuid
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright

from .browser import observe
from .providers import parse_action, provider_for, task_for


def in_scope(url, base):
    a, b = urlsplit(url), urlsplit(base)
    return (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port) and not a.username and not a.password


def summarize(page):
    """Fresh opaque IDs map to actual ElementHandles, never model-provided selectors."""
    handles, elements = {}, []
    for handle in page.locator('a,button,input,textarea,select').element_handles():
        if not handle.is_visible():
            handle.dispose()
            continue
        element_id = uuid.uuid4().hex[:12]
        info = handle.evaluate('''e => ({tag:e.tagName.toLowerCase(),
          label:(e.labels?.[0]?.textContent || e.innerText || e.getAttribute('aria-label') || '').trim().slice(0,160),
          value:e.type==='password'?(e.value?'[filled]':''):(e.value || ''), readonly:!!e.readOnly, enabled:!e.disabled,
          href:e.tagName==='A'?e.href:null})''')
        info['id'] = element_id
        elements.append(info)
        handles[element_id] = handle
    return {'url': page.url, 'text': page.locator('body').inner_text()[:3000], 'elements': elements[:60]}, handles


def validate_action(action, summary, base):
    action = parse_action(action)
    if not in_scope(summary['url'], base):
        raise ValueError('Current page outside test site')
    kind = action['type']
    if kind == 'goto' and not in_scope(action['url'], base):
        raise ValueError('Navigation outside test site')
    if kind in ('click', 'fill'):
        element = next((e for e in summary['elements'] if e['id'] == action['element_id']), None)
        if element is None:
            raise ValueError('Unknown or stale element id')
        if not element['enabled']:
            raise ValueError('Element disabled')
        if kind == 'fill' and (element['tag'] not in ('input', 'textarea') or element['readonly']):
            raise ValueError('Element is not editable')
        if kind == 'click' and element['tag'] not in ('button', 'a'):
            raise ValueError('Element is not a button or link')
        if element.get('href') and not in_scope(element['href'], base):
            raise ValueError('Link outside test site')
    return action


def perform_action(page, handles, action, summary, base_url, site=None):
    """Shared browser executor. Callers must validate and persist write intent first."""
    from .adapters import get_adapter
    adapter = site or get_adapter()
    kind = action['type']
    if kind in ('fill', 'click'):
        handle = handles[action['element_id']]
        if page.url != summary['url'] or not handle.evaluate('e => e.isConnected && e.ownerDocument === document') or not handle.is_visible():
            raise ValueError('Element no longer belongs to current visible page')
        if kind == 'fill':
            handle.fill(action['value'])
        elif handle.evaluate("e => e.tagName === 'BUTTON' && !!e.form"):
            with page.expect_response(lambda r: r.request.resource_type in ('fetch', 'xhr', 'document')):
                handle.click()
            if urlsplit(summary['url']).path == adapter.login:
                page.wait_for_url(base_url + adapter.catalog)
            else:
                page.wait_for_timeout(50)
        else:
            handle.click()
    elif kind == 'goto':
        page.goto(action['url'], wait_until='networkidle')
    elif kind == 'wait':
        page.wait_for_timeout(100)
    else:
        raise ValueError('Only browser actions may be executed here')


def execute_agent(base_url, sku, artifacts, judge, provider='scripted', max_steps=50, max_calls=50, timeout=120, call_timeout=30, plan=None, action_timeout=5000, shop='classic'):
    from .adapters import get_adapter
    adapter = get_adapter(shop)
    initial = (plan or {}).get('initial', {'name': 'FlowGuard 测试商品', 'price': 9900, 'stock': 10})
    target = (plan or {}).get('target', {**initial, 'stock': 0})
    result = {'status': 'INCONCLUSIVE', 'checks': [], 'steps': [], 'provider': provider}
    deadline = time.monotonic() + timeout
    phase, calls = 'login', 0
    log_path = artifacts / 'agent.jsonl'
    result['agent_log'] = str(log_path)
    history = []
    with log_path.open('w', encoding='utf-8') as log:
        def record(event, **data):
            log.write(json.dumps({'event': event, 'elapsed': round(timeout - (deadline - time.monotonic()), 3), **data}, ensure_ascii=False) + '\n')
            log.flush()

        with sync_playwright() as pw:
            browser = pw.chromium.launch(timeout=max(1, timeout * 1000))
            context = browser.new_context(service_workers='block')
            # Enforce origin on requests, including redirects, subresources and popups.
            context.route('**/*', lambda route: route.continue_() if in_scope(route.request.url, base_url) else route.abort())
            context.on('page', lambda popup: popup.close() if len(context.pages) > 1 else None)
            context.tracing.start(screenshots=True, snapshots=True, sources=True)
            page = context.new_page()
            page.set_default_timeout(action_timeout)
            try:
                policy = provider_for(provider)
                page.goto(base_url + adapter.login, wait_until='networkidle', timeout=min(action_timeout, timeout * 1000))
                for step in range(max_steps):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('Agent total time limit reached')
                    page.set_default_timeout(max(1, min(action_timeout, remaining * 1000)))
                    if not in_scope(page.url, base_url):
                        raise ValueError('Page outside test site')
                    # Milestones are verified from UI, never from provider claims.
                    if phase == 'login' and adapter.is_catalog(page.url):
                        result['steps'].append({'name': 'login', 'status': 'PASS'})
                        phase = 'create'
                    if phase == 'create' and adapter.is_catalog(page.url):
                        row = adapter.row(page, sku)
                        if row.count() == 1:
                            text = row.inner_text()
                            if not adapter.row_matches(row, initial):
                                raise ValueError('Created product values not confirmed')
                            phase = 'confirm'
                    if phase == 'confirm' and adapter.searched(page.url, sku):
                        row = adapter.row(page, sku)
                        if not adapter.row_matches(row, initial):
                            raise ValueError('Search did not confirm created product')
                        result['steps'].append({'name': 'create_and_confirm', 'status': 'PASS', 'evidence': row.inner_text()})
                        phase = 'inspect' if initial == target else 'zero'
                    if phase == 'zero' and adapter.is_catalog(page.url):
                        row = adapter.row(page, sku)
                        if adapter.row_matches(row, target):
                            result['steps'].append({'name': 'update_stock', 'status': 'PASS', 'evidence': row.inner_text()})
                            phase = 'inspect'
                    summary, handles = summarize(page)
                    record('page_summary', step=step, phase=phase, summary=summary)
                    try:
                        if calls >= max_calls:
                            raise RuntimeError('Model call limit reached')
                        calls += 1
                        task = task_for(phase, sku, base_url, initial, target, site=adapter)
                        action = policy.choose(task, summary, history, min(call_timeout, max(0.001, deadline - time.monotonic())))
                        record('model_action', step=step, call=calls, action=action)
                        action = validate_action(action, summary, base_url)
                        if time.monotonic() >= deadline:
                            raise TimeoutError('Agent total time limit reached')
                        page.set_default_timeout(max(1, min(action_timeout, (deadline - time.monotonic()) * 1000)))
                        kind = action['type']
                        if kind != 'finish':
                            perform_action(page, handles, action, summary, base_url, adapter)
                        else:
                            if phase != 'inspect' or urlsplit(page.url).path != adapter.front(sku):
                                raise ValueError('Premature finish: workflow or product not confirmed')
                            observation = adapter.observe(page, page.url)
                            if time.monotonic() >= deadline:
                                raise TimeoutError('Agent total time limit reached')
                            result.update(judge(observation))
                            result['observation'] = observation
                            record('checker', observation=observation, verdict=result['status'], checks=result['checks'])
                        if kind != 'finish':
                            page.wait_for_load_state('networkidle')
                        if time.monotonic() >= deadline:
                            raise TimeoutError('Agent total time limit reached')
                        record('execution_result', step=step, outcome='executed', url=page.url)
                        history.append({'action': action, 'outcome': 'executed', 'url': page.url})
                        if kind == 'finish':
                            break
                    finally:
                        for handle in handles.values():
                            handle.dispose()
                else:
                    raise RuntimeError('Agent step limit reached')
            except Exception as exc:
                result.update(status='INCONCLUSIVE', error=str(exc))
                result['checks'].append({'name': 'agent_workflow', 'expected': 'complete verified workflow within limits', 'actual': str(exc), 'status': 'INCONCLUSIVE', 'evidence': str(log_path)})
                record('execution_result', outcome='rejected_or_error', error=str(exc), phase=phase)
                record('checker', verdict='INCONCLUSIVE', checks=result['checks'], reason='No completed, confirmed final observation')
            finally:
                result.update(calls=calls, limits={'max_steps': max_steps, 'max_calls': max_calls, 'timeout': timeout, 'call_timeout': call_timeout})
                if result['status'] != 'PASS':
                    try:
                        page.screenshot(path=str(artifacts / 'failure.png'), full_page=True, timeout=5000)
                        result['screenshot'] = str(artifacts / 'failure.png')
                    except Exception as exc:
                        result['screenshot_error'] = str(exc)
                context.tracing.stop(path=str(artifacts / 'trace.zip'))
                browser.close()
    return result
