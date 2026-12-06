"""RAP (Run Attest Protocol) — portable, verifiable records of
governed agent work.

Reference implementation of RAP, the Run Attest Protocol, draft v0.1
(see SPEC.md): declarations, sessions, capability grants with
reserve-before-execute budgets, hash-chained traces with cost, and
signed verification attestations in which *completed* and *verified*
are separate, first-class facts. (The package and project name remain
``runattest``; RAP is the protocol's introduction form.)
"""

from .attestation import (PREDICATE_TYPE, build_statement,
                          derive_verification, sign_envelope,
                          verify_envelope)
from .declaration import AgentDeclaration
from .errors import (ApprovalDenied, BudgetExceeded, DigestMismatch,
                     ImmutableCriteria, InvalidTransition, OutOfGrant,
                     RunAttestError, UndeclaredTool, ValidationError)
from .grant import BudgetGovernor, CapabilityGrant
from .harness import Harness
from .session import Session
from .trace import Trace
from .verifier import Verifier

__version__ = "0.1.0"
SPEC_VERSION = "0.1"

__all__ = [
    "AgentDeclaration", "Session", "CapabilityGrant", "BudgetGovernor",
    "Trace", "Harness", "Verifier", "build_statement", "sign_envelope",
    "verify_envelope", "derive_verification", "PREDICATE_TYPE",
    "RunAttestError", "ValidationError", "DigestMismatch",
    "UndeclaredTool", "OutOfGrant", "ApprovalDenied", "BudgetExceeded",
    "ImmutableCriteria", "InvalidTransition",
]
