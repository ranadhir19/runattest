# RunAttest Protocol — Draft Specification v0.1

| | |
|---|---|
| **Status** | DRAFT v0.1 — for review. Not published, not a standard. Nothing in this document is final. |
| **Date** | 2026-12-06 |
| **Editor** | Ranadhir Ghosh (draft) |
| **Seed implementation** | open-managed-agents ("fleetsteward") — https://github.com/ranadhir19/open-managed-agents |
| **Companion document** | STUDY.md / study HTML in the same directory (problem analysis, landscape, adoption strategy) |

## Abstract

RunAttest is a small set of JSON document formats and message flows that let any
agent harness (the platform layer that runs autonomous agents) produce
**portable, verifiable records of governed agent work**: what the agent was
declared to be, what it was allowed to do, what it actually did and spent, and —
the piece no current standard provides — **a signed attestation of what was
checked about the result, by what method, with what evidence, and what passed**.

RunAttest does not standardise how agents reason, plan, or talk to tools or to
each other. It standardises the *records* around a run, because agent behaviour
is non-deterministic but records can be exact.

## 1. Introduction

### 1.1 The problem

Four structural difficulties govern the design (see the companion study for the
full analysis):

1. **Non-determinism.** The same task run twice can take different paths.
   Behaviour cannot be specified; records can. → RunAttest standardises
   **traces**, not behaviour (Part 4).
2. **The verification gap.** Agents routinely *complete* work that was never
   *verified*. In the seed implementation's published recovery experiment, the
   system completed 4 of 4 tasks but verified only 2 of 4 — and today there is
   no standard way to even state that result across systems. → RunAttest's core
   is a **verification attestation** (Part 5).
3. **The autonomy–control tradeoff.** Control must be expressed per task, in
   machine-readable form, before the run starts. → **Declarations** (Part 1)
   and **capability grants with budgets and approvals** (Part 3).
4. **No settled standards.** The kernel must be tiny, versioned, and
   extensible, or it will not survive contact with the field. → Five parts,
   nothing more (§3, §9).

### 1.2 Relationship to existing standards

RunAttest **composes with** and does not replace:

| Standard | Its layer | RunAttest's relationship |
|---|---|---|
| MCP (Model Context Protocol) | Agent ↔ tools/data | A RunAttest trace records MCP calls; it does not define them. |
| A2A (Agent2Agent) | Agent ↔ agent | Delegation between agents is A2A's layer; a delegated run can still produce RunAttest records on each side. |
| OpenTelemetry GenAI conventions | Telemetry vocabulary | Trace events (§7) are designed to export losslessly to `gen_ai.*` spans for the fields OTel defines; RunAttest adds the governance events OTel does not (grants, reservations, approvals, verdicts). |
| in-toto / SLSA | Signed attestation formats for software artifacts | Part 5 is an in-toto *predicate*: RunAttest reuses the Statement + DSSE envelope unchanged and defines the predicate vocabulary for agent-run verification. |
| A2A Signed Agent Cards | Agent identity | Complementary: a card says who an agent claims to be; a RunAttest attestation says what a specific run provably did and had checked. |

### 1.3 Scope

In scope for v0.1: the five document/message families of §4–§8, their
lifecycles, and conformance requirements. Out of scope: see §11.

## 2. Conventions and terminology

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, and **MAY**
are to be interpreted as described in RFC 2119.

| Term | Meaning |
|---|---|
| **Principal** | The human or organisation on whose behalf an agent runs. |
| **Harness** | The platform that declares, runs, governs, and records agents. |
| **Agent** | A declared configuration (role, tools, model policy) that performs tasks; not a model. |
| **Declaration** | The versioned, machine-readable agent definition (Part 1). |
| **Session** | One bounded run of one agent against one task (Part 2). Also called a *run*. |
| **Step** | One node of a session's plan. |
| **Grant** | A capability + budget authorisation issued to a session (Part 3). |
| **Trace** | The ordered, hash-chained event record of a session (Part 4). |
| **Verifier** | Any process or person that checks a session's results against the task's success criteria. A verifier MAY be independent of the harness. |
| **Attestation** | A signed statement, by a verifier, of what was checked and what passed (Part 5). |
| **Relying party** | Anyone who consumes declarations, traces, or attestations to decide whether to trust a run's output. |

### 2.1 Common document rules

- All RunAttest documents are JSON objects carrying `runattest_version`
  (string, this version: `"0.1"`), `kind`, and `id`.
- **Digests** are `sha256:<hex>` over the RFC 8785 (JCS) canonical form of the
  referenced document with its own digest field omitted.
- Timestamps are RFC 3339 UTC. Durations are integer milliseconds. Money is
  `{ "amount": <number>, "currency": "<ISO 4217>" }` — never a bare float.
- Consumers MUST ignore fields they do not recognise (see §9 on extensions).

## 3. Architecture at a glance

```
 Principal ──declares──► Declaration ──┐
                                       ▼
 Task ──► Session ──► Grant (capabilities + budget) ──► Steps execute
              │                                            │
              │◄──────── approval requests/decisions ──────┤
              ▼                                            ▼
        Trace (hash-chained events, incl. cost) ──► Verifier checks
                                                           │
                                                           ▼
                                        Attestation (signed, in-toto/DSSE)
                                                           │
                                                           ▼
                                                     Relying party
```

A conforming system implements one or more **profiles** (§10): *Harness*
(produces Parts 1–4), *Verifier* (produces Part 5), *Consumer* (validates and
presents any part). A single product MAY implement all three.

## 4. Part 1 — Agent Declaration

### 4.1 Purpose

The declaration is the contract everything else enforces: policy can only bind
what was written down before the run. It fixes what MUST NOT change mid-run —
role, tool set, model policy, memory scope, default budget, approval-gated
actions — and it is versioned, so any session can name exactly which
declaration produced it.

### 4.2 Schema (sketch)

```json
{
  "runattest_version": "0.1",
  "kind": "AgentDeclaration",
  "id": "urn:runattest:agent:dependency-maintainer",
  "version": "1.3.0",
  "name": "dependency-maintainer",
  "role": "Upgrade dependencies and keep the test suite green",
  "instructions_ref": { "uri": "repo://agents/maintainer.md", "digest": "sha256:9f2c…" },
  "skills": ["research", "edit", "test"],
  "tools": [
    { "name": "read_repo",        "side_effects": "none" },
    { "name": "edit_files",       "side_effects": "workspace" },
    { "name": "run_tests",        "side_effects": "compute" },
    { "name": "open_pull_request","side_effects": "external", "approval": "required" }
  ],
  "model_policy": { "class": "frontier", "providers": ["any"], "pin": null },
  "memory_scope": [ { "store": "project_facts", "access": "read-write" } ],
  "budget_defaults": {
    "max_cost": { "amount": 2.50, "currency": "USD" },
    "max_tokens": 200000, "max_steps": 60, "max_wall_clock_seconds": 1800
  },
  "approval_gated": ["open_pull_request"]
}
```

`side_effects` is one of `none | compute | workspace | external`. Tools with
`side_effects: "external"` SHOULD be approval-gated unless a grant explicitly
waives the gate for a bounded scope (§6).

### 4.3 Lifecycle

`draft → published → deprecated`. A published declaration is immutable; any
change is a new `version`. A session MUST reference a declaration by `id`,
`version`, **and digest** — the digest is what an attestation later binds to.

### 4.4 Conformance

- A Harness MUST NOT execute a tool not listed in the session's declaration.
- A Harness MUST reject a session whose declaration digest does not match the
  referenced declaration.
- Declarations SHOULD be stored content-addressed, so a digest always resolves.
- A declaration MAY omit `budget_defaults`; a session grant (§6) then MUST
  supply a budget.

**Seed mapping:** open-managed-agents `registry.py` — `AgentSpec` frozen
dataclasses (name, role, instructions, skills, allowed tools, provider
preference, approval-gated skills, per-agent token cap) are a direct Part 1
implementation minus serialisation and digesting.

## 5. Part 2 — Session Contract

### 5.1 Purpose

A session is one bounded run: one declaration, one task, one plan, one sandbox
profile, one terminal state. The contract fixes the state machine and —
critically — requires the task's **success criteria to be declared before
execution**, because Part 5's attestation is meaningless against criteria
written after the fact.

### 5.2 Schema (sketch)

```json
{
  "runattest_version": "0.1",
  "kind": "Session",
  "id": "urn:runattest:session:01JXYZ…",
  "declaration": { "id": "urn:runattest:agent:dependency-maintainer",
                   "version": "1.3.0", "digest": "sha256:41ab…" },
  "task": {
    "goal": "Move all direct dependencies to their latest compatible versions",
    "inputs": [ { "name": "repo", "uri": "repo://acme/app", "digest": "sha256:77e0…" } ],
    "success_criteria": [
      { "id": "sc-1", "statement": "Full test suite passes",
        "check": { "method": "test-suite", "ref": "ci://suite/full" } },
      { "id": "sc-2", "statement": "Diff touches only dependency manifests and lockfiles",
        "check": { "method": "static-check", "ref": "policy://diff-scope" } }
    ]
  },
  "plan": { "digest": "sha256:b31d…", "steps": 4, "mode": "dynamic" },
  "sandbox": { "profile": "workspace-write", "network": "deny-by-default",
               "egress_allow": ["registry.npmjs.org"] },
  "state": "running"
}
```

Check `method` values are the same registry used by Part 5:
`test-suite | static-check | replay | model-judge | human-review | external-system`.

### 5.3 State machine

```
created → planned → running ⇄ awaiting_approval
running → completed | completed_partial | completed_with_denials
        | failed | budget_exceeded | denied | cancelled
```

Terminal states are **derived from step outcomes, never asserted** by the
agent. (These mirror the seed runtime's derived statuses: `completed`,
`completed_with_denials`, `completed_partial`, `failed`, `budget_exceeded`.)

### 5.4 Workflow

1. `session.create` — principal submits task + declaration reference; harness
   validates the declaration digest and the presence of success criteria.
2. Planning — the harness compiles a plan (static or dynamic DAG); the plan is
   hashed and recorded. Plans are data: inspectable and priceable before a
   single model call.
3. Execution under a grant (§6), emitting trace events (§7). Checkpoints: a
   harness SHOULD be able to resume a session from its trace after a crash;
   recovery actions (retry, replan) are themselves trace events.
4. Termination — harness derives the terminal state and closes the trace.

### 5.5 Conformance

- A session MUST NOT start without at least one success criterion.
- A session's success criteria are immutable once `running`; changing them
  requires a new session.
- A harness MUST record the plan digest before the first step executes.
- Cancellation MUST leave the trace intact and end it with `session.ended`.

**Seed mapping:** `planner.py` (`DynamicPlanner`, `replan_step`),
`workflow.py` (`WorkflowPlan`, `plan_hash()` — SHA-256 over canonical JSON,
already the Part 2 plan digest), `compiler.py` (plan → executable graph),
`runtime.py` (the execute → inspect → replan loop and derived statuses).

## 6. Part 3 — Capability & Approval Protocol

### 6.1 Purpose

Difficulty 3 (autonomy vs control) becomes manageable only when control is a
*protocol*, not a settings page: grants that scope what a session may touch,
budgets that bind before money is spent, approvals that are first-class
messages with recorded decisions, and revocation that works mid-run.

### 6.2 Capability grant (sketch)

```json
{
  "runattest_version": "0.1",
  "kind": "CapabilityGrant",
  "id": "urn:runattest:grant:01JXYA…",
  "session_id": "urn:runattest:session:01JXYZ…",
  "issued_by": "harness",
  "capabilities": [
    { "resource": "tool:edit_files", "actions": ["call"],
      "constraints": { "paths": ["package.json", "package-lock.json"] } },
    { "resource": "tool:open_pull_request", "actions": ["call"],
      "constraints": { "approval": "required" } },
    { "resource": "network:egress", "actions": ["connect"],
      "constraints": { "hosts": ["registry.npmjs.org"] } }
  ],
  "budget": {
    "max_cost": { "amount": 2.50, "currency": "USD" },
    "max_tokens": 200000, "max_steps": 60, "max_wall_clock_seconds": 1800
  },
  "expires_at": "2026-12-06T18:00:00Z",
  "revocable": true
}
```

### 6.3 Messages

| Message | Direction | Meaning |
|---|---|---|
| `capability.grant` | principal/harness → session | Issue the grant above. |
| `capability.revoke` | principal/harness → session | Withdraw some or all capabilities, effective immediately. |
| `approval.request` | session → approver | A gated action is pending: action, resource, context digest, expiry. |
| `approval.decision` | approver → session | `approved \| denied \| approved_with_changes`, with `decided_by` and rationale. A denial is a recorded terminal fact for that action, never an exception. |
| `budget.reserve` / `budget.release` | session → governor | Reserve estimated spend *before* a step runs; release/reconcile after. |

**Reservation semantics.** Post-hoc accounting cannot enforce a hard cap when
steps run in parallel — concurrent branches jointly overshoot before any of
them reports. A harness claiming hard budget enforcement MUST therefore
reserve estimated cost before executing a step and MUST record both the
estimate and the reconciled actual in the trace.

### 6.4 Conformance

- A session MUST NOT perform an action outside its current grant; an attempted
  out-of-grant action MUST be refused and MUST appear in the trace.
- A harness MUST stop a session at its budget cap (`budget_exceeded`) — spend
  beyond a hard cap is a conformance failure, not an overage.
- Approval decisions MUST be recorded with decider identity and timestamp.
- Revocation MUST take effect before the next step starts.
- Grants SHOULD be least-privilege: scoped by resource, action, and
  constraints, and SHOULD expire.

**Seed mapping:** `runtime.py` — the budget governor (reserve-before-execute
against run, step, and per-agent caps; refusal is a recorded `budget_blocked`
state) and the approval gates (sensitive steps call an approver; denial is a
recorded terminal state that blocks dependents) are direct Part 3 behaviour.

## 7. Part 4 — Trace & Cost Schema

### 7.1 Purpose

Difficulty 1 says behaviour cannot be specified — but a run can be *recorded*
exactly. The trace is that record: an append-only, hash-chained sequence of
events covering plans, steps, tool and model calls, approvals, budget
movements, recovery, and cost. It is the evidence base Parts 5's verifier cites
and the artefact a relying party audits.

### 7.2 Event envelope (sketch)

```json
{
  "runattest_version": "0.1",
  "kind": "TraceEvent",
  "event_id": "urn:runattest:event:01JXYB…",
  "session_id": "urn:runattest:session:01JXYZ…",
  "seq": 17,
  "ts": "2026-12-06T17:04:31Z",
  "type": "step.completed",
  "actor": { "agent": "dependency-maintainer", "step": "step-3" },
  "prev_event_hash": "sha256:0be1…",
  "event_hash": "sha256:5d77…",
  "payload": { "status": "ok", "attempts": 1 },
  "cost": { "provider": "example-provider", "model": "example-model",
            "input_tokens": 1820, "output_tokens": 240,
            "amount": 0.031, "currency": "USD" }
}
```

`event_hash` is the digest of the event with `event_hash` omitted, chained via
`prev_event_hash`: deleting or editing any event breaks every later hash.
`seq` is a strictly increasing per-session integer; gaps MUST be treated as
evidence of loss.

### 7.3 Event type registry (v0.1)

| Type | Emitted when |
|---|---|
| `session.started` / `session.ended` | Session enters `running` / reaches a terminal state. |
| `plan.compiled` | A plan (or recovery replan) is hashed and adopted. Carries the plan digest. |
| `step.started` / `step.completed` / `step.failed` / `step.blocked` | Step lifecycle. `blocked` records *why* (dependency, denial, budget). |
| `tool.called` | A tool invocation begins; result digest in payload. |
| `model.called` | A model invocation; provider, model, token counts, cost. |
| `capability.granted` / `capability.revoked` | Grant lifecycle; carries grant digest. |
| `approval.requested` / `approval.decided` | The §6 approval flow, in-band. |
| `budget.reserved` / `budget.consumed` | Reservation and reconciliation; estimate vs actual. |
| `recovery.retried` / `recovery.replanned` | A retry or replan occurs, with reason and new plan digest. |
| `verification.attested` | A Part 5 attestation is issued for this session; carries its digest. |

### 7.4 Cost accounting

Every `model.called` and `tool.called` event SHOULD carry `cost` when the
resource is metered. A session's total cost is the sum of its events' costs; a
consumer MUST be able to reconcile the session total from the trace alone.
Estimates (from `budget.reserved`) and actuals MUST both be present when a
reservation model is used — the estimate/actual gap is itself audit data.

### 7.5 Conformance

- Events MUST be append-only within a session and MUST form a single hash
  chain from `session.started` to `session.ended`.
- A harness MUST emit `plan.compiled` before the first `step.started`.
- Consumers MUST reject a trace whose chain does not verify.
- Traces SHOULD be exportable to OpenTelemetry spans using `gen_ai.*`
  attributes for the fields those conventions define; governance-only events
  (approvals, reservations, verdicts) have no OTel equivalent in v0.1 and are
  carried as span events.
- Payloads SHOULD reference large artefacts by digest rather than embedding
  them; traces are evidence, not a data lake.

**Seed mapping:** `runtime.py` `StepTrace` / `RunRecord` (per-step agent,
provider, attempts, tokens, cost, latency, status) are the Part 4 payload
shape; the hash chain and event registry are the standardisation layer the
seed does not yet have.

## 8. Part 5 — Verification Attestation

### 8.1 Purpose — the novel core

Every other part of this protocol has an adjacent standard or an established
pattern. This one does not. Platforms can say a run *completed*; nothing lets a
verifier state, in a signed and portable form, **what was checked about the
result, against which pre-declared criteria, by what method, citing what
evidence, and what passed** — so that "completed 4 of 4, verified 2 of 4"
becomes a sentence any two systems can exchange and any relying party can
audit.

RunAttest defines that statement as an **in-toto predicate**, reusing the
supply-chain world's proven envelope rather than inventing a new one:
the attestation is an in-toto Statement (subject = the session and its output
artefacts, by digest) carried in a DSSE envelope, with predicate type
`https://runattest.dev/attestation/v1` (draft identifier URI).

### 8.2 Predicate (sketch)

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    { "name": "session/01JXYZ…", "digest": { "sha256": "c41e…" } },
    { "name": "artifact/brief.md", "digest": { "sha256": "98aa…" } }
  ],
  "predicateType": "https://runattest.dev/attestation/v1",
  "predicate": {
    "runattest_version": "0.1",
    "session_id": "urn:runattest:session:01JXYZ…",
    "declaration_digest": "sha256:41ab…",
    "trace_head_hash": "sha256:5d77…",
    "verifier": { "id": "verifier://example-ci", "type": "automated", "version": "2.1.0" },
    "criteria_digest": "sha256:6b0f…",
    "checks": [
      { "criterion_id": "sc-1", "method": "test-suite", "result": "pass",
        "evidence": [ { "type": "trace-range", "from_seq": 9, "to_seq": 14 } ],
        "detail": "612 tests run, 0 failures" },
      { "criterion_id": "sc-2", "method": "static-check", "result": "fail",
        "evidence": [ { "type": "artifact", "digest": "sha256:98aa…" } ],
        "detail": "Diff also modified src/config.ts, outside the declared scope" }
    ],
    "summary": {
      "steps_completed": 4, "steps_total": 4,
      "criteria_checked": 2, "criteria_passed": 1,
      "completion": "completed", "verification": "partially_verified"
    },
    "issued_at": "2026-12-06T17:09:02Z"
  }
}
```

- `criteria_digest` is the digest of the session's success-criteria array.
  An attestation whose criteria do not digest-match the session's declared
  criteria is invalid — criteria cannot be rewritten after the run.
- `checks[].result` is `pass | fail | not_checked`. `not_checked` is a
  first-class, honest outcome: claiming a check that did not happen is the one
  unforgivable sin in this format.
- `evidence` entries point into the trace (`trace-range`, by `seq`), to
  artefacts by digest, or to external systems by URI. An attestation without
  evidence references is an opinion, and consumers SHOULD treat it as such.
- `verifier.type` is `automated | human | hybrid`. A verifier MAY be the
  harness itself (self-attestation), an independent service, or a human
  reviewer; the type and identity are always declared, and relying parties set
  their own trust policy. Self-attestation is permitted and *labelled* —
  the format's job is to make the claim precise, not to manufacture trust.

### 8.3 Verdict derivation (normative)

`summary.verification` is **derived**, never free-text:

| Condition over all declared criteria | `verification` |
|---|---|
| Every criterion has ≥1 check and all checks pass | `verified` |
| ≥1 criterion passed, and ≥1 failed or not checked | `partially_verified` |
| 0 passed and ≥1 failed | `failed_verification` |
| No criterion checked | `unverified` |

`summary.completion` is the session's terminal state (§5.3). Completion and
verification are separate axes on purpose: the entire point of this part is
that `completed` says nothing about `verified`.

### 8.4 Signing and verification

Attestations MUST be carried in a DSSE envelope
(`payloadType: "application/vnd.in-toto+json"`) and MUST be signed by the
verifier. Consumers MUST verify (a) the DSSE signature, (b) the criteria
digest against the session, (c) the trace head hash against the presented
trace, and (d) the verdict derivation against the checks. Failure of any one
invalidates the attestation. Key distribution and trust registries are out of
scope for v0.1 (§11); Sigstore-style keyless signing is a anticipated profile.

### 8.5 Conformance

- A Verifier MUST echo the session's criteria (by digest) and MUST NOT attest
  criteria that were not declared before execution.
- A Verifier MUST include at least one evidence reference per check.
- A Verifier MUST NOT mark a check `pass` on the basis of the agent's own
  claim alone; evidence must be independently inspectable (a trace range, an
  artefact digest, an external record).
- A Harness SHOULD emit `verification.attested` in the trace when an
  attestation is issued for its session.
- Consumers MUST distinguish `verified` from `completed` in any presentation;
  collapsing them defeats the purpose of the format.

**Seed mapping:** the seed runtime derives run status from step outcomes but
issues no criteria-bound, signed verdict — its recovery experiment's
"completed 4/4, verified 2/4" was computed inside one experiment script.
Part 5 is precisely the generalisation of that one-off computation into a
portable format; the seed's `RunRecord` supplies the subject and evidence
material.

## 9. Worked example (end to end)

A four-step run on the seed platform's shape — three research steps and a
synthesis/write step — deliberately ending in the outcome that motivates this
protocol: **completed 4/4, verified 2/4**.

1. **Declaration** — `research-brief-writer` v0.9.0: tools `search`, `fetch`,
   `compute`, `write_file`; `write_file` is `side_effects: workspace`;
   budget defaults 100k tokens / 30 steps.
2. **Session** — task: *"Answer a four-part research question and write a
   brief."* Success criteria declared up front:
   - `sc-1` every sub-question answered with a cited source (`human-review` over the brief + trace),
   - `sc-2` every computed figure reproduces from the cited inputs (`replay`),
   - `sc-3` the brief contains no claim without a citation (`model-judge`),
   - `sc-4` the brief's publication step was approved (`external-system` — the CMS record).
3. **Grant** — capabilities for the four tools, budget as declared, no network
   egress beyond the search API.
4. **Trace** (excerpt) — `session.started` → `plan.compiled` (4 steps) →
   `step.completed` ×4 (one after a `recovery.replanned`: a failed research
   step re-issued to a second agent) → `budget.consumed` reconciliations →
   `session.ended` with derived state `completed`. Steps completed: **4/4**.
5. **Attestation** — the verifier's checks: `sc-1` **pass** (all four
   sub-questions cited); `sc-2` **pass** (figures reproduce under replay);
   `sc-3` **fail** (the judge found one uncited claim in §2 of the brief);
   `sc-4` **not_checked** (the CMS record was unreachable at verification
   time — recorded honestly rather than assumed). Criteria passed: **2/4**.
   Derived verdict: `completion: completed`, `verification: partially_verified`.

A relying party reading only the attestation learns the whole story in one
object — and learns *which* quarter of the work is unproven and why. No
existing format lets the seed platform say this to another system.

## 10. Versioning and extensions

- This specification is versioned with semantic versioning; every document
  carries `runattest_version`. Within `0.x`, breaking changes MAY occur but
  MUST be recorded in a changelog; from `1.0`, breaking changes require a new
  major version and a migration note.
- **Extensions.** New fields MUST be namespaced (`x_<org>_<field>` in
  documents; new event types as `<org>.<event>`; new check methods and
  predicate types by URI). Consumers MUST ignore unknown namespaced fields and
  MUST NOT reject a document solely for carrying them.
- **Critical extensions.** An extension that changes the meaning of existing
  fields MUST be declared in a document's `critical_extensions` array;
  consumers that do not understand a listed critical extension MUST reject the
  document.
- **Negotiation.** `session.create` SHOULD carry `supported_versions` and
  `extensions` so harness and tooling agree on the dialect before work starts
  (the LSP/MCP capability-negotiation lesson, §study).

## 11. Conformance and the test suite

### 11.1 Profiles

| Profile | MUST implement |
|---|---|
| **Harness Core** | Parts 1–4: declarations, session state machine, grants/budgets/approvals, hash-chained trace with cost. |
| **Verifier** | Part 5: criteria-digest binding, evidence-bearing checks, derived verdicts, DSSE signing. |
| **Consumer** | Validation of any part it reads: digests, chain integrity, signature and verdict verification. |

### 11.2 Conformance test suite (outline)

The suite is a set of golden documents, scripted scenarios, and negative
tests. Passing it — not self-declaration — is what "RunAttest-conformant"
means.

| Part | Test categories |
|---|---|
| 1 Declaration | Schema valid/invalid corpus; digest stability across serialisations; undeclared-tool execution attempt refused. |
| 2 Session | State-machine transition legality; terminal-state derivation from step outcomes; criteria immutability; cancel leaves a closed, verifiable trace. |
| 3 Capability | Out-of-grant action refused and traced; **parallel budget invariant** (concurrent steps cannot jointly overshoot a hard cap — reservation test); revocation effective before next step; denial propagation to dependent steps. |
| 4 Trace | Hash-chain verification; sequence-gap detection; cost reconciliation (sum of events = session total); tamper tests (edit/delete/reorder any event → consumer MUST reject). |
| 5 Attestation | DSSE signature verification; criteria-digest mismatch rejected; verdict truth-table (all §8.3 rows as fixtures); evidence-reference resolution; `not_checked` honesty fixtures; self-attestation correctly labelled. |
| Cross-cutting | The §9 worked example as a golden end-to-end run; unknown-extension tolerance; critical-extension rejection. |

## 12. Out of scope for v0.1

- **Transport bindings.** RunAttest defines documents and message semantics,
  not a wire protocol; HTTP/gRPC/file bindings are future profiles.
- **Tool connection** (MCP's layer) and **agent-to-agent negotiation** (A2A's
  layer).
- **Memory formats.** Declarations scope memory; the store format is not
  standardised here.
- **Verifier accreditation and trust registries.** The format declares who
  verified; deciding whom to trust is policy, deliberately left to relying
  parties.
- **Billing and settlement.** Traces record cost; they do not move money.
- **Step-level provenance receipts** (per-step signed lineage of inputs and
  outputs) — adjacent work exists (see study §3); a future profile MAY bind
  such receipts as Part 5 evidence.
- **Conversation records.** Covered by IETF work on verifiable agent
  conversations; not duplicated here.

## 13. Security considerations

- Hash chains make traces tamper-*evident*, not tamper-proof; traces that
  matter SHOULD be anchored (e.g., head hash witnessed in the attestation, as
  §8 does, or in an external log).
- Grants are bearer instruments inside a session: harnesses MUST bind a grant
  to its session and agent instance, and MUST honour expiry and revocation.
- Evidence by digest, not by payload: attestations and traces SHOULD reference
  sensitive content by hash so verification does not require disclosure.
- A signature proves *who said it*, not that it is true; §8.2's declared
  verifier identity and §8.5's evidence rules exist so relying parties can
  price that distinction.
- Approval decisions are security events: they MUST be authenticated to the
  decider and MUST NOT be forgeable by the agent under approval.

## 14. References (informative)

- RFC 2119 (key words); RFC 3339 (timestamps); RFC 8785 (JCS canonicalisation).
- Model Context Protocol specification — modelcontextprotocol.io.
- Agent2Agent (A2A) Protocol specification v1.0.0 — a2a-protocol.org.
- OpenTelemetry GenAI semantic conventions — opentelemetry.io /
  open-telemetry/semantic-conventions-genai.
- in-toto Attestation Framework & DSSE — in-toto.io; SLSA provenance and
  Verification Summary Attestations — slsa.dev.
- Language Server Protocol specification — microsoft.github.io/language-server-protocol.

---
*End of draft v0.1. Publication, repository creation, and any public claim of
standard status are separate steps requiring the owner's decision.*
