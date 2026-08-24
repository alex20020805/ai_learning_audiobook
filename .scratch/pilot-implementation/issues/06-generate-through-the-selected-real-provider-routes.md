# 06 — Generate through the selected real provider routes

**What to build:** A learner can generate an Episode through the stage-specific real text and speech routes selected by the decision work. Local and hosted attempts use common validated contracts, separately billed fallbacks remain approval-gated, and the result records reproducible provider, cost, chunk, and assembly evidence.

**Blocked by:** 03 — Generate one retained verbatim Episode.

**Status:** resolved

- [x] The selected local and hosted adapters consume equivalent versioned requests and return validated provider-neutral results for their assigned stages.
- [x] Exact model/runtime, voice, prompt, schema, decoding or synthesis settings, input hashes, timestamps, latency, and metered cost are recorded for each attempt.
- [x] Subscription unavailability or rate limiting pauses in `awaiting_paid_approval`; it never activates separately billed API usage automatically.
- [x] Paid approval identifies the exact job, stage, provider/model, reason, incremental estimate, projected book total, and one authorized attempt.
- [x] The US$1 per Episode and US$25 per book ceilings are enforced unless the learner explicitly approves an override.
- [x] Speech is rendered from the approved script in shared sentence/paragraph chunks, assembled from 24 kHz WAV with source-aware offsets, and encoded as AAC-LC/M4A.
- [x] Deterministic contract tests cover every adapter without network access; real-provider evaluation runs only through an explicit operator action and never as part of the ordinary automated suite.
- [x] Provider requests and responses are traceable using bounded previews, hashes, artifact references, and credential redaction; every named adapter function and callback satisfies the documentation contract.

## QA Summary

- Exercised local text/speech contracts, hosted-speech and paid-text approval pauses, decline, approve, replay, malformed routes, absent operator consent, unqualified real runtime, and an explicit US$25 book-budget override through the HTTP boundary without network use.
- Verified exact attempt settings/hashes/artifact references, one-attempt authorization consumption, zero automatic paid use, source-aware 24 kHz chunks, and AAC-LC codec/container output via FFmpeg probing.
- The first M4A QA exposed that this Mac's `afconvert` build has no usable AAC encoder. Replaced it with pinned `imageio-ffmpeg`, added codec probing, and retained the WAV on encoding failure.
- Ran the real-book pages 393–409 fixture through the local contract routes: 102 source-aware segments produced a 217,223-byte M4A, and a 64-byte range request returned HTTP 206 with `ftypM4A` evidence. Real providers remain preflight-blocked until their exact local runtime/model configuration is qualified; no ordinary test can invoke them.
