# RAP — the Run Attest Protocol

**Portable, verifiable records of governed agent work.**

RAP (the Run Attest Protocol) is a small set of JSON document formats
and message flows — plus this reference implementation — that let any
agent harness (the platform layer that runs autonomous agents)
produce records a third party can actually check: what the agent was
declared to be, what it was allowed to do, what it did and spent, and
what was *verified* about the result.

This repository contains the draft specification
(**RAP (Run Attest Protocol) — Draft Specification v0.1**,
[SPEC.md](SPEC.md)), a design and architecture document
([DESIGN.md](DESIGN.md)), a Python reference implementation of all
five parts, a runnable demo, three standalone sample applications
([examples/](examples/)), and the conformance suite that defines what
"RAP-conformant" means. (The project, package, and repository name
remain RunAttest / `runattest`; RAP is how the protocol is
introduced.)

> Status: **draft v0.1**. This is a proposal under active development,
> not an adopted standard. Nothing here is final.

## The problem: completed is not verified

Agent platforms record that a run *completed*. They cannot state, in
any portable form, what was *checked* about the result. In the seed
project behind this protocol, a published recovery experiment
completed 4 of 4 tasks but verified only 2 of 4 — and there was no
standard way to even say that across systems. "Completed 4/4,
verified 2/4" is the sentence RAP exists to make exchangeable:
a signed attestation binds the run's declaration, its pre-declared
success criteria, and its trace, and states per criterion what was
checked, by what method, citing what evidence, and what passed —
with the verdict *derived* from the checks, never asserted.

RAP does not standardise how agents reason, plan, or talk to
tools (that is MCP's and A2A's layer). Behaviour is non-deterministic;
records can be exact. RAP standardises the records.

## The five parts

| Part | What it fixes |
|---|---|
| 1. Agent Declaration | Role, tools (with side-effect classes), model policy, memory scope, budget defaults, approval-gated actions — versioned and digest-referenced. A harness MUST NOT execute an undeclared tool. |
| 2. Session Contract | One bounded run. Success criteria are declared **before** execution and immutable; terminal states are **derived** from step outcomes, never asserted by the agent. |
| 3. Capability & Approval Protocol | Scoped grants, hard budgets enforced by **reserve-before-execute** (the only semantics that survive parallel steps), approvals and revocation as first-class recorded messages. |
| 4. Trace & Cost Schema | An append-only, hash-chained event record; per-event cost that reconciles to the session total from the trace alone. |
| 5. Verification Attestation | An in-toto Statement in a DSSE envelope: checks against the pre-declared criteria with evidence references, and a derived verdict on a separate axis from completion. |

## Install

The implementation uses only the Python 3 standard library
(Python ≥ 3.9). There is nothing to compile and no dependency to
install:

```bash
git clone https://github.com/ranadhir19/runattest.git
cd runattest
python3 -c "import runattest; print(runattest.__version__)"
```

Optionally, `pip install .` installs the `runattest` package from the
local tree.

## Usage

Run the demo — the spec's worked example, executed end to end
(a four-step run that completes 4/4 and verifies 2/4, emitting a real
signed attestation):

```bash
python3 demo/demo_run.py                 # prints the run + envelope
python3 demo/demo_run.py --out att.json  # also writes the envelope
```

Run the sample applications — three standalone host applications
with generic use cases, each integrating RAP end to end
(declaration → session → grant/approvals → hash-chained trace →
signed attestation → independent consumer verification), as
described in [DESIGN.md](DESIGN.md) §11.2:

```bash
python3 examples/support_triage.py       # completes, verified 3/3
python3 examples/invoice_processing.py   # completes, verified 2/3 (one criterion fails its check)
python3 examples/code_review.py          # filing denied, completed_with_denials, verified 2/3
```

Run the conformance suite — the battery an independent implementation
runs to claim conformance (35 MUST cases + SHOULD cases, organised by
spec part):

```bash
python3 conformance/run_conformance.py
```

Run the unit tests and the full validation harness:

```bash
python3 -m unittest discover -s tests
python3 validate.py
```

Minimal library example:

```python
from runattest import Harness, Verifier, verify_envelope

harness = Harness(approver=lambda req: {"decision": "approved",
                                        "decided_by": "you"})
decl = harness.register_declaration({...})   # Part 1 document
session = harness.create_session(decl, {...})  # task + criteria
harness.set_plan(session, [{"id": "s1", "tool": "read"}])
harness.issue_grant(session, {...})          # Part 3 grant
harness.run_step(session, "s1", "read", lambda: {"result_digest": "..."})
harness.end_session(session)                 # derived terminal state

verifier = Verifier("verifier://you", key, "key-1")
envelope = verifier.attest(session, decl, harness.trace_of(session),
                            checks=[...])    # Part 5, signed
result = verify_envelope(envelope, key=key, session=session,
                         trace=harness.trace_of(session))
assert result["valid"]
```

## Known gaps in v0.1 (stated, not hidden)

- **Signing is a demo profile.** Attestations are signed with
  HMAC-SHA256 over the DSSE pre-auth encoding, because the standard
  library has no asymmetric signer. The envelope mechanics are real;
  production use needs an asymmetric signer (the spec anticipates a
  Sigstore-style keyless profile). Do not protect anything real with
  the demo key.
- **Canonicalisation is a JCS-aligned subset.** Digests use a
  deterministic canonical JSON form aligned with RFC 8785 for the
  value shapes RAP documents use; the full JCS number
  serialisation algorithm for exotic floats is not implemented.
- **No transport bindings.** Per the spec, v0.1 defines documents and
  message semantics, not a wire protocol.
- **No OpenTelemetry export yet.** Traces are designed to export to
  `gen_ai.*` spans; the exporter is not in this release.
- **The conformance battery is Python.** It drives implementations
  through this package's public API. A language-neutral
  golden-document corpus is future work.
- **Wall-clock budgets** are enforced in-process (monotonic clock);
  distributed enforcement is a harness's own concern in v0.1.

## Repository layout

```
SPEC.md            the draft specification (v0.1)
DESIGN.md          the design & architecture document (companion to SPEC.md)
runattest/         the reference implementation (Parts 1-5 + harness)
demo/              the worked example, runnable
examples/          three standalone sample applications (support
                   triage, invoice processing, code review)
conformance/       the conformance battery (the standard's teeth)
tests/             unit tests
validate.py        the repo validation harness (tests + conformance
                   + demo + licence/dependency + secrets + integrity
                   scans + docs checks)
NAME_CHECK.md      the name collision-check record
COMPLIANCE.md      the IP/legal compliance record
THIRD_PARTY_NOTICES.md
```

## License

MIT — see [LICENSE](LICENSE).
