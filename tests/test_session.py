import unittest

from runattest import Session, ValidationError
from runattest.errors import ImmutableCriteria


def doc(**kw):
    base = {
        "runattest_version": "0.1", "kind": "Session",
        "id": "urn:runattest:session:t",
        "declaration": {"id": "a", "version": "1.0.0",
                        "digest": "sha256:" + "0" * 64},
        "task": {"goal": "g", "success_criteria": [
            {"id": "sc-1", "statement": "s",
             "check": {"method": "replay", "ref": "r"}},
        ]},
    }
    base.update(kw)
    return base


class TestSession(unittest.TestCase):
    def test_criteria_digest_stable(self):
        s = Session(doc())
        self.assertEqual(s.criteria_digest(), Session(doc()).criteria_digest())

    def test_bad_check_method_rejected(self):
        bad = doc()
        bad["task"]["success_criteria"][0]["check"]["method"] = "vibes"
        with self.assertRaises(ValidationError):
            Session(bad)

    def test_duplicate_criterion_ids_rejected(self):
        bad = doc()
        bad["task"]["success_criteria"].append(
            {"id": "sc-1", "statement": "again",
             "check": {"method": "replay", "ref": "r"}})
        with self.assertRaises(ValidationError):
            Session(bad)

    def test_plan_digest_recorded(self):
        s = Session(doc())
        digest = s.set_plan([{"id": "s1", "tool": "read"}])
        self.assertTrue(digest.startswith("sha256:"))
        self.assertEqual(s.plan_digest, digest)
        self.assertEqual(s.doc["plan"]["digest"], digest)

    def test_derive_no_steps_is_failed(self):
        s = Session(doc())
        s.set_plan([{"id": "s1", "tool": "read"}])
        self.assertEqual(s.derive_terminal_state(), "failed")

    def test_derive_partial(self):
        s = Session(doc())
        s.set_plan([{"id": "s1", "tool": "read"},
                    {"id": "s2", "tool": "read"}])
        s.record_step("s1", "completed")
        s.record_step("s2", "blocked", block_reason="out_of_grant")
        self.assertEqual(s.derive_terminal_state(), "completed_partial")

    def test_close_is_terminal_and_sticky(self):
        s = Session(doc())
        s.set_plan([{"id": "s1", "tool": "read"}])
        s.record_step("s1", "completed")
        self.assertEqual(s.close(), "completed")
        self.assertEqual(s.close(), "completed")

    def test_criteria_mutation_raises(self):
        s = Session(doc())
        with self.assertRaises(ImmutableCriteria):
            s.set_success_criteria([])


if __name__ == "__main__":
    unittest.main()
