"""Repeatable eval CLI, pre-run freeze, uncensored row-level scores and exports."""
import csv
import hashlib
from importlib.metadata import version
import json
import os
import platform
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .runner import canonical_hash

ROOT=Path(__file__).resolve().parents[2]
DATA=Path(__file__).parent


def positive(value):
    number=int(value)
    if number<=0:
        raise ValueError('Expected a positive integer')
    return number


def arguments(commands):
    parser=commands.add_parser('eval',help='Isolated comparison of A/B/C executors')
    parser.add_argument('--suite',choices=['dev','eval'],default='dev')
    parser.add_argument('--executors',nargs='+',choices=['A','B','C'],default=['A','B','C'])
    parser.add_argument('--provider',choices=['scripted','openai'],default='scripted')
    parser.add_argument('--count',type=positive)
    parser.add_argument('--cases',help='Comma separated case IDs; default all/first count')
    parser.add_argument('--repeat',type=positive,default=1)
    parser.add_argument('--timeout',type=positive,default=120)
    parser.add_argument('--max-steps',type=positive,default=50)
    parser.add_argument('--max-calls',type=positive,default=50)
    parser.add_argument('--call-timeout',type=positive,default=30)
    parser.add_argument('--action-timeout-ms',type=positive,default=5000)
    parser.add_argument('--max-retries',type=positive,default=2)
    parser.add_argument('--seed',type=int,default=20261129)
    parser.add_argument('--stage',choices=['smoke','pilot','formal'],default='smoke')
    parser.add_argument('--freeze-only',type=Path,help='New freeze directory; do not execute')
    parser.add_argument('--frozen-config',type=Path,help='Freeze JSON required for formal runs')
    parser.add_argument('--output',type=Path,default=Path('artifacts/evals'))


def source_hashes():
    paths=list(DATA.glob('*.py'))+[ROOT/'flowguard'/name for name in ['agent.py','browser.py','checker.py','providers.py','resilient.py','shop.py','harbor_shop.py','adapters.py','durable.py','__main__.py']]+[DATA/'dev.json',DATA/'eval.json',DATA/'scoring.json',ROOT/'pyproject.toml',ROOT/'requirements.lock.txt']
    return {str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def usage(directory, model_used):
    if not model_used:
        return dict(model_calls=0,prompt_tokens=0,completion_tokens=0,total_tokens=0,usage_status='not_applicable',usage_returned_calls=0,observed_total_tokens=0)
    path=directory/'model-usage.jsonl'
    entries=[json.loads(l) for l in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
    requests={e['call_id'] for e in entries if e['event']=='request'}
    reported={e['call_id']:e['usage'] for e in entries if e['event']=='response' and isinstance(e.get('usage'),dict) and all(isinstance(e['usage'].get(k),int) and e['usage'][k]>=0 for k in ('prompt_tokens','completion_tokens','total_tokens'))}
    known=[u for call,u in reported.items() if call in requests]
    complete=bool(requests) and len(known)==len(requests)
    return dict(model_calls=len(requests),usage_returned_calls=len(known),usage_status='complete' if complete else ('partial' if known else 'unknown'),
                **{k:sum(u[k] for u in known) if complete else None for k in ('prompt_tokens','completion_tokens','total_tokens')},
                observed_total_tokens=sum(u['total_tokens'] for u in known))


def fraction(numerator,denominator):
    return {'numerator':numerator,'denominator':denominator,'rate':numerator/denominator if denominator else None}


def metrics(rows):
    positive=[r for r in rows if r['expected_judgment']=='PASS']
    negative=[r for r in rows if r['expected_judgment']=='FAIL']
    recovery=[r for r in positive if r['recoverable']]
    def successful(r):
        return r['actual_judgment']=='PASS' and r['run_status']=='COMPLETED' and r['sku_rows']==1 and r['create_requests']==1
    return {'normal_pass_rate':fraction(sum(successful(r) for r in positive),len(positive)),
            'defect_detection_rate':fraction(sum(r['actual_judgment']=='FAIL' and r['run_status']=='COMPLETED' for r in negative),len(negative)),
            'false_allow_rate':fraction(sum(r['actual_judgment']=='PASS' for r in negative),len(negative)),
            'inconclusive_rate':fraction(sum(r['actual_judgment']=='INCONCLUSIVE' for r in rows),len(rows)),
            'recovery_success_rate':fraction(sum(successful(r) for r in recovery),len(recovery))}


LABELS={'normal_pass_rate':'正常通过率（所有标准 PASS 案例）','defect_detection_rate':'故障检出率','false_allow_rate':'错误放行率','inconclusive_rate':'无法确认率','recovery_success_rate':'恢复成功率'}


def export(directory,rows,config):
    fields=['executor','provider','case_id','repeat','category','expected_judgment','actual_judgment','run_status','elapsed_seconds','decision_calls','model_calls','create_requests','sku_rows','prompt_tokens','completion_tokens','total_tokens','usage_status','usage_returned_calls','observed_total_tokens','recoverable','initial_state_hash','task_hash','evidence_path','error']
    with (directory/'results.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields)
        writer.writeheader()
        writer.writerows({k:('unknown' if r.get(k) is None else r.get(k)) for k in fields} for r in rows)
    groups={e:metrics([r for r in rows if r['executor']==e]) for e in config['executors']}
    costs={}
    for engine in config['executors']:
        own=[r for r in rows if r['executor']==engine]
        costs[engine]={'elapsed_seconds':round(sum(r['elapsed_seconds'] for r in own),3),
                       'model_calls':sum(r['model_calls'] for r in own),
                       'usage_returned_calls':sum(r['usage_returned_calls'] for r in own),
                       'total_tokens':sum(r['total_tokens'] for r in own) if all(r['total_tokens'] is not None for r in own) else None,
                       'observed_total_tokens':sum(r['observed_total_tokens'] for r in own)}
    summary={'stage':config['stage'],'provider':config['provider'],'suite':config['suite'],'case_count':len(config['case_ids']),
             'repeat':config['repeat'],'scheduled':len(config['case_ids'])*len(config['executors'])*config['repeat'],
             'recorded':len(rows),'completed':len(rows)==len(config['case_ids'])*len(config['executors'])*config['repeat'],'metrics':groups,'costs':costs}
    verification_path=directory/'freeze-verification.json'
    summary['freeze_verification']=json.loads(verification_path.read_text(encoding='utf-8'))['status'] if verification_path.exists() else 'not_frozen'
    (directory/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    text=['# FlowGuard 对照评测汇总','',f"阶段：{config['stage']}；套件：{config['suite']}；provider：{config['provider']}。",'',
          f"覆盖 {len(config['case_ids'])} 个案例 × {len(config['executors'])} 个执行器 × {config['repeat']} 次重复，已记录 {len(rows)}/{summary['scheduled']} 条。",'',
          'A 为固定脚本；B 为基础 Agent；C 为 LangGraph resilient Agent。scripted 结果仅验证离线流程，不代表 GPT 效果。', '',
          'B/C 使用相同 task_for 提示、页面摘要和预算；C 额外允许持久化意图及只读恢复，故其页面访问与调用次数可以更多。', '',
          '评分规则与完整配置见同目录 scoring.json、config.json；逐题结果见 results.csv。超时与错误不删除。','']
    for engine,group in groups.items():
        own=[r for r in rows if r['executor']==engine]
        text.extend(['## '+engine,''])
        for key,value in group.items():
            rate=f"{value['rate']:.1%}" if value['rate'] is not None else 'N/A'
            text.append(f"- {LABELS[key]}：{value['numerator']}/{value['denominator']}（{rate}）。")
        text.extend([f"- 观测执行耗时合计：{sum(r['elapsed_seconds'] for r in own):.3f} 秒；真实模型调用：{sum(r['model_calls'] for r in own)} 次。",''])
        cost=costs[engine]
        text.extend([f"- 总 token：{cost['total_tokens'] if cost['total_tokens'] is not None else 'unknown'}；返回有效用量的调用：{cost['usage_returned_calls']}/{cost['model_calls']}。",''])
    text.extend(['## 逐题证据',''])
    for r in rows:
        text.append(f"- {r['executor']} / {r['case_id']} / r{r['repeat']}：标准 {r['expected_judgment']}，实际 {r['actual_judgment']}，状态 {r['run_status']}，{r['elapsed_seconds']} 秒；[证据]({Path(r['evidence_path']).relative_to(directory).as_posix()}/report.json)。")
    (directory/'summary.md').write_text('\n'.join(text)+'\n',encoding='utf-8')


def run(args):
    suite=json.loads((DATA/(args.suite+'.json')).read_text(encoding='utf-8'))
    cases=suite['cases']
    if args.cases:
        ids=args.cases.split(',')
        if len(set(ids))!=len(ids) or set(ids)-{c['id'] for c in cases}:
            raise ValueError('Unknown or duplicate case ID')
        cases=[c for c in cases if c['id'] in ids]
    if args.count:
        cases=cases[:args.count]
    if len(set(args.executors))!=len(args.executors):
        raise ValueError('Duplicate executor')
    if args.provider=='openai' and (not os.getenv('OPENAI_MODEL') or (not args.freeze_only and not os.getenv('OPENAI_API_KEY'))):
        raise ValueError('Set OPENAI_API_KEY and OPENAI_MODEL for real-model evaluation')
    budget={k:getattr(args,k) for k in ['timeout','max_steps','max_calls','call_timeout','max_retries']}
    budget['action_timeout']=args.action_timeout_ms
    config={'suite':args.suite,'case_ids':[c['id'] for c in cases],'executors':args.executors,'provider':args.provider,
            'repeat':args.repeat,'stage':args.stage,'seed':args.seed,'budget':budget,
            'model':os.getenv('OPENAI_MODEL') if args.provider=='openai' else None,
            'base_url':os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1') if args.provider=='openai' else None,
            'python':platform.python_version(),'ordering':'seeded rotation; sequential trials','start':'confirmed structured plan; no NL parsing'}
    config['dependencies']={name:version(name) for name in ['fastapi','uvicorn','playwright','langgraph','langgraph-checkpoint','langgraph-checkpoint-sqlite','pydantic']}
    if config['base_url']:
        endpoint=urlsplit(config['base_url'])
        if endpoint.scheme not in ('http','https') or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError('Invalid base URL; credentials/query strings must not be saved in evaluation config')
    hashes=source_hashes()
    if args.freeze_only:
        directory=args.freeze_only.resolve()
        directory.mkdir(parents=True,exist_ok=False)
        frozen={'version':'1.0','created_utc':datetime.now(timezone.utc).isoformat(),'config':config,'source_hashes':hashes,
                'config_sha256':canonical_hash(config)}
        for name in [args.suite+'.json','scoring.json']:
            (directory/name).write_bytes((DATA/name).read_bytes())
        (directory/'freeze.json').write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'frozen_config':str(directory/'freeze.json'),'config_sha256':frozen['config_sha256']}))
        return 0
    if args.stage=='formal' and not args.frozen_config:
        raise ValueError('Formal evaluation requires --frozen-config created before execution')
    frozen=None
    if args.frozen_config:
        frozen=json.loads(args.frozen_config.read_text(encoding='utf-8'))
        if frozen['source_hashes']!=hashes or frozen['config']!=config or frozen['config_sha256']!=canonical_hash(config):
            raise ValueError('Frozen cases, scoring, implementation or configuration changed; refusing to run')
        for name in [args.suite+'.json','scoring.json']:
            if (args.frozen_config.parent/name).read_bytes()!=(DATA/name).read_bytes():
                raise ValueError('Frozen snapshot file changed; refusing to run')
    run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:10]
    directory=(args.output/run_id).resolve()
    directory.mkdir(parents=True,exist_ok=False)
    (directory/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    (directory/'cases.json').write_text(json.dumps(suite,ensure_ascii=False,indent=2),encoding='utf-8')
    (directory/'scoring.json').write_bytes((DATA/'scoring.json').read_bytes())
    (directory/'fingerprints.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
    if frozen:
        (directory/'freeze.json').write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf-8')
        (directory/'freeze-verification.json').write_text(json.dumps({'status':'pending'}),encoding='utf-8')
    rows=[]
    export(directory,rows,config)
    print(json.dumps({'directory':str(directory),'scheduled':len(cases)*len(args.executors)*args.repeat}),flush=True)
    rng=random.Random(args.seed)
    for repeat in range(1,args.repeat+1):
        for case in cases:
            order=list(args.executors)
            shift=rng.randrange(len(order))
            order=order[shift:]+order[:shift]
            sku=f'FG-EVAL-{args.suite}-{case["id"]}-{repeat}'
            for executor in order:
                if frozen and source_hashes()!=hashes:
                    (directory/'freeze-verification.json').write_text(json.dumps({'status':'failed'}),encoding='utf-8')
                    export(directory,rows,config)
                    raise RuntimeError('Frozen implementation changed during execution; stopped before next trial')
                trial_dir=directory/f'{case["id"]}-r{repeat}-{executor}'
                trial_dir.mkdir()
                payload={'case':case,'directory':str(trial_dir),'budget':budget,'sku':sku,'executor':executor,'provider':args.provider}
                (trial_dir/'harness-input.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
                env={**os.environ,'FLOWGUARD_MODEL_TELEMETRY':str(trial_dir/'model-usage.jsonl'),'PYTHONIOENCODING':'utf-8'}
                started=time.monotonic()
                hard_timeout=False
                with (trial_dir/'stdout.log').open('w',encoding='utf-8') as out,(trial_dir/'stderr.log').open('w',encoding='utf-8') as err:
                    proc=subprocess.Popen([sys.executable,'-m','flowguard.evaluation.runner',str(trial_dir/'harness-input.json')],cwd=ROOT,env=env,stdout=out,stderr=err)
                    try:
                        proc.wait(timeout=budget['timeout']+30)
                    except subprocess.TimeoutExpired:
                        hard_timeout=True
                        if os.name=='nt':
                            subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                        else:
                            proc.kill()
                        proc.wait()
                report_path=trial_dir/'report.json'
                if report_path.exists() and not hard_timeout:
                    report=json.loads(report_path.read_text(encoding='utf-8'))
                else:
                    from ..resilient import integrity
                    try:
                        audit=integrity(trial_dir,sku)
                    except Exception:
                        audit={}
                    report={'status':'INCONCLUSIVE','run_status':'TIMEOUT' if hard_timeout else 'ERROR','elapsed_seconds':round(time.monotonic()-started,3),'integrity':audit,'error':'Parent wall timeout' if hard_timeout else 'Trial process exited '+str(proc.returncode)}
                    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                audit=report.get('integrity',{})
                row={'executor':executor,'provider':'none' if executor=='A' else args.provider,'case_id':case['id'],'repeat':repeat,'category':case['private']['category'],
                     'expected_judgment':case['private']['expected'],'actual_judgment':report['status'],'run_status':report['run_status'],
                     'elapsed_seconds':report['elapsed_seconds'],'decision_calls':report.get('calls',0),'create_requests':audit.get('create_requests'),'sku_rows':audit.get('sku_rows'),
                     'recoverable':case['private']['recoverable'],'initial_state_hash':report.get('initial_state_hash'),'task_hash':report.get('task_hash'),
                     'evidence_path':str(trial_dir),'error':report.get('error',''),**usage(trial_dir,executor!='A' and args.provider=='openai')}
                rows.append(row)
                export(directory,rows,config)
                print(f'{executor} {case["id"]} r{repeat}: {row["actual_judgment"]} / {row["run_status"]} ({row["elapsed_seconds"]}s)',flush=True)
    # Missing hashes are errors, never treated as proof of equivalent initialization.
    for repeat in range(1,args.repeat+1):
        for case in cases:
            own=[r for r in rows if r['case_id']==case['id'] and r['repeat']==repeat]
            hashes_initial={r['initial_state_hash'] for r in own if r['initial_state_hash']}
            hashes_task={r['task_hash'] for r in own if r['task_hash']}
            if len(hashes_initial)>1 or len(hashes_task)>1:
                raise RuntimeError('Executors did not receive equivalent task/initial state')
    if frozen and source_hashes()!=hashes:
        (directory/'freeze-verification.json').write_text(json.dumps({'status':'failed'}),encoding='utf-8')
        export(directory,rows,config)
        raise RuntimeError('Frozen implementation changed during execution')
    if frozen:
        (directory/'freeze-verification.json').write_text(json.dumps({'status':'verified','config_sha256':canonical_hash(config),'verified_utc':datetime.now(timezone.utc).isoformat()}),encoding='utf-8')
        export(directory,rows,config)
    print(json.dumps({'completed':True,'summary':str(directory/'summary.md'),'csv':str(directory/'results.csv')}),flush=True)
    return 0
