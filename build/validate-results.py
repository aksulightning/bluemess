"""Fail closed before assigning the validated artifact name."""
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'vm'))
from benchmark import within_budget

out = pathlib.Path(sys.argv[1])
for name in ('SHA256SUMS', 'target-packages.tsv', 'installer-packages.tsv',
             'build-tools.tsv', 'build-metadata.json', 'build-metadata.txt',
             'builder-image.json', 'repositories.list', 'logs/build.log',
             'logs/iso-layout.log', 'verification/report.md',
             'verification/installer-engine.log', 'verification/memory.json',
             'hardware-installer.json', 'hardware-target.json',
             'verification/fresh-uefi-variables.json', 'verification/efi-fallback.log'):
    if not (out / name).is_file() or (out / name).stat().st_size == 0:
        raise SystemExit(f'Required artifact missing or empty: {name}')
for role in ('installer', 'target'):
    hardware = json.loads((out / f'hardware-{role}.json').read_text())
    if (hardware.get('status') != 'passed' or hardware.get('role') != role
            or hardware.get('profile') != 'amdgpu-stoney' or not hardware.get('kernels')
            or any(not kernel.get('firmware') for kernel in hardware['kernels'])):
        raise SystemExit(f'{role} AMDGPU image-content verification failed')
variables = json.loads((out / 'verification/fresh-uefi-variables.json').read_text())
if variables.get('reset_after_installation') is not True:
    raise SystemExit('Installed disk was not tested with fresh UEFI variables')
verification = json.loads((out / 'verification/results.json').read_text())
if verification.get('status') != 'passed':
    raise SystemExit('VM verification is incomplete or failed')
audio = verification.get('audio', [])
if len(audio) != 4 or any(not capture.get('passed') or capture.get('audible_samples', 0) < 1000 for capture in audio):
    raise SystemExit('Initial and three-boot audio playback verification failed')
for capture in audio:
    path = out / 'verification' / capture['capture']
    if not path.is_file() or path.stat().st_size <= 44:
        raise SystemExit('Audio playback capture is missing or empty')
iso = out / verification['iso']
with iso.open('rb') as stream:
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
if digest != verification['iso_sha256']:
    raise SystemExit('Verification report belongs to different ISO bytes')
memory = json.loads((out / 'verification/memory.json').read_text())
readings = memory['readings']
if len(readings) != 3 or not all(within_budget(r['MemTotal_kib'], r['MemAvailable_kib'],
                                              r['SwapUsed_kib']) for r in readings):
    raise SystemExit('Three-boot memory acceptance failed')
metadata = json.loads((out / 'build-metadata.json').read_text())
metadata['validated'] = True
(out / 'build-metadata.json').write_text(json.dumps(metadata, indent=2) + '\n')
