"""Independent browser runs for both sites, plus an actual process restart."""
import argparse
import json
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--output',type=Path,default=Path('artifacts'))
parser.add_argument('--shops',nargs='+',choices=['classic','harbor'],default=['classic','harbor'])
args=parser.parse_args()
root=(args.output/('adapter-check-'+uuid.uuid4().hex[:8])).resolve()
root.mkdir(parents=True)
rows=[]
for shop in ('classic','harbor'):
    if shop not in args.shops:
        continue
    cases=[('script','healthy',0),('agent','healthy',0),('resilient','healthy',0),('resilient','wrong-stock-display',1),('resilient','create-response-timeout',0),('resilient','crash-after-create',86)]
    for engine,scenario,expected_exit in cases:
        output=root/f'{shop}-{engine}-{scenario}'
        command=[sys.executable,'-m','flowguard','demo','--shop',shop,'--engine',engine,'--provider','scripted','--scenario',scenario,'--output',str(output)]
        result=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',timeout=150)
        output.mkdir(exist_ok=True)
        (output/'command.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        assert result.returncode==expected_exit,(command,result.returncode,result.stdout,result.stderr)
        run=next(p for p in output.iterdir() if p.is_dir())
        before=json.loads((run/'report.json').read_text(encoding='utf-8'))
        if expected_exit==86:
            assert before['integrity']['sku_rows']==before['integrity']['create_requests']==1
            resumed=subprocess.run([sys.executable,'-m','flowguard','resume','--run-id',run.name,'--output',str(output)],capture_output=True,text=True,encoding='utf-8',timeout=150)
            (output/'resume.log').write_text(resumed.stdout+'\n'+resumed.stderr,encoding='utf-8')
            assert resumed.returncode==0,resumed.stdout+resumed.stderr
        report=json.loads((run/'report.json').read_text(encoding='utf-8'))
        expected='FAIL' if scenario=='wrong-stock-display' else 'PASS'
        assert report['status']==expected,report
        assert report['shop']==shop
        assert report['integrity']['sku_rows']==report['integrity']['create_requests']==1
        if scenario=='create-response-timeout':
            events=[json.loads(line) for line in (run/'resilient.jsonl').read_text(encoding='utf-8').splitlines()]
            assert any(e['event']=='execution_result' and e.get('operation')=='create' and e.get('outcome')=='timeout_or_browser_error' for e in events)
            assert any(e['event']=='reconciliation' and e.get('operation')=='create' and e.get('verdict')=='confirmed' and e.get('read_only') for e in events)
        for trace in run.glob('trace*.zip'):
            with zipfile.ZipFile(trace) as archive:assert archive.testzip() is None
        rows.append(dict(shop=shop,engine=engine,scenario=scenario,status=report['status'],sku=report['sku'],integrity=report['integrity'],evidence=str(run)))
        (root/'summary.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'{shop} {engine} {scenario}: {report["status"]}',flush=True)
print(root,flush=True)
