# Sample applications — RAP integrations, end to end

Three standalone host applications with generic use cases. Each one
integrates RAP (the Run Attest Protocol) with the reference library in
this repository — declaration → session contract → capability grants
and approvals → hash-chained trace → verification attestation →
independent consumer verification — and nothing else. Their scope is
deliberately limited to demonstrating the integration; they are not
products, and they integrate with no other system. The design
document's integration architecture ([DESIGN.md](../DESIGN.md) §11)
is written against these samples.

| Sample | Use case | What it demonstrates | Attestation outcome |
|---|---|---|---|
| [`support_triage.py`](support_triage.py) | A support agent classifies a ticket, looks up the account, drafts and sends a reply (send approval-gated) | The everyday integration shape; an approval decision in the record | `completed`, `verified`, criteria 3/3 |
| [`invoice_processing.py`](invoice_processing.py) | An agent extracts invoice fields, validates totals, posts to a ledger (posting approval-gated, hard budget) | Reserve-before-execute budgets in a money-adjacent flow; one invoice's stated total fails its replay check — the step completes, the criterion fails | `completed`, `partially_verified`, criteria 2/3 |
| [`code_review.py`](code_review.py) | An agent reads a change, analyses it, files its findings (filing approval-gated) | A recorded **denial**: the filing step is blocked, the terminal state is derived as `completed_with_denials`, and a criterion the verifier cannot reach is honestly `not_checked` | `completed_with_denials`, `partially_verified`, criteria 2/3 |

Run any of them (Python 3 standard library only, like everything in
this repository):

```bash
python3 examples/support_triage.py
python3 examples/invoice_processing.py
python3 examples/code_review.py
# add --out attestation.json to write the DSSE envelope to a file
```

Each sample prints its run summary and its attestation summary line,
verifies its own envelope through the consumer path (signature,
criteria digest, trace head and chain, verdict derivation), and exits
0 only if the whole claim checks out. The samples' signing keys are
labelled demo keys, like the main demo's — never use them to protect
anything real.

The specification's own worked example (SPEC.md §9, executed by
[`demo/demo_run.py`](../demo/demo_run.py)) remains the canonical
illustration of the verdict itself; these samples are its runnable
companions for host-application integration.
