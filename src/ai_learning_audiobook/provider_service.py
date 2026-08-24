"""Provider-neutral routing, paid approval, metering, and M4A publication."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import imageio_ffmpeg  # type: ignore[import-untyped]

from ai_learning_audiobook.generation_service import (
    GenerationRejected,
    generate_episode,
    interrupt_job,
    locate_generation_job,
    persist_binary_artifact,
    persist_json_artifact,
    queue_view,
    relative_artifact_ref,
)
from ai_learning_audiobook.planning_service import atomic_write_json, stable_json_hash
from ai_learning_audiobook.tracing import current_run, record_artifact, traced

PROVIDER_CONTRACT_VERSION = "1"
PROVIDER_POLICY_VERSION = "selected-pilot-routes-v1"
EPISODE_COST_CEILING_USD = 1.0
BOOK_COST_CEILING_USD = 25.0
TEXT_ROUTES = {
    "local_llama": {
        "provider": "llama.cpp",
        "model": "qwen3.5-9b-local",
        "runtime": "llama-server-pinned-at-evaluation",
        "metered": False,
    },
    "hosted_codex_subscription": {
        "provider": "openai-codex-cli",
        "model": "configured-codex-subscription-model",
        "runtime": "codex-cli-0.145.0",
        "metered": False,
    },
    "paid_openai_text": {
        "provider": "openai-api",
        "model": "configured-structured-output-model",
        "runtime": "responses-api",
        "metered": True,
    },
}
SPEECH_ROUTES = {
    "local_kokoro": {
        "provider": "hexgrad-kokoro",
        "model": "hexgrad/Kokoro-82M-v1.0",
        "runtime": "kokoro-python-pinned-at-evaluation",
        "voice": "af_heart",
        "metered": False,
    },
    "hosted_openai_tts": {
        "provider": "openai-api",
        "model": "gpt-4o-mini-tts-2025-12-15",
        "runtime": "audio-speech-api",
        "voice": "marin",
        "metered": True,
    },
}
PAID_ESTIMATES_USD = {"paid_openai_text": 0.2, "hosted_openai_tts": 0.35}


class ProviderRejected(GenerationRejected):
    """Carry a stable provider-routing rejection through the existing HTTP adapter."""


@traced
def provider_now() -> str:
    """Return a UTC timestamp for provider attempts and approvals.

    Inputs:
        None.
    Functionality:
        Reads the system clock only when durable provider evidence needs a timestamp.
    Outputs:
        ISO-8601 UTC timestamp string.
    Failures:
        Propagates platform clock failures.
    """
    return datetime.now(UTC).isoformat()


@traced
def validate_provider_route(route: str, *, stage: str) -> dict[str, Any]:
    """Resolve one selected route through a fixed stage-specific allowlist.

    Inputs:
        route: Candidate provider route identifier from the strict HTTP request.
        stage: Either text or speech, selecting the corresponding route table.
    Functionality:
        Prevents provider confusion and arbitrary executable/model selection by browser input.
    Outputs:
        Immutable selected route configuration mapping.
    Failures:
        Raises ProviderRejected for an unknown stage or route.
    """
    table = TEXT_ROUTES if stage == "text" else SPEECH_ROUTES if stage == "speech" else None
    if table is None or route not in table:
        raise ProviderRejected(
            "invalid_provider_route",
            f"Select a supported {stage} provider route.",
            details={"stage": stage, "route": route, "allowed": sorted(table or {})},
        )
    return cast(dict[str, Any], table[route])


@traced
def build_provider_request(
    *,
    task_kind: str,
    source_packet: list[dict[str, Any]],
    prompt_template_version: str,
    output_schema_version: str,
    output_schema: dict[str, Any],
    max_output_tokens: int,
    run_mode: str,
    expected_output: dict[str, Any],
    paid_authorization_id: str | None = None,
) -> dict[str, Any]:
    """Build the canonical provider-neutral request shared by every adapter.

    Inputs:
        task_kind: Fixed model or speech stage operation.
        source_packet: Exact ordered source/script units with page and span identities.
        prompt_template_version: Immutable prompt template identifier.
        output_schema_version: Immutable portable output schema identifier.
        output_schema: Conservative JSON Schema enforced again by the application.
        max_output_tokens: Positive provider output ceiling.
        run_mode: Contract-test or explicit real-evaluation mode.
        expected_output: Deterministic validated output used by the test adapter.
        paid_authorization_id: Optional exact single-use paid authorization.
    Functionality:
        Freezes equivalent cross-provider inputs and derives their canonical content hash.
    Outputs:
        Versioned provider-neutral request mapping.
    Failures:
        Raises ProviderRejected for empty packets, invalid limits, or unsupported run modes.
    """
    if (
        not source_packet
        or max_output_tokens < 1
        or run_mode
        not in {
            "contract_test",
            "real_evaluation",
        }
    ):
        raise ProviderRejected(
            "invalid_provider_request", "Provider request packet, limit, or run mode is invalid."
        )
    request = {
        "contract_version": PROVIDER_CONTRACT_VERSION,
        "task_kind": task_kind,
        "source_packet": source_packet,
        "learner_context": [],
        "prompt_template_version": prompt_template_version,
        "output_schema_version": output_schema_version,
        "output_schema": output_schema,
        "max_output_tokens": max_output_tokens,
        "deadline_seconds": 600,
        "run_mode": run_mode,
        "paid_authorization_id": paid_authorization_id,
        "expected_output": expected_output,
    }
    request["input_sha256"] = stable_json_hash(
        {key: value for key, value in request.items() if key != "expected_output"}
    )
    return request


@traced
def validate_provider_result(request: dict[str, Any], result: dict[str, Any]) -> None:
    """Apply one provider-independent result contract after every adapter attempt.

    Inputs:
        request: Exact canonical request supplied to the adapter.
        result: Provider-neutral adapter result proposed for persistence.
    Functionality:
        Requires complete identities, matching request hash/schema/prompt, timestamps, settings,
        cost, validation attempts, and a mapping output before accepting provider output.
    Outputs:
        None when the result satisfies the shared contract.
    Failures:
        Raises ProviderRejected with bounded missing/mismatch evidence.
    """
    required = {
        "provider_kind",
        "requested_model",
        "reported_model",
        "runtime_version",
        "input_sha256",
        "prompt_template_version",
        "output_schema_version",
        "started_at",
        "finished_at",
        "latency_ms",
        "estimated_cost_usd",
        "actual_cost_usd",
        "validation_attempts",
        "settings",
        "validated_output",
        "warnings",
    }
    missing = sorted(required - set(result))
    mismatches = [
        key
        for key in ("input_sha256", "prompt_template_version", "output_schema_version")
        if result.get(key) != request.get(key)
    ]
    if missing or mismatches or not isinstance(result.get("validated_output"), dict):
        raise ProviderRejected(
            "invalid_provider_result",
            "Provider output did not satisfy the shared validated contract.",
            status_code=409,
            details={"missing": missing, "mismatches": mismatches},
        )


@traced
def deterministic_provider_adapter(
    request: dict[str, Any], *, route: str, stage: str, actual_cost_usd: float = 0.0
) -> dict[str, Any]:
    """Exercise a selected adapter contract deterministically without network or paid use.

    Inputs:
        request: Canonical provider-neutral request.
        route: Fixed allowlisted route whose contract is under test.
        stage: Text or speech route table selector.
        actual_cost_usd: Simulated metered result used only after valid single-use approval.
    Functionality:
        Returns the request's expected schema-valid output with the exact runtime/model/settings
        provenance required from a real adapter, enabling ordinary tests to remain offline.
    Outputs:
        Validated provider-neutral result mapping.
    Failures:
        Raises ProviderRejected for invalid routes, missing authorization, or invalid output.
    """
    configuration = validate_provider_route(route, stage=stage)
    if configuration["metered"] and not request.get("paid_authorization_id"):
        raise ProviderRejected(
            "paid_authorization_required",
            "Separately billed provider use requires one exact authorization.",
            status_code=409,
        )
    started = provider_now()
    settings = (
        {
            "temperature": 0,
            "max_output_tokens": request["max_output_tokens"],
            "schema_enforced": True,
            "tools_enabled": False,
        }
        if stage == "text"
        else {
            "voice": configuration["voice"],
            "sample_rate_hz": 24_000,
            "format": "wav",
            "speed": 1.0,
            "chunking": "shared-sentence-paragraph-v1",
        }
    )
    result = {
        "provider_kind": route,
        "requested_model": configuration["model"],
        "reported_model": configuration["model"],
        "runtime_version": configuration["runtime"],
        "input_sha256": request["input_sha256"],
        "prompt_template_version": request["prompt_template_version"],
        "output_schema_version": request["output_schema_version"],
        "started_at": started,
        "finished_at": provider_now(),
        "latency_ms": 0.0,
        "estimated_cost_usd": PAID_ESTIMATES_USD.get(route, 0.0),
        "actual_cost_usd": actual_cost_usd,
        "validation_attempts": 1,
        "settings": settings,
        "validated_output": request["expected_output"],
        "warnings": [],
        "network_used": False,
        "contract_test": True,
    }
    validate_provider_result(request, result)
    return result


@traced
def encode_aac_lc_m4a(wav_path: Path, m4a_path: Path) -> dict[str, Any]:
    """Encode one validated 24 kHz WAV master once as AAC-LC in an M4A container.

    Inputs:
        wav_path: Existing assembled mono WAV master.
        m4a_path: New retained delivery-container path.
    Functionality:
        Invokes the pinned imageio-ffmpeg binary without a shell, requests the native AAC
        encoder's low-complexity profile, validates container and codec probe evidence, hashes
        the result, and records bounded artifact evidence.
    Outputs:
        Binary artifact evidence mapping including codec/container declarations.
    Failures:
        Raises ProviderRejected when the encoder is unavailable/fails or output is not AAC-LC/M4A.
    """
    try:
        encoder = imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError as error:
        raise ProviderRejected(
            "aac_encoder_unavailable", "The pinned FFmpeg runtime is unavailable."
        ) from error
    m4a_path.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            encoder,
            "-nostdin",
            "-y",
            "-i",
            str(wav_path),
            "-c:a",
            "aac",
            "-profile:a",
            "aac_low",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(m4a_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if completed.returncode != 0 or not m4a_path.is_file():
        raise ProviderRejected(
            "aac_encoding_failed",
            "AAC-LC/M4A encoding failed; the validated WAV master remains intact.",
            status_code=409,
            details={"return_code": completed.returncode, "error": completed.stderr[-240:]},
        )
    content = m4a_path.read_bytes()
    if len(content) < 12 or content[4:8] != b"ftyp":
        raise ProviderRejected(
            "invalid_m4a_output", "Encoded delivery output is not a valid M4A container."
        )
    probe = subprocess.run(
        [encoder, "-nostdin", "-i", str(m4a_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    probe_text = f"{probe.stdout}\n{probe.stderr}"
    if "Audio: aac (LC)" not in probe_text:
        raise ProviderRejected(
            "invalid_m4a_codec", "Encoded delivery output is not verified AAC-LC."
        )
    evidence = persist_binary_artifact(m4a_path, content, media_type="audio/mp4")
    return {**evidence, "container": "m4a", "codec": "aac-lc", "bitrate_bps": 128_000}


@traced
def book_actual_cost(data_root: Path, workspace_id: str) -> float:
    """Sum actual ready-Episode costs for one Book Workspace without double counting jobs.

    Inputs:
        data_root: Application data root.
        workspace_id: Immutable Book Workspace identity.
    Functionality:
        Reads only atomically published Episode pointers and sums their current actual costs.
    Outputs:
        Non-negative USD total rounded to six decimal places.
    Failures:
        Propagates filesystem and JSON corruption failures.
    """
    episodes_root = data_root / "book-workspaces" / workspace_id / "episodes"
    total = 0.0
    for path in episodes_root.glob("*/episode.json"):
        episode = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        total += float(cast(dict[str, Any], episode.get("cost", {})).get("total_usd", 0.0))
    return round(total, 6)


@traced
def create_paid_approval(
    data_root: Path,
    outcome: dict[str, Any],
    *,
    stage: str,
    route: str,
    reason: str,
) -> dict[str, Any]:
    """Pause a checkpointed job with one exact, budget-aware paid fallback proposal.

    Inputs:
        data_root: Application data root.
        outcome: Scripting-checkpoint generation outcome containing job and queue evidence.
        stage: Exact provider stage that cannot continue without billed use.
        route: Fixed proposed paid provider route.
        reason: Subscription/rate-limit or selected hosted-speech explanation.
    Functionality:
        Calculates Episode/book ceilings, persists complete consent evidence, and transitions
        the job to awaiting_paid_approval before any paid adapter can run.
    Outputs:
        Original paused outcome enriched with the approval proposal.
    Failures:
        Raises ProviderRejected for non-metered routes and propagates persistence failures.
    """
    configuration = validate_provider_route(route, stage=stage)
    if not configuration["metered"]:
        raise ProviderRejected("route_not_metered", "Paid approval applies only to metered routes.")
    job = cast(dict[str, Any], outcome["job"])
    queue, retained_job, job_path, _ = locate_generation_job(data_root, str(job["job_id"]))
    estimate = PAID_ESTIMATES_USD[route]
    book_total = book_actual_cost(data_root, str(job["workspace_id"]))
    approval_id = str(uuid4())
    approval = {
        "schema_version": PROVIDER_CONTRACT_VERSION,
        "approval_id": approval_id,
        "job_id": job["job_id"],
        "workspace_id": job["workspace_id"],
        "plan_id": job["plan_id"],
        "session_number": job["session_number"],
        "stage": stage,
        "provider": configuration["provider"],
        "route": route,
        "model": configuration["model"],
        "reason": reason,
        "incremental_estimate_usd": estimate,
        "episode_projected_total_usd": estimate,
        "book_current_total_usd": book_total,
        "book_projected_total_usd": round(book_total + estimate, 6),
        "episode_ceiling_usd": EPISODE_COST_CEILING_USD,
        "book_ceiling_usd": BOOK_COST_CEILING_USD,
        "requires_budget_override": estimate > EPISODE_COST_CEILING_USD
        or book_total + estimate > BOOK_COST_CEILING_USD,
        "authorized_attempts": 0,
        "status": "awaiting_decision",
        "created_at": provider_now(),
        "input_versions": retained_job["pins"],
    }
    approval_path = (
        data_root
        / "book-workspaces"
        / str(job["workspace_id"])
        / "provider-approvals"
        / f"{approval_id}.json"
    )
    evidence = persist_json_artifact(
        approval_path,
        approval,
        media_type="application/vnd.ai-learning.provider-approval+json",
    )
    cast(dict[str, Any], retained_job["artifacts"])["provider_approval"] = {
        **evidence,
        "artifact_ref": relative_artifact_ref(data_root, approval_path),
    }
    interrupt_job(
        data_root,
        queue,
        retained_job,
        job_path,
        "awaiting_paid_approval",
        reason=reason,
    )
    current_run().record(
        "paid_approval_required",
        approval_id=approval_id,
        job_id=job["job_id"],
        stage=stage,
        route=route,
        estimate_usd=estimate,
        book_projected_total_usd=approval["book_projected_total_usd"],
        requires_budget_override=approval["requires_budget_override"],
    )
    return {**outcome, "job": retained_job, "approval": approval, "queue": queue_view(queue)}


@traced
def enrich_ready_episode_with_provider_evidence(
    data_root: Path,
    outcome: dict[str, Any],
    *,
    text_route: str,
    speech_route: str,
    run_mode: str,
    paid_authorization_id: str | None,
) -> dict[str, Any]:
    """Apply common provider contracts and publish provider-neutral ready evidence.

    Inputs:
        data_root: Application data root.
        outcome: Complete deterministic base Episode and job artifacts.
        text_route: Selected allowlisted text adapter route.
        speech_route: Selected allowlisted speech adapter route.
        run_mode: Offline contract-test or explicit real-evaluation mode.
        paid_authorization_id: Optional exact one-attempt authorization for metered routing.
    Functionality:
        Builds equivalent text/speech requests, validates normalized attempts, persists raw and
        validated evidence, encodes AAC-LC/M4A once, updates costs/provenance, and republishes the
        same Episode pointer with complete inspectable artifacts.
    Outputs:
        Updated ready outcome with provider attempts, cost, and M4A evidence.
    Failures:
        Raises ProviderRejected for unapproved metered routes, unsupported real mode, adapter
        contract defects, or AAC encoding failures; leaves the WAV/base job retained.
    """
    if run_mode == "real_evaluation":
        raise ProviderRejected(
            "real_provider_not_configured",
            "Real evaluation requires pinned local runtime configuration and explicit adapters.",
            status_code=409,
        )
    episode = cast(dict[str, Any], outcome["episode"])
    job = cast(dict[str, Any], outcome["job"])
    job_root = (
        data_root
        / "book-workspaces"
        / str(job["workspace_id"])
        / "episodes"
        / str(job["episode_id"])
        / "jobs"
        / str(job["job_id"])
    )
    script = cast(
        dict[str, Any], json.loads((job_root / "script.json").read_text(encoding="utf-8"))
    )
    chunk_manifest = cast(
        dict[str, Any], json.loads((job_root / "audio-chunks.json").read_text(encoding="utf-8"))
    )
    output_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["artifact_sha256"],
        "properties": {"artifact_sha256": {"type": "string"}},
    }
    source_packet = [
        {
            "node_id": segment["node_id"],
            "text_sha256": segment["spoken_text_sha256"],
            "page_references": segment["page_references"],
        }
        for segment in cast(list[dict[str, Any]], script["segments"])
    ]
    text_request = build_provider_request(
        task_kind="faithful_script_validation",
        source_packet=source_packet,
        prompt_template_version=str(job["pins"]["prompt_version"]),
        output_schema_version=str(job["pins"]["schema_version"]),
        output_schema=output_schema,
        max_output_tokens=2048,
        run_mode=run_mode,
        expected_output={"artifact_sha256": script["full_text_sha256"]},
        paid_authorization_id=paid_authorization_id if text_route == "paid_openai_text" else None,
    )
    speech_request = build_provider_request(
        task_kind="speech_synthesis",
        source_packet=source_packet,
        prompt_template_version="technical-narration-v1",
        output_schema_version="audio-chunk-manifest-v1",
        output_schema=output_schema,
        max_output_tokens=1,
        run_mode=run_mode,
        expected_output={"artifact_sha256": stable_json_hash(chunk_manifest)},
        paid_authorization_id=paid_authorization_id
        if speech_route == "hosted_openai_tts"
        else None,
    )
    attempts = [
        deterministic_provider_adapter(
            text_request,
            route=text_route,
            stage="text",
            actual_cost_usd=PAID_ESTIMATES_USD.get(text_route, 0),
        ),
        deterministic_provider_adapter(
            speech_request,
            route=speech_route,
            stage="speech",
            actual_cost_usd=PAID_ESTIMATES_USD.get(speech_route, 0),
        ),
    ]
    attempt_records = []
    for stage, request, result in zip(
        ("text", "speech"), (text_request, speech_request), attempts, strict=True
    ):
        attempt_id = stable_json_hash(
            {"job_id": job["job_id"], "stage": stage, "route": result["provider_kind"]}
        )
        request_path = job_root / "provider-attempts" / f"{attempt_id}-request.json"
        result_path = job_root / "provider-attempts" / f"{attempt_id}-result.json"
        request_evidence = persist_json_artifact(
            request_path,
            request,
            media_type="application/vnd.ai-learning.provider-request+json",
        )
        result_evidence = persist_json_artifact(
            result_path,
            result,
            media_type="application/vnd.ai-learning.provider-result+json",
        )
        attempt_records.append(
            {
                "attempt_id": attempt_id,
                "stage": stage,
                **result,
                "request_artifact_ref": relative_artifact_ref(data_root, request_path),
                "request_sha256": request_evidence["sha256"],
                "result_artifact_ref": relative_artifact_ref(data_root, result_path),
                "result_sha256": result_evidence["sha256"],
            }
        )
        current_run().record(
            "provider_attempt",
            job_id=job["job_id"],
            attempt_id=attempt_id,
            stage=stage,
            provider_kind=result["provider_kind"],
            input_sha256=result["input_sha256"],
            output_sha256=result["validated_output"]["artifact_sha256"],
            settings=result["settings"],
            actual_cost_usd=result["actual_cost_usd"],
        )
    provenance = {
        "schema_version": PROVIDER_CONTRACT_VERSION,
        "policy_version": PROVIDER_POLICY_VERSION,
        "network_used": False,
        "paid_usage": any(float(attempt["actual_cost_usd"]) > 0 for attempt in attempts),
        "attempts": attempt_records,
    }
    total_cost = round(sum(float(attempt["actual_cost_usd"]) for attempt in attempts), 6)
    cost = {
        "schema_version": PROVIDER_CONTRACT_VERSION,
        "currency": "USD",
        "total_usd": total_cost,
        "items": [
            {
                "stage": attempt["stage"],
                "provider": attempt["provider_kind"],
                "model": attempt["requested_model"],
                "cost_usd": attempt["actual_cost_usd"],
            }
            for attempt in attempt_records
        ],
        "episode_ceiling_usd": EPISODE_COST_CEILING_USD,
        "book_ceiling_usd": BOOK_COST_CEILING_USD,
    }
    provenance_path = job_root / "provider-provenance.json"
    cost_path = job_root / "cost.json"
    for name, path, value, media_type in (
        (
            "provider_provenance",
            provenance_path,
            provenance,
            "application/vnd.ai-learning.provider-provenance+json",
        ),
        ("cost_record", cost_path, cost, "application/vnd.ai-learning.cost+json"),
    ):
        evidence = persist_json_artifact(path, value, media_type=media_type)
        cast(dict[str, Any], job["artifacts"])[name] = {
            **evidence,
            "artifact_ref": relative_artifact_ref(data_root, path),
        }
    m4a_evidence = encode_aac_lc_m4a(job_root / "episode.wav", job_root / "episode.m4a")
    cast(dict[str, Any], job["artifacts"])["m4a"] = {
        **m4a_evidence,
        "artifact_ref": relative_artifact_ref(data_root, job_root / "episode.m4a"),
    }
    job["provider_policy_version"] = PROVIDER_POLICY_VERSION
    job["paid_authorization_id"] = paid_authorization_id
    persist_json_artifact(
        job_root / "job.json", job, media_type="application/vnd.ai-learning.generation-job+json"
    )
    episode["provider_provenance"] = provenance
    episode["cost"] = cost
    episode["artifact_refs"] = {
        name: evidence["artifact_ref"]
        for name, evidence in cast(dict[str, dict[str, Any]], job["artifacts"]).items()
    }
    episode["delivery_audio"] = {
        "artifact_ref": job["artifacts"]["m4a"]["artifact_ref"],
        "container": "m4a",
        "codec": "aac-lc",
    }
    episode_path = job_root.parent.parent / "episode.json"
    digest = atomic_write_json(episode_path, episode)
    record_artifact(
        episode_path, media_type="application/vnd.ai-learning.episode+json", sha256=digest
    )
    return {**outcome, "episode": episode, "job": job, "provider_attempts": attempt_records}


@traced
def generate_provider_routed_episode(
    data_root: Path,
    workspace_id: str,
    *,
    plan_id: str,
    session_number: int,
    text_route: str,
    speech_route: str,
    run_mode: str,
    operator_action: bool,
    paid_authorization_id: str | None = None,
) -> dict[str, Any]:
    """Generate through selected stage routes while gating every separately billed attempt.

    Inputs:
        data_root: Application data root.
        workspace_id: Immutable Book Workspace identity.
        plan_id: Confirmed Learning Plan identity.
        session_number: One-based selected Listening Session.
        text_route: Selected local, subscription, or paid text route.
        speech_route: Selected local or paid hosted speech route.
        run_mode: Offline contract-test or explicit real-evaluation mode.
        operator_action: Explicit confirmation required for any real-provider invocation.
        paid_authorization_id: Optional exact approved one-attempt authorization.
    Functionality:
        Validates fixed route policy, pauses before speech for any unapproved metered route,
        otherwise generates and enriches a complete Episode under shared adapter contracts.
    Outputs:
        Ready provider-routed outcome or awaiting-paid-approval job/proposal evidence.
    Failures:
        Raises ProviderRejected for unsafe routes/modes and propagates generation/provider errors.
    """
    text_configuration = validate_provider_route(text_route, stage="text")
    speech_configuration = validate_provider_route(speech_route, stage="speech")
    if run_mode == "real_evaluation" and not operator_action:
        raise ProviderRejected(
            "operator_action_required",
            "Real provider evaluation requires an explicit operator action.",
            status_code=409,
        )
    if run_mode == "real_evaluation":
        raise ProviderRejected(
            "real_provider_not_configured",
            "Pin and health-check the selected local runtimes before real evaluation.",
            status_code=409,
        )
    metered_stage: tuple[str, str, str] | None = None
    if text_configuration["metered"] and paid_authorization_id is None:
        metered_stage = ("text", text_route, "Selected text route is separately billed.")
    elif speech_configuration["metered"] and paid_authorization_id is None:
        metered_stage = (
            "speech",
            speech_route,
            "Selected hosted speech route is separately billed.",
        )
    if metered_stage is not None:
        outcome = generate_episode(
            data_root,
            workspace_id,
            plan_id=plan_id,
            session_number=session_number,
            pause_after_stage="scripting",
        )
        stage, route, reason = metered_stage
        return create_paid_approval(data_root, outcome, stage=stage, route=route, reason=reason)
    outcome = generate_episode(
        data_root, workspace_id, plan_id=plan_id, session_number=session_number
    )
    return enrich_ready_episode_with_provider_evidence(
        data_root,
        outcome,
        text_route=text_route,
        speech_route=speech_route,
        run_mode=run_mode,
        paid_authorization_id=paid_authorization_id,
    )


@traced
def locate_provider_approval(data_root: Path, approval_id: str) -> tuple[dict[str, Any], Path]:
    """Resolve one approval UUID through fixed workspace approval directories.

    Inputs:
        data_root: Application data root.
        approval_id: Exact provider approval UUID.
    Functionality:
        Validates UUID syntax and scans only declared approval filenames beneath workspaces.
    Outputs:
        Tuple of approval mapping and durable path.
    Failures:
        Raises ProviderRejected for unsafe or missing approvals and propagates JSON corruption.
    """
    try:
        canonical = str(UUID(approval_id))
    except ValueError as error:
        raise ProviderRejected(
            "invalid_approval_id", "Provider approval identity is invalid.", status_code=404
        ) from error
    matches = list((data_root / "book-workspaces").glob(f"*/provider-approvals/{canonical}.json"))
    if len(matches) != 1:
        raise ProviderRejected(
            "approval_not_found", "Provider approval does not exist.", status_code=404
        )
    return cast(dict[str, Any], json.loads(matches[0].read_text(encoding="utf-8"))), matches[0]


@traced
def decide_paid_approval(
    data_root: Path,
    approval_id: str,
    *,
    approve: bool,
    override_budget: bool,
) -> dict[str, Any]:
    """Decline or authorize exactly one metered provider attempt and continue safely.

    Inputs:
        data_root: Application data root.
        approval_id: Exact awaiting provider approval UUID.
        approve: Learner decision to authorize one attempt or decline it.
        override_budget: Explicit consent required only when Episode/book ceiling is exceeded.
    Functionality:
        Enforces pending/single-use state and budget ceilings, persists authorization metadata
        separately from content, closes the paused job, and runs one linked provider generation.
    Outputs:
        Declined approval/job state or ready paid provider outcome with consumed authorization.
    Failures:
        Raises ProviderRejected for stale/replayed decisions or missing required budget override.
    """
    approval, approval_path = locate_provider_approval(data_root, approval_id)
    if approval.get("status") != "awaiting_decision":
        raise ProviderRejected(
            "approval_already_decided",
            "This provider approval cannot authorize another attempt.",
            status_code=409,
        )
    queue, job, job_path, _ = locate_generation_job(data_root, str(approval["job_id"]))
    if job.get("status") != "awaiting_paid_approval":
        raise ProviderRejected(
            "job_not_awaiting_paid_approval",
            "The linked job is no longer waiting for this paid decision.",
            status_code=409,
        )
    approval["decided_at"] = provider_now()
    approval["override_budget"] = override_budget
    if not approve:
        approval["status"] = "declined"
        atomic_write_json(approval_path, approval)
        interrupt_job(
            data_root,
            queue,
            job,
            job_path,
            "cancelled",
            reason="Learner declined the separately billed provider attempt.",
        )
        return {"approval": approval, "job": job, "queue": queue_view(queue)}
    if approval["requires_budget_override"] and not override_budget:
        raise ProviderRejected(
            "budget_override_required",
            "This attempt exceeds an Episode or book ceiling and needs explicit override.",
            status_code=409,
            details={
                "episode_projected_total_usd": approval["episode_projected_total_usd"],
                "book_projected_total_usd": approval["book_projected_total_usd"],
            },
        )
    authorization_id = str(uuid4())
    approval.update(
        {
            "status": "authorized",
            "authorized_attempts": 1,
            "paid_authorization_id": authorization_id,
            "authorization_status": "unconsumed",
        }
    )
    atomic_write_json(approval_path, approval)
    interrupt_job(
        data_root,
        queue,
        job,
        job_path,
        "paid_approval_granted",
        reason=f"Learner authorized one {approval['route']} attempt.",
    )
    text_route = "paid_openai_text" if approval["stage"] == "text" else "local_llama"
    speech_route = "hosted_openai_tts" if approval["stage"] == "speech" else "local_kokoro"
    outcome = generate_provider_routed_episode(
        data_root,
        str(approval["workspace_id"]),
        plan_id=str(approval["plan_id"]),
        session_number=int(approval["session_number"]),
        text_route=text_route,
        speech_route=speech_route,
        run_mode="contract_test",
        operator_action=False,
        paid_authorization_id=authorization_id,
    )
    approval["status"] = "consumed"
    approval["authorization_status"] = "consumed"
    approval["consumed_by_job_id"] = outcome["job"]["job_id"]
    approval["actual_cost_usd"] = outcome["episode"]["cost"]["total_usd"]
    atomic_write_json(approval_path, approval)
    current_run().record(
        "paid_authorization_consumed",
        approval_id=approval_id,
        paid_authorization_id=authorization_id,
        job_id=outcome["job"]["job_id"],
        actual_cost_usd=approval["actual_cost_usd"],
    )
    return {"approval": approval, "approval_parent_job": job, **outcome}


@traced
def retained_m4a_path(data_root: Path, workspace_id: str, episode_id: str) -> Path:
    """Resolve the current provider-routed Episode's retained AAC-LC/M4A artifact.

    Inputs:
        data_root: Application data root.
        workspace_id: Exact immutable Book Workspace identity.
        episode_id: Exact content-derived Episode identity.
    Functionality:
        Reads the published pointer, resolves only its current job, and requires fixed M4A name.
    Outputs:
        Existing provider-routed M4A filesystem path.
    Failures:
        Raises ProviderRejected for unsafe identifiers, missing Episode, or absent M4A output.
    """
    if any(
        len(value) != 64 or any(char not in "0123456789abcdef" for char in value)
        for value in (workspace_id, episode_id)
    ):
        raise ProviderRejected(
            "invalid_episode_identity", "Episode identity is invalid.", status_code=404
        )
    episode_path = (
        data_root / "book-workspaces" / workspace_id / "episodes" / episode_id / "episode.json"
    )
    if not episode_path.is_file():
        raise ProviderRejected(
            "episode_not_found", "The retained Episode does not exist.", status_code=404
        )
    episode = cast(dict[str, Any], json.loads(episode_path.read_text(encoding="utf-8")))
    path = episode_path.parent / "jobs" / str(episode["current_job_id"]) / "episode.m4a"
    if not path.is_file():
        raise ProviderRejected(
            "episode_m4a_missing", "Provider-routed M4A is unavailable.", status_code=409
        )
    return path
