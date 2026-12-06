# Third-party notices

RunAttest has **no runtime dependencies**. The implementation uses
only the Python 3 standard library. All code in this repository is
original.

The protocol *formats* reference public specifications. Referencing a
specification's document structure is not a code dependency; no
third-party code is copied or vendored.

| Referenced work | How it is used | Licence / terms of the reference |
|---|---|---|
| in-toto Attestation Framework (Statement v1) | Part 5 attestations are in-toto Statements; the subject/predicate shape is used unchanged. | Specification published by the in-toto project (Apache-2.0 project); referenced, not copied. |
| DSSE (Dead Simple Signing Envelope) | Attestations are carried in DSSE envelopes; the pre-auth encoding (PAE) is implemented from the DSSE specification. | Specification from the Secure Systems Lab / DSSE project; referenced, not copied. |
| RFC 2119 | Normative key words (MUST, SHOULD, MAY) in SPEC.md. | IETF document, cited. |
| RFC 3339 | Timestamp format for all RunAttest documents. | IETF document, cited. |
| RFC 8785 (JSON Canonicalization Scheme) | Digest canonical form target; see the README's known-gaps note for the subset this implementation covers. | IETF document, cited. |
| Model Context Protocol (MCP) | Named as an adjacent standard RunAttest composes with; no code or text copied. | Referenced by name and URL only. |
| Agent2Agent Protocol (A2A) | Named as an adjacent standard; no code or text copied. | Referenced by name and URL only. |
| OpenTelemetry GenAI semantic conventions | Named as the telemetry vocabulary RunAttest traces are designed to export to; no code copied. | Referenced by name and URL only. |
| SLSA | Named as prior art for artifact attestations; no code copied. | Referenced by name and URL only. |

Design provenance: the protocol's patterns (agent declarations,
reserve-before-execute budget governance, approval gates, derived run
statuses) generalise the author's own earlier open-source work,
open-managed-agents. Ideas and patterns only were carried over; every
line of code in this repository was written for it.
