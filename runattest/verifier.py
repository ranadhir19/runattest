"""The Verifier profile — produces Part 5 attestations.

A verifier checks a session's results against the criteria declared
before execution and signs what it found. It MAY be the harness
itself (self-attestation, always labelled), an independent service,
or a human reviewer; the identity and type are part of the claim.
"""

from __future__ import annotations

from .attestation import build_statement, sign_envelope
from .trace import utcnow_iso


class Verifier:
    def __init__(self, verifier_id: str, key: bytes, keyid: str,
                 verifier_type: str = "automated", version=None):
        self.id = verifier_id
        self.type = verifier_type
        self.version = version
        self._key = key
        self._keyid = keyid

    def identity(self) -> dict:
        out = {"id": self.id, "type": self.type}
        if self.version:
            out["version"] = self.version
        return out

    def attest(self, session, declaration, trace, checks, subjects=None,
               issued_at=None) -> dict:
        """Build, sign, and return the DSSE envelope for this session."""
        statement = build_statement(
            session, declaration, trace, checks, self.identity(),
            subjects=subjects, issued_at=issued_at or utcnow_iso())
        return sign_envelope(statement, self._key, self._keyid)
