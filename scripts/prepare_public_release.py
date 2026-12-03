"""Create an explicit allowlist source archive; never bundle local runtime data."""
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
files = [ROOT / name for name in [
    'README.md', 'DEMO.md', 'LICENSE', 'CONTRIBUTING.md', 'SECURITY.md',
    'pyproject.toml', 'requirements.lock.txt', 'requirements.ci.txt', 'Dockerfile', 'compose.yaml',
    '.gitignore', '.dockerignore', '.env.example', 'docs/ARCHITECTURE.md',
    'docs/EVALUATION.md', 'docs/RELEASE_CHECK.md', 'docs/TRYOUT.md', 'docs/SECOND_SHOP.md', 'web/package.json', 'web/package-lock.json',
    'web/index.html', 'web/src.jsx', 'web/style.css',
    'scripts/prepare_public_release.py', 'scripts/update_ci_lock.py', 'scripts/record_public_demo.py', 'scripts/check_smoke.py', 'scripts/validate_adapters.py', 'scripts/validate_shop_console.py', 'CHANGELOG.md']]
for directory in ['web/src', 'web/tests', '.github']:
    files += [p for p in (ROOT / directory).rglob('*') if p.is_file()
              and p.suffix in {'.js', '.jsx', '.md', '.yml', '.yaml'}]
files += [p for p in (ROOT / 'docs/images').glob('*') if p.suffix in {'.png', '.mp4'}]
for directory in ['flowguard', 'tests', 'deploy']:
    files += [p for p in (ROOT / directory).rglob('*') if p.is_file()
              and '__pycache__' not in p.parts and p.suffix in {'.py', '.json', '.conf'}]
files = sorted(set(files))
for path in files:
    assert path.is_file(), path
    data = path.read_bytes()
    if re.search(rb'(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9_]{20,})', data):
        raise ValueError('Possible API credential in ' + str(path.relative_to(ROOT)))
out = ROOT / 'artifacts/releases'
out.mkdir(parents=True, exist_ok=True)
archive = out / 'flowguard-demo-source.zip'
manifest = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as target:
    for path in files:
        target.write(path, 'FlowGuard/' + path.relative_to(ROOT).as_posix())
    target.writestr('FlowGuard/PUBLIC-MANIFEST.json', json.dumps(manifest, indent=2))
with zipfile.ZipFile(archive) as target:
    assert target.testzip() is None
print(json.dumps({'archive': str(archive), 'source_files': len(files),
                  'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}))
