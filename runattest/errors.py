"""RunAttest error types.

Refusals are facts, not surprises: every refusal raised by the harness
is also recorded in the session trace before the exception propagates.
"""

from __future__ import annotations


class RunAttestError(Exception):
    """Base class for all RunAttest errors."""


class ValidationError(RunAttestError):
    """A document or argument failed validation."""


class DigestMismatch(RunAttestError):
    """A referenced document's digest does not match its content."""


class UndeclaredTool(RunAttestError):
    """Execution was attempted for a tool absent from the declaration."""


class OutOfGrant(RunAttestError):
    """Execution was attempted outside the session's current grant."""


class ApprovalDenied(RunAttestError):
    """An approver denied a gated action. The denial is recorded."""


class BudgetExceeded(RunAttestError):
    """A reservation or reconciliation would breach a hard budget cap."""


class ImmutableCriteria(RunAttestError):
    """Success criteria cannot change once a session exists."""


class InvalidTransition(RunAttestError):
    """A session state transition the state machine does not allow."""
