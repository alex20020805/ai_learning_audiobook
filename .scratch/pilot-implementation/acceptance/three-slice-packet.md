# Three-slice pilot acceptance packet

This is the operator handoff for the private reference Source Document. It intentionally contains
no book text, rendered pages, credentials, provider secrets, or fabricated human observations.
Use the browser's **Three-slice pilot acceptance** section or the corresponding HTTP endpoints.

## Frozen slice definition

| Slice | Stress case | Exact physical span | Start boundary | End boundary |
| --- | --- | ---: | --- | --- |
| A | Prose and hierarchy | 393–409 | Design Your Evaluation Pipeline | Summary |
| B | Mathematical notation | 240–252 | Understanding Language Modeling Metrics | Immediately before Exact Evaluation |
| C | Code and visual narration | 252–266 | Exact Evaluation | Before Introduction to Embedding |

For each slice, the private gold manifest must contain a SHA-256 for every rendered physical page,
the atomic-unit count, hashes of technical-term and pronunciation lists, confirmed boundaries, a
private artifact reference, and completed creator/second-pass/reconciliation flags. Do not paste
the source or gold content into this tracked document.

## Runtime pins required before freeze

- Local and hosted text candidate runtime/model snapshots.
- Local and hosted speech candidate runtime/voice snapshots.
- Prompt, schema, speech-chunking, and AAC encoder versions.
- Documentation-contract and trace-contract evidence references.
- An explicit book-cost override reference only if the US$25 ceiling is intentionally exceeded.

The freeze response exposes only `Text A`/`Text B` and `Voice A`/`Voice B`. The private mapping is
revealed only after all twelve ratings are locked with an accepted blinded text and speech route.

## Run and play a frozen slice

A frozen evaluation packet locks slice definitions, gold hashes, runtime pins, and blind labels;
it is not an audio file and does not start generation. Playback comes from a retained Episode made
from the matching exact-span Learning Plan. Keep the packet ID visible in the acceptance section so
the resulting artifact, provenance, trace, cost, and reviewer notes can be submitted to that packet.

### 1. Start or reopen the private application

From the repository root, start the loopback server with an ignored durable data directory:

```bash
AI_AUDIOBOOK_DATA_ROOT=work/pilot-acceptance \
  .venv/bin/uvicorn ai_learning_audiobook.runtime:create_runtime_app \
  --factory --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. Import the authorized PDF if this data directory is new. Otherwise,
choose it under **Retained Book Workspace** and click **Inspect chapters**. Do not place the PDF or
the ignored data directory in Git.

### 2. Recreate the exact slice plan

Select the chapter shown below, replace the suggested page range with the exact physical pages,
leave the duration bounds at 15 and 25 minutes, add a boundary note naming the slice, and click
**Confirm span and build plan**.

| Slice | Detected chapter | Start page | End page |
| --- | --- | ---: | ---: |
| A | 4. Evaluate AI Systems | 393 | 409 |
| B | 3. Evaluation Methodology | 240 | 252 |
| C | 3. Evaluation Methodology | 252 | 266 |

Before generation, verify the returned span, source-index hash, warning count, session duration,
and `cuts_atomic_unit: false`. Stop and review any changed boundary, duration outside 15–25 minutes,
blocking/review-required extraction warning, or atomic-unit cut. Never adjust a span merely to make
a gate pass.

### 3. Generate the Episode for the intended run

Choose session 1 and the text/speech routes required by the frozen packet. For a listening-quality
evaluation, select **Explicit real-provider evaluation**, check the explicit operator-action box,
and click **Generate through selected routes**. Complete any extraction review or exact paid-attempt
approval presented by the application; do not bypass it or silently switch providers.

The **Offline deterministic contract test** is useful for checking orchestration, persistence,
traces, and M4A delivery without network or paid use. Its audio is a tone-marker fixture—not narration.
It must not be used for blind speech ratings, the endurance listen, or pilot acceptance.
If real evaluation returns a runtime-qualification or provider failure, retain that failure and stop;
do not report the slice as listened to or accepted.

### 4. Play and inspect the retained audio

Immediately after successful provider generation, use the browser's provider audio player. After a
reload, select the ready Episode under **Complete result and offline delivery**, click **Inspect
complete trust evidence**, and use the retained M4A endpoint in a browser or audio-capable client:

```text
http://127.0.0.1:8765/api/book-workspaces/<workspace_id>/episodes/<episode_id>/m4a
```

Do not guess either ID: copy `workspace_id` and `episode_id` from the complete result. Before rating,
confirm the result names the exact physical span and includes a passing validation, page-referenced
transcript, Transformation Report, provider/runtime provenance, cost, M4A hash, and trace reference.
Refreshing or reopening the browser must resolve the same retained Episode; generating again creates
new run evidence and must not overwrite the prior attempt.

### 5. Attach the run and finish playback acceptance

In **Three-slice pilot acceptance**, submit one run record containing the displayed artifact,
provenance, trace, cost, metrics, reviewer notes, and the SHA-256 of the exact stage input. Blind
comparisons require two independently traced attempts per label, and all labels within a stage must
use the same input hash. A coordinator should present candidate artifacts only as `Text A`/`Text B`
or `Voice A`/`Voice B`; do not inspect the private mapping before ratings lock.

For offline playback, first approve an existing output folder and click **Copy only M4A to approved
folder**. Copy success proves delivery only. Open the delivered M4A from iPhone Files, disable Wi-Fi
and cellular networking, play it, and then record the separate manual check described below.

## Required run evidence

- One passing nine-gate pipeline run for each slice.
- Two runs with the identical input SHA-256 for each blind candidate on each slice.
- Metrics, reviewer notes, artifact/provenance/trace references, version pins, and cost for every
  run. Every critical or major failure must name its permanent regression case before submission.
- No new run may be added after blind ratings lock.

## Human acceptance form

The primary learner must perform and record both checks; successful generation or delivery cannot
stand in for either observation.

1. Listen continuously to one complete 15–25-minute Episode. Record duration, acceptance, an empty
   hard-defect list, and notes covering skips, repeats, truncation, corrupt joins, and effort.
2. Copy the M4A through delivery, open it from iPhone Files, disable Wi-Fi and cellular networking,
   play it, and record the delivery ID, corruption result, learner identity, and notes.

## Current real-reference preparation evidence (2026-08-23)

The public local HTTP surface imported the learner-authorized 991-page PDF as workspace
`fb0915c…ce03`. It confirmed all three exact spans as one session each without cutting an atomic
unit: A 22.67 minutes/102 nodes, B 16.93 minutes/77 nodes, and C 19.26 minutes/99 nodes. The source
index identities and complete traces remain in ignored `work/qa-ticket-08-20260823` storage.

The real packet is not frozen yet: the live endpoint deliberately returned
`incomplete_gold_packet` when asked to freeze without the private, two-pass human gold manifest.
Blind ratings, endurance listening, and offline iPhone playback are also pending human execution.
