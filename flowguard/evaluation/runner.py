"""One isolated process/database/browser per trial; oracle stays in the parent."""
import argparse
import json
import socket
import sqlite3
import threading
import time
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

import uvicorn
from langgraph.checkpoint.sqlite import SqliteSaver
from playwright.sync_api import sync_playwright

from ..agent import execute_agent
from ..checker import evaluate, read_product
from ..resilient import Runtime, integrity, save_json
from ..shop import create_app, initialize
from .fixed import execute as fixed
from .site import EvaluationSite


def canonical_hash(value):
    import hashlib
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def run_c(base, sku, directory, plan, budget, provider):
    started=time.monotonic()
    # This manifest deliberately contains NO perturbation name, oracle or expected verdict.
    manifest = {'run_id': directory.name, 'sku': sku, 'candidates': [sku], 'scenario': 'healthy',
                'provider': provider, 'plan': plan, **budget}
    result = {'status': 'INCONCLUSIVE', 'checks': []}
    with (directory/'resilient.jsonl').open('w',encoding='utf-8') as log, SqliteSaver.from_conn_string(str(directory/'checkpoints.sqlite3')) as saver, sync_playwright() as pw:
        browser=pw.chromium.launch(timeout=budget['timeout']*1000)
        context=browser.new_context(service_workers='block')
        context.tracing.start(screenshots=True,snapshots=True,sources=True)
        page=context.new_page()
        page.set_default_timeout(budget['action_timeout'])
        runtime=Runtime(manifest,directory,base,page,context,log,'eval')
        runtime.deadline=started+budget['timeout']
        context.route('**/*',runtime.route_request)
        context.on('page', lambda popup: popup.close() if len(context.pages)>1 else None)
        graph=runtime.graph(saver)
        config={'configurable':{'thread_id':directory.name},'recursion_limit':budget['max_steps']*10+100}
        try:
            output=graph.invoke({'sku':sku,'phase':'login','calls':0,'cycles':0,'retries':0,'steps':[],'history':[]},config)
            if output.get('__interrupt__'):
                result.update(paused=True,human_confirmation=output['__interrupt__'][0].value,calls=output.get('calls',0))
            else:
                result=output['result']
        except Exception as exc:
            result.update(error=str(exc),calls=graph.get_state(config).values.get('calls',0))
        finally:
            runtime.release()
            if result['status']!='PASS':
                try:
                    page.screenshot(path=str(directory/'failure.png'),full_page=True,timeout=5000)
                except Exception as exc:
                    result['screenshot_error']=str(exc)
            context.tracing.stop(path=str(directory/'trace.zip'))
            browser.close()
    return result


def trial(payload_path):
    payload=json.loads(Path(payload_path).read_text(encoding='utf-8'))
    case, directory, budget = payload['case'], Path(payload['directory']), payload['budget']
    sku, plan=payload['sku'], case['task']
    directory.mkdir(parents=True,exist_ok=True)
    database=directory/'shop.sqlite3'
    initialize(database)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('DELETE FROM products')
        db.executemany('INSERT INTO products VALUES (?,?,?,?)', [(p['sku'],p['name'],p['price'],p['stock']) for p in case['initial_data']])
    initial_hash=canonical_hash(case['initial_data'])
    save_json(directory/'executor-input.json',{'task':plan,'sku':sku,'initial_data':case['initial_data'],'assertions':case['assertions'],'budget':budget})
    app=EvaluationSite(create_app(database,'healthy'),case['private']['faults'],directory/'harness.jsonl')
    sock=socket.socket()
    sock.bind(('127.0.0.1',0))
    base=f'http://127.0.0.1:{sock.getsockname()[1]}'
    server=uvicorn.Server(uvicorn.Config(app,log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
    thread.start()
    started=time.monotonic()
    result={'status':'INCONCLUSIVE','checks':[]}
    try:
        for _ in range(100):
            conn=HTTPConnection('127.0.0.1',sock.getsockname()[1],timeout=.5)
            try:
                conn.request('GET','/login')
                if conn.getresponse().status==200:
                    break
            except OSError:
                time.sleep(.05)
            finally:
                conn.close()
        else:
            raise RuntimeError('Evaluation shop did not start')
        judge=lambda observation:evaluate(sku,observation,read_product(database,sku),plan['target']['price'],plan['target']['stock'])
        if payload['executor']=='A':
            result=fixed(base,sku,directory,plan,judge,budget)
        elif payload['executor']=='B':
            result=execute_agent(base,sku,directory,judge,payload['provider'],budget['max_steps'],budget['max_calls'],budget['timeout'],budget['call_timeout'],plan=plan,action_timeout=budget['action_timeout'])
        else:
            result=run_c(base,sku,directory,plan,budget,payload['provider'])
    except Exception as exc:
        result.update(status='INCONCLUSIVE',error=str(exc))
    finally:
        elapsed=time.monotonic()-started
        server.should_exit=True
        thread.join(timeout=12)
        sock.close()
    error=result.get('error') or result.get('human_confirmation',{}).get('reason') or next((c.get('actual','') for c in result.get('checks',[]) if c.get('status')=='INCONCLUSIVE' and c.get('name')=='resilient_workflow'),'')
    if result['status'] in ('PASS','FAIL'):
        run_status='COMPLETED'
    elif result.get('paused'):
        run_status='WAITING_HUMAN'
    elif any(word in str(error).lower() for word in ('timeout','time limit','timed out')):
        run_status='TIMEOUT'
    else:
        run_status='ERROR'
    result.update(elapsed_seconds=round(elapsed,3),run_status=run_status,initial_state_hash=initial_hash,
                  task_hash=canonical_hash({'sku':sku,'task':plan}),integrity=integrity(directory,sku))
    if error:
        result['error']=str(error)
    save_json(directory/'report.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('payload')
    trial(parser.parse_args().payload)
