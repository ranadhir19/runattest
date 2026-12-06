"""Canonical JSON serialisation and digests.

RunAttest digests are ``sha256:<hex>`` over the canonical form of a
document. The canonical form implemented here is a deterministic JSON
serialisation aligned with RFC 8785 (JCS) for the value subset
RunAttest documents use: objects with sorted keys, arrays in order,
strings as UTF-8, integers, and short-decimal numbers. Exotic float
serialisation (the full JCS number algorithm for values such as
1e30 or 0.30000000000000004) is out of scope for this v0.1 reference
implementation and is recorded as a known gap in the README.
"""

from __future__ import annotations

import copy
import hashlib
import json


def canonical_bytes(obj) -> bytes:
    """Return the canonical byte form of a JSON-compatible value."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(obj, omit=()) -> str:
    """Return ``sha256:<hex>`` of the canonical form of ``obj``.

    ``omit`` names top-level keys removed before hashing (a document's
    own digest field is omitted when computing that digest).
    """
    if omit and isinstance(obj, dict):
        obj = {k: v for k, v in obj.items() if k not in omit}
    return "sha256:" + hashlib.sha256(canonical_bytes(obj)).hexdigest()


def digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def without(obj, *keys):
    """Deep copy of a dict with the named top-level keys removed."""
    out = copy.deepcopy(obj)
    if isinstance(out, dict):
        for key in keys:
            out.pop(key, None)
    return out
