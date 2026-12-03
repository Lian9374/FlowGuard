import argparse
import json
import socket
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from http.client import HTTPConnection

import uvicorn

from .browser import execute
from .checker import evaluate, read_product
from .shop import create_app, initialize
from .adapters import get_adapter
from .agent import execute_agent
from .providers import provider_for, parse_action


def positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError('must be a positive integer')
    return number


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('demo')
    demo.add_argument('--engine', choices=['script', 'agent', 'resilient'], required=True)
    demo.add_argument('--shop', choices=['classic','harbor'], default='classic')
    demo.add_argument('--provider', choices=['scripted', 'openai'], default='scripted')
    demo.add_argument('--max-steps', type=positive, default=50)
    demo.add_argument('--max-calls', type=positive, default=50)
    demo.add_argument('--timeout', type=positive, default=120)
    demo.add_argument('--call-timeout', type=positive, default=30)
    demo.add_argument('--scenario', choices=['healthy', 'wrong-stock-display', 'button-change', 'create-response-timeout', 'crash-after-create', 'target-ambiguous', 'read-glitch'], required=True)
    demo.add_argument('--run-id')
    demo.add_argument('--max-retries', type=positive, default=2)
    demo.add_argument('--output', type=Path, default=Path('artifacts'))
    probe = commands.add_parser('probe-model')
    probe.add_argument('--provider', choices=['scripted', 'openai'], default='openai')
    probe.add_argument('--call-timeout', type=positive, default=30)
    probe.add_argument('--output', type=Path, default=Path('artifacts'))
    recovery = commands.add_parser('resume')
    recovery.add_argument('--run-id', required=True)
    recovery.add_argument('--output', type=Path, default=Path('artifacts'))
    recovery.add_argument('--confirm-sku')
    console = commands.add_parser('console')
    console.add_argument('--port', type=positive, default=8000)
    commands.add_parser('worker')
    from .evaluation.cli import arguments as eval_arguments
    eval_arguments(commands)
    args = parser.parse_args()
    if args.command == 'eval':
        from .evaluation.cli import run as eval_run
        try:
            return eval_run(args)
        except (ValueError,FileExistsError) as exc:
            print(json.dumps({'status':'ERROR','error':str(exc)},ensure_ascii=False))
            return 2
    if args.command == 'console':
        uvicorn.run('flowguard.console_api:app', host='127.0.0.1', port=args.port)
        return 0
    if args.command == 'worker':
        from .worker import main as worker_main
        import sys
        sys.argv = [sys.argv[0]]
        return worker_main()
    if args.command == 'resume' or (args.command == 'demo' and args.engine == 'resilient'):
        from .resilient import run
        try:
            return run(args, resume=args.command == 'resume')
        except (ValueError, FileExistsError, FileNotFoundError, RuntimeError) as exc:
            print(json.dumps({'status': 'INCONCLUSIVE', 'error': str(exc)}, ensure_ascii=False))
            return 2
    if args.command == 'demo' and (args.scenario not in ('healthy', 'wrong-stock-display') or args.run_id):
        parser.error('Fault scenarios and --run-id require --engine resilient')
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex
    directory = (args.output / run_id).resolve()
    directory.mkdir(parents=True)
    if args.command == 'probe-model':
        result = {'status': 'INCONCLUSIVE', 'provider': args.provider, 'live_model': args.provider == 'openai'}
        try:
            action = provider_for(args.provider).choose({'probe': True, 'goal': 'Return only {"type":"wait"} as JSON.'}, {'url': 'probe', 'text': '', 'elements': []}, [], args.call_timeout)
            result.update(status='PASS', action=parse_action(action))
        except Exception as exc:
            result['error'] = str(exc)
        path = directory / 'probe.json'
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({**result, 'report': str(path)}, ensure_ascii=False))
        return 0 if result['status'] == 'PASS' else 2
    database = directory / 'shop.sqlite3'
    adapter = get_adapter(args.shop)
    adapter.initialize(database)
    sku = 'FG-' + uuid.uuid4().hex
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(adapter.app(database, args.scenario), log_level='warning'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    result = {'status': 'INCONCLUSIVE', 'checks': []}
    try:
        thread.start()
        base = f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                connection = HTTPConnection('127.0.0.1', port, timeout=0.5)
                try:
                    connection.request('GET', adapter.login)
                    if connection.getresponse().status == 200:
                        break
                finally:
                    connection.close()
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError('Demo server did not start')
        judge = lambda observation: evaluate(sku, observation, adapter.read_product(database, sku))
        if args.engine == 'script':
            result = execute(base, sku, directory, judge, shop=args.shop)
        else:
            result = execute_agent(base, sku, directory, judge, args.provider, args.max_steps, args.max_calls, args.timeout, args.call_timeout, shop=args.shop)
    except Exception as exc:
        result['error'] = str(exc)
        result['checks'].append({'name': 'execution_ready', 'expected': 'local server and browser available', 'actual': str(exc), 'status': 'INCONCLUSIVE', 'evidence': str(directory)})
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        result.update(run_id=run_id, sku=sku, shop=args.shop, integrity=adapter.integrity(directory, sku), scenario=args.scenario, engine=args.engine, artifacts=str(directory), trace=str(directory / 'trace.zip') if (directory / 'trace.zip').exists() else None)
        (directory / 'report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': result['status'], 'report': str(directory / 'report.json')}, ensure_ascii=False))
    return {'PASS': 0, 'FAIL': 1, 'INCONCLUSIVE': 2}[result['status']]


if __name__ == '__main__':
    raise SystemExit(main())
