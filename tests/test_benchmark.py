import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('benchmark', Path(__file__).resolve().parents[1] / 'vm/benchmark.py')
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


def mem(available=1048576, swapfree=0, swaptotal=0, total=2097152):
    return f'MemTotal: {total} kB\nMemAvailable: {available} kB\nSwapTotal: {swaptotal} kB\nSwapFree: {swapfree} kB\n'


class MemoryAcceptance(unittest.TestCase):
    def test_boundary_is_inclusive(self):
        self.assertEqual(benchmark.MEMORY_LIMIT_MIB, 1024)
        self.assertEqual(benchmark.parse_meminfo(mem())['used_MiB'], '1024')
        self.assertTrue(benchmark.parse_meminfo(mem())['accepted'])

    def test_below_new_budget_is_accepted(self):
        result = benchmark.parse_meminfo(mem(1572864))
        self.assertEqual(result['used_MiB'], '512')
        self.assertTrue(result['accepted'])

    def test_one_kib_over_is_failure_without_rounding(self):
        result = benchmark.parse_meminfo(mem(1048575))
        self.assertEqual(result['used_MiB'], '1024.0009765625')
        self.assertFalse(result['accepted'])

    def test_swap_is_failure_even_with_low_ram(self):
        self.assertFalse(benchmark.parse_meminfo(mem(1572864, 99, 100))['accepted'])

    def test_guest_must_be_large_enough_to_exceed_budget(self):
        self.assertFalse(benchmark.parse_meminfo(mem(524288, total=1048576))['accepted'])

    def test_cannot_hide_failed_boot_with_average(self):
        readings = [benchmark.parse_meminfo(mem(1572864)), benchmark.parse_meminfo(mem()), benchmark.parse_meminfo(mem(1048575))]
        self.assertFalse(benchmark.summarize(readings)['accepted'])
        self.assertEqual(benchmark.summarize(readings)['maximum_MiB'], '1024.0009765625')

    def test_incomplete_and_impossible_data_fail(self):
        for value in ('MemTotal: 100 kB', mem(2097153), mem(-1), mem(1572864, 200, 100)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                benchmark.parse_meminfo(value)

    def test_requires_three_boots(self):
        with self.assertRaises(ValueError):
            benchmark.summarize([benchmark.parse_meminfo(mem())])


if __name__ == '__main__':
    unittest.main()
