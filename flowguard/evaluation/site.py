"""Evaluator-only ASGI perturbations. Executors only receive the resulting website."""
import asyncio
import json
import re


class EvaluationSite:
    def __init__(self, app, faults, log_path):
        self.app, self.faults, self.log_path = app, faults, log_path
        self.delayed = False

    def event(self, kind, **data):
        with self.log_path.open('a', encoding='utf-8') as log:
            log.write(json.dumps({'event': kind, **data}, ensure_ascii=False) + '\n')

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        messages = []

        async def capture(message):
            messages.append(message)

        await self.app(scope, receive, capture)
        start = next(m for m in messages if m['type'] == 'http.response.start')
        body = b''.join(m.get('body', b'') for m in messages if m['type'] == 'http.response.body')
        path = scope['path']
        delay = self.faults.get('commit_delay', 0)
        if path == '/api/products' and scope['method'] == 'POST' and start['status'] == 200 and delay and not self.delayed:
            self.delayed = True
            self.event('committed_response_delayed', seconds=delay)
            await asyncio.sleep(delay)
        content_type = dict(start['headers']).get(b'content-type', b'')
        if b'text/html' in content_type and start['status'] == 200:
            text = body.decode('utf-8')
            if self.faults.get('rename'):
                text = text.replace('<button>保存</button>', '<button>' + self.faults['rename'] + '</button>')
            if self.faults.get('nav_replace') and path == '/admin':
                text += '''<script>const a=document.querySelector('a[href="/admin/new"]');
if(a&&!sessionStorage.getItem('nav-replaced'))a.addEventListener('pointerover',()=>{
sessionStorage.setItem('nav-replaced','1');let b=a.cloneNode(true);b.textContent='新建条目';a.replaceWith(b);
fetch('/__eval/nav-replaced').catch(()=>{});},{once:true});</script>'''
            if self.faults.get('overlay_ms') and path == '/admin/new':
                duration = self.faults['overlay_ms']
                text += f'''<div id="loading-cover" role="status" style="position:fixed;inset:0;background:#eeeeeedb;z-index:99999;display:grid;place-items:center">页面正在加载，请稍候</div><script>setTimeout(()=>document.querySelector('#loading-cover')?.remove(),{duration})</script>'''
            if path.startswith('/product/'):
                defect = self.faults.get('defect')
                if defect == 'available_zero':
                    text = text.replace(' disabled>', '>').replace('已售罄', '有货')
                elif defect == 'wrong_price':
                    text = re.sub(r'(<p id="price">)[^<]+', r'\g<1>0.01', text)
                elif defect == 'wrong_text':
                    text = text.replace('已售罄', '有货')
                elif defect == 'disabled_positive':
                    text = text.replace('<button id="buy" >', '<button id="buy" disabled>')
                if defect:
                    self.event('business_defect_rendered', defect=defect)
            body = text.encode('utf-8')
        if path == '/__eval/nav-replaced':
            self.event('navigation_element_replaced')
        start['headers'] = [(k,v) for k,v in start['headers'] if k.lower() != b'content-length'] + [(b'content-length', str(len(body)).encode())]
        await send(start)
        await send({'type': 'http.response.body', 'body': body})
