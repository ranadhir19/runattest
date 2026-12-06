"""End-to-end tests for the standalone sample applications.

Each sample is run as a subprocess, exactly as a reader would run it,
and its printed attestation summary is asserted against the outcome
the sample exists to demonstrate (DESIGN.md §11.2). A sample that
exits non-zero, or whose summary drifts from its documented outcome,
fails here — the samples are public examples, so their behaviour is
part of the repository's contract.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_sample(name):
    proc = subprocess.run(
        [sys.executable, str(ROOT / "examples" / name)],
        capture_output=True, text=True, timeout=120)
    return proc


class TestSupportTriageSample(unittest.TestCase):
    def test_verified_end_to_end(self):
        proc = run_sample("support_triage.py")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("completion=completed verification=verified",
                      proc.stdout)
        self.assertIn("steps_completed=4/4 criteria_passed=3/3",
                      proc.stdout)
        self.assertIn("valid=True", proc.stdout)


class TestInvoiceProcessingSample(unittest.TestCase):
    def test_failed_criterion_is_reported_not_hidden(self):
        proc = run_sample("invoice_processing.py")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(
            "completion=completed verification=partially_verified",
            proc.stdout)
        self.assertIn("steps_completed=3/3 criteria_passed=2/3",
                      proc.stdout)
        self.assertIn("valid=True", proc.stdout)


class TestCodeReviewSample(unittest.TestCase):
    def test_denial_is_a_recorded_outcome(self):
        proc = run_sample("code_review.py")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("filing step blocked by recorded denial",
                      proc.stdout)
        self.assertIn(
            "completion=completed_with_denials "
            "verification=partially_verified", proc.stdout)
        self.assertIn("steps_completed=2/3 criteria_passed=2/3",
                      proc.stdout)
        self.assertIn("valid=True", proc.stdout)


if __name__ == "__main__":
    unittest.main()
