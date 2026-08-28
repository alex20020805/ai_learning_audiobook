"""HTTP application boundary for the private Local Orchestrator."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from ai_learning_audiobook.delivery_service import (
    DeliveryRejected,
    configure_delivery,
    deliver_episode,
    emit_status_notification,
    list_notifications,
    read_complete_episode_result,
    read_delivery_configuration,
)
from ai_learning_audiobook.evaluation_service import (
    EvaluationRejected,
    evaluation_decision,
    freeze_evaluation_packet,
    lock_blind_ratings,
    public_evaluation_packet,
    record_manual_acceptance,
    submit_evaluation_run,
)
from ai_learning_audiobook.generation_service import (
    GenerationRejected,
    cancel_generation_job,
    generate_episode,
    list_retained_episodes,
    queue_view,
    read_generation_job,
    read_generation_queue,
    read_retained_episode,
    resolve_generation_warning,
    retained_audio_path,
    retry_generation_job,
    supersede_generation_job,
)
from ai_learning_audiobook.import_service import (
    SourceRejected,
    import_source_document_content,
    list_published_book_workspaces,
)
from ai_learning_audiobook.narration_service import (
    NarrationTextRunner,
    decide_narration_candidate,
    generate_narration_candidate,
    invoke_local_qwen,
    list_narration_candidates,
    read_approved_narration_script,
    read_narration_candidate,
)
from ai_learning_audiobook.planning_service import (
    PlanningRejected,
    confirm_chapter_plan,
    inspect_chapter_catalog,
    read_planning_state,
)
from ai_learning_audiobook.provider_service import (
    ProviderRejected,
    decide_paid_approval,
    generate_provider_routed_episode,
    retained_m4a_path,
)
from ai_learning_audiobook.tracing import TraceRun, current_run, read_trace, traced
from ai_learning_audiobook.web import PRIVATE_APPLICATION_HTML


class ChapterPlanRequest(BaseModel):
    """Strict HTTP input for one confirmed Source Chapter planning request."""

    model_config = ConfigDict(extra="forbid", strict=True)

    heading_index: int
    start_physical_page: int
    end_physical_page: int
    minimum_minutes: float = 15.0
    maximum_minutes: float = 25.0
    allow_cross_chapter: bool = False
    approve_short_tail: bool = False
    boundary_note: str = ""


class EpisodeGenerationRequest(BaseModel):
    """Strict HTTP input for one deterministic Episode Generation Job."""

    model_config = ConfigDict(extra="forbid", strict=True)

    plan_id: str
    session_number: int
    pause_after_stage: str | None = None


class WarningDecisionRequest(BaseModel):
    """Strict HTTP input for one exact extraction-warning decision."""

    model_config = ConfigDict(extra="forbid", strict=True)

    action: str
    correction_text: str = ""


class GenerationJobActionRequest(BaseModel):
    """Strict HTTP input for cancellation, retry, or supersession of one job."""

    model_config = ConfigDict(extra="forbid", strict=True)

    action: str
    workspace_id: str | None = None
    plan_id: str | None = None
    session_number: int | None = None
    pause_after_stage: str | None = None


class ProviderGenerationRequest(BaseModel):
    """Strict HTTP input for one stage-routed provider Episode evaluation."""

    model_config = ConfigDict(extra="forbid", strict=True)

    plan_id: str
    session_number: int
    text_route: str
    speech_route: str
    run_mode: str = "contract_test"
    operator_action: bool = False


class PaidApprovalDecisionRequest(BaseModel):
    """Strict HTTP input for one exact paid provider approval decision."""

    model_config = ConfigDict(extra="forbid", strict=True)

    approve: bool
    override_budget: bool = False


class NarrationCandidateRequest(BaseModel):
    """Strict HTTP input for one explicit real text-model narration candidate."""

    model_config = ConfigDict(extra="forbid", strict=True)

    episode_id: str
    text_route: str
    run_mode: str
    operator_action: bool


class NarrationDecisionRequest(BaseModel):
    """Strict HTTP input for one immutable narration candidate decision."""

    model_config = ConfigDict(extra="forbid", strict=True)

    approve: bool
    supersede: bool = False


class DeliveryConfigurationRequest(BaseModel):
    """Strict HTTP input for one explicitly approved delivery destination."""

    model_config = ConfigDict(extra="forbid", strict=True)

    destination: str
    notification_mode: str = "in_app"


class EvaluationPacketRequest(BaseModel):
    """Strict HTTP input for freezing the three-slice pilot packet."""

    model_config = ConfigDict(extra="forbid", strict=True)

    gold_manifest: list[dict[str, Any]]
    runtime_configuration: dict[str, Any]


class EvaluationRunRequest(BaseModel):
    """Strict HTTP input for one retained pipeline or blind-comparison run."""

    model_config = ConfigDict(extra="forbid", strict=True)

    slice_id: str
    stage: str
    blind_label: str | None = None
    input_sha256: str
    metrics: dict[str, Any]
    gates: dict[str, bool]
    artifact_ref: str
    provenance_ref: str
    trace_ref: str
    cost_usd: float = 0.0
    cost_override_ref: str | None = None
    reviewer_notes: str
    failures: list[dict[str, Any]] = Field(default_factory=list)
    verified_regression_case_refs: list[str] = Field(default_factory=list)


class BlindRatingsRequest(BaseModel):
    """Strict HTTP input for locking complete owner ratings and a blinded route rule."""

    model_config = ConfigDict(extra="forbid", strict=True)

    ratings: list[dict[str, Any]]
    routing_rule: dict[str, str]


class ManualAcceptanceRequest(BaseModel):
    """Strict HTTP input for learner-only endurance and offline iPhone evidence."""

    model_config = ConfigDict(extra="forbid", strict=True)

    confirmed_by: str
    endurance: dict[str, Any]
    iphone_offline_playback: dict[str, Any]


def evaluation_rejection_response(error: EvaluationRejected) -> JSONResponse:
    """Translate one evaluation-domain rejection into its stable traced HTTP envelope.

    Inputs:
        error: EvaluationRejected carrying public code, message, details, and status.
    Functionality:
        Adds the active request correlation identifier without exposing private evidence.
    Outputs:
        JSONResponse matching the application's other stable domain-error contracts.
    Failures:
        Raises when invoked outside an active trace or when response serialization fails.
    """
    return JSONResponse(
        status_code=error.status_code,
        content={
            "run_id": current_run().run_id,
            "error": {"code": error.code, "message": error.message, "details": error.details},
        },
    )


def narration_rejection_response(error: GenerationRejected) -> JSONResponse:
    """Translate one narration-domain rejection into the stable traced HTTP envelope.

    Inputs:
        error: Narration-domain or prerequisite rejection with public code, details, and status.
    Functionality:
        Adds the active Orchestrator Run identity without exposing source or model output.
    Outputs:
        Stable JSON domain-error response.
    Failures:
        Raises when invoked outside an active trace or when serialization fails.
    """
    return JSONResponse(
        status_code=error.status_code,
        content={
            "run_id": current_run().run_id,
            "error": {"code": error.code, "message": error.message, "details": error.details},
        },
    )


def create_app(
    data_root: Path, *, narration_text_runner: NarrationTextRunner | None = None
) -> FastAPI:
    """Create the private Local Orchestrator HTTP application.

    Inputs:
        data_root: Writable directory that exclusively contains pilot application data.
        narration_text_runner: Optional external real-text boundary used by isolated HTTP tests;
            production defaults to the qualified loopback Qwen adapter.
    Functionality:
        Configures the loopback-oriented API, durable request tracing, and Book Workspace
        persistence so production and tests cannot share state accidentally.
    Outputs:
        A configured FastAPI application suitable for an ASGI server or test client.
    Failures:
        Raises an operating-system error if the data or run roots cannot be created.
    """
    data_root.mkdir(parents=True, exist_ok=True)
    runs_root = data_root / "runs"
    runs_root.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="AI Learning Audiobook Local Orchestrator")
    selected_narration_runner = narration_text_runner or invoke_local_qwen

    @app.middleware("http")
    async def trace_http_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Trace one HTTP request from bounded input through terminal response.

        Inputs:
            request: Incoming Local Orchestrator HTTP request.
            call_next: ASGI callback that invokes the selected downstream route.
        Functionality:
            Creates a durable run, records safe request metadata, propagates correlation,
            records terminal status, and exposes the run identifier as a response header.
        Outputs:
            The downstream HTTP response with an `x-run-id` correlation header.
        Failures:
            Records and re-raises downstream failures after finalizing the run as failed.
        Callback contract:
            `call_next` accepts the original Request and asynchronously returns one Response;
            any exception is recorded and propagated unchanged.
        """
        run = TraceRun(runs_root)
        request_body = await request.body()
        safe_headers = {
            key: value
            for key, value in request.headers.items()
            if key.casefold()
            in {
                "content-type",
                "content-length",
                "x-source-filename",
                "x-source-edition-of",
            }
        }
        with run.activate():
            middleware_span = run.run_id + ":http"
            run.record(
                "function_started",
                function="trace_http_request",
                span_id=middleware_span,
                inputs={"method": request.method, "path": request.url.path},
            )
            try:
                with run.correlate_children(middleware_span):
                    run.record(
                        "request_received",
                        method=request.method,
                        path=request.url.path,
                        headers=safe_headers,
                        body=request_body,
                    )
                    response = await call_next(request)
                    run.record(
                        "request_completed",
                        method=request.method,
                        path=request.url.path,
                        status_code=response.status_code,
                    )
                run.record(
                    "function_completed",
                    function="trace_http_request",
                    span_id=middleware_span,
                    output={"status_code": response.status_code},
                )
                run.finish("completed")
            except Exception as error:
                run.record(
                    "function_failed",
                    function="trace_http_request",
                    span_id=middleware_span,
                    error_type=type(error).__name__,
                    error=str(error),
                )
                run.finish("failed")
                raise
        response.headers["x-run-id"] = run.run_id
        return response

    @app.get("/")
    @traced
    async def show_private_application() -> HTMLResponse:
        """Render the private Ticket 01 Source Document import surface.

        Inputs:
            None.
        Functionality:
            Presents source selection, explicit prior-edition linkage, status, and structured
            Book Workspace evidence while using the public HTTP boundary for all data.
        Outputs:
            An HTML response containing the self-contained private browser application.
        Failures:
            Does not perform filesystem or provider work and has no expected domain failure.
        """
        return HTMLResponse(PRIVATE_APPLICATION_HTML)

    @app.post("/api/book-workspaces/import")
    @traced
    async def import_source_document(
        request: Request,
        source_bytes: Annotated[bytes, Body(media_type="application/pdf")],
    ) -> JSONResponse:
        """Import native PDF bytes into a persistent Book Workspace.

        Inputs:
            request: HTTP request carrying filename and optional explicit edition lineage.
            source_bytes: Complete raw PDF body supplied by FastAPI's public request parser.
        Functionality:
            Delegates immutable identity, validation, scan, and atomic publication to the
            import service and exposes stable learner-facing rejection errors.
        Outputs:
            A JSON response containing run identity and the Book Workspace representation.
        Failures:
            Converts SourceRejected into HTTP 422 and propagates unexpected storage errors.
        """
        filename = request.headers.get("x-source-filename", "source.pdf")
        edition_of = request.headers.get("x-source-edition-of")
        try:
            outcome = import_source_document_content(
                data_root=data_root,
                source_bytes=source_bytes,
                filename=filename,
                edition_of=edition_of,
            )
        except SourceRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            return JSONResponse(
                status_code=422,
                content={
                    "run_id": current_run().run_id,
                    "error": {"code": error.code, "message": error.message},
                },
            )
        return JSONResponse(
            status_code=200 if outcome["reopened"] else 201,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.get("/api/book-workspaces")
    @traced
    async def list_book_workspaces() -> JSONResponse:
        """List every successfully published Book Workspace.

        Inputs:
            None.
        Functionality:
            Reads public workspace records while ignoring uncommitted temporary artifacts.
        Outputs:
            A JSON response containing zero or more Book Workspace representations.
        Failures:
            Propagates filesystem or JSON errors if retained application data is corrupt.
        """
        return JSONResponse(content={"workspaces": list_published_book_workspaces(data_root)})

    @app.get("/api/book-workspaces/{workspace_id}/chapters")
    @traced
    async def get_chapter_catalog(workspace_id: str) -> JSONResponse:
        """Inspect detected chapter boundaries and adjacent page evidence.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
        Functionality:
            Loads bounded page previews, printed/physical references, neighboring headings,
            and suggested spans without starting detailed extraction.
        Outputs:
            JSON chapter catalog or a stable local error response.
        Failures:
            Converts PlanningRejected into its declared HTTP status and propagates unexpected
            retained-source or filesystem failures.
        """
        try:
            catalog = inspect_chapter_catalog(data_root, workspace_id)
        except PlanningRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, **catalog})

    @app.post("/api/book-workspaces/{workspace_id}/plans")
    @traced
    async def confirm_source_chapter(
        workspace_id: str, plan_request: ChapterPlanRequest
    ) -> JSONResponse:
        """Confirm one adjusted chapter span and produce its provisional Learning Plan.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
            plan_request: Strict JSON selection, duration policy, and approval request.
        Functionality:
            Validates learner choices, runs span-scoped detailed extraction, packs atomic
            Source Index nodes, and persists immutable plan evidence.
        Outputs:
            HTTP 201 for a confirmed plan, 409 for a visible approval/structure gate, or a
            stable domain error response.
        Failures:
            Converts PlanningRejected into its declared HTTP status and propagates unexpected
            extraction, JSON, or filesystem failures.
        """
        try:
            outcome = confirm_chapter_plan(
                data_root,
                workspace_id,
                heading_index=plan_request.heading_index,
                start_physical_page=plan_request.start_physical_page,
                end_physical_page=plan_request.end_physical_page,
                minimum_minutes=plan_request.minimum_minutes,
                maximum_minutes=plan_request.maximum_minutes,
                allow_cross_chapter=plan_request.allow_cross_chapter,
                approve_short_tail=plan_request.approve_short_tail,
                boundary_note=plan_request.boundary_note,
            )
        except PlanningRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        status = str(outcome["plan"]["status"])
        return JSONResponse(
            status_code=201 if status == "confirmed" else 409,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.get("/api/book-workspaces/{workspace_id}/planning")
    @traced
    async def get_planning_state(workspace_id: str) -> JSONResponse:
        """Inspect current duration policy and immutable Learning Plan history.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
        Functionality:
            Reads the replace-safe planning pointer and every referenced plan artifact.
        Outputs:
            JSON planning state or a stable local error response.
        Failures:
            Converts PlanningRejected into its declared HTTP status and propagates retained
            artifact corruption or filesystem failures.
        """
        try:
            planning = read_planning_state(data_root, workspace_id)
        except PlanningRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, **planning})

    @app.post("/api/book-workspaces/{workspace_id}/episodes")
    @traced
    async def start_episode_generation(
        workspace_id: str, generation_request: EpisodeGenerationRequest
    ) -> JSONResponse:
        """Generate one retained verbatim Episode through deterministic fake adapters.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
            generation_request: Strict confirmed plan and Listening Session selection.
        Functionality:
            Creates a versioned pinned job, advances it through the durable FIFO lifecycle,
            validates every required artifact, and publishes only a complete ready Episode.
        Outputs:
            HTTP 201 with bounded Episode, job, and queue evidence or a stable rejection.
        Failures:
            Converts GenerationRejected into its declared HTTP response and propagates
            unexpected filesystem, JSON, audio, or trace failures.
        """
        try:
            outcome = generate_episode(
                data_root,
                workspace_id,
                plan_id=generation_request.plan_id,
                session_number=generation_request.session_number,
                pause_after_stage=generation_request.pause_after_stage,
            )
        except GenerationRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            emit_status_notification(
                data_root,
                event_type="failure",
                job_id=None,
                episode_id=None,
                message="Episode generation failed; inspect the correlated run for recovery.",
            )
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        paused = outcome.get("episode") is None
        review_paused = outcome.get("review") is not None
        if review_paused:
            emit_status_notification(
                data_root,
                event_type="review",
                job_id=str(outcome["job"]["job_id"]),
                episode_id=None,
                message="Extraction evidence needs review before generation can continue.",
            )
        elif not paused:
            emit_status_notification(
                data_root,
                event_type="readiness",
                job_id=str(outcome["job"]["job_id"]),
                episode_id=str(outcome["episode"]["episode_id"]),
                message="Episode is ready for local inspection.",
            )
        return JSONResponse(
            status_code=409 if review_paused else (202 if paused else 201),
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.get("/api/generation-jobs/{job_id}")
    @traced
    async def get_generation_job(job_id: str) -> JSONResponse:
        """Inspect one durable Generation Job and its extraction-review evidence.

        Inputs:
            job_id: Exact Generation Job UUID returned by generation or queue inspection.
        Functionality:
            Resolves the job through the shared FIFO and exposes its review and queue state.
        Outputs:
            JSON job evidence or a stable missing/unsafe identifier response.
        Failures:
            Converts GenerationRejected into its declared HTTP response and propagates
            retained JSON corruption.
        """
        try:
            outcome = read_generation_job(data_root, job_id)
        except GenerationRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, **outcome})

    @app.post("/api/generation-jobs/{job_id}/actions")
    @traced
    async def act_on_generation_job(
        job_id: str, action_request: GenerationJobActionRequest
    ) -> JSONResponse:
        """Cancel, retry, or supersede one exact durable Generation Job.

        Inputs:
            job_id: Exact Generation Job UUID selected from the durable queue.
            action_request: Strict action, optional replacement inputs, and optional pause gate.
        Functionality:
            Delegates state-safe cancellation, exact-pin retry, or terminal-first supersession
            and returns the resulting bounded job, checkpoint, Episode, and queue evidence.
        Outputs:
            HTTP 200 for cancellation, 201 for ready replacement, 202 for checkpoint pause,
            or a stable domain rejection.
        Failures:
            Converts GenerationRejected into its declared response and propagates unexpected
            persistence, hashing, copy, or trace failures.
        """
        try:
            if action_request.action == "cancel":
                outcome = cancel_generation_job(data_root, job_id)
            elif action_request.action == "retry":
                outcome = retry_generation_job(
                    data_root,
                    job_id,
                    workspace_id=action_request.workspace_id,
                    plan_id=action_request.plan_id,
                    session_number=action_request.session_number,
                    pause_after_stage=action_request.pause_after_stage,
                )
            elif action_request.action == "supersede":
                outcome = supersede_generation_job(
                    data_root,
                    job_id,
                    workspace_id=action_request.workspace_id,
                    plan_id=action_request.plan_id,
                    session_number=action_request.session_number,
                    pause_after_stage=action_request.pause_after_stage,
                )
            else:
                raise GenerationRejected(
                    "invalid_job_action", "Select cancel, retry, or supersede."
                )
        except GenerationRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        status_code = (
            200
            if action_request.action == "cancel"
            else (201 if outcome.get("episode") is not None else 202)
        )
        return JSONResponse(
            status_code=status_code,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.post("/api/generation-jobs/{job_id}/warnings/{warning_id}/decisions")
    @traced
    async def decide_generation_warning(
        job_id: str, warning_id: str, decision_request: WarningDecisionRequest
    ) -> JSONResponse:
        """Resolve, rerun, or cancel one exact version-pinned extraction warning.

        Inputs:
            job_id: Paused Generation Job UUID.
            warning_id: Exact warning identity exposed by that job's review artifact.
            decision_request: Strict action and optional replacement source text.
        Functionality:
            Enforces severity-specific actions, persists immutable decision evidence, and
            continues through a causally linked job only when the outcome is safe.
        Outputs:
            HTTP 201 for ready continuation, 200 for cancellation, 409 for another review,
            or a stable rejection explaining why an action is unsafe.
        Failures:
            Converts GenerationRejected into its declared HTTP response and propagates
            unexpected persistence, trace, generation, or validation failures.
        """
        try:
            outcome = resolve_generation_warning(
                data_root,
                job_id,
                warning_id,
                action=decision_request.action,
                correction_text=decision_request.correction_text,
            )
        except GenerationRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        if outcome.get("job", {}).get("status") == "cancelled":
            status_code = 200
        elif outcome.get("episode") is None:
            status_code = 409
        else:
            status_code = 201
        return JSONResponse(
            status_code=status_code,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.post("/api/book-workspaces/{workspace_id}/narration-candidates")
    @traced
    async def post_narration_candidate(
        workspace_id: str, candidate_request: NarrationCandidateRequest
    ) -> JSONResponse:
        """Generate one real source-grounded narration candidate without synthesizing speech.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
            candidate_request: Ready Episode, local text route, real mode, and explicit action.
        Functionality:
            Invokes the selected external text boundary, validates its source fidelity and
            provenance, and retains a complete candidate for separate learner review.
        Outputs:
            HTTP 201 with the reviewable immutable candidate or a stable rejection.
        Failures:
            Converts NarrationRejected into its declared response and propagates unexpected I/O.
        """
        try:
            candidate = generate_narration_candidate(
                data_root,
                workspace_id,
                episode_id=candidate_request.episode_id,
                text_route=candidate_request.text_route,
                run_mode=candidate_request.run_mode,
                operator_action=candidate_request.operator_action,
                text_runner=selected_narration_runner,
            )
        except GenerationRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            return narration_rejection_response(error)
        return JSONResponse(
            status_code=201,
            content={"run_id": current_run().run_id, "candidate": candidate},
        )

    @app.get(
        "/api/book-workspaces/{workspace_id}/narration-candidates/{candidate_id}"
    )
    @traced
    async def get_narration_candidate(workspace_id: str, candidate_id: str) -> JSONResponse:
        """Return one retained narration candidate and its separate decision evidence.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
            candidate_id: Exact narration candidate UUID.
        Functionality:
            Loads the immutable candidate and optional decision without invoking a provider.
        Outputs:
            HTTP 200 inspectable evidence or a stable not-found rejection.
        Failures:
            Converts NarrationRejected and propagates unexpected persistence corruption.
        """
        try:
            outcome = read_narration_candidate(data_root, workspace_id, candidate_id)
        except GenerationRejected as error:
            return narration_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, **outcome})

    @app.get("/api/book-workspaces/{workspace_id}/narration-candidates")
    @traced
    async def get_narration_candidates(workspace_id: str) -> JSONResponse:
        """List reload-safe narration candidate summaries without returning source text.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
        Functionality:
            Lists retained candidates and their effective decision status for browser recovery.
        Outputs:
            HTTP 200 ordered candidate summaries or a stable identity rejection.
        Failures:
            Converts NarrationRejected and propagates unexpected persistence corruption.
        """
        try:
            candidates = list_narration_candidates(data_root, workspace_id)
        except GenerationRejected as error:
            return narration_rejection_response(error)
        return JSONResponse(
            content={"run_id": current_run().run_id, "candidates": candidates}
        )

    @app.post("/api/narration-candidates/{candidate_id}/decisions")
    @traced
    async def post_narration_candidate_decision(
        candidate_id: str, decision_request: NarrationDecisionRequest
    ) -> JSONResponse:
        """Approve or reject one exact narration candidate without mutating the candidate.

        Inputs:
            candidate_id: Exact narration candidate UUID.
            decision_request: Strict approval and explicit supersession booleans.
        Functionality:
            Persists an immutable decision and atomically points Speech Synthesis at an approved
            script; exact repeated decisions are idempotent and conflicting decisions fail.
        Outputs:
            HTTP 200 candidate, decision, and optional approved-script evidence.
        Failures:
            Converts NarrationRejected and propagates unexpected persistence corruption.
        """
        try:
            outcome = decide_narration_candidate(
                data_root,
                candidate_id,
                approve=decision_request.approve,
                supersede=decision_request.supersede,
            )
        except GenerationRejected as error:
            return narration_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, **outcome})

    @app.get("/api/book-workspaces/{workspace_id}/approved-narration-script")
    @traced
    async def get_approved_narration_script(workspace_id: str) -> JSONResponse:
        """Return the exact script currently frozen for later Speech Synthesis.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
        Functionality:
            Reads the fixed approval pointer and its complete source-linked script evidence.
        Outputs:
            HTTP 200 approved script or a stable not-found rejection.
        Failures:
            Converts NarrationRejected and propagates unexpected persistence corruption.
        """
        try:
            approved_script = read_approved_narration_script(data_root, workspace_id)
        except GenerationRejected as error:
            return narration_rejection_response(error)
        return JSONResponse(
            content={"run_id": current_run().run_id, "approved_script": approved_script}
        )

    @app.post("/api/book-workspaces/{workspace_id}/provider-episodes")
    @traced
    async def start_provider_episode_generation(
        workspace_id: str, provider_request: ProviderGenerationRequest
    ) -> JSONResponse:
        """Generate through selected provider routes or pause before separately billed use.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
            provider_request: Strict plan/session, stage routes, run mode, and operator consent.
        Functionality:
            Executes provider-neutral contracts in offline test mode, gates real evaluation on an
            explicit action, and returns exact paid approval evidence before any metered attempt.
        Outputs:
            HTTP 201 ready provider Episode, 409 awaiting approval, or stable rejection.
        Failures:
            Converts ProviderRejected into its declared response and propagates unexpected
            persistence, provider, audio encoding, or trace failures.
        """
        try:
            outcome = generate_provider_routed_episode(
                data_root,
                workspace_id,
                plan_id=provider_request.plan_id,
                session_number=provider_request.session_number,
                text_route=provider_request.text_route,
                speech_route=provider_request.speech_route,
                run_mode=provider_request.run_mode,
                operator_action=provider_request.operator_action,
            )
        except ProviderRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            emit_status_notification(
                data_root,
                event_type="failure",
                job_id=None,
                episode_id=None,
                message="Provider routing stopped safely; inspect the correlated run.",
            )
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        if outcome.get("approval"):
            emit_status_notification(
                data_root,
                event_type="paid_approval",
                job_id=str(outcome["job"]["job_id"]),
                episode_id=None,
                message="One exact provider attempt is awaiting paid approval.",
            )
        else:
            emit_status_notification(
                data_root,
                event_type="readiness",
                job_id=str(outcome["job"]["job_id"]),
                episode_id=str(outcome["episode"]["episode_id"]),
                message="Provider-routed Episode is ready for inspection and delivery.",
            )
        return JSONResponse(
            status_code=409 if outcome.get("approval") else 201,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.post("/api/provider-approvals/{approval_id}/decisions")
    @traced
    async def decide_provider_approval(
        approval_id: str, decision_request: PaidApprovalDecisionRequest
    ) -> JSONResponse:
        """Decline or authorize one exact separately billed provider attempt.

        Inputs:
            approval_id: Exact approval UUID returned by a paused provider-routed job.
            decision_request: Strict approval and explicit budget-override booleans.
        Functionality:
            Enforces pending, budget, and one-attempt rules before continuing through a linked
            provider Generation Job or closing the paused job without paid use.
        Outputs:
            HTTP 201 ready paid result, 200 declined state, or stable rejection.
        Failures:
            Converts ProviderRejected into its declared response and propagates unexpected
            persistence, adapter, audio encoding, and trace failures.
        """
        try:
            outcome = decide_paid_approval(
                data_root,
                approval_id,
                approve=decision_request.approve,
                override_budget=decision_request.override_budget,
            )
        except ProviderRejected as error:
            current_run().record("validation_completed", outcome="rejected", error_code=error.code)
            emit_status_notification(
                data_root,
                event_type="failure",
                job_id=None,
                episode_id=None,
                message="Paid provider decision did not continue; inspect the approval evidence.",
            )
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        if outcome.get("episode"):
            emit_status_notification(
                data_root,
                event_type="readiness",
                job_id=str(outcome["job"]["job_id"]),
                episode_id=str(outcome["episode"]["episode_id"]),
                message="Approved provider attempt completed; Episode is ready.",
            )
        return JSONResponse(
            status_code=201 if outcome.get("episode") else 200,
            content={"run_id": current_run().run_id, **outcome},
        )

    @app.get("/api/generation-queue")
    @traced
    async def get_generation_queue() -> JSONResponse:
        """Inspect the single durable FIFO Episode-generation queue.

        Inputs:
            None.
        Functionality:
            Loads ordered queue history and computes the current active-job count.
        Outputs:
            JSON queue evidence with at most one active job under valid operation.
        Failures:
            Propagates filesystem or JSON errors when retained queue state is corrupt.
        """
        return JSONResponse(
            content={
                "run_id": current_run().run_id,
                "queue": queue_view(read_generation_queue(data_root)),
            }
        )

    @app.put("/api/delivery-configuration")
    @traced
    async def put_delivery_configuration(
        configuration_request: DeliveryConfigurationRequest,
    ) -> JSONResponse:
        """Approve one exact copy-only output folder and notification behavior.

        Inputs:
            configuration_request: Strict absolute destination and notification mode selection.
        Functionality:
            Revalidates a canonical existing non-link directory and persists explicit local
            approval without writing or scanning destination content.
        Outputs:
            HTTP 200 with retained delivery configuration or stable rejection.
        Failures:
            Converts DeliveryRejected into its declared response and propagates unexpected writes.
        """
        try:
            configuration = configure_delivery(
                data_root,
                destination=configuration_request.destination,
                notification_mode=configuration_request.notification_mode,
            )
        except DeliveryRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(
            content={"run_id": current_run().run_id, "configuration": configuration}
        )

    @app.get("/api/delivery-configuration")
    @traced
    async def get_delivery_configuration() -> JSONResponse:
        """Inspect the currently approved delivery destination and capability claims.

        Inputs:
            None.
        Functionality:
            Reads and revalidates the exact approved configuration without touching its contents.
        Outputs:
            JSON configuration or stable unconfigured/changed response.
        Failures:
            Converts DeliveryRejected into its declared response and propagates corrupt JSON.
        """
        try:
            configuration = read_delivery_configuration(data_root)
        except DeliveryRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(
            content={"run_id": current_run().run_id, "configuration": configuration}
        )

    @app.post("/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries")
    @traced
    async def post_episode_delivery(workspace_id: str, episode_id: str) -> JSONResponse:
        """Copy one complete M4A to the approved destination and update plan progress.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
            episode_id: Exact ready provider-routed Episode identity.
        Functionality:
            Delegates copy-only atomic delivery, hash verification, honest offline claim,
            idempotent retry, session completion, next unlock, and status notification.
        Outputs:
            HTTP 201 delivered outcome or stable actionable failure with local result preserved.
        Failures:
            Converts DeliveryRejected into its declared response and propagates unexpected I/O.
        """
        try:
            outcome = deliver_episode(data_root, workspace_id, episode_id)
        except (DeliveryRejected, GenerationRejected) as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(status_code=201, content={"run_id": current_run().run_id, **outcome})

    @app.get("/api/book-workspaces/{workspace_id}/episodes/{episode_id}/result")
    @traced
    async def get_complete_episode_result(workspace_id: str, episode_id: str) -> JSONResponse:
        """Inspect a complete Episode, trust evidence, delivery history, and progress.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
            episode_id: Exact retained Episode identity.
        Functionality:
            Assembles local transcript/page references, transformations, validation, provider,
            cost, M4A, trace, delivery, offline-claim, and unlock evidence in one response.
        Outputs:
            Complete structured JSON result or a stable missing/unsafe artifact response.
        Failures:
            Converts GenerationRejected/DeliveryRejected and propagates unexpected JSON errors.
        """
        try:
            result = read_complete_episode_result(data_root, workspace_id, episode_id)
        except (DeliveryRejected, GenerationRejected) as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, **result})

    @app.get("/api/notifications")
    @traced
    async def get_notifications() -> JSONResponse:
        """List source-free in-app review, approval, failure, readiness, and delivery status.

        Inputs:
            None.
        Functionality:
            Reads retained notification records without invoking the optional macOS surface.
        Outputs:
            JSON list ordered by retained creation timestamp and notification identity.
        Failures:
            Propagates filesystem and JSON corruption errors.
        """
        return JSONResponse(
            content={"run_id": current_run().run_id, "notifications": list_notifications(data_root)}
        )

    @app.get("/api/book-workspaces/{workspace_id}/episodes")
    @traced
    async def get_retained_episodes(workspace_id: str) -> JSONResponse:
        """List complete ready Episodes retained in one Book Workspace.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
        Functionality:
            Reads only atomically published Episode records and ignores partial job work.
        Outputs:
            JSON list of retained ready Episode summaries.
        Failures:
            Converts GenerationRejected into a stable response and propagates corrupt JSON.
        """
        try:
            episodes = list_retained_episodes(data_root, workspace_id)
        except GenerationRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, "episodes": episodes})

    @app.get("/api/book-workspaces/{workspace_id}/episodes/{episode_id}")
    @traced
    async def get_retained_episode(workspace_id: str, episode_id: str) -> JSONResponse:
        """Inspect a ready Episode and every structured trust artifact.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
            episode_id: Exact content-derived Episode identity.
        Functionality:
            Loads the current job plus script, transcript, transformations, coverage,
            validation, provenance, and cost evidence without embedding binary audio.
        Outputs:
            JSON complete Episode evidence or a stable missing-identity response.
        Failures:
            Converts GenerationRejected into its declared HTTP response and propagates JSON
            corruption for incomplete retained artifacts.
        """
        try:
            episode = read_retained_episode(data_root, workspace_id, episode_id)
        except GenerationRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return JSONResponse(content={"run_id": current_run().run_id, **episode})

    @app.get("/api/book-workspaces/{workspace_id}/episodes/{episode_id}/audio")
    @traced
    async def get_retained_episode_audio(workspace_id: str, episode_id: str) -> Response:
        """Stream one retained validated deterministic WAV artifact.

        Inputs:
            workspace_id: Exact hash-keyed Book Workspace identity.
            episode_id: Exact content-derived Episode identity.
        Functionality:
            Resolves only the published current job audio and returns it with a fixed MIME type.
        Outputs:
            FileResponse for valid audio or a stable JSON rejection response.
        Failures:
            Converts GenerationRejected into its declared HTTP response and propagates
            unexpected filesystem streaming errors.
        """
        try:
            path = retained_audio_path(data_root, workspace_id, episode_id)
        except GenerationRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return FileResponse(path, media_type="audio/wav", filename=f"{episode_id}.wav")

    @app.get("/api/book-workspaces/{workspace_id}/episodes/{episode_id}/m4a")
    @traced
    async def get_retained_episode_m4a(workspace_id: str, episode_id: str) -> Response:
        """Stream the current provider-routed AAC-LC/M4A delivery artifact.

        Inputs:
            workspace_id: Exact immutable Book Workspace identity.
            episode_id: Exact retained Episode identity.
        Functionality:
            Resolves only the current job's validated fixed-name M4A and delegates range-capable
            streaming to Starlette without reading binary content into traces.
        Outputs:
            FileResponse for the retained M4A or stable local JSON rejection.
        Failures:
            Converts ProviderRejected into its declared response and propagates streaming errors.
        """
        try:
            path = retained_m4a_path(data_root, workspace_id, episode_id)
        except ProviderRejected as error:
            return JSONResponse(
                status_code=error.status_code,
                content={
                    "run_id": current_run().run_id,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "details": error.details,
                    },
                },
            )
        return FileResponse(path, media_type="audio/mp4", filename=f"{episode_id}.m4a")

    @app.post("/api/book-workspaces/{workspace_id}/evaluation-packets")
    @traced
    async def post_evaluation_packet(
        workspace_id: str, packet_request: EvaluationPacketRequest
    ) -> JSONResponse:
        """Freeze complete gold evidence and runtime pins for the accepted three slices.

        Inputs:
            workspace_id: Exact immutable reference Book Workspace identity.
            packet_request: Strict gold-manifest and runtime-configuration evidence.
        Functionality:
            Validates all three accepted spans and creates private blind mappings while returning
            only the frozen public packet definition.
        Outputs:
            HTTP 201 packet envelope or stable actionable evaluation rejection.
        Failures:
            Converts EvaluationRejected and propagates unexpected persistence failures.
        """
        try:
            packet = freeze_evaluation_packet(
                data_root,
                workspace_id,
                gold_manifest=packet_request.gold_manifest,
                runtime_configuration=packet_request.runtime_configuration,
            )
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(
            status_code=201, content={"run_id": current_run().run_id, "packet": packet}
        )

    @app.get("/api/evaluation-packets/{packet_id}")
    @traced
    async def get_evaluation_packet(packet_id: str) -> JSONResponse:
        """Inspect one public packet and current decision without premature identity reveal.

        Inputs:
            packet_id: Exact evaluation packet UUID.
        Functionality:
            Loads hash-based evidence, hides the blind mapping until ratings lock, and recomputes
            the decision from immutable run, cost, regression, and manual evidence.
        Outputs:
            Public packet and decision envelope or stable missing-packet rejection.
        Failures:
            Converts EvaluationRejected and propagates corrupted retained JSON.
        """
        try:
            outcome = public_evaluation_packet(data_root, packet_id)
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, **outcome})

    @app.post("/api/evaluation-packets/{packet_id}/runs")
    @traced
    async def post_evaluation_run(
        packet_id: str, run_request: EvaluationRunRequest
    ) -> JSONResponse:
        """Retain one reproducible zero-tolerance pipeline or blinded comparison run.

        Inputs:
            packet_id: Exact frozen evaluation packet UUID.
            run_request: Strict metrics, gates, hashes, references, costs, notes, and failures.
        Functionality:
            Validates stage contracts and permanently registers every critical/major failure as a
            regression before accepting the run.
        Outputs:
            HTTP 201 retained run evidence or stable corrective rejection.
        Failures:
            Converts EvaluationRejected and propagates unexpected persistence failures.
        """
        try:
            run = submit_evaluation_run(data_root, packet_id, run_request.model_dump(mode="json"))
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(
            status_code=201, content={"run_id": current_run().run_id, "evaluation_run": run}
        )

    @app.post("/api/evaluation-packets/{packet_id}/ratings/lock")
    @traced
    async def post_blind_ratings_lock(
        packet_id: str, ratings_request: BlindRatingsRequest
    ) -> JSONResponse:
        """Lock all blinded ratings and accepted routing before revealing provider identities.

        Inputs:
            packet_id: Exact frozen evaluation packet UUID.
            ratings_request: Complete per-slice ratings and blinded text/speech routing rule.
        Functionality:
            Rejects duplicates or omissions, persists scores/notes, then reveals the private map
            and resolves the accepted stage-specific routes exactly once.
        Outputs:
            Locked ratings, reveal, and selected routes or stable corrective rejection.
        Failures:
            Converts EvaluationRejected and propagates private mapping corruption.
        """
        try:
            result = lock_blind_ratings(
                data_root,
                packet_id,
                ratings_request.ratings,
                ratings_request.routing_rule,
            )
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, **result})

    @app.post("/api/evaluation-packets/{packet_id}/manual-acceptance")
    @traced
    async def post_manual_acceptance(
        packet_id: str, acceptance_request: ManualAcceptanceRequest
    ) -> JSONResponse:
        """Record the learner-performed endurance listen and separate offline iPhone check.

        Inputs:
            packet_id: Exact frozen evaluation packet UUID.
            acceptance_request: Named learner, listen defects/notes, and offline Files evidence.
        Functionality:
            Requires a 15–25-minute accepted listen and playback from Files with networking off;
            never infers either human observation from a successful delivery copy.
        Outputs:
            Retained manual acceptance evidence or stable incomplete-check rejection.
        Failures:
            Converts EvaluationRejected and propagates unexpected persistence failures.
        """
        try:
            result = record_manual_acceptance(
                data_root, packet_id, acceptance_request.model_dump(mode="json")
            )
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, "manual_acceptance": result})

    @app.get("/api/evaluation-packets/{packet_id}/decision")
    @traced
    async def get_evaluation_decision(packet_id: str) -> JSONResponse:
        """Recompute the non-averaged pilot decision from all retained packet evidence.

        Inputs:
            packet_id: Exact frozen evaluation packet UUID.
        Functionality:
            Evaluates run repetition, identical inputs, trust gates, severe failures, costs,
            ratings, and manual checks without allowing good scores to mask one severe defect.
        Outputs:
            Reproducible decision matrix with status, blockers, costs, and evidence hashes.
        Failures:
            Converts EvaluationRejected and propagates corrupted retained JSON.
        """
        try:
            decision = evaluation_decision(data_root, packet_id)
        except EvaluationRejected as error:
            return evaluation_rejection_response(error)
        return JSONResponse(content={"run_id": current_run().run_id, "decision": decision})

    @app.get("/api/runs/{run_id}")
    @traced
    async def get_run_trace(run_id: str) -> JSONResponse:
        """Retrieve one durable run manifest and its ordered events.

        Inputs:
            run_id: Exact run identifier returned by a prior HTTP request.
        Functionality:
            Reads the target run without conflating it with this inspection request's run.
        Outputs:
            A JSON response containing the target manifest and event stream.
        Failures:
            Returns HTTP 404 for unknown or invalid run identifiers.
        """
        try:
            trace = read_trace(runs_root, run_id)
        except (FileNotFoundError, ValueError):
            return JSONResponse(
                status_code=404,
                content={"error": {"code": "run_not_found", "message": "Run not found."}},
            )
        return JSONResponse(content=trace)

    return app
