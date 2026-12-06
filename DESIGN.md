# RAP (Run Attest Protocol) — Design and Architecture

| | |
|---|---|
| **Status** | Companion to the draft specification v0.1. Descriptive, not normative: where this document and [SPEC.md](SPEC.md) disagree, SPEC.md governs. |
| **Date** | 2026-12-06 |
| **Scope** | System context, component architecture, the full data model of the five kernel parts, message and event flows, signing profiles, the conformance model, versioning, security considerations, and the integration architecture for host applications. |

## 1. Purpose and reading guide

RAP (the Run Attest Protocol) standardises the *records* of a governed
agent run: what the agent was declared to be, what it was allowed to do,
what it did and spent, and what was *verified* about the result. The
specification (SPEC.md) states the normative requirements — document
shapes, lifecycles, conformance rules. This document explains the
design those requirements produce: the components a conforming system
is built from, how they interact, the complete data model with field
semantics, and how a host application integrates RAP in practice.

Readers implementing a harness start at §4–§6; readers implementing a
verifier or a consumer start at §5.6, §6.5–§6.6, and §7; readers
integrating RAP into an existing product start at §11, which is
illustrated end to end by the three standalone sample applications in
[`examples/`](examples/).

## 2. Design goals and non-goals

**Goals.**

1. **Records, not behaviour.** Agent behaviour is non-deterministic;
   records can be exact. RAP standardises declarations, sessions,
   grants, traces, and attestations — never reasoning, planning, or
   tool protocols (SPEC §1.1, difficulty 1).
2. **Completed ≠ verified, as data.** The verification verdict is a
   first-class, signed, portable fact, *derived* from checks against
   criteria declared before execution — never asserted by the agent
   and never free-text (Part 5).
3. **Control as a protocol.** Authority is expressed per task, in
   machine-readable form, before the run: scoped grants, hard budgets
   with reserve-before-execute semantics, approvals and revocations as
   recorded messages (Parts 1 and 3).
4. **A tiny, versioned kernel.** Five parts, nothing more; growth
   happens through namespaced extensions, never by enlarging the
   kernel (SPEC §10).
5. **Composition over invention.** RAP reuses the in-toto Statement +
   DSSE envelope for attestations, RFC 8785 canonicalisation for
   digests, and is designed to export traces to OpenTelemetry
   `gen_ai.*` spans. It composes with MCP (tool connection) and A2A
   (agent-to-agent delegation) and replaces neither.

**Non-goals (v0.1).** Transport bindings; tool connection; agent-to-
agent negotiation; memory formats; verifier accreditation and trust
registries; billing and settlement; step-level provenance receipts;
conversation records (SPEC §12).

## 3. System context

### 3.1 Actors and roles

| Actor | Role in RAP | Produces | Consumes |
|---|---|---|---|
| **Principal** | The human or organisation on whose behalf an agent runs. Commissions work; holds approval authority. | Tasks; approval decisions | Attestations |
| **Declaration issuer** | Authors and publishes agent declarations. In a product this is the configuration function: whoever defines the agent defines it as a Part 1 document. | Part 1 declarations | — |
| **Harness / runtime** | The platform that runs agents under governance: validates declarations, creates sessions, issues grants, enforces budgets and approvals, executes steps, records the trace. | Parts 1–4 artefacts (sessions, grants, traces) | Declarations, tasks, approval decisions |
| **Agent** | A declared configuration (role, tools, model policy) performing a task. The agent is *subject* of the records, never their author: it cannot assert terminal states or verdicts. | Step results (via the harness) | Grants, plan |
| **Approver** | A person or policy process that decides approval requests for gated actions. May be the principal or a delegate. | `approval.decision` messages | `approval.request` messages |
| **Verifier** | Any process or person that checks a session's results against its pre-declared criteria and signs the outcome. May be the harness itself (self-attestation, always labelled), an independent service, or a human reviewer. | Part 5 attestations | Sessions, traces, artefacts |
| **Relying party (consumer)** | Anyone who validates RAP artefacts to decide whether to trust a run's output: an auditor, a buyer, a regulator's examiner, another system. | Trust decisions | Declarations, traces, attestations |

### 3.2 Context diagram

```
                    ┌────────────────────┐
        declares    │  Declaration       │
   Principal ──────►│  issuer            │── publishes ──┐
        │           └────────────────────┘               ▼
        │ task                              ┌──────────────────────┐
        └──────────────►                    │  Harness / runtime   │
        │                                   │  session · grant ·   │
        │ approval.request / decision ◄────►│  budget · trace      │
        │                                   └─────────┬────────────┘
        │                                             │ session + trace
        │                                             ▼
        │                                   ┌──────────────────────┐
        │            attestation (DSSE)     │  Verifier            │
        └───────────────◄───────────────────│  checks → verdict    │
                                            └─────────┬────────────┘
                                                      │ attestation
                                                      ▼
                                            ┌──────────────────────┐
                                            │  Relying party       │
                                            │  validates & decides │
                                            └──────────────────────┘
```

### 3.3 Trust boundaries

- The **harness** is trusted to record faithfully; the hash-chained
  trace makes its record tamper-*evident*, and the attestation binds
  the trace head so post-hoc edits are detectable by any consumer.
- The **agent** is inside the boundary of what is governed, never a
  trusted author: terminal states and verdicts are derived by the
  harness and verifier respectively.
- The **verifier** is trusted exactly as far as its declared identity
  and type let a relying party price it (§5.6, §10). RAP makes claims
  precise; trust policy belongs to relying parties.
- **Approval decisions** cross a security boundary: they must be
  authenticated to the decider and must not be forgeable by the agent
  under approval (SPEC §13).

## 4. Component architecture

A conforming system decomposes into seven components. A single product
may implement all of them; the conformance profiles (§8) let a system
implement only the ones its role needs.

| Component | Responsibility | Kernel parts |
|---|---|---|
| **Declaration registry** | Stores declarations content-addressed by digest; enforces the `draft → published → deprecated` lifecycle; published declarations are immutable. | Part 1 |
| **Session manager** | Owns the session state machine; validates the declaration reference (id + version + digest) and the presence of success criteria at creation; derives terminal states from step outcomes. | Part 2 |
| **Grant service** | Issues, scopes, and revokes capability grants bound to a session; answers authorisation queries (`allows(resource, action)`), including approval-gating. | Part 3 |
| **Budget governor** | Enforces hard budgets with reserve-before-execute semantics; thread-safe so parallel steps cannot jointly overshoot; reconciles estimates against actuals. | Part 3 |
| **Approval channel** | Carries `approval.request` / `approval.decision` messages between session and approver; records both in the trace; a denial is a terminal fact for the action and blocks its dependents. | Part 3 |
| **Trace store** | Append-only, hash-chained event log per session; the evidence base for verification and audit; cost reconciles from the trace alone. | Part 4 |
| **Verifier service** | Runs checks against the session's pre-declared criteria, assembles evidence references, derives the verdict, signs the attestation (DSSE). | Part 5 |
| **Consumer verifier** | A library (not a service): validates envelopes, signatures, digests, chains, and verdict derivations for relying parties. | Part 5 (consumption) |

### 4.1 Component interactions

```
Declaration registry ──digest-checked reference──► Session manager
Session manager ──plan digest──► Trace store
Grant service ──grant──► Session manager ──reserve/consume──► Budget governor
Session manager ──approval.request──► Approval channel ──decision──► Session manager
Trace store ──events + head hash──► Verifier service ──DSSE envelope──► Consumer verifier
```

Every interaction that changes what a run was allowed to do, did, or
was found to be is itself a trace event (§6), so the component history
is reconstructible from the trace alone.

### 4.2 Deployment shapes

- **Embedded library** (the reference implementation's shape): all
  components in-process with the host application. Appropriate for a
  single-product harness; the records produced are identical in form
  to any other shape.
- **Platform-integrated**: the components sit inside an agent platform;
  the declaration issuer is the platform's configuration surface, the
  trace store is fed by the platform's normalised record stream, and
  the verifier service is the platform's evaluation function. (The
  strategy document analyses this shape for a commercial platform;
  the protocol design is indifferent to it.)
- **Split verifier**: harness and verifier are different systems,
  possibly different organisations. The session document, the trace,
  and artefact digests are the entire interface — this is the shape
  the H×V collapse (one harness implementation × any verifier) exists
  to enable.

## 5. The data model

### 5.1 Common rules (all documents)

- Every RAP document is a JSON object carrying `runattest_version`
  (string; `"0.1"` in this version), `kind`, and `id`.
- **Identifiers** are URNs of the form `urn:runattest:<family>:<local>`
  (families in v0.1: `agent`, `session`, `grant`, `event`). Local parts
  are opaque; systems SHOULD use collision-resistant values (the
  reference implementation uses sequential demo ids only inside its
  own fixtures).
- **Digests** are `sha256:<hex>` over the canonical form of the
  referenced document with its own digest field omitted (§5.7).
- **Timestamps** are RFC 3339 UTC. **Durations** are integer
  milliseconds (budget documents express wall-clock limits in seconds,
  as shown in §5.4). **Money** is always an object
  `{ "amount": <number>, "currency": "<ISO 4217>" }` — never a bare
  float.
- Consumers MUST ignore fields they do not recognise; extensions are
  namespaced (§9).

### 5.2 Part 1 — Agent Declaration

The contract everything else enforces. Fixed before any run; published
declarations are immutable; any change is a new `version`.

| Field | Type | Req. | Semantics |
|---|---|---|---|
| `runattest_version` | string | ✓ | `"0.1"` |
| `kind` | string | ✓ | `"AgentDeclaration"` |
| `id` | string (URN) | ✓ | Stable agent identity across versions |
| `version` | string (semver) | ✓ | Version of this declaration |
| `name` | string | ✓ | Short agent name |
| `role` | string | ✓ | What the agent is for, in one statement |
| `instructions_ref` | `{uri, digest}` | — | Pointer to the full instruction artefact, by digest |
| `skills` | string[] | — | Named capability bundles the agent claims |
| `tools` | object[] | ✓ | At least one tool (below) |
| `tools[].name` | string | ✓ | Unique within the declaration |
| `tools[].side_effects` | enum | ✓ | `none \| compute \| workspace \| external` |
| `tools[].approval` | enum | — | `required \| not_required`; external-effect tools SHOULD be `required` unless a grant waives the gate for a bounded scope |
| `model_policy` | object | — | `{class, providers[], pin}` — the class of model the agent may run on |
| `memory_scope` | object[] | — | `{store, access}` with `access ∈ read \| read-write \| none` |
| `budget_defaults` | object | — | Default budget (§5.4 shape); a grant MUST supply a budget if the declaration omits one |
| `approval_gated` | string[] | — | Tool names gated in addition to per-tool `approval` flags; every name must be a declared tool |

**Derived values.** `digest` — the declaration's digest (§5.7);
`reference` = `{id, version, digest}` — the triple a session carries.
**Conformance hooks.** A harness MUST NOT execute a tool absent from
the declaration, and MUST reject a session whose declaration digest
does not match the referenced declaration.

### 5.3 Part 2 — Session Contract

One bounded run: one declaration, one task, one plan, one terminal
state — derived, never asserted.

| Field | Type | Req. | Semantics |
|---|---|---|---|
| `runattest_version` | string | ✓ | `"0.1"` |
| `kind` | string | ✓ | `"Session"` |
| `id` | string (URN) | ✓ | Session identity |
| `declaration` | `{id, version, digest}` | ✓ | Digest-checked reference to Part 1 |
| `task.goal` | string | ✓ | The work, in one statement |
| `task.inputs` | object[] | — | `{name, uri, digest}` — inputs bound by digest |
| `task.success_criteria` | object[] | ✓ | At least one criterion (below); **immutable** once the session exists |
| `criteria[].id` | string | ✓ | Unique within the session (`sc-1`, …) |
| `criteria[].statement` | string | ✓ | What success means, stated before execution |
| `criteria[].check` | `{method, ref}` | ✓ | `method` from the check-method registry (Appendix B); `ref` points at the checker |
| `plan` | `{digest, steps, mode}` | — | Set when planned; `digest` is the plan digest (§5.7); `mode ∈ static \| dynamic` |
| `sandbox` | object | — | `{profile, network, egress_allow[]}` — the execution confinement the run claims |
| `state` | enum | ✓ | State machine below |
| `critical_extensions` | string[] | — | Extensions that change the meaning of existing fields (§9) |

**State machine.**

```
created → planned → running ⇄ awaiting_approval
running → completed | completed_partial | completed_with_denials
        | failed | budget_exceeded | denied | cancelled
```

**Terminal-state derivation** (from step outcomes, in precedence
order): `cancelled` if cancelled; else `budget_exceeded` if the budget
flag is set; else `completed` if every step completed; else `denied`
if denials occurred and nothing completed or failed; else
`completed_with_denials` if denials occurred and some steps completed;
else `completed_partial` if some steps completed; else `failed`.
**Plan steps** carry `{id, tool, depends_on[]}` and a live outcome
record `{status ∈ pending \| running \| completed \| failed \| blocked,
block_reason, attempts}`; a step blocked by a denial blocks its pending
dependents with `block_reason: dependency`.

### 5.4 Part 3 — Capability Grant

| Field | Type | Req. | Semantics |
|---|---|---|---|
| `runattest_version` | string | ✓ | `"0.1"` |
| `kind` | string | ✓ | `"CapabilityGrant"` |
| `id` | string (URN) | ✓ | Grant identity |
| `session_id` | string (URN) | ✓ | The one session this grant binds to |
| `issued_by` | string | ✓ | Issuer identity |
| `capabilities` | object[] | ✓ | At least one capability (below) |
| `capabilities[].resource` | string | ✓ | e.g. `tool:<name>`, `network:egress` |
| `capabilities[].actions` | string[] | ✓ | e.g. `["call"]`, `["connect"]` |
| `capabilities[].constraints` | object | — | Scope limiters: `paths[]`, `hosts[]`, `approval: "required"`, … |
| `budget` | object | — | `{max_cost (money), max_tokens, max_steps, max_wall_clock_seconds}` — hard caps |
| `expires_at` | RFC 3339 | — | Grants SHOULD expire |
| `revocable` | boolean | — | Whether mid-run revocation is permitted |

**Live state** (not part of the signed document): the set of revoked
resources, or full revocation. Revocation takes effect before the next
step starts. **Budget governor state**: per-reservation
`{estimate_cost, estimate_tokens, actual_cost, actual_tokens, status ∈
open \| consumed \| released}` plus consumed/reserved totals — the
reservation is created *before* a step executes and reconciled after,
which is the only semantics under which parallel steps cannot jointly
overshoot a hard cap.

### 5.5 Part 4 — Trace Event

| Field | Type | Req. | Semantics |
|---|---|---|---|
| `runattest_version` | string | ✓ | `"0.1"` |
| `kind` | string | ✓ | `"TraceEvent"` |
| `event_id` | string (URN) | ✓ | Event identity |
| `session_id` | string (URN) | ✓ | Owning session |
| `seq` | integer | ✓ | Strictly increasing per session, from 1; a gap is evidence of loss |
| `ts` | RFC 3339 | ✓ | Event time (harness clock) |
| `type` | enum | ✓ | Event-type registry (Appendix A) |
| `actor` | object | ✓ | `{agent, step}` / `{harness}` / `{approver}` — who caused the event |
| `prev_event_hash` | digest | ✓ | Previous event's hash; the genesis value is `sha256:00…0` |
| `event_hash` | digest | ✓ | Digest of the event with `event_hash` omitted |
| `payload` | object | ✓ | Type-specific content (below) |
| `cost` | object | — | `{provider, model, input_tokens, output_tokens, amount, currency}` on metered events |

**Chain rule.** `event_hash` chains through `prev_event_hash`:
deleting, editing, or reordering any event breaks every later hash.
Consumers MUST reject a trace whose chain does not verify, and MUST be
able to reconcile the session's total cost from the trace alone (sum
of event costs per currency). **Payload conventions:** step events
carry `{tool, status, attempts, result_digest}`; budget events carry
the reservation id with estimate and actual side by side (the
estimate/actual gap is itself audit data); approval events carry the
request context and the decision with `decided_by` and timestamp;
artefacts are referenced by digest, never embedded — traces are
evidence, not a data lake.

### 5.6 Part 5 — Verification Attestation

An in-toto Statement carried in a DSSE envelope. Predicate type:
`https://runattest.dev/attestation/v1` (draft identifier URI).

**Statement.**

| Field | Type | Semantics |
|---|---|---|
| `_type` | string | `"https://in-toto.io/Statement/v1"` |
| `subject` | object[] | `{name, digest{sha256}}` — the session (digest of the session document) plus any output artefacts, by digest |
| `predicateType` | string | The RAP predicate type URI |
| `predicate` | object | Below |

**Predicate.**

| Field | Type | Semantics |
|---|---|---|
| `runattest_version` | string | `"0.1"` |
| `session_id` | URN | The attested session |
| `declaration_digest` | digest | Binds the exact declaration version the run executed under |
| `trace_head_hash` | digest | The trace head at issuance (§6.5 for the trailing-event rule) |
| `verifier` | `{id, type, version?}` | `type ∈ automated \| human \| hybrid`; self-attestation is permitted and labelled here |
| `criteria_digest` | digest | Digest of the session's success-criteria array; a mismatch with the session invalidates the attestation |
| `checks` | object[] | One or more checks per criterion (below) |
| `summary` | object | Counts plus the two verdict axes (below) |
| `issued_at` | RFC 3339 | Issuance time |

**Check.** `{criterion_id, method, result, evidence[], detail?}` —
`method` from Appendix B; `result ∈ pass \| fail \| not_checked`
(`not_checked` is a first-class honest outcome); `evidence` has at
least one entry: `{type: "trace-range", from_seq, to_seq}`,
`{type: "artifact", digest}`, or `{type: "external-ref", uri}`. A
verifier MUST NOT mark a check `pass` on the agent's own claim alone.

**Summary.** `{steps_completed, steps_total, criteria_checked,
criteria_passed, completion, verification}` — `completion` is the
session's derived terminal state; `verification` is derived from the
checks by the normative truth table (Appendix C). The two axes are
independent by design: `completed` says nothing about `verified`.

**Envelope (DSSE).** `{payloadType: "application/vnd.in-toto+json",
payload: base64(canonical statement bytes), signatures: [{keyid, sig,
profile}]}`. The signature covers the DSSE pre-auth encoding (PAE) of
the payload (§7).

### 5.7 Canonicalisation and digests

All digests are `sha256:<hex>` over the **canonical form** of the
value: deterministic JSON with sorted object keys, arrays in order,
UTF-8 strings, compact separators. The canonical form targets
RFC 8785 (JCS); the v0.1 reference implementation covers the value
shapes RAP documents use (objects, arrays, strings, integers,
short-decimal numbers) and does **not** implement the full JCS number
serialisation for exotic floats — a recorded gap, closed in the
strategy's Phase 2 before second implementations are recruited,
because digest disagreement is the first way cross-implementation
conformance fails. A document's own digest is always computed with
the digest field omitted; the plan digest and criteria digest are
digests of the plan document `{steps, mode}` and the criteria array
respectively.

## 6. Message and event flows

### 6.1 Session lifecycle (main flow)

```
Principal        Harness                Registry/Grant svc     Agent steps
   │ task+decl ref  │                          │                    │
   │───────────────►│ validate decl digest     │                    │
   │                │◄───────── declaration ───│                    │
   │                │ create session (criteria required, immutable)│
   │                │── trace: session.started                     │
   │                │ compile plan ── trace: plan.compiled         │
   │                │ issue grant ── trace: capability.granted     │
   │                │                          │         execute    │
   │                │◄─────────────────────────────────────────────│
   │                │        (per step: §6.2–§6.4)                 │
   │                │ derive terminal state                        │
   │                │── trace: session.ended (state + totals)      │
```

Sequence: (1) the principal submits a task with a declaration
reference; (2) the harness validates the digest against the registry
and requires ≥ 1 success criterion; (3) the plan is compiled and its
digest recorded **before** the first step executes — plans are data:
inspectable and priceable before a single model call; (4) a grant is
issued and recorded; (5) steps execute under §6.2; (6) the harness
derives the terminal state and closes the trace with `session.ended`.

### 6.2 Step execution

For each planned step, in order: (1) **declaration check** — an
undeclared tool is refused (`step.blocked`, reason `undeclared_tool`)
and the refusal is raised; (2) **grant check** — an out-of-grant
action is refused and traced the same way; (3) **approval gate** — if
the tool is gated, §6.3 runs first; (4) **reservation** — the governor
reserves estimated cost/tokens (`budget.reserved`); a refusal here
blocks the step and flags the session budget-exceeded; (5) **execute**
— `step.started`, `tool.called` per attempt, `model.called` with cost
when metered, retries recorded as `recovery.retried`; (6)
**reconcile** — the reservation is consumed with actuals
(`budget.consumed`); if actuals breach a cap the session is flagged
`budget_exceeded`; (7) `step.completed` with the result digest — or,
after the final failed attempt, the reservation is released and
`step.failed` recorded with the error.

### 6.3 Approval flow

A gated action suspends the session (`awaiting_approval`) and emits
`approval.requested` with `{action, resource, step, session_id}`. The
approver returns `approval.decision ∈ approved \| denied \|
approved_with_changes` with `decided_by` and optional rationale; both
messages are trace events (`approval.requested`, `approval.decided`).
With no approver configured, gated actions **deny by default**. A
denial blocks the step (reason `denial`) and every pending dependent
(reason `dependency`); it is a recorded terminal fact for that action,
never an exception swallowed by the runtime.

### 6.4 Revocation flow

`capability.revoke` (principal/harness → session) withdraws named
resources or the whole grant, effective before the next step starts,
and is recorded as `capability.revoked`. Subsequent attempts on a
revoked resource fail the grant check in §6.2 exactly like
never-granted ones.

### 6.5 Attestation issuance

After the session closes: (1) the verifier assembles checks against
the criteria **as declared** — the criteria digest is recomputed from
the session, so criteria rewritten after the run cannot be attested;
(2) each check cites evidence (trace ranges by `seq`, artefact
digests, external references); (3) the summary is computed — counts
from the session, `verification` derived by the truth table; (4) the
statement is wrapped in a DSSE envelope and signed (§7); (5) the
harness records `verification.attested` in the trace with the
envelope's digest. **Trailing-event rule:** that announcement event
cannot be inside the chain its own attestation binds (its
`prev_event_hash` *is* the issuance head), so a consumer unwraps a
trailing `verification.attested` event that names the envelope before
comparing head hashes (§6.6). A future spec revision should settle
this in normative text; v0.1 records the interpretation here and in
the reference implementation.

### 6.6 Consumer verification

A relying party MUST verify all four: **(a)** the DSSE signature
against the verifier's key; **(b)** the `criteria_digest` against the
presented session; **(c)** the `trace_head_hash` against the presented
trace (with the §6.5 unwrap), plus full chain verification;
**(d)** the verdict derivation — recompute `verification` from the
checks and compare with the claimed summary. Failure of any one
invalidates the attestation. A check that was not performed is
reported as *not performed*, never as passed.

## 7. Signing profiles

An attestation's signature entry carries `{keyid, sig, profile}`; the
profile names the signature scheme so consumers never guess.

| Profile | Status | Mechanics |
|---|---|---|
| `hmac-sha256-demo` | **Current (v0.1 reference)** | HMAC-SHA256 over the DSSE pre-auth encoding: `DSSEv1 <len(payloadType)> <payloadType> <len(payload)> <payload>`. Symmetric and labelled a demo: it proves the envelope mechanics with the Python standard library only (which has no asymmetric signer). **Never protect anything real with a demo key.** |
| Ed25519 (name reserved) | Planned (strategy Phase 1–2) | Asymmetric signatures over the same PAE; public keys distributed by the verifier out of band in v0.x. |
| Sigstore keyless (name reserved) | Planned (strategy Phase 2) | Fulcio-issued identity-bound certificates with a Rekor transparency entry, anchoring attestations in the same public log the supply-chain ecosystem already watches. |

Rules for all profiles: the profile is recorded in the envelope, never
implied; a demo profile is never silently upgraded — a deployment
changes profiles by issuing new attestations under the new profile;
key distribution and trust registries are out of scope for v0.1, so a
consumer's key source is its own trust policy.

## 8. Conformance model

Passing the suite — not self-declaration — is what "RAP-conformant"
means. Three profiles (SPEC §11):

| Profile | Must implement |
|---|---|
| **Harness Core** | Parts 1–4: declarations, the session state machine, grants/budgets/approvals, the hash-chained trace with cost. |
| **Verifier** | Part 5: criteria-digest binding, evidence-bearing checks, derived verdicts, DSSE signing. |
| **Consumer** | Validation of any part it reads: digests, chain integrity, signature and verdict verification. |

The v0.1 battery (in [`conformance/`](conformance/)) drives an
implementation through its public API across 36 cases — 35 MUST and 1
SHOULD — organised by part: schema and digest stability, undeclared-
tool refusal; state-machine legality, criteria immutability,
terminal-state derivation; out-of-grant refusal, the **parallel budget
invariant** (concurrent reservations cannot jointly overshoot a hard
cap), revocation timing, denial propagation; chain verification,
sequence-gap detection, cost reconciliation, tamper tests (edit,
delete, or reorder any event → the consumer MUST reject); signature
verification, criteria-digest mismatch rejection, the verdict
truth-table as fixtures, `not_checked` honesty fixtures, labelled
self-attestation; and the spec §9 worked example as a golden
end-to-end run. Current result for the reference implementation:
**35/35 MUST and 1/1 SHOULD pass.**

Known limitation, stated in the open: the battery is Python and
drives this package's API. The strategy's Phase 2 converts it into a
**language-neutral golden corpus** (input documents + expected
verdicts) so any language can implement a thin runner — that corpus,
not this battery, is the long-term teeth of the standard.

## 9. Versioning and extensions

- The specification is semantically versioned; every document carries
  `runattest_version`. Within `0.x`, breaking changes MAY occur but
  MUST be recorded in a changelog; from `1.0`, breaking changes
  require a new major version and a migration note. Spec 1.0 freezes
  only after a second implementation passes the conformance suite.
- **Extensions.** New fields MUST be namespaced (`x_<org>_<field>` in
  documents; new event types as `<org>.<event>`; new check methods
  and predicate types by URI). Consumers MUST ignore unknown
  namespaced fields and MUST NOT reject a document solely for
  carrying them.
- **Critical extensions.** An extension that changes the meaning of
  existing fields MUST be listed in the document's
  `critical_extensions`; a consumer that does not understand a listed
  critical extension MUST reject the document.
- **Negotiation.** `session.create` SHOULD carry
  `supported_versions` and `extensions` so harness and tooling agree
  on the dialect before work starts — the LSP/MCP capability-
  negotiation lesson: protocols evolve without flag days when peers
  announce capabilities and use only the intersection.

## 10. Security considerations

| Threat | Design response | Residual risk |
|---|---|---|
| Trace edited or truncated after the run | Hash chain (§5.5); the attestation binds the head hash; sequence gaps are treated as evidence of loss | A harness that rewrites the *whole* chain before any attestation is issued is undetectable from the trace alone — anchor heads externally (attestation, transparency log) for high-stakes runs |
| Criteria rewritten after the run to make checks pass | Criteria are immutable in the session; the attestation binds `criteria_digest`; consumers recompute it | None at the format level |
| Agent asserts its own success | Terminal states and verdicts are *derived* by harness/verifier; the agent authors neither | A harness and verifier colluding can still lie — the format makes the lie precise and attributable, which is the most a format can do |
| Forged approval | Decisions must be authenticated to the decider and recorded with identity + timestamp; deny-by-default with no approver | Authentication mechanism is deployment-specific in v0.1 |
| Parallel steps overspend a hard cap | Reserve-before-execute with a locked governor (§5.4); over-cap reconciliation flags `budget_exceeded` | Estimates can under-price a step; the cap binds on reconciliation, and the overshoot is recorded |
| Grant misuse (bearer instrument) | Grants are bound to one session and agent instance, scoped least-privilege, expiring, revocable mid-run | A compromised harness process holds its sessions' grants |
| Self-attestation gaming | Verifier identity and type are mandatory and always labelled; evidence citations are required per check; verdicts are derived, not asserted | Relying parties must still price verifier trust — deliberately their policy, not the format's |
| Evidence disclosure | Artefacts and sensitive content are referenced by digest, not embedded; verification does not require disclosure | Trace payloads can still leak operational detail; deployments should treat traces as sensitive records |

A signature proves *who said it*, not that it is true; §5.6's declared
verifier identity and evidence rules exist so relying parties can
price that distinction.

## 11. Integration architecture

### 11.1 The integration contract

Integrating RAP into a host application is a mapping exercise: the
host already has agents, tools, budgets, and some notion of checking
work. RAP asks the host to externalise those as the five parts.

**The host provides:**

1. **Declarations** — one Part 1 document per agent configuration,
   published (immutable) before runs reference it.
2. **Tool execution** — the actual work behind each step; the harness
   calls it only after the declaration, grant, approval, and budget
   gates pass, and receives back a result digest plus metered cost.
3. **An approver** — a callable or endpoint that answers approval
   requests with a decision and a decider identity.
4. **Cost reporting** — per-call cost (provider, model, tokens,
   amount) so the trace reconciles.
5. **Checkers** — for each success criterion, a check (Appendix B
   methods) the verifier can run against evidence.

**RAP provides:** the document formats and validation; the session
state machine with derived terminal states; grant scoping and the
budget governor; the approval message flow; the hash-chained trace;
attestation assembly, verdict derivation, and signing; and the
consumer verifier a relying party uses.

**Integration steps:** (1) declare the agent; (2) open a session with
criteria stated *before* execution; (3) record the plan and its
digest; (4) issue the grant (least-privilege, expiring); (5) execute
steps through the harness so every gate and refusal is recorded;
(6) close the session — the terminal state is derived; (7) verify and
attest; (8) hand the envelope to relying parties, who verify it
independently (§6.6). An integration MUST NOT: let the agent assert
terminal states or verdicts; write criteria after execution; mark a
check `pass` on the agent's claim alone; or collapse `completed` and
`verified` in any presentation.

### 11.2 The sample applications

The integration architecture is illustrated **only** by three
standalone sample applications in [`examples/`](examples/). Each is a
small, self-contained host application with a generic use case; each
integrates RAP end to end with the reference library; none integrates
with any other product. Their scope is deliberately limited to
demonstrating the integration.

#### Sample 1 — Customer-support triage (`examples/support_triage.py`)

A support agent classifies an incoming ticket, looks up the
customer's account, drafts a reply, and sends it.

| Host concept | RAP artefact |
|---|---|
| Agent configuration (queues, tools, send gate) | Part 1 declaration: `classify_ticket` (compute), `lookup_account` (none), `draft_reply` (workspace), `send_reply` (external, approval required) |
| One ticket handled | Part 2 session; criteria declared first: routing correctness, plan-tier citation, no unapproved send |
| Send permission | Part 3 grant + approval flow; the approval decision is in the trace |
| The run's record | Part 4 trace with per-step cost |
| The outcome | Part 5 attestation: `completion=completed`, `verification=verified`, criteria 3/3 |

Demonstrates: the everyday integration shape, and the truth table's
top row — every criterion checked, every check passed.

#### Sample 2 — Invoice processing (`examples/invoice_processing.py`)

An agent extracts fields from invoices, validates their totals, and
posts them to a ledger. One fixture invoice's stated total does not
equal the sum of its line items.

| Host concept | RAP artefact |
|---|---|
| Agent configuration | Part 1 declaration: `extract_fields` (compute), `validate_totals` (compute), `post_ledger` (external, approval required) |
| One batch processed | Part 2 session; criteria: totals arithmetic (replay), no unapproved posting, budget respected |
| Posting permission + spend cap | Part 3 grant with a hard budget; reserve-before-execute on every step |
| The finding | The validation step *completes* — finding the mismatch is its job; the **criterion** fails, with the recomputation as evidence |
| The outcome | Part 5 attestation: `completion=completed`, `verification=partially_verified`, criteria 2/3 |

Demonstrates: budgets doing real work in a money-adjacent flow, and
the completed/verified split — the run finished; one thing it claimed
did not check out.

#### Sample 3 — Code review (`examples/code_review.py`)

An agent reads a change, analyses it, and files its findings as a
review. In the sample's run the approver **denies** the filing.

| Host concept | RAP artefact |
|---|---|
| Agent configuration | Part 1 declaration: `read_diff` (none), `analyse_change` (compute), `post_review` (external, approval required) |
| One change reviewed | Part 2 session; criteria: findings cite file+line, CI result recorded, no unapproved posting |
| The denial | Part 3 approval flow: `approval.decided (denied)` → step blocked (reason `denial`); derived terminal state `completed_with_denials` |
| The honest gap | The CI criterion is `not_checked` — the external CI record is unavailable to the sample's verifier, and says so |
| The outcome | Part 5 attestation: `completion=completed_with_denials`, `verification=partially_verified`, criteria 2/3 |

Demonstrates: denial as a first-class recorded outcome (not an
error), and `not_checked` as an honest verdict component.

Each sample is runnable (`python3 examples/<name>.py`), prints its
attestation summary line, verifies its own envelope through the
consumer path (§6.6), and exits non-zero if any of that fails. The
samples' keys are labelled demo keys, like the main demo's.

## 12. The canonical worked example

SPEC §9 works one run end to end on paper — a four-step
research-and-write run ending **completed 4/4, verified 2/4** — and
[`demo/demo_run.py`](demo/demo_run.py) executes exactly that run
against the reference implementation, emitting the real signed
attestation. The worked example is the protocol's founding case (it
is the result that motivated RAP); the §11.2 samples are its runnable
companions for host-application integration.

## 13. Known gaps and where they close

| Gap (v0.1) | Where it closes |
|---|---|
| HMAC demo signing profile only | Ed25519 profile, then Sigstore keyless (§7) — strategy Phases 1–2 |
| JCS-aligned subset canonicalisation | Full RFC 8785 — strategy Phase 2, before second implementations |
| No transport bindings | Future profiles; documents and message semantics are the v0.1 layer |
| No OpenTelemetry exporter | Strategy Phase 2; the event model is designed for `gen_ai.*` export |
| Conformance battery is Python-only | Language-neutral golden corpus — strategy Phase 2 (§8) |
| Wall-clock budgets enforced in-process only | Distributed enforcement is a harness's own concern in v0.1 |
| §6.5 trailing-event interpretation is implementation-recorded, not yet normative | A future spec revision should settle it in SPEC §8 |

## Appendix A — Event-type registry (v0.1)

| Type | Emitted when |
|---|---|
| `session.started` / `session.ended` | Session enters `running` / reaches a terminal state |
| `plan.compiled` | A plan (or recovery replan) is hashed and adopted; carries the plan digest |
| `step.started` / `step.completed` / `step.failed` / `step.blocked` | Step lifecycle; `blocked` records why (dependency, denial, budget, undeclared tool, out-of-grant) |
| `tool.called` | A tool invocation begins; result digest in payload |
| `model.called` | A model invocation; provider, model, token counts, cost |
| `capability.granted` / `capability.revoked` | Grant lifecycle; carries the grant digest |
| `approval.requested` / `approval.decided` | The §6.3 approval flow, in-band |
| `budget.reserved` / `budget.consumed` | Reservation and reconciliation; estimate vs actual |
| `recovery.retried` / `recovery.replanned` | A retry or replan occurs, with reason and new plan digest |
| `verification.attested` | A Part 5 attestation is issued for the session; carries its digest |

## Appendix B — Check-method registry (v0.1)

| Method | Meaning |
|---|---|
| `test-suite` | A test suite was run against the result |
| `static-check` | A deterministic check over artefacts or the trace (policy, shape, presence) |
| `replay` | The computation was re-executed from cited inputs and compared |
| `model-judge` | A model evaluated the result against the criterion |
| `human-review` | A human inspected the result |
| `external-system` | An external system's record was consulted |

## Appendix C — Verdict derivation (normative truth table)

Per criterion: `passed` if it has ≥ 1 check and all pass; `failed` if
any check fails; otherwise `not_checked`. Then:

| Condition over all declared criteria | `verification` |
|---|---|
| Every criterion passed | `verified` |
| ≥ 1 passed, and ≥ 1 failed or not checked | `partially_verified` |
| 0 passed and ≥ 1 failed | `failed_verification` |
| No criterion checked | `unverified` |

`summary.completion` is the session's derived terminal state (§5.3).
Completion and verification are separate axes on purpose.

---
*End of design document. SPEC.md remains the normative text; the
reference implementation in this repository is the executable
companion to both.*
