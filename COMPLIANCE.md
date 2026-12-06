# IP / legal compliance record — runattest

Written compliance record for this repository, per the portfolio
IP/legal compliance gate. A gap in any section blocks publication
until resolved.

## Original name

- The name **RunAttest** is original to this portfolio and was
  collision-checked on 2026-12-06 across PyPI, npm, GitHub, and web
  search before publication. Full record: NAME_CHECK.md.
- Since 2026-12-06 the protocol is introduced everywhere by its
  nickname **RAP (Run Attest Protocol)** — first mention in full, RAP
  thereafter — per the owner's ruling of that date. The project,
  package, and repository name remain RunAttest / `runattest`; RAP is
  the introduction form, not a rename.
- Rejected candidates and their collision evidence are recorded in
  NAME_CHECK.md, including the direct collision that eliminated the
  working title "Harness Protocol".

## Original code and copy

- All code in this repository was written for this repository. The
  design generalises patterns from the author's own earlier
  open-source project (open-managed-agents) — ideas and patterns
  only, never copied code, structure, or text.
- SPEC.md is the author's own draft specification, written for this
  project. No third-party specification text is reproduced; adjacent
  standards are referenced by name and URL (THIRD_PARTY_NOTICES.md).

## License

- This repository is licensed under the MIT License (LICENSE).
- The licence was chosen by the author for this project.

## Third-party dependencies

- Runtime dependencies: **none**. The implementation uses only the
  Python 3 standard library (`dependencies = []` in pyproject.toml,
  enforced by validate.py).
- Referenced formats (in-toto Statement, DSSE envelope) are document
  structures implemented from their public specifications; no
  third-party code is copied, vendored, or linked. Full provenance
  table: THIRD_PARTY_NOTICES.md.

## Asset provenance

- No images, fonts, data files, or other media assets are bundled.
- The only documents are the author's own: SPEC.md, DESIGN.md,
  README.md, NAME_CHECK.md, THIRD_PARTY_NOTICES.md, and this record.
- The demonstration and the sample applications under `examples/`
  use synthetic fixture data created for them; the demonstration
  signing keys are labelled demo values ("not-a-secret"), not
  credentials.

## Secrets scan

- A secrets-pattern sweep of the exact tree runs as a stage of
  validate.py (common token shapes, private-key headers, and
  credential-assignment patterns); the run that gates publication
  reported no hits.
- No real credentials, tokens, or private keys exist anywhere in this
  tree. Signing keys in tests, the conformance battery, and the demo
  are fixed, publicly labelled test values.
- The portfolio pre-push reference-integrity scan also runs as a
  validate.py stage over the exact content; the gating run reported
  zero candidate hits.

## Publication gates for this repository

- validate.py — must run green on the exact tree before any push
  (the harness output is recorded in the publishing run's report).
- Agent-output evaluation, GitHub channel — must clear (exit 0)
  before push.
- Push route: the repository is created through the browser route
  (the GitHub connector cannot create repositories), the tree is
  pushed as a snapshot, and every pushed file is then read back and
  hash-compared against the local file — zero mismatches required.
  The outcome is recorded in the snapshot sync record kept beside
  the local tree, not in this file, so this record never claims a
  result that has not happened yet.
