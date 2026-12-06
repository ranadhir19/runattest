import unittest

from runattest.canonical import canonical_bytes, digest, without


class TestCanonical(unittest.TestCase):
    def test_key_order_irrelevant(self):
        a = {"b": 1, "a": {"y": 2, "x": 3}}
        b = {"a": {"x": 3, "y": 2}, "b": 1}
        self.assertEqual(canonical_bytes(a), canonical_bytes(b))

    def test_digest_format(self):
        d = digest({"a": 1})
        self.assertTrue(d.startswith("sha256:"))
        self.assertEqual(len(d), len("sha256:") + 64)

    def test_digest_omit(self):
        doc = {"a": 1, "digest": "sha256:whatever"}
        self.assertEqual(digest(doc, omit=("digest",)), digest({"a": 1}))

    def test_digest_changes_with_content(self):
        self.assertNotEqual(digest({"a": 1}), digest({"a": 2}))

    def test_without_deep_copies(self):
        doc = {"a": {"b": 1}, "digest": "x"}
        out = without(doc, "digest")
        out["a"]["b"] = 99
        self.assertEqual(doc["a"]["b"], 1)
        self.assertNotIn("digest", out)

    def test_unicode_strings(self):
        self.assertEqual(digest({"s": "café"}), digest({"s": "café"}))


if __name__ == "__main__":
    unittest.main()
