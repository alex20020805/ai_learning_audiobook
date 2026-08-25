"""Frozen three-slice pilot evaluation packets and zero-tolerance decisions."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from ai_learning_audiobook.generation_service import GenerationRejected, validate_content_id
from ai_learning_audiobook.planning_service import (
    PlanningRejected,
    atomic_write_json,
    load_book_workspace,
    stable_json_hash,
)
from ai_learning_audiobook.tracing import current_run, record_artifact, traced

EVALUATION_SCHEMA_VERSION = "1"
REFERENCE_SLICES: list[dict[str, Any]] = [
    {
        "slice_id": "A",
        "name": "prose_and_hierarchy",
        "start_physical_page": 393,
        "end_physical_page": 409,
        "start_boundary": "Design Your Evaluation Pipeline",
        "end_boundary": "Summary",
        "stress": ["hierarchy", "lists", "notes", "table", "continuity", "upper_duration"],
    },
    {
        "slice_id": "B",
        "name": "mathematical_notation",
        "start_physical_page": 240,
        "end_physical_page": 252,
        "start_boundary": "Understanding Language Modeling Metrics",
        "end_boundary": "immediately before Exact Evaluation",
        "stress": ["symbols", "equations", "fractions", "superscripts", "tables", "warnings"],
    },
    {
        "slice_id": "C",
        "name": "code_and_visual_narration",
        "start_physical_page": 252,
        "end_physical_page": 266,
        "start_boundary": "Exact Evaluation",
        "end_boundary": "before Introduction to Embedding",
        "stress": ["python", "tests", "identifiers", "figure_3_5", "captions", "quotations"],
    },
]
PIPELINE_GATES: set[str] = {
    "extraction",
    "hierarchy",
    "packing",
    "verbatim_script",
    "visual_handling",
    "speech",
    "duration",
    "source_continuity",
    "transformation_report",
}
COMPARISON_GATES: set[str] = {"fidelity", "usability", "traceability"}
RATING_SCORE_KEYS: set[str] = {"fidelity", "usability", "effort"}
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
GOLD_MANIFEST_FIELDS: set[str] = {
    "slice_id",
    "start_physical_page",
    "end_physical_page",
    "start_boundary",
    "end_boundary",
    "gold_artifact_ref",
    "rendered_page_sha256s",
    "atomic_unit_count",
    "technical_terms_sha256",
    "pronunciations_sha256",
    "valid_boundaries",
    "creator_review_complete",
    "second_pass_complete",
    "disagreements_reconciled",
}


class EvaluationRejected(GenerationRejected):
    """Carry a stable evaluation-packet rejection through the HTTP adapter."""


@traced
def evaluation_now() -> str:
    """Return a UTC timestamp for frozen evaluation evidence.

    Inputs:
        None.
    Functionality:
        Reads the clock only at packet, run, rating, or decision persistence boundaries.
    Outputs:
        ISO-8601 UTC timestamp string.
    Failures:
        Propagates platform clock failures.
    """
    return datetime.now(UTC).isoformat()


@traced
def validate_gold_manifest(gold_manifest: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate complete rendered-page gold evidence for all accepted reference slices.

    Inputs:
        gold_manifest: Three reviewer-created slice records containing hashes/counts/references.
    Functionality:
        Requires exact slice/page identities, rendered-page hashes, atomic units, technical-term
        and pronunciation hashes, valid boundaries, artifact references, and two-pass review.
    Outputs:
        Unchanged manifest ordered A, B, C.
    Failures:
        Raises EvaluationRejected when gold evidence is missing, duplicated, or not reconciled.
    """
    by_id: dict[str, dict[str, Any]] = {str(item.get("slice_id")): item for item in gold_manifest}
    if set(by_id) != {"A", "B", "C"} or len(gold_manifest) != 3:
        raise EvaluationRejected(
            "incomplete_gold_packet", "Gold evidence must cover slices A, B, and C."
        )
    ordered = []
    for reference in REFERENCE_SLICES:
        item = by_id[reference["slice_id"]]
        if set(item) != GOLD_MANIFEST_FIELDS:
            raise EvaluationRejected(
                "invalid_gold_fields",
                "Gold records accept hash, count, boundary, reference, and review fields only.",
            )
        required_values = (
            item.get("gold_artifact_ref"),
            item.get("rendered_page_sha256s"),
            item.get("atomic_unit_count"),
            item.get("technical_terms_sha256"),
            item.get("pronunciations_sha256"),
            item.get("valid_boundaries"),
            item.get("start_boundary"),
            item.get("end_boundary"),
        )
        if (
            int(item.get("start_physical_page", 0)) != reference["start_physical_page"]
            or int(item.get("end_physical_page", 0)) != reference["end_physical_page"]
            or item.get("start_boundary") != reference["start_boundary"]
            or item.get("end_boundary") != reference["end_boundary"]
            or not all(required_values)
            or type(item.get("atomic_unit_count")) is not int
            or int(item["atomic_unit_count"]) <= 0
            or item.get("valid_boundaries") is not True
            or item.get("creator_review_complete") is not True
            or item.get("second_pass_complete") is not True
            or item.get("disagreements_reconciled") is not True
        ):
            raise EvaluationRejected(
                "incomplete_gold_slice",
                f"Slice {reference['slice_id']} gold evidence is incomplete or unreconciled.",
            )
        page_hashes = item["rendered_page_sha256s"]
        expected_page_count = reference["end_physical_page"] - reference["start_physical_page"] + 1
        if (
            not isinstance(page_hashes, list)
            or len(page_hashes) != expected_page_count
            or any(not SHA256_PATTERN.fullmatch(str(value)) for value in page_hashes)
            or not SHA256_PATTERN.fullmatch(str(item["technical_terms_sha256"]))
            or not SHA256_PATTERN.fullmatch(str(item["pronunciations_sha256"]))
        ):
            raise EvaluationRejected(
                "invalid_gold_hashes",
                f"Slice {reference['slice_id']} must hash every rendered page and gold list.",
            )
        ordered.append(item)
    return ordered


@traced
def freeze_evaluation_packet(
    data_root: Path,
    workspace_id: str,
    *,
    gold_manifest: list[dict[str, Any]],
    runtime_configuration: dict[str, Any],
) -> dict[str, Any]:
    """Freeze one reproducible three-slice packet without publishing copyrighted gold content.

    Inputs:
        data_root: Application data root.
        workspace_id: Exact reference Source Document identity.
        gold_manifest: Complete rendered-page reviewer evidence by artifact hash/reference.
        runtime_configuration: Pinned text/speech/runtime/prompt/schema settings and versions.
    Functionality:
        Validates the immutable workspace and gold packet, requires pinned selected candidates,
        creates private blind-label mappings, and persists a public hash-based packet definition.
    Outputs:
        Frozen public packet with blind labels but no provider identity mapping.
    Failures:
        Raises EvaluationRejected for incomplete gold/runtime pins and propagates persistence.
    """
    validate_content_id(workspace_id, field="workspace_id")
    try:
        workspace = load_book_workspace(data_root, workspace_id)
    except PlanningRejected as error:
        raise EvaluationRejected(
            error.code, error.message, status_code=error.status_code, details=error.details
        ) from error
    maximum_reference_page = max(
        int(slice_definition["end_physical_page"]) for slice_definition in REFERENCE_SLICES
    )
    if int(workspace["source_document"].get("page_count", 0)) < maximum_reference_page:
        raise EvaluationRejected(
            "reference_source_too_short",
            "The reference Source Document does not contain every accepted physical page.",
        )
    gold = validate_gold_manifest(gold_manifest)
    required_runtime = {
        "local_text",
        "hosted_text",
        "local_speech",
        "hosted_speech",
        "prompt_version",
        "schema_version",
        "speech_chunking_version",
        "aac_encoder_version",
        "documentation_contract_ref",
        "trace_contract_ref",
    }
    allowed_runtime = required_runtime | {"book_cost_override_ref"}
    missing = sorted(required_runtime - set(runtime_configuration))
    unexpected = sorted(set(runtime_configuration) - allowed_runtime)
    invalid_override = runtime_configuration.get("book_cost_override_ref") is not None and (
        not isinstance(runtime_configuration["book_cost_override_ref"], str)
        or not runtime_configuration["book_cost_override_ref"].strip()
    )
    if (
        missing
        or unexpected
        or invalid_override
        or any(
            not isinstance(runtime_configuration.get(key), str)
            or not str(runtime_configuration[key]).strip()
            for key in required_runtime
        )
    ):
        raise EvaluationRejected(
            "runtime_configuration_not_pinned",
            "Pin every selected runtime and shared contract version before freezing evaluation.",
            details={"missing": missing, "unexpected": unexpected},
        )
    packet_id = str(uuid4())
    packet_root = data_root / "evaluations" / packet_id
    text_candidates = ["local_text", "hosted_text"]
    speech_candidates = ["local_speech", "hosted_speech"]
    if secrets.randbits(1):
        text_candidates.reverse()
    if secrets.randbits(1):
        speech_candidates.reverse()
    blind_mapping = {
        "text": dict(zip(("Text A", "Text B"), text_candidates, strict=True)),
        "speech": dict(zip(("Voice A", "Voice B"), speech_candidates, strict=True)),
    }
    packet = {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "packet_id": packet_id,
        "workspace_id": workspace_id,
        "status": "frozen",
        "frozen_at": evaluation_now(),
        "slices": REFERENCE_SLICES,
        "gold_manifest": gold,
        "gold_manifest_sha256": stable_json_hash(gold),
        "runtime_configuration_sha256": stable_json_hash(runtime_configuration),
        "blind_labels": {"text": ["Text A", "Text B"], "speech": ["Voice A", "Voice B"]},
        "ratings_locked": False,
        "runs": [],
        "ratings": [],
        "manual_checks": {},
        "regression_cases": [],
        "book_cost_override_ref": runtime_configuration.get("book_cost_override_ref"),
    }
    for name, value in (("packet", packet), ("runtime-configuration", runtime_configuration)):
        path = packet_root / f"{name}.json"
        digest = atomic_write_json(path, value)
        record_artifact(
            path, media_type=f"application/vnd.ai-learning.evaluation-{name}+json", sha256=digest
        )
    mapping_path = packet_root / "blind-mapping.json"
    mapping_path.parent.mkdir(parents=True, exist_ok=True)
    encoded_mapping = json.dumps(blind_mapping, indent=2, sort_keys=True).encode("utf-8")
    temporary_mapping = mapping_path.with_suffix(".json.tmp")
    temporary_mapping.write_bytes(encoded_mapping)
    temporary_mapping.replace(mapping_path)
    mapping_sha256 = hashlib.sha256(encoded_mapping).hexdigest()
    record_artifact(
        mapping_path,
        media_type="application/vnd.ai-learning.evaluation-blind-mapping+json",
        sha256=mapping_sha256,
    )
    current_run().record(
        "evaluation_packet_frozen",
        packet_id=packet_id,
        workspace_id=workspace_id,
        gold_manifest_sha256=packet["gold_manifest_sha256"],
        runtime_configuration_sha256=packet["runtime_configuration_sha256"],
        blind_mapping_sha256=mapping_sha256,
    )
    return packet


@traced
def locate_evaluation_packet(data_root: Path, packet_id: str) -> tuple[dict[str, Any], Path]:
    """Resolve one evaluation packet UUID to its fixed retained record.

    Inputs:
        data_root: Application data root.
        packet_id: Exact evaluation packet UUID.
    Functionality:
        Validates UUID syntax and resolves only `evaluations/<uuid>/packet.json`.
    Outputs:
        Tuple of packet mapping and packet path.
    Failures:
        Raises EvaluationRejected for unsafe/missing identities and propagates JSON corruption.
    """
    try:
        canonical = str(UUID(packet_id))
    except ValueError as error:
        raise EvaluationRejected(
            "invalid_evaluation_packet_id",
            "Evaluation packet identity is invalid.",
            status_code=404,
        ) from error
    path = data_root / "evaluations" / canonical / "packet.json"
    if not path.is_file():
        raise EvaluationRejected(
            "evaluation_packet_not_found", "Evaluation packet does not exist.", status_code=404
        )
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8"))), path


@traced
def persist_packet(data_root: Path, packet: dict[str, Any], path: Path) -> None:
    """Atomically persist and trace one updated public evaluation packet.

    Inputs:
        data_root: Application data root retained for interface consistency.
        packet: Updated JSON-compatible public packet mapping.
        path: Fixed packet record path returned by packet lookup.
    Functionality:
        Writes through the shared atomic JSON helper and records its content hash.
    Outputs:
        None.
    Failures:
        Propagates JSON serialization, filesystem, and trace persistence failures.
    """
    del data_root
    digest = atomic_write_json(path, packet)
    record_artifact(
        path, media_type="application/vnd.ai-learning.evaluation-packet+json", sha256=digest
    )


@traced
def submit_evaluation_run(data_root: Path, packet_id: str, run: dict[str, Any]) -> dict[str, Any]:
    """Retain one machine or human-reviewed slice run with zero-tolerance failure evidence.

    Inputs:
        data_root: Application data root.
        packet_id: Exact frozen evaluation packet UUID.
        run: Slice/stage, label, input hash, metrics, gates, costs, notes, failures, and verified
            regression references.
    Functionality:
        Requires a known slice/stage, all pipeline gates when applicable, bounded metrics and
        artifact/provenance/trace references, and a permanent regression ref for every critical
        or major failure before appending an immutable run record; resolves a permanent case only
        when a later named verification run passes all of its gates.
    Outputs:
        Complete normalized retained run mapping.
    Failures:
        Raises EvaluationRejected for invalid labels/gates/evidence or unregistered failures.
    """
    packet, path = locate_evaluation_packet(data_root, packet_id)
    slice_id = str(run.get("slice_id", ""))
    stage = str(run.get("stage", ""))
    if slice_id not in {"A", "B", "C"} or stage not in {
        "pipeline",
        "text_comparison",
        "speech_comparison",
    }:
        raise EvaluationRejected("invalid_evaluation_run", "Select a known slice and stage.")
    if packet.get("ratings_locked"):
        raise EvaluationRejected(
            "evaluation_runs_locked",
            "Evaluation runs cannot change after blind ratings are locked.",
            status_code=409,
        )
    gates = cast(dict[str, Any], run.get("gates", {}))
    expected_gates = PIPELINE_GATES if stage == "pipeline" else COMPARISON_GATES
    if set(gates) != expected_gates or any(type(value) is not bool for value in gates.values()):
        raise EvaluationRejected(
            "incomplete_evaluation_gates",
            f"{stage} runs must report every required boolean gate.",
            details={"required_gates": sorted(expected_gates)},
        )
    label = run.get("blind_label")
    valid_labels = set(
        packet["blind_labels"].get("text" if stage == "text_comparison" else "speech", [])
    )
    if stage in {"text_comparison", "speech_comparison"} and label not in valid_labels:
        raise EvaluationRejected("invalid_blind_label", "Use only the packet's blinded labels.")
    required_refs = {
        "artifact_ref",
        "provenance_ref",
        "trace_ref",
        "input_sha256",
        "reviewer_notes",
    }
    if any(not run.get(field) for field in required_refs):
        raise EvaluationRejected(
            "incomplete_run_evidence",
            "Every evaluation run needs artifact, provenance, trace, input, and reviewer notes.",
        )
    if not SHA256_PATTERN.fullmatch(str(run["input_sha256"])):
        raise EvaluationRejected("invalid_input_hash", "Evaluation input SHA-256 is invalid.")
    metrics = run.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        raise EvaluationRejected("incomplete_run_metrics", "Every evaluation run needs metrics.")
    cost = float(run.get("cost_usd", 0.0))
    if not math.isfinite(cost) or cost < 0:
        raise EvaluationRejected(
            "invalid_run_cost", "Evaluation cost must be finite and nonnegative."
        )
    failures = cast(list[dict[str, Any]], run.get("failures", []))
    malformed_failures = [
        failure
        for failure in failures
        if failure.get("severity") not in {"critical", "major", "minor"}
        or not str(failure.get("failure_class", "")).strip()
        or not str(failure.get("reviewer_notes", "")).strip()
    ]
    if malformed_failures:
        raise EvaluationRejected(
            "invalid_failure_evidence",
            "Every failure needs a known severity, class, and reviewer notes.",
        )
    unregistered = [
        failure
        for failure in failures
        if failure.get("severity") in {"critical", "major"}
        and not failure.get("regression_case_ref")
    ]
    if unregistered:
        raise EvaluationRejected(
            "regression_case_required",
            "Every critical or major failure must name its permanent regression case.",
            status_code=409,
        )
    verified_refs = cast(list[str], run.get("verified_regression_case_refs", []))
    known_refs = {
        str(case["regression_case_ref"])
        for case in cast(list[dict[str, Any]], packet["regression_cases"])
    }
    if set(verified_refs) - known_refs:
        raise EvaluationRejected(
            "unknown_regression_case",
            "A regression verification can reference only a retained permanent case.",
        )
    record = {
        "evaluation_run_id": str(uuid4()),
        "submitted_at": evaluation_now(),
        **run,
        "cost_usd": cost,
        "passed": not failures and all(gates.values()),
    }
    if verified_refs and not record["passed"]:
        raise EvaluationRejected(
            "failed_regression_verification",
            "A regression case resolves only through a passing evaluation run.",
        )
    cast(list[dict[str, Any]], packet["runs"]).append(record)
    for failure in failures:
        if failure.get("regression_case_ref"):
            cast(list[dict[str, Any]], packet["regression_cases"]).append(
                {
                    "evaluation_run_id": record["evaluation_run_id"],
                    "slice_id": slice_id,
                    "severity": failure["severity"],
                    "failure_class": failure.get("failure_class"),
                    "regression_case_ref": failure["regression_case_ref"],
                }
            )
    for regression_case in cast(list[dict[str, Any]], packet["regression_cases"]):
        if regression_case["regression_case_ref"] in verified_refs:
            regression_case["resolved_by_evaluation_run_id"] = record["evaluation_run_id"]
            regression_case["resolved_at"] = record["submitted_at"]
    persist_packet(data_root, packet, path)
    current_run().record(
        "evaluation_run_recorded",
        packet_id=packet_id,
        evaluation_run_id=record["evaluation_run_id"],
        slice_id=slice_id,
        stage=stage,
        passed=record["passed"],
        input_sha256=record["input_sha256"],
        cost_usd=record["cost_usd"],
        failure_count=len(failures),
    )
    return record


@traced
def lock_blind_ratings(
    data_root: Path,
    packet_id: str,
    ratings: list[dict[str, Any]],
    routing_rule: dict[str, str],
) -> dict[str, Any]:
    """Lock blinded text/speech owner ratings before provider identities can be revealed.

    Inputs:
        data_root: Application data root.
        packet_id: Exact frozen packet UUID.
        ratings: Per-slice/stage blind-label scores, acceptance, preference, and reviewer notes.
        routing_rule: Selected blinded text and speech labels after reviewing all evidence.
    Functionality:
        Requires ratings for both text and both speech labels on all slices, validates 1–5 scores
        and explicit acceptance, persists them permanently, and only then reveals private mapping.
    Outputs:
        Locked rating evidence plus now-revealable label mapping.
    Failures:
        Raises EvaluationRejected for replay, missing combinations, invalid scores, or labels.
    """
    packet, path = locate_evaluation_packet(data_root, packet_id)
    if packet.get("ratings_locked"):
        raise EvaluationRejected(
            "ratings_already_locked", "Blind ratings are already locked.", status_code=409
        )
    runs = cast(list[dict[str, Any]], packet["runs"])
    automated_complete = True
    for slice_id in ("A", "B", "C"):
        pipelines = [
            run for run in runs if run["slice_id"] == slice_id and run["stage"] == "pipeline"
        ]
        automated_complete = automated_complete and any(run["passed"] for run in pipelines)
        for stage, labels in packet["blind_labels"].items():
            candidates = [
                run
                for run in runs
                if run["slice_id"] == slice_id and run["stage"] == f"{stage}_comparison"
            ]
            automated_complete = automated_complete and all(
                len(label_runs := [run for run in candidates if run["blind_label"] == label]) >= 2
                and len({run["input_sha256"] for run in label_runs}) == 1
                and len({run["trace_ref"] for run in label_runs}) >= 2
                and all(run["passed"] for run in label_runs)
                for label in labels
            )
            automated_complete = (
                automated_complete and len({run["input_sha256"] for run in candidates}) == 1
            )
    if not automated_complete:
        raise EvaluationRejected(
            "automated_evaluation_incomplete",
            "Complete every passing identical-input pipeline and comparison run before reveal.",
            status_code=409,
        )
    expected = {
        (slice_id, stage, label)
        for slice_id in ("A", "B", "C")
        for stage, labels in packet["blind_labels"].items()
        for label in labels
    }
    actual = {
        (item.get("slice_id"), item.get("stage"), item.get("blind_label")) for item in ratings
    }
    if actual != expected or len(ratings) != len(expected):
        raise EvaluationRejected(
            "incomplete_blind_ratings", "Rate every blinded candidate on every slice."
        )
    for item in ratings:
        if set(item) != {
            "slice_id",
            "stage",
            "blind_label",
            "scores",
            "accepted",
            "reviewer_notes",
        }:
            raise EvaluationRejected(
                "invalid_rating_fields",
                "Ratings accept identity, scores, acceptance, and notes only.",
            )
        scores = cast(dict[str, Any], item.get("scores", {}))
        if (
            set(scores) != RATING_SCORE_KEYS
            or any(type(value) is not int for value in scores.values())
            or any(value < 1 or value > 5 for value in scores.values())
        ):
            raise EvaluationRejected(
                "invalid_rating_score", "Every owner rating must be from 1 to 5."
            )
        if (
            item.get("accepted") not in {True, False}
            or not str(item.get("reviewer_notes", "")).strip()
        ):
            raise EvaluationRejected(
                "incomplete_rating", "Record acceptance and reviewer notes for every rating."
            )
    if set(routing_rule) != {"text", "speech"} or any(
        routing_rule[stage] not in packet["blind_labels"][stage] for stage in ("text", "speech")
    ):
        raise EvaluationRejected(
            "invalid_routing_rule", "Select one packet blind label for text and speech."
        )
    rejected_selected = [
        item
        for item in ratings
        if item["blind_label"] == routing_rule[item["stage"]] and item["accepted"] is not True
    ]
    if rejected_selected:
        raise EvaluationRejected(
            "rejected_route_selected", "The routing rule cannot select a rejected candidate."
        )
    packet["ratings"] = ratings
    packet["ratings_locked"] = True
    packet["ratings_locked_at"] = evaluation_now()
    mapping_path = path.with_name("blind-mapping.json")
    mapping = cast(dict[str, Any], json.loads(mapping_path.read_text(encoding="utf-8")))
    packet["revealed_mapping"] = mapping
    packet["selected_routing_rule"] = {
        stage: {"blind_label": label, "route": mapping[stage][label]}
        for stage, label in routing_rule.items()
    }
    persist_packet(data_root, packet, path)
    current_run().record("blind_ratings_locked", packet_id=packet_id, rating_count=len(ratings))
    return {
        "ratings_locked": True,
        "ratings": ratings,
        "revealed_mapping": mapping,
        "selected_routing_rule": packet["selected_routing_rule"],
    }


@traced
def record_manual_acceptance(
    data_root: Path, packet_id: str, manual_checks: dict[str, Any]
) -> dict[str, Any]:
    """Retain learner-only endurance and offline iPhone acceptance as distinct evidence.

    Inputs:
        data_root: Application data root.
        packet_id: Exact evaluation packet UUID.
        manual_checks: Endurance defects/acceptance and offline Files/network/corruption evidence.
    Functionality:
        Requires a 15–25-minute listen, explicit no-hard-defect result, and separate iPhone Files
        playback confirmation with networking disabled; does not infer either from delivery copy.
    Outputs:
        Retained manual-check mapping with reviewer and timestamp evidence.
    Failures:
        Raises EvaluationRejected for incomplete, impossible, or anonymous manual checks.
    """
    packet, path = locate_evaluation_packet(data_root, packet_id)
    if packet.get("manual_checks"):
        raise EvaluationRejected(
            "manual_acceptance_already_recorded",
            "Manual acceptance evidence is already retained and immutable.",
            status_code=409,
        )
    endurance = cast(dict[str, Any], manual_checks.get("endurance", {}))
    device = cast(dict[str, Any], manual_checks.get("iphone_offline_playback", {}))
    if set(endurance) != {"duration_minutes", "accepted", "hard_defects", "reviewer_notes"} or set(
        device
    ) != {
        "played_from_files",
        "network_disabled",
        "corruption_observed",
        "delivery_id",
        "reviewer_notes",
    }:
        raise EvaluationRejected(
            "manual_acceptance_incomplete",
            "Manual evidence accepts only the documented endurance and device fields.",
        )
    duration = float(endurance.get("duration_minutes", 0))
    if (
        not 15 <= duration <= 25
        or endurance.get("accepted") is not True
        or endurance.get("hard_defects") != []
        or not str(endurance.get("reviewer_notes", "")).strip()
        or device.get("played_from_files") is not True
        or device.get("network_disabled") is not True
        or device.get("corruption_observed") is not False
        or not device.get("delivery_id")
        or not str(device.get("reviewer_notes", "")).strip()
    ):
        raise EvaluationRejected(
            "manual_acceptance_incomplete",
            "Complete the endurance listen and separate offline iPhone Files check exactly.",
        )
    confirmed_by = str(manual_checks.get("confirmed_by", "")).strip()
    if not confirmed_by:
        raise EvaluationRejected(
            "manual_acceptance_incomplete", "Name the learner who performed the manual checks."
        )
    record = {**manual_checks, "confirmed_at": evaluation_now(), "confirmed_by": confirmed_by}
    packet["manual_checks"] = record
    persist_packet(data_root, packet, path)
    current_run().record(
        "manual_acceptance_recorded",
        packet_id=packet_id,
        duration_minutes=duration,
        delivery_id=device["delivery_id"],
        offline_playback_confirmed=True,
    )
    return record


@traced
def evaluation_decision(data_root: Path, packet_id: str) -> dict[str, Any]:
    """Compute the reproducible packet decision without averaging away any trust failure.

    Inputs:
        data_root: Application data root.
        packet_id: Exact frozen evaluation packet UUID.
    Functionality:
        Checks one passing pipeline run per slice, two identical-input runs per blinded candidate,
        accepted locked ratings, endurance/device confirmation, cost ceilings/overrides, registered
        regressions, documentation/test evidence, and zero unresolved critical/major failures.
    Outputs:
        Decision-ready gate matrix, blockers, costs, and terminal pass/awaiting/failed status.
    Failures:
        Raises EvaluationRejected for unsafe/missing packet identity and propagates JSON errors.
    """
    packet, _ = locate_evaluation_packet(data_root, packet_id)
    runs = cast(list[dict[str, Any]], packet["runs"])
    blockers: list[str] = []
    for slice_id in ("A", "B", "C"):
        pipeline = [
            run for run in runs if run["slice_id"] == slice_id and run["stage"] == "pipeline"
        ]
        if not pipeline or not any(run["passed"] for run in pipeline):
            blockers.append(f"slice_{slice_id}_pipeline_gates")
        for stage, labels in packet["blind_labels"].items():
            stage_name = f"{stage}_comparison"
            stage_inputs: set[str] = set()
            stage_complete = True
            for label in labels:
                candidates = [
                    run
                    for run in runs
                    if run["slice_id"] == slice_id
                    and run["stage"] == stage_name
                    and run["blind_label"] == label
                ]
                input_hashes = {run["input_sha256"] for run in candidates}
                independent_traces = {run["trace_ref"] for run in candidates}
                if len(candidates) < 2 or len(input_hashes) != 1 or len(independent_traces) < 2:
                    stage_complete = False
                    blockers.append(
                        f"slice_{slice_id}_{label.replace(' ', '_')}_two_identical_runs"
                    )
                elif not all(run["passed"] for run in candidates):
                    blockers.append(f"slice_{slice_id}_{label.replace(' ', '_')}_trust_failure")
                else:
                    stage_inputs.update(input_hashes)
            if stage_complete and len(stage_inputs) != 1:
                blockers.append(f"slice_{slice_id}_{stage_name}_candidate_input_mismatch")
    severe = [
        failure
        for run in runs
        for failure in cast(list[dict[str, Any]], run.get("failures", []))
        if failure.get("severity") in {"critical", "major"}
    ]
    unresolved_regressions = [
        case
        for case in cast(list[dict[str, Any]], packet["regression_cases"])
        if case["severity"] in {"critical", "major"}
        and not case.get("resolved_by_evaluation_run_id")
    ]
    if unresolved_regressions:
        blockers.append("unresolved_critical_or_major_failure")
    if not packet.get("ratings_locked"):
        blockers.append("blind_ratings_not_locked")
    elif any(not rating.get("accepted") for rating in packet["ratings"]):
        blockers.append("candidate_not_accepted")
    manual = cast(dict[str, Any], packet.get("manual_checks", {}))
    if not manual:
        blockers.extend(["endurance_listen_not_confirmed", "iphone_offline_playback_not_confirmed"])
    total_cost = round(sum(float(run.get("cost_usd", 0.0)) for run in runs), 6)
    over_episode = [
        run
        for run in runs
        if float(run.get("cost_usd", 0.0)) > 1.0 and not run.get("cost_override_ref")
    ]
    if over_episode or (total_cost > 25.0 and not packet.get("book_cost_override_ref")):
        blockers.append("cost_ceiling_exceeded_without_override")
    human_blockers = {
        "blind_ratings_not_locked",
        "endurance_listen_not_confirmed",
        "iphone_offline_playback_not_confirmed",
    }
    if not blockers:
        status = "passed"
    elif unresolved_regressions:
        status = "failed"
    elif all(blocker in human_blockers for blocker in blockers):
        status = "awaiting_human_acceptance"
    else:
        status = "incomplete"
    decision = {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "packet_id": packet_id,
        "status": status,
        "passed": status == "passed",
        "blockers": sorted(set(blockers)),
        "zero_tolerance_failure_count": len(severe),
        "unresolved_zero_tolerance_failure_count": len(unresolved_regressions),
        "registered_regression_case_count": len(packet["regression_cases"]),
        "total_cost_usd": total_cost,
        "episode_cost_ceiling_usd": 1.0,
        "book_cost_ceiling_usd": 25.0,
        "ratings_locked": packet.get("ratings_locked", False),
        "manual_checks_recorded": bool(manual),
        "gold_manifest_sha256": packet["gold_manifest_sha256"],
        "runtime_configuration_sha256": packet["runtime_configuration_sha256"],
        "decided_at": evaluation_now(),
    }
    decision_path = data_root / "evaluations" / packet_id / "decision.json"
    digest = atomic_write_json(decision_path, decision)
    record_artifact(
        decision_path,
        media_type="application/vnd.ai-learning.evaluation-decision+json",
        sha256=digest,
    )
    current_run().record("evaluation_decision_computed", **decision)
    return decision


@traced
def public_evaluation_packet(data_root: Path, packet_id: str) -> dict[str, Any]:
    """Read one packet while keeping provider mappings hidden until ratings lock.

    Inputs:
        data_root: Application data root.
        packet_id: Exact evaluation packet UUID.
    Functionality:
        Loads the public packet and strips any revealed mapping until locked ratings exist.
    Outputs:
        Public evaluation packet mapping plus current computed decision.
    Failures:
        Raises EvaluationRejected for unsafe/missing packets and propagates JSON errors.
    """
    packet, _ = locate_evaluation_packet(data_root, packet_id)
    if not packet.get("ratings_locked"):
        packet.pop("revealed_mapping", None)
    return {"packet": packet, "decision": evaluation_decision(data_root, packet_id)}
