"""Gate the known offline comparison contract, including expected timeout rows."""
import argparse
import csv
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('output', type=Path)
args = parser.parse_args()
summaries = sorted(args.output.glob('*/summary.json'))
assert len(summaries) == 1, 'Use an empty, dedicated CI output directory'
summary = json.loads(summaries[0].read_text(encoding='utf-8'))
assert summary['completed'] and summary['recorded'] == summary['scheduled'] == 9
with summaries[0].with_name('results.csv').open(encoding='utf-8-sig', newline='') as stream:
    rows = list(csv.DictReader(stream))
assert {(r['case_id'], r['executor']) for r in rows} == {(case, engine) for case in ['d01', 'd07', 'd08'] for engine in 'ABC'}
for row in rows:
    assert row['model_calls'] == '0', row
    assert row['create_requests'] == row['sku_rows'] == '1', row
    if row['case_id'] == 'd07' and row['executor'] in 'AB':
        assert (row['actual_judgment'], row['run_status']) == ('INCONCLUSIVE', 'TIMEOUT'), row
    else:
        expected = 'FAIL' if row['case_id'] == 'd08' else 'PASS'
        assert (row['actual_judgment'], row['run_status']) == (expected, 'COMPLETED'), row
print('Offline smoke contract PASS: all 9 rows retained, no model calls or duplicate creates.')
