"""Fail closed on unreviewed files; validate synthetic capture hashes. No network."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
allowed = set(json.loads((ROOT / 'safety_checks/import_allowlist.json').read_text()))
actual = set()
errors = []
for item in ROOT.rglob('*'):
    name = item.relative_to(ROOT).as_posix()
    if any(part in {'.git', '.venv', '__pycache__'} for part in item.relative_to(ROOT).parts):
        continue
    if item.is_symlink():
        errors.append(name + ': symlink forbidden')
    elif item.is_file():
        actual.add(name)
        if name not in allowed:
            errors.append(name + ': not reviewed')
            continue
        if item.stat().st_size > 2 * 1024 * 1024:
            errors.append(name + ': unexpectedly large')
        if item.suffix != '.pcap':
            data = item.read_bytes()
            patterns = [rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
                        rb'gh[pousr]_[A-Za-z0-9]{30,}', rb'github_pat_[A-Za-z0-9_]{40,}',
                        rb'AKIA[A-Z0-9]{16}', rb'xox[baprs]-[A-Za-z0-9-]{20,}']
            if any(re.search(pattern, data) for pattern in patterns):
                errors.append(name + ': credential pattern (value redacted)')
for name in sorted(allowed - actual):
    errors.append(name + ': missing')
fixtures = set()
for manifest in ('manifest.json', 'disassoc_manifest.json', 'retry_manifest.json'):
    content = json.loads((ROOT / 'fixtures' / manifest).read_text())
    if content['origin'] != 'synthetic':
        errors.append(manifest + ': synthetic provenance required')
    for row in content['files']:
        name = 'fixtures/' + row['name']
        if Path(row['name']).name != row['name']:
            errors.append(manifest + ': invalid fixture path')
            continue
        fixtures.add(name)
        if name not in actual or hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != row['sha256']:
            errors.append(name + ': hash mismatch')
if {name for name in actual if Path(name).suffix == '.pcap'} != fixtures:
    errors.append('Only the manifested synthetic PCAP fixtures may be imported')
if errors:
    raise SystemExit('\n'.join(errors))
print(json.dumps({'reviewed_files': len(actual), 'synthetic_pcaps': len(fixtures),
                  'fixture_hashes_verified': True, 'credential_patterns_found': False}, indent=2))
