"""Safe copy-only offline delivery, progress, complete inspection, and notifications."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from ai_learning_audiobook.generation_service import (
    GenerationRejected,
    read_retained_episode,
    validate_content_id,
)
from ai_learning_audiobook.planning_service import atomic_write_json
from ai_learning_audiobook.provider_service import retained_m4a_path
from ai_learning_audiobook.tracing import current_run, record_artifact, traced

DELIVERY_SCHEMA_VERSION = "1"
NOTIFICATION_TYPES = {
    "review",
    "paid_approval",
    "failure",
    "readiness",
    "delivery",
}


class DeliveryRejected(GenerationRejected):
    """Carry a stable delivery/configuration rejection through the HTTP adapter."""


@traced
def delivery_now() -> str:
    """Return one UTC timestamp for delivery, progress, and notification evidence.

    Inputs:
        None.
    Functionality:
        Reads the system clock at a durable delivery-domain event boundary.
    Outputs:
        ISO-8601 UTC timestamp string.
    Failures:
        Propagates platform clock failures.
    """
    return datetime.now(UTC).isoformat()


@traced
def validate_delivery_destination(destination: str) -> Path:
    """Validate one explicitly selected output directory without traversing links.

    Inputs:
        destination: Absolute directory path chosen by the local learner.
    Functionality:
        Requires a normalized absolute existing directory and rejects symlink destinations so
        later copy operations cannot silently leave the approved boundary.
    Outputs:
        Resolved existing destination Path.
    Failures:
        Raises DeliveryRejected for relative, missing, non-directory, symlink, or non-normal paths.
    """
    path = Path(destination)
    if not path.is_absolute() or not path.exists() or not path.is_dir() or path.is_symlink():
        raise DeliveryRejected(
            "invalid_delivery_destination",
            "Choose an existing absolute output directory that is not a symbolic link.",
        )
    resolved = path.resolve()
    if resolved != path:
        raise DeliveryRejected(
            "noncanonical_delivery_destination",
            "Choose the normalized destination path shown by Finder.",
        )
    return resolved


@traced
def configure_delivery(
    data_root: Path, *, destination: str, notification_mode: str
) -> dict[str, Any]:
    """Persist explicit learner approval for one delivery folder and notification mode.

    Inputs:
        data_root: Application data root.
        destination: Absolute existing folder selected for M4A copies.
        notification_mode: None, in_app, or macos delivery-status notifications.
    Functionality:
        Validates the directory and stores only the exact approved path plus honest capability
        claims; it never creates, scans, or writes the destination during configuration.
    Outputs:
        Versioned delivery configuration mapping.
    Failures:
        Raises DeliveryRejected for unsafe destination/mode and propagates configuration writes.
    """
    destination_path = validate_delivery_destination(destination)
    if notification_mode not in {"none", "in_app", "macos"}:
        raise DeliveryRejected(
            "invalid_notification_mode", "Select none, in_app, or macos notifications."
        )
    configuration = {
        "schema_version": DELIVERY_SCHEMA_VERSION,
        "destination": str(destination_path),
        "destination_sha256": hashlib.sha256(str(destination_path).encode("utf-8")).hexdigest(),
        "notification_mode": notification_mode,
        "approved_at": delivery_now(),
        "approved_by": "local_learner",
        "copy_only_m4a": True,
        "offline_retention_verifiable": False,
    }
    path = data_root / "delivery-configuration.json"
    digest = atomic_write_json(path, configuration)
    record_artifact(
        path,
        media_type="application/vnd.ai-learning.delivery-configuration+json",
        sha256=digest,
    )
    current_run().record(
        "delivery_configuration_approved",
        destination_sha256=configuration["destination_sha256"],
        notification_mode=notification_mode,
    )
    return configuration


@traced
def read_delivery_configuration(data_root: Path) -> dict[str, Any]:
    """Read and revalidate the currently approved delivery configuration.

    Inputs:
        data_root: Application data root.
    Functionality:
        Loads the single replace-safe configuration and confirms its destination still matches
        the exact approved canonical directory before any delivery attempt.
    Outputs:
        Current delivery configuration mapping.
    Failures:
        Raises DeliveryRejected when unconfigured/changed and propagates JSON corruption.
    """
    path = data_root / "delivery-configuration.json"
    if not path.is_file():
        raise DeliveryRejected(
            "delivery_not_configured", "Approve an output folder before delivery.", status_code=409
        )
    configuration = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    destination = validate_delivery_destination(str(configuration.get("destination", "")))
    digest = hashlib.sha256(str(destination).encode("utf-8")).hexdigest()
    if digest != configuration.get("destination_sha256"):
        raise DeliveryRejected(
            "delivery_destination_changed",
            "The approved destination identity changed; approve it again.",
            status_code=409,
        )
    return configuration


@traced
def emit_status_notification(
    data_root: Path,
    *,
    event_type: str,
    job_id: str | None,
    episode_id: str | None,
    message: str,
    mode: str | None = None,
) -> dict[str, Any]:
    """Persist a source-free in-app status and optionally request a macOS notification.

    Inputs:
        data_root: Application data root.
        event_type: Review, paid_approval, failure, readiness, or delivery category.
        job_id: Optional exact correlated Generation Job identity.
        episode_id: Optional exact correlated Episode identity.
        message: Short fixed operational message containing no source text or credentials.
        mode: Optional explicit override; otherwise uses approved delivery notification mode.
    Functionality:
        Rejects unsafe categories/long messages, persists a notification record, and for explicit
        macos mode invokes `/usr/bin/osascript` with fixed script structure and escaped text.
    Outputs:
        Durable notification mapping including whether macOS presentation was attempted/succeeded.
    Failures:
        Raises DeliveryRejected for unsafe input; macOS presentation failure is retained visibly.
    """
    if event_type not in NOTIFICATION_TYPES or len(message) > 180:
        raise DeliveryRejected(
            "invalid_notification", "Notification type or bounded message is invalid."
        )
    if any(secret in message.casefold() for secret in ("api_key", "authorization:", "bearer ")):
        raise DeliveryRejected(
            "unsafe_notification_content", "Notification content may not contain credentials."
        )
    if mode is None:
        configuration_path = data_root / "delivery-configuration.json"
        configured = (
            cast(dict[str, Any], json.loads(configuration_path.read_text(encoding="utf-8")))
            if configuration_path.is_file()
            else {}
        )
        mode = str(configured.get("notification_mode", "in_app"))
    notification_id = str(uuid4())
    notification = {
        "schema_version": DELIVERY_SCHEMA_VERSION,
        "notification_id": notification_id,
        "event_type": event_type,
        "job_id": job_id,
        "episode_id": episode_id,
        "message": message,
        "mode": mode,
        "created_at": delivery_now(),
        "macos_attempted": False,
        "macos_succeeded": False,
    }
    if mode == "macos":
        safe_message = message.replace("\\", "\\\\").replace('"', '\\"')
        completed = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                f'display notification "{safe_message}" with title "AI Learning Audiobook"',
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        notification["macos_attempted"] = True
        notification["macos_succeeded"] = completed.returncode == 0
        if completed.returncode != 0:
            notification["macos_error"] = completed.stderr[-180:]
    path = data_root / "notifications" / f"{notification_id}.json"
    digest = atomic_write_json(path, notification)
    record_artifact(path, media_type="application/vnd.ai-learning.notification+json", sha256=digest)
    current_run().record(
        "notification_recorded",
        notification_id=notification_id,
        notification_type=event_type,
        job_id=job_id,
        episode_id=episode_id,
        mode=mode,
        macos_succeeded=notification["macos_succeeded"],
    )
    return notification


@traced
def list_notifications(data_root: Path) -> list[dict[str, Any]]:
    """List retained source-free notification records in creation order.

    Inputs:
        data_root: Application data root.
    Functionality:
        Reads fixed JSON records beneath the notification directory without invoking macOS and
        orders them by retained creation timestamp plus identity rather than random UUID filename.
    Outputs:
        Ordered notification mappings.
    Failures:
        Propagates filesystem and JSON corruption errors.
    """
    records = [
        cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        for path in (data_root / "notifications").glob("*.json")
        if path.is_file()
    ]
    return sorted(records, key=lambda item: (item["created_at"], item["notification_id"]))


@traced
def build_delivery_filename(episode: dict[str, Any]) -> str:
    """Create one portable collision-resistant M4A filename from bounded Episode metadata.

    Inputs:
        episode: Retained ready Episode containing stable identity and session number.
    Functionality:
        Uses only ASCII fixed labels, session number, and the first 12 digest characters.
    Outputs:
        Filesystem-safe `.m4a` basename.
    Failures:
        Raises KeyError or ValueError when retained Episode schema is corrupt.
    """
    return f"session-{int(episode['session_number']):03d}-{str(episode['episode_id'])[:12]}.m4a"


@traced
def read_progress(data_root: Path, workspace_id: str, plan_id: str) -> dict[str, Any]:
    """Read current per-plan Listening Session completion and unlock evidence.

    Inputs:
        data_root: Application data root.
        workspace_id: Exact immutable Book Workspace identity.
        plan_id: Exact confirmed Learning Plan identity.
    Functionality:
        Loads the replace-safe progress pointer or supplies an empty initial state.
    Outputs:
        Versioned progress mapping.
    Failures:
        Raises GenerationRejected for unsafe identifiers and propagates JSON corruption.
    """
    validate_content_id(workspace_id, field="workspace_id")
    validate_content_id(plan_id, field="plan_id")
    path = data_root / "book-workspaces" / workspace_id / "progress" / f"{plan_id}.json"
    if not path.is_file():
        return {
            "schema_version": DELIVERY_SCHEMA_VERSION,
            "workspace_id": workspace_id,
            "plan_id": plan_id,
            "completed_session_numbers": [],
            "unlocked_session_numbers": [1],
            "generation_started_session_numbers": [],
        }
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


@traced
def complete_and_unlock_session(data_root: Path, episode: dict[str, Any]) -> dict[str, Any]:
    """Complete one delivered session and unlock, but never generate, its next session.

    Inputs:
        data_root: Application data root.
        episode: Successfully delivered retained Episode mapping.
    Functionality:
        Reads the immutable plan, idempotently records current completion, unlocks the next
        existing session number, and preserves an empty generation-start list for new sessions.
    Outputs:
        Updated durable progress mapping with explicit next-session state.
    Failures:
        Raises DeliveryRejected for missing plan/session evidence and propagates writes/JSON.
    """
    workspace_id = validate_content_id(str(episode["workspace_id"]), field="workspace_id")
    plan_id = validate_content_id(str(episode["plan_id"]), field="plan_id")
    plan_path = data_root / "book-workspaces" / workspace_id / "plans" / f"{plan_id}.json"
    if not plan_path.is_file():
        raise DeliveryRejected("plan_not_found", "Delivered Episode plan is unavailable.")
    plan = cast(dict[str, Any], json.loads(plan_path.read_text(encoding="utf-8")))
    session_numbers = [
        int(session["session_number"])
        for session in cast(list[dict[str, Any]], plan["listening_sessions"])
    ]
    current_number = int(episode["session_number"])
    if current_number not in session_numbers:
        raise DeliveryRejected("session_not_found", "Delivered session is absent from its plan.")
    progress = read_progress(data_root, workspace_id, plan_id)
    completed = cast(list[int], progress["completed_session_numbers"])
    unlocked = cast(list[int], progress["unlocked_session_numbers"])
    if current_number not in completed:
        completed.append(current_number)
        completed.sort()
    next_number = next((number for number in session_numbers if number > current_number), None)
    if next_number is not None and next_number not in unlocked:
        unlocked.append(next_number)
        unlocked.sort()
    progress.update(
        {
            "completed_session_numbers": completed,
            "unlocked_session_numbers": unlocked,
            "next_session_number": next_number,
            "next_session_unlocked": next_number in unlocked if next_number is not None else False,
            "next_session_generation_started": next_number
            in cast(list[int], progress["generation_started_session_numbers"])
            if next_number is not None
            else False,
            "updated_at": delivery_now(),
        }
    )
    path = data_root / "book-workspaces" / workspace_id / "progress" / f"{plan_id}.json"
    digest = atomic_write_json(path, progress)
    record_artifact(path, media_type="application/vnd.ai-learning.progress+json", sha256=digest)
    return progress


@traced
def record_failed_delivery(
    data_root: Path,
    episode: dict[str, Any],
    *,
    destination_hash: str,
    code: str,
    message: str,
) -> dict[str, Any]:
    """Retain one actionable failed copy attempt without changing ready Episode artifacts.

    Inputs:
        data_root: Application data root.
        episode: Complete ready Episode mapping that remains locally retained.
        destination_hash: SHA-256 identity of the approved path, not raw path trace content.
        code: Stable machine-readable delivery failure.
        message: Actionable learner-facing recovery instruction.
    Functionality:
        Persists a unique failed attempt and emits a source-free in-app failure notification.
    Outputs:
        Failed delivery attempt mapping.
    Failures:
        Propagates JSON/filesystem/notification persistence errors.
    """
    delivery_id = str(uuid4())
    attempt = {
        "schema_version": DELIVERY_SCHEMA_VERSION,
        "delivery_id": delivery_id,
        "episode_id": episode["episode_id"],
        "job_id": episode["current_job_id"],
        "status": "failed",
        "destination_sha256": destination_hash,
        "error": {"code": code, "message": message},
        "copied": False,
        "offline_retention_verified": False,
        "created_at": delivery_now(),
        "run_id": current_run().run_id,
    }
    path = (
        data_root
        / "book-workspaces"
        / str(episode["workspace_id"])
        / "episodes"
        / str(episode["episode_id"])
        / "deliveries"
        / f"{delivery_id}.json"
    )
    digest = atomic_write_json(path, attempt)
    record_artifact(path, media_type="application/vnd.ai-learning.delivery+json", sha256=digest)
    emit_status_notification(
        data_root,
        event_type="failure",
        job_id=str(episode["current_job_id"]),
        episode_id=str(episode["episode_id"]),
        message="Episode delivery failed; the complete local result is still ready for retry.",
    )
    current_run().record("delivery_completed", outcome="failed", **attempt)
    return attempt


@traced
def deliver_episode(data_root: Path, workspace_id: str, episode_id: str) -> dict[str, Any]:
    """Copy only one ready M4A to the exact approved folder and record honest outcome.

    Inputs:
        data_root: Application data root.
        workspace_id: Exact immutable Book Workspace identity.
        episode_id: Exact ready provider-routed Episode identity.
    Functionality:
        Revalidates configuration, hashes the local M4A, rejects conflicting output, copies via a
        sibling temporary file and atomic replace, verifies bytes, records idempotency and honest
        offline-retention limits, then completes/unlocks plan progress without generation.
    Outputs:
        Delivery attempt, unchanged complete local result, progress, and notification evidence.
    Failures:
        Raises DeliveryRejected after retaining an actionable failed attempt; never removes or
        mutates the local Episode/M4A.
    """
    retained = read_retained_episode(data_root, workspace_id, episode_id)
    episode = cast(dict[str, Any], retained["episode"])
    if episode.get("status") != "ready":
        raise DeliveryRejected("episode_not_ready", "Only a complete ready Episode can deliver.")
    source = retained_m4a_path(data_root, workspace_id, episode_id)
    source_content = source.read_bytes()
    source_sha256 = hashlib.sha256(source_content).hexdigest()
    try:
        configuration = read_delivery_configuration(data_root)
    except DeliveryRejected as error:
        record_failed_delivery(
            data_root,
            episode,
            destination_hash="unavailable",
            code=error.code,
            message=error.message,
        )
        raise
    destination_root = Path(str(configuration["destination"]))
    target = destination_root / build_delivery_filename(episode)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        attempt = record_failed_delivery(
            data_root,
            episode,
            destination_hash=str(configuration["destination_sha256"]),
            code="unsafe_delivery_target",
            message="Remove the non-file or symbolic-link target, then retry.",
        )
        raise DeliveryRejected(
            "unsafe_delivery_target", attempt["error"]["message"], status_code=409
        )
    idempotent = False
    if target.is_file():
        target_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
        if target_sha256 != source_sha256:
            attempt = record_failed_delivery(
                data_root,
                episode,
                destination_hash=str(configuration["destination_sha256"]),
                code="delivery_target_conflict",
                message="A different file already uses the delivery name; move it, then retry.",
            )
            raise DeliveryRejected(
                "delivery_target_conflict", attempt["error"]["message"], status_code=409
            )
        idempotent = True
    else:
        temporary = target.with_suffix(target.suffix + f".{uuid4()}.tmp")
        temporary.write_bytes(source_content)
        if hashlib.sha256(temporary.read_bytes()).hexdigest() != source_sha256:
            attempt = record_failed_delivery(
                data_root,
                episode,
                destination_hash=str(configuration["destination_sha256"]),
                code="delivery_verification_failed",
                message="Copied bytes failed hash verification; local M4A remains intact.",
            )
            temporary.unlink(missing_ok=True)
            raise DeliveryRejected(
                "delivery_verification_failed", attempt["error"]["message"], status_code=409
            )
        temporary.replace(target)
    delivery_id = str(uuid4())
    attempt = {
        "schema_version": DELIVERY_SCHEMA_VERSION,
        "delivery_id": delivery_id,
        "episode_id": episode_id,
        "job_id": episode["current_job_id"],
        "status": "delivered",
        "copied": True,
        "idempotent": idempotent,
        "source_sha256": source_sha256,
        "destination_sha256": configuration["destination_sha256"],
        "delivered_filename": target.name,
        "delivered_size_bytes": target.stat().st_size,
        "offline_retention_verified": False,
        "offline_retention_claim": "Copy succeeded; iPhone offline retention is not verified.",
        "created_at": delivery_now(),
        "run_id": current_run().run_id,
    }
    attempt_path = source.parent.parent.parent / "deliveries" / f"{delivery_id}.json"
    digest = atomic_write_json(attempt_path, attempt)
    record_artifact(
        attempt_path, media_type="application/vnd.ai-learning.delivery+json", sha256=digest
    )
    progress = complete_and_unlock_session(data_root, episode)
    notification = emit_status_notification(
        data_root,
        event_type="delivery",
        job_id=str(episode["current_job_id"]),
        episode_id=episode_id,
        message="M4A copy completed; confirm offline retention separately on iPhone.",
    )
    episode_path = source.parent.parent.parent / "episode.json"
    episode["delivery_status"] = {
        "status": "delivered",
        "latest_delivery_id": delivery_id,
        "copied": True,
        "offline_retention_verified": False,
        "updated_at": attempt["created_at"],
    }
    episode_digest = atomic_write_json(episode_path, episode)
    record_artifact(
        episode_path, media_type="application/vnd.ai-learning.episode+json", sha256=episode_digest
    )
    current_run().record("delivery_completed", outcome="delivered", **attempt)
    return {
        "delivery": attempt,
        "episode": episode,
        "progress": progress,
        "notification": notification,
    }


@traced
def read_complete_episode_result(
    data_root: Path, workspace_id: str, episode_id: str
) -> dict[str, Any]:
    """Assemble every retained trust artifact and delivery/progress record for inspection.

    Inputs:
        data_root: Application data root.
        workspace_id: Exact immutable Book Workspace identity.
        episode_id: Exact retained Episode identity.
    Functionality:
        Loads the existing complete structured result, all delivery attempts, current progress,
        M4A metadata, trace reference, and explicit offline-retention claim in one response.
    Outputs:
        Complete inspectable Episode result mapping; binary audio remains a dedicated URL.
    Failures:
        Raises GenerationRejected/DeliveryRejected for unsafe or missing artifacts and JSON errors.
    """
    retained = read_retained_episode(data_root, workspace_id, episode_id)
    episode = cast(dict[str, Any], retained["episode"])
    m4a = retained_m4a_path(data_root, workspace_id, episode_id)
    deliveries_root = m4a.parent.parent.parent / "deliveries"
    deliveries = [
        cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        for path in deliveries_root.glob("*.json")
        if path.is_file()
    ]
    deliveries.sort(key=lambda item: (item["created_at"], item["delivery_id"]))
    progress = read_progress(data_root, workspace_id, str(episode["plan_id"]))
    trace_parts = str(episode["trace_manifest_ref"]).split("/")
    if len(trace_parts) != 3 or trace_parts[0] != "runs" or trace_parts[2] != "manifest.json":
        raise DeliveryRejected(
            "invalid_trace_reference", "Episode trace reference is invalid.", status_code=409
        )
    return {
        **retained,
        "m4a": {
            "artifact_ref": episode["artifact_refs"]["m4a"],
            "sha256": hashlib.sha256(m4a.read_bytes()).hexdigest(),
            "size_bytes": m4a.stat().st_size,
            "media_type": "audio/mp4",
            "codec": "aac-lc",
            "stream_url": f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/m4a",
        },
        "deliveries": deliveries,
        "progress": progress,
        "offline_retention_verified": False,
        "trace_url": f"/api/runs/{trace_parts[1]}",
    }
