"""Publication gate tests use synthetic bytes, never represent a real ISO run."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'build/validate-results.py'
sys.path.insert(0, str(SCRIPT.parents[1] / 'vm'))
from benchmark import MEMORY_LIMIT_MIB

MEM_TOTAL_KIB = 2097152
AVAILABLE_AT_LIMIT_KIB = MEM_TOTAL_KIB - MEMORY_LIMIT_MIB * 1024


class DeliveryGate(unittest.TestCase):
    def prepare(self, root):
        for name in ('SHA256SUMS', 'target-packages.tsv', 'installer-packages.tsv',
                     'build-tools.tsv', 'build-metadata.txt', 'builder-image.json',
                     'repositories.list', 'logs/build.log', 'logs/iso-layout.log',
                     'verification/report.md', 'verification/installer-engine.log',
                     'verification/efi-fallback.log'):
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('test fixture\n')
        (root / 'fixture.iso').write_bytes(b'synthetic fixture, not an ISO')
        (root / 'build-metadata.json').write_text('{"validated": false}')
        for role in ('installer', 'target'):
            (root / f'hardware-{role}.json').write_text(json.dumps({
                'status': 'passed', 'role': role, 'profile': 'amdgpu-stoney',
                'kernels': [{'firmware': [{'name': 'amdgpu/stoney_ce.bin'}]}]}))
        (root / 'verification/fresh-uefi-variables.json').write_text(json.dumps({
            'reset_after_installation': True}))
        (root / 'verification/audio.wav').write_bytes(b'synthetic playback fixture' * 4)
        (root / 'verification/results.json').write_text(json.dumps({
            'status': 'passed', 'iso': 'fixture.iso',
            'audio': [{'passed': True, 'audible_samples': 1001, 'capture': 'audio.wav'} for _ in range(4)],
            'iso_sha256': hashlib.sha256((root / 'fixture.iso').read_bytes()).hexdigest()}))
        readings = [{'MemTotal_kib': MEM_TOTAL_KIB, 'MemAvailable_kib': AVAILABLE_AT_LIMIT_KIB,
                     'SwapUsed_kib': 0} for _ in range(3)]
        (root / 'verification/memory.json').write_text(json.dumps({'readings': readings}))

    def run_gate(self, root):
        return subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True)

    def test_matching_complete_results_accept_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root)
            result = self.run_gate(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads((root / 'build-metadata.json').read_text())['validated'])

    def test_changed_bytes_cannot_reuse_a_passed_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root)
            (root / 'fixture.iso').write_bytes(b'different candidate')
            result = self.run_gate(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('different ISO bytes', result.stderr)

    def test_missing_manifest_cannot_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root)
            (root / 'target-packages.tsv').unlink()
            self.assertNotEqual(self.run_gate(root).returncode, 0)

    def test_hardware_or_fresh_firmware_failure_cannot_publish(self):
        cases = [('hardware-installer.json', {'status': 'failed'}),
                 ('hardware-target.json', {'status': 'passed', 'role': 'target',
                                           'profile': 'amdgpu-stoney', 'kernels': []}),
                 ('verification/fresh-uefi-variables.json', {'reset_after_installation': False})]
        for name, data in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.prepare(root)
                (root / name).write_text(json.dumps(data))
                self.assertNotEqual(self.run_gate(root).returncode, 0)

    def test_missing_or_silent_audio_cannot_publish(self):
        for captures in ([], [{'passed': True, 'audible_samples': 0}] * 4):
            with self.subTest(captures=captures), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.prepare(root)
                path = root / 'verification/results.json'
                results = json.loads(path.read_text())
                results['audio'] = captures
                path.write_text(json.dumps(results))
                self.assertNotEqual(self.run_gate(root).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root)
            (root / 'verification/audio.wav').unlink()
            self.assertNotEqual(self.run_gate(root).returncode, 0)

    def test_partial_or_over_budget_measurements_cannot_publish(self):
        at_limit = {'MemTotal_kib': MEM_TOTAL_KIB, 'MemAvailable_kib': AVAILABLE_AT_LIMIT_KIB,
                    'SwapUsed_kib': 0}
        over_limit = {**at_limit, 'MemAvailable_kib': AVAILABLE_AT_LIMIT_KIB - 1}
        swap_used = {**at_limit, 'SwapUsed_kib': 1}
        undersized = {**at_limit, 'MemTotal_kib': 1048576, 'MemAvailable_kib': 524288}
        for readings in ([], [over_limit] * 3,
                         [undersized] * 3,
                         [{**at_limit, 'MemAvailable_kib': MEM_TOTAL_KIB + 1}] * 3,
                         [at_limit, over_limit, at_limit],
                         [at_limit, swap_used, at_limit]):
            with self.subTest(readings=readings), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.prepare(root)
                (root / 'verification/memory.json').write_text(json.dumps({'readings': readings}))
                self.assertNotEqual(self.run_gate(root).returncode, 0)
