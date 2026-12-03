"""Explicitly regenerate CI wheel hashes for versions in the runtime lock."""
import concurrent.futures
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
requirements = [line for line in (ROOT / 'requirements.lock.txt').read_text().splitlines() if line and not line.startswith('#')]

def hashes(requirement):
    name, version = requirement.split('==')
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=30) as response:
        metadata = json.load(response)
    values = sorted({file['digests']['sha256'] for file in metadata['urls'] if file['packagetype'] == 'bdist_wheel'})
    if not values:
        raise ValueError('No binary wheels: ' + requirement)
    return requirement + ' \\\n' + ' \\\n'.join('    --hash=sha256:' + value for value in values)

with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    blocks = list(pool.map(hashes, requirements))
target = ROOT / 'requirements.ci.txt'
target.write_text('# Generated from requirements.lock.txt and PyPI wheel digests; review changes before use.\n' + '\n'.join(blocks) + '\n', encoding='utf-8')
print(target)
