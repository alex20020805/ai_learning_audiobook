# 02 — Generate speech from an approved narration script

**What to build:** A learner can synthesize recognizable speech from the exact approved narration script through a qualified local candidate and, with explicit paid authorization, an optional hosted candidate, then inspect and compare offline M4A results without either route changing the text.

**Blocked by:** 01 — Generate and approve a source-grounded narration script.

**Status:** ready-for-agent

- [ ] Speech Synthesis accepts only the frozen approved-script identity and hash; missing, rejected, stale, or altered scripts cannot be synthesized.
- [ ] The exact local runtime, model, voice, pronunciation controls, synthesis settings, and health-check result are pinned and qualified before a real local attempt can start.
- [ ] Local and hosted candidates receive identical approved text chunks and source references, while hosted use remains separately billed, budget-limited, and authorized for one exact attempt only.
- [ ] Both routes produce human-recognizable 24 kHz speech chunks with source-aware cumulative offsets and assemble them into validated AAC-LC/M4A artifacts suitable for offline Files playback.
- [ ] Each candidate records provider/runtime provenance, script and chunk hashes, timings, latency, assembly validation, network use, cost, warnings, and trace references without retaining credentials.
- [ ] The learner can inspect and blindly compare technical pronunciation, listening comfort, prosody, generation time, assembly quality, offline playback, and cost using the identical approved script.
- [ ] Retrying, reloading, rejecting, or superseding a candidate preserves prior evidence, never spends paid credit automatically, and never treats deterministic tone-marker audio as real listening evidence.
- [ ] Public HTTP/browser tests cover successful local synthesis, absent or changed approval, unqualified runtime, malformed provider output, chunk/assembly failure, repeated actions, hosted approval and budget gates, persistence, traceability, and offline byte-range playback.
