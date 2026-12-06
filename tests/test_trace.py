import unittest

from runattest import Trace, ValidationError
from runattest.trace import GENESIS_HASH


def make_trace():
    ticks = iter(["2026-12-06T00:00:0%dZ" % i for i in range(1, 10)])
    trace = Trace("urn:runattest:session:t", clock=lambda: next(ticks))
    trace.append("session.started")
    trace.append("plan.compiled", payload={"plan_digest": "sha256:x"})
    trace.append("model.called", cost={"amount": 0.05, "currency": "USD",
                                       "input_tokens": 7,
                                       "output_tokens": 3})
    trace.append("session.ended", payload={"terminal_state": "completed"})
    return trace


class TestTrace(unittest.TestCase):
    def test_chain_and_genesis(self):
        trace = make_trace()
        self.assertEqual(trace.events[0]["prev_event_hash"], GENESIS_HASH)
        ok, problems = trace.verify_chain()
        self.assertTrue(ok, problems)
        self.assertEqual(trace.head_hash(), trace.events[-1]["event_hash"])

    def test_seq_increments(self):
        trace = make_trace()
        self.assertEqual([e["seq"] for e in trace.events], [1, 2, 3, 4])

    def test_totals(self):
        trace = make_trace()
        self.assertEqual(trace.total_cost(), {"USD": 0.05})
        self.assertEqual(trace.total_tokens(),
                         {"input_tokens": 7, "output_tokens": 3})

    def test_unknown_type_rejected(self):
        trace = Trace("s")
        with self.assertRaises(ValidationError):
            trace.append("session.exploded")

    def test_from_events_roundtrip(self):
        trace = make_trace()
        clone = Trace.from_events(trace.session_id, trace.events)
        self.assertTrue(clone.verify_chain()[0])
        self.assertEqual(clone.head_hash(), trace.head_hash())


if __name__ == "__main__":
    unittest.main()
