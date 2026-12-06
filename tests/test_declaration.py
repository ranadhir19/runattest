import unittest

from runattest import AgentDeclaration, ValidationError


def doc(**kw):
    base = {
        "runattest_version": "0.1",
        "kind": "AgentDeclaration",
        "id": "urn:runattest:agent:t",
        "version": "1.0.0",
        "name": "t",
        "role": "test agent",
        "tools": [
            {"name": "read", "side_effects": "none"},
            {"name": "publish", "side_effects": "external",
             "approval": "required"},
        ],
        "approval_gated": ["publish"],
    }
    base.update(kw)
    return base


class TestDeclaration(unittest.TestCase):
    def test_valid(self):
        decl = AgentDeclaration.from_dict(doc())
        self.assertTrue(decl.declares_tool("read"))
        self.assertFalse(decl.declares_tool("delete"))
        self.assertTrue(decl.tool_requires_approval("publish"))
        self.assertFalse(decl.tool_requires_approval("read"))

    def test_reference_carries_digest(self):
        decl = AgentDeclaration.from_dict(doc())
        ref = decl.reference()
        self.assertEqual(ref["digest"], decl.digest())
        self.assertEqual(ref["version"], "1.0.0")

    def test_wrong_version_rejected(self):
        with self.assertRaises(ValidationError):
            AgentDeclaration.from_dict(doc(runattest_version="9.9"))

    def test_duplicate_tool_rejected(self):
        bad = doc()
        bad["tools"].append({"name": "read", "side_effects": "none"})
        with self.assertRaises(ValidationError):
            AgentDeclaration.from_dict(bad)

    def test_gated_undeclared_rejected(self):
        with self.assertRaises(ValidationError):
            AgentDeclaration.from_dict(doc(approval_gated=["ghost"]))

    def test_empty_tools_rejected(self):
        with self.assertRaises(ValidationError):
            AgentDeclaration.from_dict(doc(tools=[]))

    def test_bad_memory_access_rejected(self):
        with self.assertRaises(ValidationError):
            AgentDeclaration.from_dict(
                doc(memory_scope=[{"store": "s", "access": "owner"}]))


if __name__ == "__main__":
    unittest.main()
