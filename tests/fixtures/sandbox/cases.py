"""Only run on the disposable snapshot. One assertion must fail on the base."""

import runpy
import unittest

can_start = runpy.run_path("tests/fixtures/sandbox/limit.py")["can_start"]


class Limits(unittest.TestCase):
    def test_at_capacity(self):
        self.assertFalse(can_start(2, 2))

    def test_spare_capacity(self):
        self.assertTrue(can_start(1, 2))

    def test_over_capacity(self):
        self.assertFalse(can_start(3, 2))
