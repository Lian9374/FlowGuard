"""Local FastAPI console. Queueing is a separate explicit version confirmation."""
import asyncio
import json
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from . import console_store as store
from .plans import draft, normalize
from .resilient import SCENARIOS


app = FastAPI(title='FlowGuard Console')


@app.on_event('startup')
def startup():
    store.setup()


class Create(BaseModel):
    shop: Literal['classic','harbor'] = 'classic'
    prompt: str = Field(min_length=3, max_length=3000)
    provider: Literal['scripted', 'openai'] = 'scripted'
    scenario: str = 'healthy'


class Version(BaseModel):
    version: int = Field(ge=1)


class Revise(Version):
    plan: dict


class Resume(BaseModel):
    sku: str


def task_or_404(task_id):
    task = store.get_task(task_id)
    if not task:
        raise HTTPException(404, '任务不存在')
    return task


@app.get('/api/health')
def health():
    with store.connect() as db:
        db.execute('SELECT 1')
    return {'status': 'ok', 'database': 'postgresql'}


@app.post('/api/tasks', status_code=201)
def create(data: Create):
    if data.scenario not in SCENARIOS:
        raise HTTPException(422, '未知测试场景')
    task_id = uuid.uuid4().hex
    try:
        plan = draft(data.prompt, data.provider, 'FG-' + task_id, data.scenario)
        plan['shop'] = data.shop
    except Exception as exc:
        raise HTTPException(422, '无法生成计划，请补充目标或检查模型配置：' + str(exc)) from None
    with store.connect() as db:
        db.execute('INSERT INTO fg_tasks(id,run_id,prompt,provider,scenario) VALUES (%s,%s,%s,%s,%s)', (task_id, 'web-' + task_id, data.prompt, data.provider, data.scenario))
        db.execute('INSERT INTO fg_plans(task_id,version,body) VALUES (%s,1,%s)', (task_id, Jsonb(plan)))
        store.event(task_id, 'plan_created', {'version': 1, 'plan': plan, 'message': '计划待确认，尚未入队'}, db)
    return task_or_404(task_id)


@app.get('/api/tasks')
def listing():
    with store.connect() as db:
        return db.execute('SELECT id,run_id,prompt,provider,scenario,status,verdict,plan_version,confirmed_version,created_at FROM fg_tasks ORDER BY created_at DESC LIMIT 100').fetchall()


@app.get('/api/tasks/{task_id}')
def get(task_id: str):
    return task_or_404(task_id)


@app.get('/api/tasks/{task_id}/progress')
def progress(task_id: str):
    task = task_or_404(task_id)
    with store.connect() as db:
        counts = db.execute('SELECT count(*) AS events,max(id) AS last_event_id FROM fg_events WHERE task_id=%s', (task_id,)).fetchone()
        phase = db.execute("SELECT data->>'phase' AS phase FROM fg_events WHERE task_id=%s AND kind='page_summary' ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
    return {'status': task['status'], 'verdict': task['verdict'], 'phase': phase['phase'] if phase else None, 'human': task['human'], 'heartbeat': task['heartbeat'], **counts}


@app.get('/api/tasks/{task_id}/plans')
def versions(task_id: str):
    task_or_404(task_id)
    with store.connect() as db:
        return db.execute('SELECT version,body,created_at FROM fg_plans WHERE task_id=%s ORDER BY version', (task_id,)).fetchall()


@app.put('/api/tasks/{task_id}/plan')
def revise(task_id: str, data: Revise):
    with store.connect() as db:
        task = db.execute('SELECT * FROM fg_tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if not task:
            raise HTTPException(404, '任务不存在')
        if task['status'] != 'DRAFT' or task['plan_version'] != data.version:
            raise HTTPException(409, '计划已变化或已确认，请刷新')
        try:
            body = normalize(data.plan, task['scenario'])
            old = db.execute('SELECT body FROM fg_plans WHERE task_id=%s AND version=%s',(task_id,task['plan_version'])).fetchone()['body']
            if body['shop'] != old.get('shop','classic'):
                raise ValueError('测试站点已绑定，请新建任务选择另一商城')
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        version = data.version + 1
        db.execute('INSERT INTO fg_plans(task_id,version,body) VALUES (%s,%s,%s)', (task_id, version, Jsonb(body)))
        db.execute('UPDATE fg_tasks SET plan_version=%s,updated_at=now() WHERE id=%s', (version, task_id))
        store.event(task_id, 'plan_revised', {'version': version, 'plan': body}, db)
    return task_or_404(task_id)


@app.post('/api/tasks/{task_id}/confirm')
def confirm(task_id: str, data: Version):
    with store.connect() as db:
        task = db.execute('SELECT * FROM fg_tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if not task:
            raise HTTPException(404, '任务不存在')
        if task['status'] != 'DRAFT' or task['plan_version'] != data.version:
            raise HTTPException(409, '只能确认当前草稿版本')
        plan = db.execute('SELECT body FROM fg_plans WHERE task_id=%s AND version=%s', (task_id, data.version)).fetchone()['body']
        if normalize(plan, task['scenario'])['questions']:
            raise HTTPException(422, '请先明确计划中的目标和参数')
        db.execute("UPDATE fg_tasks SET status='QUEUED',confirmed_version=%s,updated_at=now() WHERE id=%s", (data.version, task_id))
        store.event(task_id, 'queued', {'confirmed_version': data.version, 'message': '已确认此版本，等待 Worker'}, db)
    return task_or_404(task_id)


@app.post('/api/tasks/{task_id}/cancel')
def cancel(task_id: str):
    with store.connect() as db:
        task = db.execute('SELECT * FROM fg_tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if not task:
            raise HTTPException(404, '任务不存在')
        if task['status'] in ('COMPLETED', 'ERROR', 'CANCELLED'):
            raise HTTPException(409, '任务已经结束')
        status = 'CANCEL_REQUESTED' if task['status'] in ('RUNNING', 'CANCEL_REQUESTED') else 'CANCELLED'
        db.execute('UPDATE fg_tasks SET status=%s,cancel_requested=true,verdict=NULL,updated_at=now() WHERE id=%s', (status, task_id))
        store.event(task_id, 'cancellation', {'status': status, 'message': '取消请求已保存；未确认写入不会重发'}, db)
    return task_or_404(task_id)


@app.post('/api/tasks/{task_id}/resume')
def resume(task_id: str, data: Resume):
    with store.connect() as db:
        task = db.execute('SELECT * FROM fg_tasks WHERE id=%s FOR UPDATE', (task_id,)).fetchone()
        if not task:
            raise HTTPException(404, '任务不存在')
        if task['status'] != 'WAITING_HUMAN':
            raise HTTPException(409, '任务当前没有等待人工确认')
        if data.sku not in (task['human'] or {}).get('candidates', []):
            raise HTTPException(422, '请选择待处理问题中的准确 SKU')
        db.execute("UPDATE fg_tasks SET status='QUEUED',resume_selection=%s,human=NULL,updated_at=now() WHERE id=%s", (data.sku, task_id))
        store.event(task_id, 'human_answer', {'sku': data.sku, 'run_id': task['run_id'], 'message': '人工确认已保存，使用原检查点恢复'}, db)
    return task_or_404(task_id)


@app.get('/api/tasks/{task_id}/timeline')
def timeline(task_id: str, after: int = 0):
    task_or_404(task_id)
    return store.events(task_id, max(0, after))


@app.get('/api/tasks/{task_id}/events')
async def stream(task_id: str, request: Request, after: int = 0):
    task_or_404(task_id)
    try:
        cursor = max(0, after, int(request.headers.get('last-event-id', '0')))
    except ValueError:
        raise HTTPException(422, '无效事件游标') from None

    async def generate():
        nonlocal cursor
        while not await request.is_disconnected():
            batch = await asyncio.to_thread(store.events, task_id, cursor)
            for entry in batch:
                cursor = entry['id']
                yield f'id: {cursor}\ndata: {json.dumps(entry, ensure_ascii=False, default=str)}\n\n'
            if not batch:
                yield ': keepalive\n\n'
                await asyncio.sleep(0.5)
    return StreamingResponse(generate(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.get('/api/tasks/{task_id}/report')
def report(task_id: str):
    task = task_or_404(task_id)
    directory = store.artifact_root() / task['run_id']
    files = [{'name': p.name, 'url': f'/api/tasks/{task_id}/artifacts/{p.name}', 'type': 'screenshot' if p.suffix == '.png' else 'trace'} for p in sorted(directory.glob('*')) if p.suffix in ('.png', '.zip')]
    return {'task_status': task['status'], 'verdict': task['verdict'], 'confirmed_version': task['confirmed_version'], 'report': task['report'], 'artifacts': files}


@app.get('/api/tasks/{task_id}/artifacts/{name}')
def artifact(task_id: str, name: str):
    task = task_or_404(task_id)
    directory = (store.artifact_root() / task['run_id']).resolve()
    path = (directory / name).resolve()
    if path.parent != directory or path.suffix not in ('.png', '.zip') or not path.is_file():
        raise HTTPException(404, '产物不存在')
    return FileResponse(path, filename=path.name if path.suffix == '.zip' else None)


frontend = Path(__file__).resolve().parents[1] / 'web' / 'dist'
if frontend.exists():
    app.mount('/', StaticFiles(directory=frontend, html=True), name='console')
