import threading
import unittest

from runattest import BudgetGovernor, CapabilityGrant, ValidationError
from runattest.errors import BudgetExceeded


def grant_doc():
    return {
        "runattest_version": "0.1", "kind": "CapabilityGrant",
        "id": "urn:runattest:grant:1",
        "session_id": "urn:runattest:session:1",
        "capabilities": [
            {"resource": "tool:read", "actions": ["call"]},
            {"resource": "tool:publish", "actions": ["call"],
             "constraints": {"approval": "required"}},
        ],
        "budget": {"max_cost": {"amount": 1.0, "currency": "USD"},
                   "max_tokens": 1000, "max_steps": 3},
    }


class TestGrant(unittest.TestCase):
    def test_allows_and_approval(self):
        grant = CapabilityGrant(grant_doc())
        self.assertTrue(grant.allows("tool:read"))
        self.assertFalse(grant.allows("tool:delete"))
        self.assertTrue(grant.approval_required("tool:publish"))
        self.assertFalse(grant.approval_required("tool:read"))

    def test_revoke_scoped_and_full(self):
        grant = CapabilityGrant(grant_doc())
        grant.revoke(["tool:read"])
        self.assertFalse(grant.allows("tool:read"))
        self.assertTrue(grant.allows("tool:publish"))
        grant.revoke()
        self.assertFalse(grant.allows("tool:publish"))

    def test_bare_float_budget_rejected(self):
        bad = grant_doc()
        bad["budget"] = {"max_cost": 1.0}
        with self.assertRaises(ValidationError):
            CapabilityGrant(bad)


class TestGovernor(unittest.TestCase):
    def gov(self, **budget):
        base = {"max_cost": {"amount": 1.0, "currency": "USD"},
                "max_tokens": 1000, "max_steps": 10}
        base.update(budget)
        return BudgetGovernor(base)

    def test_reserve_consume_reconciles(self):
        gov = self.gov()
        rid = gov.reserve(0.40, 100)
        rec = gov.consume(rid, 0.35, 90)
        self.assertEqual(rec["estimate_cost"], 0.40)
        self.assertEqual(rec["actual_cost"], 0.35)
        self.assertFalse(rec["over_cap"])
        totals = gov.totals()
        self.assertEqual(totals["consumed_cost"], 0.35)
        self.assertEqual(totals["reserved_cost"], 0.0)

    def test_reserve_beyond_cap_refused(self):
        gov = self.gov()
        gov.reserve(0.80, 0)
        with self.assertRaises(BudgetExceeded):
            gov.reserve(0.30, 0)

    def test_release_frees_reservation(self):
        gov = self.gov()
        rid = gov.reserve(0.80, 0)
        gov.release(rid)
        gov.reserve(0.90, 0)  # fits now

    def test_token_cap(self):
        gov = self.gov()
        with self.assertRaises(BudgetExceeded):
            gov.reserve(0.0, 1001)

    def test_step_cap(self):
        gov = BudgetGovernor({"max_steps": 2})
        gov.begin_step()
        gov.begin_step()
        with self.assertRaises(BudgetExceeded):
            gov.begin_step()

    def test_double_consume_rejected(self):
        gov = self.gov()
        rid = gov.reserve(0.10, 0)
        gov.consume(rid, 0.10, 0)
        with self.assertRaises(ValidationError):
            gov.consume(rid, 0.10, 0)

    def test_parallel_reservations_never_overshoot(self):
        gov = self.gov()
        admitted = []

        def worker():
            try:
                admitted.append(gov.reserve(0.25, 0))
            except BudgetExceeded:
                pass

        threads = [threading.Thread(target=worker) for _ in range(24)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(admitted), 4)
        self.assertLessEqual(gov.totals()["reserved_cost"], 1.0)


if __name__ == "__main__":
    unittest.main()
