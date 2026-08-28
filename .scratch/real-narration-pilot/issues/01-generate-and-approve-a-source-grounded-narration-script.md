# 01 — Generate and approve a source-grounded narration script

**What to build:** A learner can run a real text-model candidate for a confirmed Listening Session, inspect a narration script that remains traceable to the immutable source, and explicitly approve one candidate as the frozen input for later Speech Synthesis.

**Blocked by:** None — can start immediately.

**Status:** resolved

- [x] An explicit real-evaluation action invokes a qualified text-model runtime through the provider-neutral contract; ordinary contract tests remain offline and cannot invoke it.
- [x] Every candidate records the exact source packet, model and runtime identity, prompt and schema versions, settings, timestamps, latency, cost, validation attempts, input/output hashes, and bounded redacted evidence.
- [x] The candidate preserves ordered source-node and page references, distinguishes verbatim source from narration transformations, and cannot be offered for approval when fidelity, coverage, schema, or traceability validation fails.
- [x] The learner can inspect the candidate beside its source references and Transformation Report, then approve or reject it explicitly without mutating the source, prior candidates, or retained deterministic Episode.
- [x] Approval freezes one immutable script artifact and records the learner decision, candidate identity, artifact hash, and timestamp; repeated approval is idempotent and conflicting approval requires an explicit superseding action.
- [x] Reloading or restarting the local application retains candidates, validation evidence, the approval decision, and the frozen script; no speech provider is invoked by this ticket.
- [x] Public HTTP/browser tests cover the successful path, malformed input, unqualified runtime, invalid model output, failed fidelity validation, rejection, repeated and conflicting approval, persistence, traceability, and proof that no Speech Synthesis or unapproved paid usage occurs.

## QA Summary

- Exercised generation, full source/narration inspection, approval, rejection, exact replay, conflicting decisions, explicit supersession, reload/restart persistence, malformed fields and identities, absent operator consent, unsupported routes, unqualified runtime, incomplete output, trace redaction, and proof of zero Speech Synthesis and paid use through the public HTTP/browser boundary.
- Adversarial runs found and fixed defects in trace privacy, output-budget batching and truncation, structured-output bounds, launcher version and API-key qualification, fidelity enforcement, provider-neutral schema validation, failed-attempt evidence, and approval-time/reload artifact integrity. Every discovered behavior now has retained regression coverage; the successful path also has qualified real-runtime evidence.
- Qualified the API-key-protected loopback runtime with llama.cpp `b10090-7347430f4` and Qwen3.5 9B Q6_K SHA-256 `91898433cf5ce0a8f45516a4cc3e9343b6e01d052d01f684309098c66a326c59`. An isolated real request produced nine ordered page-linked segments in 25.751 seconds with every gate passing, 100% source-token retention, zero cost, no external network, and no speech, then froze the approved script successfully.
- Eleven narration/documentation contract tests pass, including the public HTTP, persistence, privacy, integrity, launcher, batching, and truncation regressions. A clean commit archive passes all 75 tests plus Ruff and strict mypy; the parallel standards and ticket-spec reviews report no remaining actionable findings.
