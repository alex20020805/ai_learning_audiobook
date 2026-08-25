# AI Learning Audiobook

Tickets 01–08 provide a private, local-first browser surface and Local Orchestrator for
importing a native-text PDF into an immutable, content-addressed Book Workspace, confirming
a chapter span, creating a provenance-preserving Source Index, and packing a provisional
Learning Plan. A confirmed Listening Session can then run through a retained, versioned,
verbatim Episode Generation Job with deterministic no-network test audio. Extraction warnings
pause before scripting when human evidence review is required, and immutable decisions can
correct, rerun, safely approve, or cancel the exact affected input version.
Every durable generation stage is content-addressed. Learners can deliberately pause, cancel,
retry, or supersede jobs without publishing partial or obsolete work.
Stage-specific provider routes share one validated request/result contract, separately billed
routes pause for exact one-attempt approval, and provider-routed Episodes include AAC-LC/M4A.
Complete results can be inspected locally and their M4A alone can be copied to one explicitly
approved output folder with honest delivery/progress evidence.
The three-slice acceptance workflow then freezes hash-only gold/runtime evidence, keeps provider
comparisons blinded until complete ratings lock, applies zero-tolerance gates and cost ceilings,
and records human endurance and offline iPhone checks separately from machine success.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/uvicorn ai_learning_audiobook.runtime:create_runtime_app \
  --factory --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. Set `AI_AUDIOBOOK_DATA_ROOT` to override the ignored default storage at `work/local-orchestrator`.

The implemented API is:

- `POST /api/book-workspaces/import` with raw `application/pdf` bytes and an optional `x-source-filename` header;
- `GET /api/book-workspaces` for successfully published Book Workspaces;
- `GET /api/book-workspaces/{workspace_id}/chapters` for detected chapter boundaries and
  bounded adjacent evidence;
- `POST /api/book-workspaces/{workspace_id}/plans` for confirmed-span extraction and atomic
  Listening Session packing;
- `GET /api/book-workspaces/{workspace_id}/planning` for retained policy and plan history;
- `POST /api/book-workspaces/{workspace_id}/episodes` for the deterministic verbatim pipeline;
- `GET /api/generation-jobs/{job_id}` for a retained job and its extraction-review evidence;
- `POST /api/generation-jobs/{job_id}/warnings/{warning_id}/decisions` for an exact-version
  correction, rerun, safe approval, or cancellation decision;
- `POST /api/generation-jobs/{job_id}/actions` for checkpoint-safe cancellation, exact-pin
  retry, or terminal-first supersession;
- `POST /api/book-workspaces/{workspace_id}/provider-episodes` for selected text/speech routes;
- `POST /api/provider-approvals/{approval_id}/decisions` for one exact paid decision;
- `GET /api/generation-queue` for the single durable FIFO and active-job evidence;
- `GET /api/book-workspaces/{workspace_id}/episodes` for retained ready Episodes;
- `GET /api/book-workspaces/{workspace_id}/episodes/{episode_id}` for complete structured
  script, transcript, Transformation Report, validation, provenance, and cost evidence;
- `GET /api/book-workspaces/{workspace_id}/episodes/{episode_id}/audio` for retained test WAV;
- `GET /api/book-workspaces/{workspace_id}/episodes/{episode_id}/m4a` for provider-routed
  AAC-LC/M4A range streaming;
- `PUT`/`GET /api/delivery-configuration` for one exact approved folder and notification mode;
- `POST /api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries` for copy-only,
  hash-verified, retryable M4A delivery;
- `GET /api/book-workspaces/{workspace_id}/episodes/{episode_id}/result` for transcript/page,
  transformation, validation, provider, cost, trace, M4A, delivery, and progress evidence;
- `GET /api/notifications` for source-free in-app status history;
- `POST /api/book-workspaces/{workspace_id}/evaluation-packets` for a frozen three-slice gold and
  runtime packet with private blind mappings;
- `GET /api/evaluation-packets/{packet_id}` and `/decision` for public evidence and the current
  non-averaged decision;
- `POST /api/evaluation-packets/{packet_id}/runs` for reproducible pipeline/comparison evidence;
- `POST /api/evaluation-packets/{packet_id}/ratings/lock` for complete blind rating lock, reveal,
  and accepted stage-specific routing;
- `POST /api/evaluation-packets/{packet_id}/manual-acceptance` for named endurance and separate
  network-disabled iPhone Files evidence;
- `GET /api/runs/{run_id}` for a durable trace manifest and ordered event stream.

Each HTTP request receives its own run ID. Named application functions record bounded inputs and outputs, causal spans, artifact hashes, failures, and terminal status. Binary inputs are represented by type, byte size, and SHA-256; credentials are excluded from traces.

## Verify

```bash
.venv/bin/ruff check src tests scripts
.venv/bin/ruff format --check src tests scripts
.venv/bin/mypy src scripts
.venv/bin/pytest
```

Run a retained HTTP smoke test against an authorized native-text book without publishing it:

```bash
.venv/bin/python scripts/smoke_plan.py \
  'test-data/private/AI Engineering by Chip Huyen.pdf' work/smoke-plan \
  --start-page 393 --end-page 409
```

The browser's **Retained Book Workspace** selector reopens planning after a reload. Planning
results show bounded hashes and statistics; complete Source Index and Learning Plan artifacts
remain available beneath the configured data root.

The deterministic Episode button is an integration-test route: it copies the approved
normalized source verbatim, renders short 24 kHz tone-marker WAV chunks, assembles them once,
and records zero network/paid use. The tone markers are intentionally not production narration.
Only a complete Episode that passes source coverage, page-reference, audio, provenance, cost,
and trace gates is published as `ready`.

Warnings are classified as `blocking`, `review_required`, or `informational`. Blocking
conditions cannot be approved and never reach scripting or speech. Review-required jobs show
bounded page evidence and permitted actions, while informational warnings remain visible in the
published Episode evidence without interrupting a clean run.

Generation requests may set `pause_after_stage` to one of `queued`, `extracting`, `scripting`,
`synthesizing`, `assembling`, or `validating` for an operator-controlled checkpoint run. Each
checkpoint binds source, plan, duration, prompt, schema, provider policy, prior checkpoint, and
artifact hashes. Exact ready retries reuse the complete chain without repeating synthesis;
incompatible pending work becomes `stale`. Cancelled, failed, stale, and superseded work keeps
its checkpoints, errors, costs, causal history, and retained-not-published dispositions.

Provider contract mode is deterministic and offline. It exercises the selected
`local_llama`/`hosted_codex_subscription`/`paid_openai_text` and
`local_kokoro`/`hosted_openai_tts` contracts without calling a network. Real evaluation requires
an explicit operator checkbox and remains blocked until the exact local runtime/model builds are
qualified. Metered routes never run without a single-use approval naming job, stage, route,
model, reason, incremental estimate, Episode projection, and book projection. The default pilot
ceilings are US$1/Episode and US$25/book; crossing either requires an explicit per-attempt
override. M4A encoding uses the pinned `imageio-ffmpeg` runtime and verifies AAC-LC before
publication.

Delivery requires an existing canonical absolute directory that is explicitly approved in the
browser. It rejects symlink destinations and different-byte filename conflicts, copies through a
temporary file and atomic rename, verifies SHA-256, and leaves every local Episode artifact
untouched. Repeating the same delivery is idempotent. A successful copy records that the current
Listening Session is complete and unlocks the next existing session without starting it. Copy
success never claims that iPhone Files retained the M4A offline; that remains a separate manual
acceptance check. In-app notifications are always retained, while macOS presentation is optional.

Acceptance packets require the exact A/B/C physical spans, a hash for every private rendered gold
page, reconciled two-pass review, complete runtime/contract pins, one passing nine-gate pipeline run
per slice, and two identical-input attempts per blind candidate. A critical or major defect cannot
be submitted without a permanent regression reference and always blocks pass. Ratings must cover
all twelve slice/stage/candidate combinations before identities are revealed; subsequent run
mutation is rejected. A copy to the delivery folder never satisfies the separate 15–25-minute
endurance listen or network-disabled iPhone Files check. See the tracked hash-only operator handoff
at `.scratch/pilot-implementation/acceptance/three-slice-packet.md`.

The learner-authorized book fixture belongs under `test-data/private/`, which is ignored by Git. Do not publish or redistribute it.
