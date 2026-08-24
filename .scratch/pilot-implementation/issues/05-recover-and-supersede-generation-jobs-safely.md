# 05 — Recover and supersede Episode Generation Jobs safely

**What to build:** A learner can cancel, retry, or replace Episode generation without corrupting retained state or accidentally publishing work based on obsolete choices. Compatible checkpoints are reused, incompatible work is invalidated explicitly, and interrupted jobs remain fully explainable.

**Blocked by:** 03 — Generate one retained verbatim Episode.

**Status:** resolved

- [x] A cancellation request allows the current atomic write to finish, publishes no partial Episode, and ends in a consistent visible terminal state.
- [x] A retry resumes only checkpoints whose source, policy, prompt, schema, provider configuration, and upstream artifact hashes remain compatible.
- [x] Changed source, span, duration, prompt, or provider policy makes affected queued work stale rather than silently reusing it.
- [x] A running superseded job cannot become the current Episode without explicit approval, and its artifacts remain distinguishable from the current result.
- [x] Failed, cancelled, stale, and superseded jobs retain their causal history, errors, checkpoints, costs, and artifact dispositions.
- [x] HTTP-boundary tests prove cancellation during each durable stage, compatible retry, incompatible retry, queued-job staleness, and running-job supersession.
- [x] Traces identify the exact compatibility decision and before/after state without duplicating large source or binary values.
- [x] Every named function and callback involved in queueing, checkpointing, cancellation, retry, and supersession satisfies the documentation contract.

## QA Summary

- Cancelled jobs after each of the six durable stages and proved checkpoint/artifact/cost evidence remained retained while no partial Episode was published.
- Exercised exact ready retry, incompatible duration/plan retry, queued staleness, forced validation failure, running supersession, repeated terminal actions, malformed actions, and invalid pause stages through the HTTP boundary.
- Used the retained real-book browser workspace to pause after scripting and inspect active FIFO, checkpoint, retained prior Episode, and recovery controls together.
- Found that the recovery selector preserved an older ready job after creating a paused job, and that paused work displayed a misleading empty Episode summary. Focused the new job automatically, rendered `episode: null`, and added regression assertions.
