"""Self-contained private browser surface for import and chapter planning."""

PRIVATE_APPLICATION_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Learning Audiobook</title>
  <style>
    :root { color-scheme: light; font-family: ui-sans-serif, system-ui, sans-serif; }
    body { margin: 0; background: #f4f0e8; color: #17211c; }
    main { max-width: 760px; margin: 8vh auto; padding: 2rem; }
    section { background: #fffdf8; border: 1px solid #d9d0c2; border-radius: 16px;
      padding: 2rem; box-shadow: 0 18px 50px rgb(51 42 28 / 10%); }
    h1 { font-family: ui-serif, Georgia, serif; font-size: clamp(2rem, 6vw, 3.6rem);
      line-height: 1; margin: 0 0 1rem; }
    p { color: #526057; line-height: 1.6; }
    label { display: block; font-weight: 700; margin: 1.5rem 0 .5rem; }
    input, select, textarea { display: block; width: 100%; box-sizing: border-box; padding: .9rem;
      border: 1px solid #aeb8b0; border-radius: 10px; background: white; }
    input[type="checkbox"] { display: inline-block; width: auto; margin-right: .5rem; }
    button { margin-top: 1rem; border: 0; border-radius: 999px; padding: .8rem 1.4rem;
      background: #145c43; color: white; font: inherit; font-weight: 700; cursor: pointer; }
    button:disabled { cursor: wait; opacity: .55; }
    #status { min-height: 1.5rem; margin-top: 1rem; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #17211c; color: #dce9df;
      padding: 1rem; border-radius: 10px; min-height: 3rem; }
    .planning { margin-top: 1.5rem; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
    .check { font-weight: 500; }
    [hidden] { display: none !important; }
  </style>
</head>
<body>
  <main>
    <section>
      <h1>Build a trustworthy listening workspace.</h1>
      <p>Select a native-text PDF. The source remains immutable and every import is traced.</p>
      <label for="source-document">Source Document</label>
      <input id="source-document" type="file" accept="application/pdf">
      <label for="source-edition-of">Prior edition (optional)</label>
      <select id="source-edition-of">
        <option value="">Start a new Book Workspace lineage</option>
      </select>
      <button id="import-source-document" type="button">Import Source Document</button>
      <p id="status" role="status" aria-live="polite"></p>
      <pre id="workspace-result" aria-label="Book Workspace result">No workspace imported.</pre>
      <label for="active-workspace">Retained Book Workspace</label>
      <select id="active-workspace">
        <option value="">Choose a retained workspace</option>
      </select>
      <button id="inspect-workspace" type="button">Inspect chapters</button>
    </section>
    <section id="planning" class="planning" hidden>
      <h2>Confirm the next Source Chapter</h2>
      <p>Inspect adjacent evidence, adjust physical-page boundaries, then create a
        provisional Learning Plan.</p>
      <label for="chapter-heading">Detected Source Chapter</label>
      <select id="chapter-heading"></select>
      <pre id="chapter-evidence" aria-label="Chapter boundary evidence">No chapter selected.</pre>
      <div class="row">
        <div><label for="start-page">Start physical page</label>
          <input id="start-page" type="number" min="1"></div>
        <div><label for="end-page">End physical page</label>
          <input id="end-page" type="number" min="1"></div>
      </div>
      <div class="row">
        <div><label for="minimum-minutes">Minimum minutes</label>
          <input id="minimum-minutes" type="number" min="5" max="25" step="0.5"
            value="15"></div>
        <div><label for="maximum-minutes">Maximum minutes</label>
          <input id="maximum-minutes" type="number" min="10" max="30" step="0.5"
            value="25"></div>
      </div>
      <label for="boundary-note">Boundary note (optional)</label>
      <textarea id="boundary-note" rows="2"
        placeholder="Why the detected boundary was adjusted"></textarea>
      <label class="check"><input id="allow-cross-chapter" type="checkbox">
        Allow this span to cross the next detected chapter boundary</label>
      <label class="check"><input id="approve-short-tail" type="checkbox">
        Approve the exact short-tail proposal shown below</label>
      <button id="confirm-chapter" type="button">Confirm span and build plan</button>
      <p id="planning-status" role="status" aria-live="polite"></p>
      <pre id="planning-result" aria-label="Learning Plan result">No plan created.</pre>
    </section>
    <section id="generation" class="planning" hidden>
      <h2>Generate a deterministic verbatim Episode</h2>
      <p>This test path uses no network or paid credit. It retains the complete script,
        transformations, transcript, 24 kHz WAV, validation, provenance, cost, and trace.</p>
      <label for="generation-session">Confirmed Listening Session</label>
      <select id="generation-session"></select>
      <label for="pause-after-stage">Pause after durable stage (optional)</label>
      <select id="pause-after-stage">
        <option value="">Run automatically to ready</option>
        <option value="queued">Queued</option>
        <option value="extracting">Extracting</option>
        <option value="scripting">Scripting</option>
        <option value="synthesizing">Synthesizing</option>
        <option value="assembling">Assembling</option>
        <option value="validating">Validating</option>
      </select>
      <button id="generate-episode" type="button">Generate deterministic Episode</button>
      <p id="generation-status" role="status" aria-live="polite"></p>
      <pre id="generation-result" aria-label="Episode Generation result">No Episode generated.</pre>
      <audio id="episode-audio" controls hidden></audio>
      <div id="extraction-review" hidden>
        <h3>Extraction review</h3>
        <label for="review-warning">Warning</label>
        <select id="review-warning"></select>
        <pre id="review-result" aria-label="Extraction warning evidence">No warning selected.</pre>
        <label for="review-action">Decision</label>
        <select id="review-action">
          <option value="approve">Approve safe handling</option>
          <option value="correct">Correct extracted source</option>
          <option value="rerun">Rerun extraction</option>
          <option value="cancel">Cancel this job</option>
        </select>
        <label for="correction-text">Corrected source text (required for correction)</label>
        <textarea id="correction-text" rows="3"></textarea>
        <button id="apply-review-decision" type="button">Apply extraction decision</button>
        <p id="review-status" role="status" aria-live="polite"></p>
      </div>
      <h3>Durable FIFO queue</h3>
      <pre id="queue-result" aria-label="Generation queue">Queue not loaded.</pre>
      <label for="recovery-job">Generation Job</label>
      <select id="recovery-job"></select>
      <label for="recovery-action">Recovery action</label>
      <select id="recovery-action">
        <option value="cancel">Cancel after the current checkpoint</option>
        <option value="retry">Retry with exact current inputs</option>
        <option value="supersede">Supersede with current plan selection</option>
      </select>
      <button id="apply-recovery-action" type="button">Apply recovery action</button>
      <p id="recovery-status" role="status" aria-live="polite"></p>
      <h3>Generate and approve narration text</h3>
      <p>This real-model step creates text only. It uses the validated source-linked script from
        a Ready Episode and does not invoke Speech Synthesis or alter existing audio.</p>
      <p>Start the pinned loopback runtime with <code>scripts/start_local_qwen.sh</code> and set
        the same <code>AI_AUDIOBOOK_LLAMA_API_KEY</code> for this application process.</p>
      <label for="narration-episode">Ready Episode source</label>
      <select id="narration-episode"></select>
      <label class="check"><input id="confirm-real-narration" type="checkbox">
        I am explicitly sending this source text to the qualified local Qwen runtime</label>
      <button id="generate-narration-candidate" type="button">
        Generate local narration candidate</button>
      <button id="refresh-narration-candidates" type="button">Refresh narration candidates</button>
      <label for="narration-candidate">Retained narration candidate</label>
      <select id="narration-candidate"></select>
      <button id="inspect-narration-candidate" type="button">Inspect source and narration</button>
      <pre id="narration-result" aria-label="Narration candidate evidence">
No narration candidate selected.</pre>
      <label for="narration-decision">Candidate decision</label>
      <select id="narration-decision">
        <option value="approve">Approve and freeze for Speech Synthesis</option>
        <option value="reject">Reject this candidate</option>
      </select>
      <label class="check"><input id="supersede-narration" type="checkbox">
        Explicitly supersede a different currently approved script</label>
      <button id="apply-narration-decision" type="button">Apply narration decision</button>
      <p id="narration-status" role="status" aria-live="polite"></p>
      <h3>Stage-specific provider route</h3>
      <label for="text-provider-route">Text route</label>
      <select id="text-provider-route">
        <option value="local_llama">Local llama.cpp / Qwen</option>
        <option value="hosted_codex_subscription">Hosted Codex subscription</option>
        <option value="paid_openai_text">Paid OpenAI text fallback</option>
      </select>
      <label for="speech-provider-route">Speech route</label>
      <select id="speech-provider-route">
        <option value="local_kokoro">Local Kokoro / af_heart</option>
        <option value="hosted_openai_tts">Hosted OpenAI TTS / marin</option>
      </select>
      <label for="provider-run-mode">Run mode</label>
      <select id="provider-run-mode">
        <option value="contract_test">Offline deterministic contract test</option>
        <option value="real_evaluation">Explicit real-provider evaluation</option>
      </select>
      <label class="check"><input id="operator-action" type="checkbox">
        I am explicitly starting a real-provider evaluation</label>
      <button id="generate-provider-episode" type="button">Generate through selected routes</button>
      <p id="provider-status" role="status" aria-live="polite"></p>
      <pre id="provider-result" aria-label="Provider generation result">No provider run.</pre>
      <audio id="provider-audio" controls hidden></audio>
      <div id="paid-approval" hidden>
        <h3>Paid provider approval</h3>
        <pre id="paid-approval-result" aria-label="Paid approval evidence"></pre>
        <label class="check"><input id="approve-paid-attempt" type="checkbox">
          Authorize this one exact paid attempt</label>
        <label class="check"><input id="override-provider-budget" type="checkbox">
          Explicitly override the displayed Episode/book ceiling</label>
        <button id="apply-paid-decision" type="button">Apply paid decision</button>
        <p id="paid-approval-status" role="status" aria-live="polite"></p>
      </div>
      <h3>Complete result and offline delivery</h3>
      <label for="delivery-destination">Approved iCloud Drive output folder</label>
      <input id="delivery-destination" type="text"
        placeholder="/Users/you/Library/Mobile Documents/com~apple~CloudDocs/AI Audiobooks">
      <label for="notification-mode">Status notifications</label>
      <select id="notification-mode">
        <option value="in_app">In-app only</option>
        <option value="none">No notifications</option>
        <option value="macos">In-app and macOS</option>
      </select>
      <button id="approve-delivery-destination" type="button">Approve delivery folder</button>
      <label for="complete-episode">Ready Episode</label>
      <select id="complete-episode"></select>
      <button id="inspect-complete-result" type="button">Inspect complete trust evidence</button>
      <button id="deliver-episode" type="button">Copy only M4A to approved folder</button>
      <p id="delivery-status" role="status" aria-live="polite"></p>
      <pre id="complete-result" aria-label="Complete Episode result">No result selected.</pre>
      <pre id="notification-result" aria-label="In-app notifications">No notifications.</pre>
      <button id="refresh-episodes" type="button">Refresh retained Episodes</button>
      <pre id="episode-result" aria-label="Retained Episodes">No retained Episodes loaded.</pre>
    </section>
    <section id="evaluation" class="planning">
      <h2>Three-slice pilot acceptance</h2>
      <p>Freeze hash-only gold evidence, retain reproducible runs, lock blinded ratings before
        reveal, and record the learner’s separate endurance and offline iPhone checks.</p>
      <label for="evaluation-packet-id">Evaluation packet ID</label>
      <input id="evaluation-packet-id" type="text" placeholder="Created after packet freeze">
      <label for="gold-manifest">Gold manifest JSON (slices A, B, and C)</label>
      <textarea id="gold-manifest" rows="5" placeholder='[{"slice_id":"A", ...}]'></textarea>
      <label for="runtime-configuration">Pinned runtime configuration JSON</label>
      <textarea id="runtime-configuration" rows="4"
        placeholder='{"local_text":"...", "hosted_text":"...", ...}'></textarea>
      <button id="freeze-evaluation-packet" type="button">Freeze evaluation packet</button>
      <label for="evaluation-run">One evaluation run JSON</label>
      <textarea id="evaluation-run" rows="5"
        placeholder='{"slice_id":"A", "stage":"pipeline", ...}'></textarea>
      <button id="submit-evaluation-run" type="button">Retain evaluation run</button>
      <label for="blind-ratings">Complete blinded ratings and routing JSON</label>
      <textarea id="blind-ratings" rows="5"
        placeholder='{"ratings":[...], "routing_rule":{"text":"Text A", ...}}'></textarea>
      <button id="lock-blind-ratings" type="button">Lock ratings and reveal routes</button>
      <label for="manual-acceptance">Learner endurance and offline iPhone JSON</label>
      <textarea id="manual-acceptance" rows="5"
        placeholder='{"confirmed_by":"learner", "endurance":{...}, ...}'></textarea>
      <button id="record-manual-acceptance" type="button">Record manual acceptance</button>
      <button id="inspect-evaluation-decision" type="button">Inspect decision and blockers</button>
      <p id="evaluation-status" role="status" aria-live="polite"></p>
      <pre id="evaluation-result" aria-label="Pilot acceptance evidence">No packet selected.</pre>
    </section>
  </main>
  <script>
    const fileInput = document.querySelector("#source-document");
    const editionInput = document.querySelector("#source-edition-of");
    const importButton = document.querySelector("#import-source-document");
    const status = document.querySelector("#status");
    const result = document.querySelector("#workspace-result");
    const activeWorkspaceInput = document.querySelector("#active-workspace");
    const inspectWorkspaceButton = document.querySelector("#inspect-workspace");
    const planningSection = document.querySelector("#planning");
    const chapterInput = document.querySelector("#chapter-heading");
    const chapterEvidence = document.querySelector("#chapter-evidence");
    const startPageInput = document.querySelector("#start-page");
    const endPageInput = document.querySelector("#end-page");
    const minimumMinutesInput = document.querySelector("#minimum-minutes");
    const maximumMinutesInput = document.querySelector("#maximum-minutes");
    const boundaryNoteInput = document.querySelector("#boundary-note");
    const crossChapterInput = document.querySelector("#allow-cross-chapter");
    const shortTailInput = document.querySelector("#approve-short-tail");
    const confirmChapterButton = document.querySelector("#confirm-chapter");
    const planningStatus = document.querySelector("#planning-status");
    const planningResult = document.querySelector("#planning-result");
    const generationSection = document.querySelector("#generation");
    const generationSessionInput = document.querySelector("#generation-session");
    const pauseAfterStageInput = document.querySelector("#pause-after-stage");
    const generateEpisodeButton = document.querySelector("#generate-episode");
    const generationStatus = document.querySelector("#generation-status");
    const generationResult = document.querySelector("#generation-result");
    const queueResult = document.querySelector("#queue-result");
    const recoveryJobInput = document.querySelector("#recovery-job");
    const recoveryActionInput = document.querySelector("#recovery-action");
    const applyRecoveryActionButton = document.querySelector("#apply-recovery-action");
    const recoveryStatus = document.querySelector("#recovery-status");
    const narrationEpisodeInput = document.querySelector("#narration-episode");
    const confirmRealNarrationInput = document.querySelector("#confirm-real-narration");
    const generateNarrationCandidateButton = document.querySelector(
      "#generate-narration-candidate"
    );
    const refreshNarrationCandidatesButton = document.querySelector(
      "#refresh-narration-candidates"
    );
    const narrationCandidateInput = document.querySelector("#narration-candidate");
    const inspectNarrationCandidateButton = document.querySelector(
      "#inspect-narration-candidate"
    );
    const narrationResult = document.querySelector("#narration-result");
    const narrationDecisionInput = document.querySelector("#narration-decision");
    const supersedeNarrationInput = document.querySelector("#supersede-narration");
    const applyNarrationDecisionButton = document.querySelector(
      "#apply-narration-decision"
    );
    const narrationStatus = document.querySelector("#narration-status");
    const textProviderRouteInput = document.querySelector("#text-provider-route");
    const speechProviderRouteInput = document.querySelector("#speech-provider-route");
    const providerRunModeInput = document.querySelector("#provider-run-mode");
    const operatorActionInput = document.querySelector("#operator-action");
    const generateProviderEpisodeButton = document.querySelector("#generate-provider-episode");
    const providerStatus = document.querySelector("#provider-status");
    const providerResult = document.querySelector("#provider-result");
    const providerAudio = document.querySelector("#provider-audio");
    const paidApproval = document.querySelector("#paid-approval");
    const paidApprovalResult = document.querySelector("#paid-approval-result");
    const approvePaidAttemptInput = document.querySelector("#approve-paid-attempt");
    const overrideProviderBudgetInput = document.querySelector("#override-provider-budget");
    const applyPaidDecisionButton = document.querySelector("#apply-paid-decision");
    const paidApprovalStatus = document.querySelector("#paid-approval-status");
    const deliveryDestinationInput = document.querySelector("#delivery-destination");
    const notificationModeInput = document.querySelector("#notification-mode");
    const approveDeliveryDestinationButton = document.querySelector(
      "#approve-delivery-destination"
    );
    const completeEpisodeInput = document.querySelector("#complete-episode");
    const inspectCompleteResultButton = document.querySelector("#inspect-complete-result");
    const deliverEpisodeButton = document.querySelector("#deliver-episode");
    const deliveryStatus = document.querySelector("#delivery-status");
    const completeResult = document.querySelector("#complete-result");
    const notificationResult = document.querySelector("#notification-result");
    const refreshEpisodesButton = document.querySelector("#refresh-episodes");
    const episodeResult = document.querySelector("#episode-result");
    const episodeAudio = document.querySelector("#episode-audio");
    const extractionReview = document.querySelector("#extraction-review");
    const reviewWarningInput = document.querySelector("#review-warning");
    const reviewResult = document.querySelector("#review-result");
    const reviewActionInput = document.querySelector("#review-action");
    const correctionTextInput = document.querySelector("#correction-text");
    const applyReviewDecisionButton = document.querySelector("#apply-review-decision");
    const reviewStatus = document.querySelector("#review-status");
    const evaluationPacketIdInput = document.querySelector("#evaluation-packet-id");
    const goldManifestInput = document.querySelector("#gold-manifest");
    const runtimeConfigurationInput = document.querySelector("#runtime-configuration");
    const freezeEvaluationPacketButton = document.querySelector("#freeze-evaluation-packet");
    const evaluationRunInput = document.querySelector("#evaluation-run");
    const submitEvaluationRunButton = document.querySelector("#submit-evaluation-run");
    const blindRatingsInput = document.querySelector("#blind-ratings");
    const lockBlindRatingsButton = document.querySelector("#lock-blind-ratings");
    const manualAcceptanceInput = document.querySelector("#manual-acceptance");
    const recordManualAcceptanceButton = document.querySelector("#record-manual-acceptance");
    const inspectEvaluationDecisionButton = document.querySelector(
      "#inspect-evaluation-decision"
    );
    const evaluationStatus = document.querySelector("#evaluation-status");
    const evaluationResult = document.querySelector("#evaluation-result");
    let activeWorkspaceId = null;
    let activePlanId = null;
    let activeReviewJobId = null;
    let activeReview = null;
    let activePaidApprovalId = null;
    let activeNarrationCandidateId = null;
    let chapterCatalog = [];

    /**
     * Inputs: none; reads no arguments and uses the Book Workspace collection endpoint.
     * Functionality: populates prior-edition and retained-workspace selectors without
     * duplicating options when the collection is refreshed after an import.
     * Outputs: Promise<void> after both selectors are populated.
     * Failures: rejects when the collection request or JSON parsing fails.
     */
    async function refreshWorkspaces() {
      const response = await fetch("/api/book-workspaces");
      const payload = await response.json();
      editionInput.replaceChildren(new Option("Start a new Book Workspace lineage", ""));
      activeWorkspaceInput.replaceChildren(new Option("Choose a retained workspace", ""));
      for (const workspace of payload.workspaces) {
        const label = `${workspace.source_document.filename} — ${workspace.workspace_id}`;
        editionInput.append(new Option(label, workspace.workspace_id));
        activeWorkspaceInput.append(new Option(label, workspace.workspace_id));
      }
    }

    /**
     * Inputs: none; reads the retained Book Workspace selector.
     * Functionality: reopens chapter inspection for an existing workspace after page reload.
     * Outputs: Promise<void> after the chapter catalog is shown.
     * Failures: catches missing selection or catalog failures and reports them in status text.
     */
    async function inspectRetainedWorkspace() {
      if (!activeWorkspaceInput.value) {
        status.textContent = "Choose a retained Book Workspace first.";
        return;
      }
      try {
        await loadChapterCatalog(activeWorkspaceInput.value);
        status.textContent = "Retained Book Workspace ready for chapter planning.";
      } catch (error) {
        status.textContent = `Could not inspect workspace: ${error.message}`;
      }
    }

    /**
     * Inputs: workspaceId, the exact imported Book Workspace hash identifier.
     * Functionality: fetches detected chapters and exposes their adjacent boundary evidence.
     * Outputs: Promise<void> after planning controls are populated and visible.
     * Failures: rejects when the catalog request fails or returns invalid JSON.
     */
    async function loadChapterCatalog(workspaceId) {
      const response = await fetch(`/api/book-workspaces/${workspaceId}/chapters`);
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      activeWorkspaceId = workspaceId;
      chapterCatalog = payload.chapters;
      chapterInput.replaceChildren();
      for (const chapter of chapterCatalog) {
        const option = document.createElement("option");
        option.value = chapter.heading_index;
        option.textContent = `${chapter.title} — physical pp. `
          + `${chapter.suggested_span.start_physical_page}–`
          + `${chapter.suggested_span.end_physical_page}`;
        chapterInput.append(option);
      }
      planningSection.hidden = false;
      renderChapterSelection();
      await loadGenerationContext();
    }

    /**
     * Inputs: none; reads the currently selected chapter catalog entry.
     * Functionality: displays evidence and initializes editable start/end physical pages.
     * Outputs: undefined after synchronously updating the chapter controls.
     * Failures: returns without mutation when no catalog entry is selected.
     */
    function renderChapterSelection() {
      const chapter = chapterCatalog[Number(chapterInput.value)];
      if (!chapter) return;
      startPageInput.value = chapter.suggested_span.start_physical_page;
      endPageInput.value = chapter.suggested_span.end_physical_page;
      chapterEvidence.textContent = JSON.stringify(chapter, null, 2);
    }

    /**
     * Inputs: payload, the JSON response returned by the chapter-planning endpoint.
     * Functionality: reduces a potentially large Source Index and plan into bounded,
     * decision-relevant browser evidence while retaining hashes and artifact references.
     * Outputs: a JSON-compatible summary containing errors or plan/session statistics.
     * Failures: returns the original small error envelope when planning was rejected.
     */
    function summarizePlanPayload(payload) {
      if (payload.error) return {run_id: payload.run_id, error: payload.error};
      const sourceIndex = payload.source_index || {};
      const plan = payload.plan || {};
      const nodes = sourceIndex.nodes || [];
      const nodeTypes = [...new Set(nodes.map((node) => node.type))].sort();
      return {
        run_id: payload.run_id,
        workspace_id: payload.workspace_id,
        source_index: {
          source_index_id: sourceIndex.source_index_id,
          sha256: sourceIndex.sha256,
          artifact_ref: sourceIndex.artifact_ref,
          span: sourceIndex.span,
          node_count: nodes.length,
          node_types: nodeTypes,
          warning_count: (sourceIndex.warnings || []).length
        },
        plan: {
          plan_id: plan.plan_id,
          status: plan.status,
          duration_policy: plan.duration_policy,
          sessions: (plan.listening_sessions || []).map((session) => ({
            session_number: session.session_number,
            node_count: (session.node_ids || []).length,
            start_physical_page: session.start_physical_page,
            end_physical_page: session.end_physical_page,
            estimated_minutes: session.estimated_minutes,
            word_count: session.word_count,
            boundary: session.boundary,
            cuts_atomic_unit: session.cuts_atomic_unit
          })),
          blocked_atomic_unit_count: (plan.blocked_atomic_units || []).length,
          short_tail_approval: plan.short_tail_approval
        }
      };
    }

    /**
     * Inputs: payload, a generation response or retained Episode record.
     * Functionality: presents bounded job, lifecycle, artifact, validation, provider, and cost
     * evidence without duplicating a complete copyrighted script or binary audio in the UI.
     * Outputs: a compact JSON-compatible learner inspection mapping.
     * Failures: returns a small error envelope unchanged when generation was rejected.
     */
    function summarizeEpisodePayload(payload) {
      if (payload.error) return {run_id: payload.run_id, error: payload.error};
      const episode = payload.episode === null ? null : (payload.episode || payload);
      const job = payload.job || {};
      return {
        run_id: payload.run_id,
        episode: episode ? {
          episode_id: episode.episode_id,
          status: episode.status,
          plan_id: episode.plan_id,
          session_number: episode.session_number,
          source_span: episode.source_span,
          estimated_listening_minutes: episode.estimated_listening_minutes,
          generated_test_audio_seconds: episode.generated_test_audio_seconds,
          script_segment_count: episode.script_segment_count,
          current_job_id: episode.current_job_id,
          current_job_version: episode.current_job_version,
          artifact_refs: episode.artifact_refs,
          validation_passed: episode.validation?.passed,
          provider_policy_version: episode.provider_provenance?.policy_version,
          network_used: episode.provider_provenance?.network_used,
          paid_usage: episode.provider_provenance?.paid_usage,
          total_cost_usd: episode.cost?.total_usd,
          extraction_warning_count: (episode.extraction_warnings || []).length,
          extraction_warning_severities: (episode.extraction_warnings || [])
            .map((warning) => warning.severity),
          warning_decision_count: (episode.warning_decisions || []).length,
          trace_manifest_ref: episode.trace_manifest_ref
        } : null,
        job: job.job_id ? {
          job_id: job.job_id,
          version: job.version,
          status: job.status,
          compatibility_sha256: job.pins?.compatibility_sha256,
          transitions: (job.transitions || []).map((transition) => transition.to)
        } : undefined,
        review: payload.review ? {
          status: payload.review.status,
          warning_count: payload.review.warning_count,
          warning_ids: payload.review.warnings.map((warning) => warning.warning_id),
          severities: payload.review.warnings.map((warning) => warning.severity)
        } : undefined
      };
    }

    /**
     * Inputs: none; reads the selected warning from the active extraction review.
     * Functionality: displays bounded page/source/evidence/handling/impact/action details and
     * disables approval whenever the exact warning is not safely approvable.
     * Outputs: undefined after synchronously updating review controls.
     * Failures: returns without mutation when no active review or warning exists.
     */
    function renderReviewWarning() {
      if (!activeReview) return;
      const warning = activeReview.warnings.find(
        (item) => item.warning_id === reviewWarningInput.value
      );
      if (!warning) return;
      reviewResult.textContent = JSON.stringify(warning, null, 2);
      for (const option of reviewActionInput.options) {
        option.disabled = !warning.permitted_actions.includes(option.value);
      }
      reviewActionInput.value = warning.permitted_actions[0] || "cancel";
      correctionTextInput.value = "";
    }

    /**
     * Inputs: review, complete bounded extraction-review evidence; job, its paused job mapping.
     * Functionality: restores job identity, warning choices, severity-safe actions, and the
     * review panel so decisions survive page reloads.
     * Outputs: undefined after synchronously displaying the selected warning.
     * Failures: hides the panel when review evidence or job identity is unavailable.
     */
    function showExtractionReview(review, job) {
      if (!review || !job?.job_id || !review.warnings?.length) {
        extractionReview.hidden = true;
        activeReview = null;
        activeReviewJobId = null;
        return;
      }
      activeReview = review;
      activeReviewJobId = job.job_id;
      reviewWarningInput.replaceChildren();
      for (const warning of review.warnings) {
        reviewWarningInput.append(new Option(
          `${warning.severity}: ${warning.code} — page `
            + `${warning.affected_pages[0]?.physical_page_number ?? "unknown"}`,
          warning.warning_id
        ));
      }
      extractionReview.hidden = false;
      renderReviewWarning();
    }

    /**
     * Inputs: plan, one confirmed immutable Learning Plan mapping.
     * Functionality: selects the active plan, populates all available Listening Sessions, and
     * exposes deterministic generation controls.
     * Outputs: undefined after synchronously updating browser state and controls.
     * Failures: hides generation and returns when the plan is missing or not confirmed.
     */
    function configureGeneration(plan) {
      if (!plan || plan.status !== "confirmed") {
        activePlanId = null;
        generationSection.hidden = true;
        return;
      }
      activePlanId = plan.plan_id;
      generationSessionInput.replaceChildren();
      for (const session of plan.listening_sessions) {
        const option = new Option(
          `Session ${session.session_number} — ${session.estimated_minutes.toFixed(2)} minutes`,
          session.session_number
        );
        generationSessionInput.append(option);
      }
      generationSection.hidden = false;
    }

    /**
     * Inputs: none; uses the active Book Workspace set by chapter inspection or import.
     * Functionality: restores the latest confirmed plan after reload and refreshes durable
     * queue and retained Episode evidence even when no generation has run in this page session.
     * Outputs: Promise<void> after all available retained generation state is displayed.
     * Failures: treats missing planning as an empty generation state and propagates other
     * transport or JSON failures.
     */
    async function loadGenerationContext() {
      if (!activeWorkspaceId) return;
      const response = await fetch(`/api/book-workspaces/${activeWorkspaceId}/planning`);
      const payload = await response.json();
      if (response.ok) {
        const confirmed = [...payload.plans].reverse().find((plan) => plan.status === "confirmed");
        configureGeneration(confirmed);
      } else if (payload.error?.code !== "planning_not_started") {
        throw new Error(payload.error.message);
      }
      await refreshGenerationQueue();
      await refreshRetainedEpisodes();
      await refreshNarrationCandidates();
      await restorePendingReview();
      await refreshNotifications();
    }

    /**
     * Inputs: none; reads the public single-queue endpoint.
     * Functionality: displays FIFO sequence, active-job identity/count, and durable job states.
     * Outputs: Promise<void> after the bounded queue mapping is rendered.
     * Failures: rejects when the queue request or JSON parsing fails.
     */
    async function refreshGenerationQueue() {
      const response = await fetch("/api/generation-queue");
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      queueResult.textContent = JSON.stringify(payload.queue, null, 2);
      const selected = recoveryJobInput.value;
      recoveryJobInput.replaceChildren();
      for (const entry of [...payload.queue.entries].reverse()) {
        recoveryJobInput.append(new Option(
          `v${entry.sequence} ${entry.status} — ${entry.job_id}`,
          entry.job_id
        ));
      }
      if ([...recoveryJobInput.options].some((option) => option.value === selected)) {
        recoveryJobInput.value = selected;
      }
    }

    /**
     * Inputs: none; reads the already rendered FIFO queue and public job inspection endpoint.
     * Functionality: finds the newest paused extraction job for the active workspace and
     * restores its exact review evidence after reload without inventing browser-side state.
     * Outputs: Promise<void> after a pending panel is restored or hidden when none exists.
     * Failures: rejects when public job inspection fails or returns invalid JSON.
     */
    async function restorePendingReview() {
      if (!activeWorkspaceId) return;
      const queue = JSON.parse(queueResult.textContent);
      const paused = [...queue.entries].reverse().find((entry) =>
        entry.workspace_id === activeWorkspaceId
        && ["awaiting_extraction_review", "blocked_extraction"].includes(entry.status)
      );
      if (!paused) {
        showExtractionReview(null, null);
        return;
      }
      const response = await fetch(`/api/generation-jobs/${paused.job_id}`);
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      showExtractionReview(payload.review, payload.job);
    }

    /**
     * Inputs: none; reads the active workspace and its retained Episode collection endpoint.
     * Functionality: lists bounded ready-Episode evidence and restores the latest audio player
     * source without loading or embedding the audio bytes eagerly.
     * Outputs: Promise<void> after retained Episode summaries and player URL are updated.
     * Failures: rejects for an unavailable workspace collection or invalid JSON.
     */
    async function refreshRetainedEpisodes() {
      if (!activeWorkspaceId) return;
      const response = await fetch(`/api/book-workspaces/${activeWorkspaceId}/episodes`);
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      const summaries = payload.episodes.map((episode) => summarizeEpisodePayload(episode).episode);
      episodeResult.textContent = JSON.stringify(summaries, null, 2);
      const selectedEpisode = completeEpisodeInput.value;
      const selectedNarrationEpisode = narrationEpisodeInput.value;
      completeEpisodeInput.replaceChildren();
      narrationEpisodeInput.replaceChildren();
      for (const episode of [...payload.episodes].reverse()) {
        const label = `Session ${episode.session_number} v${episode.current_job_version}`
          + ` — ${episode.status}`;
        completeEpisodeInput.append(new Option(label, episode.episode_id));
        narrationEpisodeInput.append(new Option(label, episode.episode_id));
      }
      if ([...completeEpisodeInput.options].some(
        (option) => option.value === selectedEpisode
      )) completeEpisodeInput.value = selectedEpisode;
      if ([...narrationEpisodeInput.options].some(
        (option) => option.value === selectedNarrationEpisode
      )) narrationEpisodeInput.value = selectedNarrationEpisode;
      const latest = payload.episodes.at(-1);
      if (latest) {
        episodeAudio.src = `/api/book-workspaces/${activeWorkspaceId}/episodes/`
          + `${latest.episode_id}/audio`;
        episodeAudio.hidden = false;
      }
    }

    /**
     * Inputs: none; reads the active workspace and retained narration-candidate collection.
     * Functionality: restores candidate choices after reload and reports the currently approved
     * script identity without loading model output until the learner explicitly inspects it.
     * Outputs: Promise<void> after candidate and approval state are current.
     * Failures: rejects for unavailable public resources or invalid JSON.
     */
    async function refreshNarrationCandidates() {
      if (!activeWorkspaceId) return;
      const response = await fetch(
        `/api/book-workspaces/${activeWorkspaceId}/narration-candidates`
      );
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      const selected = narrationCandidateInput.value || activeNarrationCandidateId;
      narrationCandidateInput.replaceChildren();
      for (const candidate of [...payload.candidates].reverse()) {
        narrationCandidateInput.append(new Option(
          `${candidate.created_at} — ${candidate.status}`,
          candidate.candidate_id
        ));
      }
      if ([...narrationCandidateInput.options].some(
        (option) => option.value === selected
      )) narrationCandidateInput.value = selected;
      activeNarrationCandidateId = narrationCandidateInput.value || null;
      const approvedResponse = await fetch(
        `/api/book-workspaces/${activeWorkspaceId}/approved-narration-script`
      );
      const approvedPayload = await approvedResponse.json();
      if (approvedResponse.ok) {
        narrationStatus.textContent = "Approved script: "
          + approvedPayload.approved_script.candidate_id;
      } else if (approvedPayload.error?.code !== "approved_narration_script_not_found") {
        throw new Error(approvedPayload.error.message);
      }
    }

    /**
     * Inputs: none; reads the selected Ready Episode and explicit local-model confirmation.
     * Functionality: invokes only the real local text route and renders either a reviewable
     * source-linked candidate or retained rejection identity; no speech endpoint is called.
     * Outputs: Promise<void> after candidate, status, and retained choices are refreshed.
     * Failures: reports transport/domain failures and always re-enables the generation button.
     */
    async function submitNarrationCandidate() {
      if (!activeWorkspaceId || !narrationEpisodeInput.value) {
        narrationStatus.textContent = "Generate or select a Ready Episode first.";
        return;
      }
      generateNarrationCandidateButton.disabled = true;
      narrationStatus.textContent = "Running the qualified local text model; no speech will run…";
      try {
        const response = await fetch(
          `/api/book-workspaces/${activeWorkspaceId}/narration-candidates`,
          {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({
              episode_id: narrationEpisodeInput.value,
              text_route: "local_llama",
              run_mode: "real_evaluation",
              operator_action: confirmRealNarrationInput.checked
            })
          }
        );
        const payload = await response.json();
        narrationResult.textContent = JSON.stringify(payload.candidate || payload.error, null, 2);
        activeNarrationCandidateId = payload.candidate?.candidate_id
          || payload.error?.details?.candidate_id
          || null;
        narrationStatus.textContent = response.ok
          ? "Narration text is ready for source-by-source review; no speech was generated."
          : payload.error.message;
        await refreshNarrationCandidates();
      } catch (error) {
        narrationStatus.textContent = `Narration generation failed: ${error.message}`;
      } finally {
        generateNarrationCandidateButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the selected retained narration candidate identity.
     * Functionality: loads full source, narration, Transformation Report, validation, provider,
     * decision, and trace evidence only after an explicit inspection action.
     * Outputs: Promise<void> after the candidate evidence panel is rendered.
     * Failures: reports missing selection, transport, or domain failures visibly.
     */
    async function inspectNarrationCandidate() {
      activeNarrationCandidateId = narrationCandidateInput.value || null;
      if (!activeWorkspaceId || !activeNarrationCandidateId) {
        narrationStatus.textContent = "Choose a retained narration candidate first.";
        return;
      }
      try {
        const response = await fetch(
          `/api/book-workspaces/${activeWorkspaceId}/narration-candidates/`
          + activeNarrationCandidateId
        );
        const payload = await response.json();
        narrationResult.textContent = JSON.stringify(payload, null, 2);
        narrationStatus.textContent = response.ok
          ? "Inspect source text, spoken text, page references, transformations, and validation."
          : payload.error.message;
      } catch (error) {
        narrationStatus.textContent = `Narration inspection failed: ${error.message}`;
      }
    }

    /**
     * Inputs: none; reads the selected candidate, approve/reject choice, and supersession consent.
     * Functionality: records one immutable learner decision and refreshes the frozen-script state;
     * exact replay is idempotent and a conflicting decision remains visible as a rejection.
     * Outputs: Promise<void> after decision evidence and candidate status are refreshed.
     * Failures: reports domain/transport failures and always re-enables the decision button.
     */
    async function submitNarrationDecision() {
      activeNarrationCandidateId = narrationCandidateInput.value || activeNarrationCandidateId;
      if (!activeNarrationCandidateId) {
        narrationStatus.textContent = "Choose a retained narration candidate first.";
        return;
      }
      applyNarrationDecisionButton.disabled = true;
      narrationStatus.textContent = "Recording the immutable narration decision…";
      try {
        const response = await fetch(
          `/api/narration-candidates/${activeNarrationCandidateId}/decisions`,
          {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({
              approve: narrationDecisionInput.value === "approve",
              supersede: supersedeNarrationInput.checked
            })
          }
        );
        const payload = await response.json();
        narrationResult.textContent = JSON.stringify(payload, null, 2);
        narrationStatus.textContent = response.ok
          ? (payload.decision.status === "approved"
            ? "Narration script frozen for later Speech Synthesis."
            : "Narration candidate rejected; no script was frozen.")
          : payload.error.message;
        await refreshNarrationCandidates();
      } catch (error) {
        narrationStatus.textContent = `Narration decision failed: ${error.message}`;
      } finally {
        applyNarrationDecisionButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the active plan and selected Listening Session controls.
     * Functionality: starts one deterministic no-network Generation Job, presents bounded
     * ready evidence, and refreshes queue, retained Episode, and audio-player state.
     * Outputs: Promise<void> after success or learner-visible rejection is rendered.
     * Failures: catches transport/JSON failures, reports them, and always re-enables the button.
     */
    async function submitEpisodeGeneration() {
      if (!activeWorkspaceId || !activePlanId) {
        generationStatus.textContent = "Confirm a Learning Plan first.";
        return;
      }
      generateEpisodeButton.disabled = true;
      generationStatus.textContent = "Running the deterministic verbatim pipeline…";
      try {
        const response = await fetch(`/api/book-workspaces/${activeWorkspaceId}/episodes`, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({
            plan_id: activePlanId,
            session_number: Number(generationSessionInput.value),
            pause_after_stage: pauseAfterStageInput.value || null
          })
        });
        const payload = await response.json();
        generationResult.textContent = JSON.stringify(summarizeEpisodePayload(payload), null, 2);
        if (payload.review) {
          showExtractionReview(payload.review, payload.job);
          generationStatus.textContent = payload.review.status === "blocked_extraction"
            ? "Blocking extraction evidence must be corrected or rerun before scripting."
            : "Review extraction evidence before scripting.";
        } else {
          showExtractionReview(null, null);
          generationStatus.textContent = payload.checkpoint
            ? `Paused safely after ${payload.checkpoint.stage}; choose a recovery action.`
            : (response.ok
              ? "Deterministic Episode is ready and retained locally."
              : payload.error.message);
        }
        await refreshGenerationQueue();
        if (payload.job?.job_id) recoveryJobInput.value = payload.job.job_id;
        await refreshRetainedEpisodes();
      } catch (error) {
        generationStatus.textContent = `Generation failed: ${error.message}`;
      } finally {
        generateEpisodeButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the visible job, action, replacement, and pause controls.
     * Functionality: submits cancellation, exact retry, or terminal-first supersession and
     * refreshes queue and Episode evidence from the orchestrator.
     * Outputs: Promise<void> after learner-visible durable views are refreshed.
     * Failures: reports transport/domain errors and always re-enables the action button.
     */
    async function submitGenerationJobAction() {
      if (!recoveryJobInput.value) {
        recoveryStatus.textContent = "Select a retained Generation Job.";
        return;
      }
      applyRecoveryActionButton.disabled = true;
      recoveryStatus.textContent = "Applying the durable recovery decision…";
      try {
        const action = recoveryActionInput.value;
        const replacement = action === "cancel" ? {} : {
          workspace_id: activeWorkspaceId,
          plan_id: activePlanId,
          session_number: Number(generationSessionInput.value),
          pause_after_stage: pauseAfterStageInput.value || null
        };
        const response = await fetch(`/api/generation-jobs/${recoveryJobInput.value}/actions`, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({action, ...replacement})
        });
        const payload = await response.json();
        generationResult.textContent = JSON.stringify(summarizeEpisodePayload(payload), null, 2);
        recoveryStatus.textContent = payload.error
          ? payload.error.message
          : (payload.episode
            ? "Recovery completed; the replacement Episode is ready."
            : `Job is now ${payload.job?.status || payload.superseded_job?.status}.`);
        await refreshGenerationQueue();
        if (payload.job?.job_id) recoveryJobInput.value = payload.job.job_id;
        await refreshRetainedEpisodes();
      } catch (error) {
        recoveryStatus.textContent = `Recovery failed: ${error.message}`;
      } finally {
        applyRecoveryActionButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the selected plan/session, fixed text/speech routes, and run consent.
     * Functionality: starts an offline contract run or explicit real evaluation and displays
     * complete provider evidence or an exact paid proposal before any metered attempt.
     * Outputs: Promise<void> after provider, queue, approval, and retained views are refreshed.
     * Failures: reports transport/domain failures and always re-enables the route button.
     */
    async function submitProviderGeneration() {
      if (!activeWorkspaceId || !activePlanId) return;
      generateProviderEpisodeButton.disabled = true;
      providerStatus.textContent = "Running selected provider contracts…";
      try {
        const response = await fetch(
          `/api/book-workspaces/${activeWorkspaceId}/provider-episodes`,
          {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({
              plan_id: activePlanId,
              session_number: Number(generationSessionInput.value),
              text_route: textProviderRouteInput.value,
              speech_route: speechProviderRouteInput.value,
              run_mode: providerRunModeInput.value,
              operator_action: operatorActionInput.checked
            })
          }
        );
        const payload = await response.json();
        providerResult.textContent = JSON.stringify(summarizeEpisodePayload(payload), null, 2);
        if (payload.approval) {
          activePaidApprovalId = payload.approval.approval_id;
          paidApprovalResult.textContent = JSON.stringify(payload.approval, null, 2);
          paidApproval.hidden = false;
          providerStatus.textContent = "Review the exact paid proposal; no paid attempt ran.";
        } else if (payload.episode) {
          activePaidApprovalId = null;
          paidApproval.hidden = true;
          providerAudio.src = `/api/book-workspaces/${activeWorkspaceId}/episodes/`
            + `${payload.episode.episode_id}/m4a`;
          providerAudio.hidden = false;
          providerStatus.textContent = "Provider-routed AAC-LC/M4A Episode is ready.";
        } else {
          providerStatus.textContent = payload.error.message;
        }
        await refreshGenerationQueue();
        await refreshRetainedEpisodes();
        await refreshNarrationCandidates();
      } catch (error) {
        providerStatus.textContent = `Provider run failed: ${error.message}`;
      } finally {
        generateProviderEpisodeButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the active exact approval and explicit approval/override checkboxes.
     * Functionality: declines or authorizes one metered attempt, then exposes the linked ready
     * M4A only when the orchestrator reports successful single-use consumption.
     * Outputs: Promise<void> after approval, queue, Episode, and audio state are refreshed.
     * Failures: reports domain/transport errors and always re-enables the decision button.
     */
    async function submitPaidDecision() {
      if (!activePaidApprovalId) return;
      applyPaidDecisionButton.disabled = true;
      paidApprovalStatus.textContent = "Recording the exact paid decision…";
      try {
        const response = await fetch(
          `/api/provider-approvals/${activePaidApprovalId}/decisions`,
          {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({
              approve: approvePaidAttemptInput.checked,
              override_budget: overrideProviderBudgetInput.checked
            })
          }
        );
        const payload = await response.json();
        paidApprovalResult.textContent = JSON.stringify(payload.approval || payload.error, null, 2);
        if (payload.episode) {
          paidApproval.hidden = true;
          activePaidApprovalId = null;
          providerAudio.src = `/api/book-workspaces/${activeWorkspaceId}/episodes/`
            + `${payload.episode.episode_id}/m4a`;
          providerAudio.hidden = false;
          paidApprovalStatus.textContent = "One paid attempt consumed; M4A is ready.";
        } else if (payload.error) {
          paidApprovalStatus.textContent = payload.error.message;
        } else {
          paidApproval.hidden = true;
          activePaidApprovalId = null;
          paidApprovalStatus.textContent = "Paid attempt declined; no Episode was published.";
        }
        await refreshGenerationQueue();
        await refreshRetainedEpisodes();
      } catch (error) {
        paidApprovalStatus.textContent = `Paid decision failed: ${error.message}`;
      } finally {
        applyPaidDecisionButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the explicitly typed output folder and notification mode controls.
     * Functionality: asks the orchestrator to approve one canonical existing copy-only folder.
     * Outputs: Promise<void> after the retained configuration or rejection is displayed.
     * Failures: reports transport/domain errors and always re-enables the approval button.
     */
    async function submitDeliveryConfiguration() {
      approveDeliveryDestinationButton.disabled = true;
      deliveryStatus.textContent = "Validating the exact delivery folder…";
      try {
        const response = await fetch("/api/delivery-configuration", {
          method: "PUT",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({
            destination: deliveryDestinationInput.value,
            notification_mode: notificationModeInput.value
          })
        });
        const payload = await response.json();
        deliveryStatus.textContent = response.ok
          ? "Delivery folder approved for copy-only M4A output."
          : payload.error.message;
      } catch (error) {
        deliveryStatus.textContent = `Delivery configuration failed: ${error.message}`;
      } finally {
        approveDeliveryDestinationButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the active workspace and selected retained Episode identity.
     * Functionality: loads transcript/page references, transformations, validation, provider,
     * cost, trace, M4A, delivery history, offline claim, and progress in one complete view.
     * Outputs: Promise<void> after complete local trust evidence is rendered.
     * Failures: reports missing/unsafe result or transport errors without changing the Episode.
     */
    async function inspectCompleteEpisode() {
      if (!activeWorkspaceId || !completeEpisodeInput.value) return;
      try {
        const response = await fetch(
          `/api/book-workspaces/${activeWorkspaceId}/episodes/`
            + `${completeEpisodeInput.value}/result`
        );
        const payload = await response.json();
        completeResult.textContent = JSON.stringify(payload, null, 2);
        deliveryStatus.textContent = response.ok
          ? "Complete trust evidence loaded; binary M4A remains separately streamable."
          : payload.error.message;
      } catch (error) {
        deliveryStatus.textContent = `Result inspection failed: ${error.message}`;
      }
    }

    /**
     * Inputs: none; reads the active workspace and selected complete Episode.
     * Functionality: requests a copy-only, hash-verified delivery, then reloads complete result,
     * retained Episodes, queue, progress evidence, and source-free notifications.
     * Outputs: Promise<void> after success or actionable failure is displayed.
     * Failures: reports domain/transport errors and always re-enables the delivery button.
     */
    async function submitEpisodeDelivery() {
      if (!activeWorkspaceId || !completeEpisodeInput.value) return;
      deliverEpisodeButton.disabled = true;
      deliveryStatus.textContent = "Copying and verifying only the finished M4A…";
      try {
        const response = await fetch(
          `/api/book-workspaces/${activeWorkspaceId}/episodes/`
            + `${completeEpisodeInput.value}/deliveries`,
          {method: "POST"}
        );
        const payload = await response.json();
        deliveryStatus.textContent = response.ok
          ? payload.delivery.offline_retention_claim
          : payload.error.message;
        await inspectCompleteEpisode();
        await refreshRetainedEpisodes();
        await refreshGenerationQueue();
        await refreshNotifications();
      } catch (error) {
        deliveryStatus.textContent = `Delivery failed: ${error.message}`;
      } finally {
        deliverEpisodeButton.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the public source-free notification collection.
     * Functionality: refreshes review, paid approval, failure, readiness, and delivery statuses.
     * Outputs: Promise<void> after the ordered in-app notification evidence is rendered.
     * Failures: rejects when the collection request or JSON parsing fails.
     */
    async function refreshNotifications() {
      const response = await fetch("/api/notifications");
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error.message);
      notificationResult.textContent = JSON.stringify(payload.notifications, null, 2);
    }

    /**
     * Inputs: none; reads the active paused job, warning, action, and optional correction text.
     * Functionality: submits one exact-version decision, displays a linked continuation or
     * cancellation, and refreshes queue/Episode/audio evidence.
     * Outputs: Promise<void> after the decision outcome is rendered.
     * Failures: catches transport/JSON failures, reports them, and re-enables the decision button.
     */
    async function submitReviewDecision() {
      if (!activeReviewJobId || !reviewWarningInput.value) return;
      applyReviewDecisionButton.disabled = true;
      reviewStatus.textContent = "Recording exact-version extraction decision…";
      try {
        const response = await fetch(
          `/api/generation-jobs/${activeReviewJobId}/warnings/`
            + `${reviewWarningInput.value}/decisions`,
          {
            method: "POST",
            headers: {"content-type": "application/json"},
            body: JSON.stringify({
              action: reviewActionInput.value,
              correction_text: correctionTextInput.value
            })
          }
        );
        const payload = await response.json();
        if (payload.error) {
          reviewStatus.textContent = payload.error.message;
        } else if (payload.review && payload.episode === null) {
          showExtractionReview(payload.review, payload.job);
          reviewStatus.textContent = "Rerun still requires extraction review.";
        } else if (payload.job?.status === "cancelled") {
          showExtractionReview(null, null);
          reviewStatus.textContent = "Generation Job cancelled; no Episode was published.";
        } else {
          showExtractionReview(null, null);
          generationResult.textContent = JSON.stringify(summarizeEpisodePayload(payload), null, 2);
          reviewStatus.textContent = "Decision recorded; the linked Episode is ready.";
        }
        await refreshGenerationQueue();
        await refreshRetainedEpisodes();
      } catch (error) {
        reviewStatus.textContent = `Review decision failed: ${error.message}`;
      } finally {
        applyReviewDecisionButton.disabled = false;
      }
    }

    /**
     * Inputs: none; uses the active workspace selected in the browser.
     * Functionality: refreshes both durable FIFO queue evidence and retained ready Episodes
     * after an explicit learner action.
     * Outputs: Promise<void> after both browser result panels are current.
     * Failures: catches transport or parsing failures and reports them in generation status.
     */
    async function refreshGenerationView() {
      try {
        await refreshGenerationQueue();
        await refreshRetainedEpisodes();
        await refreshNarrationCandidates();
      } catch (error) {
        generationStatus.textContent = `Refresh failed: ${error.message}`;
      }
    }

    /**
     * Inputs: none; reads the visible chapter, page, policy, and approval controls.
     * Functionality: confirms the adjusted span through the Local Orchestrator and presents
     * immutable Source Index and Learning Plan evidence, including any blocking gate.
     * Outputs: Promise<void> after the learner-visible result and status are updated.
     * Failures: catches transport/JSON failures, reports them, and always re-enables the button.
     */
    async function submitChapterPlan() {
      if (!activeWorkspaceId) { planningStatus.textContent = "Import a workspace first."; return; }
      confirmChapterButton.disabled = true;
      planningStatus.textContent = "Extracting only the confirmed span and packing atomic units…";
      try {
        const response = await fetch(`/api/book-workspaces/${activeWorkspaceId}/plans`, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify({
            heading_index: Number(chapterInput.value),
            start_physical_page: Number(startPageInput.value),
            end_physical_page: Number(endPageInput.value),
            minimum_minutes: Number(minimumMinutesInput.value),
            maximum_minutes: Number(maximumMinutesInput.value),
            allow_cross_chapter: crossChapterInput.checked,
            approve_short_tail: shortTailInput.checked,
            boundary_note: boundaryNoteInput.value
          })
        });
        const payload = await response.json();
        planningResult.textContent = JSON.stringify(summarizePlanPayload(payload), null, 2);
        if (response.status === 409
            && payload.plan?.status === "awaiting_short_tail_approval") {
          planningStatus.textContent = "Review the short-tail evidence, check approval, "
            + "and submit again.";
        } else if (response.status === 409) {
          planningStatus.textContent = "Source structure must be corrected before this plan "
            + "can proceed.";
        } else {
          planningStatus.textContent = response.ok
            ? "Learning Plan confirmed." : payload.error.message;
          if (response.ok) configureGeneration(payload.plan);
        }
      } catch (error) {
        planningStatus.textContent = `Planning failed: ${error.message}`;
      } finally {
        confirmChapterButton.disabled = false;
      }
    }

    /**
     * Inputs: field, one evaluation textarea containing a required JSON value.
     * Functionality: parses operator evidence locally and rejects empty input before transport.
     * Outputs: the parsed JSON array or object supplied by the operator.
     * Failures: throws a SyntaxError for empty or malformed JSON so no partial request is sent.
     */
    function parseEvaluationJson(field) {
      if (!field.value.trim()) throw new SyntaxError("Required evaluation JSON is empty.");
      return JSON.parse(field.value);
    }

    /**
     * Inputs: action, one of freeze, run, ratings, or manual; reads matching visible controls.
     * Functionality: builds the exact acceptance endpoint/request, submits retained evidence,
     * stores a newly frozen packet ID, and renders the complete bounded server response.
     * Outputs: Promise<void> after the packet result and learner-readable status are updated.
     * Failures: catches malformed JSON, missing workspace/packet identity, and HTTP failures.
     */
    async function submitEvaluationAction(action) {
      const buttons = {
        freeze: freezeEvaluationPacketButton,
        run: submitEvaluationRunButton,
        ratings: lockBlindRatingsButton,
        manual: recordManualAcceptanceButton
      };
      const button = buttons[action];
      button.disabled = true;
      evaluationStatus.textContent = `Submitting ${action} evidence…`;
      try {
        let endpoint;
        let body;
        if (action === "freeze") {
          if (!activeWorkspaceId) throw new Error("Inspect a Book Workspace first.");
          endpoint = `/api/book-workspaces/${activeWorkspaceId}/evaluation-packets`;
          body = {
            gold_manifest: parseEvaluationJson(goldManifestInput),
            runtime_configuration: parseEvaluationJson(runtimeConfigurationInput)
          };
        } else {
          const packetId = evaluationPacketIdInput.value.trim();
          if (!packetId) throw new Error("Enter an evaluation packet ID first.");
          const suffix = {run: "runs", ratings: "ratings/lock", manual: "manual-acceptance"};
          const fields = {
            run: evaluationRunInput,
            ratings: blindRatingsInput,
            manual: manualAcceptanceInput
          };
          endpoint = `/api/evaluation-packets/${packetId}/${suffix[action]}`;
          body = parseEvaluationJson(fields[action]);
        }
        const response = await fetch(endpoint, {
          method: "POST",
          headers: {"content-type": "application/json"},
          body: JSON.stringify(body)
        });
        const payload = await response.json();
        evaluationResult.textContent = JSON.stringify(payload, null, 2);
        if (payload.packet?.packet_id) evaluationPacketIdInput.value = payload.packet.packet_id;
        evaluationStatus.textContent = response.ok
          ? `${action} evidence retained.`
          : payload.error.message;
      } catch (error) {
        evaluationStatus.textContent = `Evaluation ${action} failed: ${error.message}`;
      } finally {
        button.disabled = false;
      }
    }

    /**
     * Inputs: none; reads the visible exact evaluation packet UUID.
     * Functionality: requests a fresh non-averaged decision with blockers, costs, hashes, and
     * human-check state while preserving blinded identities until ratings have locked.
     * Outputs: Promise<void> after decision evidence and terminal/incomplete status are shown.
     * Failures: catches missing packet identity, transport errors, and malformed responses.
     */
    async function inspectEvaluationDecision() {
      const packetId = evaluationPacketIdInput.value.trim();
      if (!packetId) {
        evaluationStatus.textContent = "Enter an evaluation packet ID first.";
        return;
      }
      inspectEvaluationDecisionButton.disabled = true;
      try {
        const response = await fetch(`/api/evaluation-packets/${packetId}`);
        const payload = await response.json();
        evaluationResult.textContent = JSON.stringify(payload, null, 2);
        evaluationStatus.textContent = response.ok
          ? `Decision status: ${payload.decision.status}.`
          : payload.error.message;
      } catch (error) {
        evaluationStatus.textContent = `Decision inspection failed: ${error.message}`;
      } finally {
        inspectEvaluationDecisionButton.disabled = false;
      }
    }

    importButton.addEventListener("click", async () => {
      const file = fileInput.files[0];
      if (!file) { status.textContent = "Choose a PDF first."; return; }
      importButton.disabled = true;
      status.textContent = "Validating and scanning the Source Document…";
      try {
        const headers = { "content-type": "application/pdf", "x-source-filename": file.name };
        if (editionInput.value) headers["x-source-edition-of"] = editionInput.value;
        const response = await fetch("/api/book-workspaces/import", {
          method: "POST", headers, body: file
        });
        const payload = await response.json();
        result.textContent = JSON.stringify(payload, null, 2);
        status.textContent = response.ok
          ? (payload.reopened ? "Existing Book Workspace reopened." : "Book Workspace created.")
          : payload.error.message;
        if (response.ok) {
          await refreshWorkspaces();
          activeWorkspaceInput.value = payload.workspace.workspace_id;
          await loadChapterCatalog(payload.workspace.workspace_id);
        }
      } catch (error) {
        status.textContent = `Import failed: ${error.message}`;
      } finally {
        importButton.disabled = false;
      }
    });

    chapterInput.addEventListener("change", renderChapterSelection);
    confirmChapterButton.addEventListener("click", submitChapterPlan);
    inspectWorkspaceButton.addEventListener("click", inspectRetainedWorkspace);
    generateEpisodeButton.addEventListener("click", submitEpisodeGeneration);
    reviewWarningInput.addEventListener("change", renderReviewWarning);
    applyReviewDecisionButton.addEventListener("click", submitReviewDecision);
    applyRecoveryActionButton.addEventListener("click", submitGenerationJobAction);
    generateNarrationCandidateButton.addEventListener("click", submitNarrationCandidate);
    refreshNarrationCandidatesButton.addEventListener("click", () => {
      refreshNarrationCandidates().catch((error) => {
        narrationStatus.textContent = `Narration refresh failed: ${error.message}`;
      });
    });
    inspectNarrationCandidateButton.addEventListener("click", inspectNarrationCandidate);
    applyNarrationDecisionButton.addEventListener("click", submitNarrationDecision);
    generateProviderEpisodeButton.addEventListener("click", submitProviderGeneration);
    applyPaidDecisionButton.addEventListener("click", submitPaidDecision);
    approveDeliveryDestinationButton.addEventListener("click", submitDeliveryConfiguration);
    inspectCompleteResultButton.addEventListener("click", inspectCompleteEpisode);
    deliverEpisodeButton.addEventListener("click", submitEpisodeDelivery);
    refreshEpisodesButton.addEventListener("click", refreshGenerationView);
    freezeEvaluationPacketButton.addEventListener(
      "click", () => submitEvaluationAction("freeze")
    );
    submitEvaluationRunButton.addEventListener("click", () => submitEvaluationAction("run"));
    lockBlindRatingsButton.addEventListener(
      "click", () => submitEvaluationAction("ratings")
    );
    recordManualAcceptanceButton.addEventListener(
      "click", () => submitEvaluationAction("manual")
    );
    inspectEvaluationDecisionButton.addEventListener("click", inspectEvaluationDecision);

    refreshWorkspaces().catch((error) => {
      status.textContent = `Could not list prior editions: ${error.message}`;
    });
  </script>
</body>
</html>"""
