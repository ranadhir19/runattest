"""Part 1 — Agent Declaration.

The declaration is the contract everything else enforces: role, tool
set (each with a side-effect class), model policy, memory scope,
default budget, and approval-gated actions, fixed before the run and
versioned. A published declaration is immutable; any change is a new
version. Sessions reference a declaration by id, version, and digest.
"""

from __future__ import annotations

import copy

from .canonical import digest as _digest
from .errors import ValidationError

RUNATTEST_VERSION = "0.1"
SIDE_EFFECT_CLASSES = ("none", "compute", "workspace", "external")
MEMORY_ACCESS = ("read", "read-write", "none")


def _require(cond, msg):
    if not cond:
        raise ValidationError(msg)


class AgentDeclaration:
    """A validated AgentDeclaration document."""

    def __init__(self, doc: dict):
        if not isinstance(doc, dict):
            raise ValidationError("declaration must be a JSON object")
        doc = copy.deepcopy(doc)
        _require(doc.get("runattest_version") == RUNATTEST_VERSION,
                 "runattest_version must be '0.1'")
        _require(doc.get("kind") == "AgentDeclaration",
                 "kind must be 'AgentDeclaration'")
        for field in ("id", "version", "name", "role"):
            _require(isinstance(doc.get(field), str) and doc[field],
                     f"declaration field {field!r} is required")
        tools = doc.get("tools")
        _require(isinstance(tools, list) and tools,
                 "declaration must list at least one tool")
        seen = set()
        for tool in tools:
            _require(isinstance(tool, dict) and tool.get("name"),
                     "each tool needs a name")
            _require(tool["name"] not in seen,
                     f"duplicate tool name {tool['name']!r}")
            seen.add(tool["name"])
            _require(tool.get("side_effects") in SIDE_EFFECT_CLASSES,
                     f"tool {tool['name']!r} has invalid side_effects "
                     f"{tool.get('side_effects')!r}")
            if "approval" in tool:
                _require(tool["approval"] in ("required", "not_required"),
                         f"tool {tool['name']!r} has invalid approval value")
        for entry in doc.get("memory_scope", []):
            _require(entry.get("access") in MEMORY_ACCESS,
                     "memory_scope access must be read, read-write or none")
        gated = doc.get("approval_gated", [])
        for name in gated:
            _require(name in seen,
                     f"approval_gated names undeclared tool {name!r}")
        self._doc = doc

    # -- accessors ------------------------------------------------------
    @property
    def doc(self) -> dict:
        return copy.deepcopy(self._doc)

    @property
    def id(self) -> str:
        return self._doc["id"]

    @property
    def version(self) -> str:
        return self._doc["version"]

    @property
    def name(self) -> str:
        return self._doc["name"]

    def digest(self) -> str:
        """Digest of the declaration with its own digest field omitted."""
        return _digest(self._doc, omit=("digest",))

    def reference(self) -> dict:
        """The {id, version, digest} reference a session carries."""
        return {"id": self.id, "version": self.version,
                "digest": self.digest()}

    def declares_tool(self, name: str) -> bool:
        return any(t["name"] == name for t in self._doc["tools"])

    def tool(self, name: str):
        for t in self._doc["tools"]:
            if t["name"] == name:
                return copy.deepcopy(t)
        return None

    def tool_requires_approval(self, name: str) -> bool:
        tool = self.tool(name)
        if tool is None:
            return False
        if tool.get("approval") == "required":
            return True
        return name in self._doc.get("approval_gated", [])

    def budget_defaults(self):
        return copy.deepcopy(self._doc.get("budget_defaults"))

    @classmethod
    def from_dict(cls, doc: dict) -> "AgentDeclaration":
        return cls(doc)
