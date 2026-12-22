"""Validate the version lock and project release evidence references."""
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('manifest', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parent
lock = json.loads((root / 'WORKFLOW_LOCK').read_text())
manifest = json.loads(args.manifest.read_text())
errors = []
for name, expected in lock['baseline'].items():
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
        errors.append(f'锁定基线校验失败：{name}')
if manifest.get('version') != lock['version']:
    errors.append('项目版本与工作流锁不一致')
for field in ('project_id', 'source', 'target', 'archive_path'):
    if not manifest.get(field):
        errors.append(f'缺少 {field}')
for number in range(1, 10):
    key = f'G{number}'
    gate = manifest.get('gates', {}).get(key, {})
    evidence = gate.get('evidence', [])
    if gate.get('passed') is not True or not evidence:
        errors.append(f'{key} 未通过或没有证据')
        continue
    for ref in evidence:
        path = args.manifest.parent / ref
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f'{key} 证据不可读或为空：{ref}')
if errors:
    parser.exit(1, '\n'.join(errors) + '\n')
print('RELEASE_GATES_OK')
