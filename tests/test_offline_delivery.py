import hashlib
import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from test_episode_generation import make_generation_pdf
from test_extraction_warning_review import inject_source_warning

from ai_learning_audiobook.app import create_app


async def create_multisession_plan(client: AsyncClient) -> tuple[str, dict[str, object]]:
    """Create one synthetic confirmed plan with at least two Listening Sessions.

    Inputs:
        client: Async client bound to an isolated Local Orchestrator.
    Functionality:
        Imports an eight-page native-text source and confirms its complete span under 5–10-minute
        packing bounds so delivery can prove next-session unlock behavior.
    Outputs:
        Tuple of workspace identity and confirmed multi-session plan mapping.
    Failures:
        Fails the calling test when import/planning rejects or packing produces fewer sessions.
    """
    imported = await client.post(
        "/api/book-workspaces/import",
        content=make_generation_pdf(page_count=8),
        headers={"content-type": "application/pdf", "x-source-filename": "delivery.pdf"},
    )
    assert imported.status_code == 201, imported.text
    workspace_id = imported.json()["workspace"]["workspace_id"]
    planned = await client.post(
        f"/api/book-workspaces/{workspace_id}/plans",
        json={
            "heading_index": 0,
            "start_physical_page": 1,
            "end_physical_page": 8,
            "minimum_minutes": 5.0,
            "maximum_minutes": 10.0,
            "allow_cross_chapter": False,
            "approve_short_tail": True,
            "boundary_note": "Multi-session delivery fixture.",
        },
    )
    assert planned.status_code == 201, planned.text
    plan = planned.json()["plan"]
    assert len(plan["listening_sessions"]) >= 2
    return str(workspace_id), plan


async def generate_local_provider_episode(
    client: AsyncClient, workspace_id: str, plan: dict[str, object]
) -> dict[str, object]:
    """Generate one offline provider-contract Episode ready for delivery tests.

    Inputs:
        client: Async client bound to an isolated Local Orchestrator.
        workspace_id: Imported synthetic Book Workspace identity.
        plan: Confirmed multi-session plan mapping.
    Functionality:
        Uses selected local contract routes for session one and asserts ready M4A publication.
    Outputs:
        Complete provider-generation HTTP payload mapping.
    Failures:
        Fails the calling test when provider generation does not return HTTP 201.
    """
    response = await client.post(
        f"/api/book-workspaces/{workspace_id}/provider-episodes",
        json={
            "plan_id": plan["plan_id"],
            "session_number": 1,
            "text_route": "local_llama",
            "speech_route": "local_kokoro",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_successful_delivery_copies_only_m4a_and_unlocks_without_generation(
    tmp_path: Path,
) -> None:
    """Verify successful copy preserves the complete result and only unlocks next work.

    Inputs:
        tmp_path: Pytest-owned isolated data root and approved output parent.
    Functionality:
        Generates session one, approves an isolated folder, delivers, inspects folder/local
        artifacts/progress/queue/complete result, and checks the honest offline-retention claim.
    Outputs:
        None; passes when only M4A is copied and session two is unlocked but not started.
    Failures:
        Fails if evidence is removed, extra files copy, offline state is overstated, or work starts.
    """
    app_root = tmp_path / "app"
    destination = tmp_path / "approved-output"
    destination.mkdir()
    app = create_app(app_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, plan = await create_multisession_plan(client)
        generated = await generate_local_provider_episode(client, workspace_id, plan)
        episode_id = str(cast_dict(generated["episode"])["episode_id"])
        job_id = str(cast_dict(generated["job"])["job_id"])
        local_job_root = (
            app_root / "book-workspaces" / workspace_id / "episodes" / episode_id / "jobs" / job_id
        )
        local_hashes_before = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in local_job_root.iterdir()
            if path.is_file()
        }
        configured = await client.put(
            "/api/delivery-configuration",
            json={"destination": str(destination), "notification_mode": "in_app"},
        )
        delivered = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        result = await client.get(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/result"
        )
        trace = await client.get(result.json()["trace_url"])
        queue = await client.get("/api/generation-queue")
        notifications = await client.get("/api/notifications")

    assert configured.status_code == 200
    assert configured.json()["configuration"]["copy_only_m4a"] is True
    assert configured.json()["configuration"]["offline_retention_verifiable"] is False
    assert delivered.status_code == 201, delivered.text
    outcome = delivered.json()
    assert outcome["delivery"]["status"] == "delivered"
    assert outcome["delivery"]["copied"] is True
    assert outcome["delivery"]["offline_retention_verified"] is False
    assert "not verified" in outcome["delivery"]["offline_retention_claim"]
    copied = list(destination.iterdir())
    assert len(copied) == 1 and copied[0].suffix == ".m4a"
    assert (
        hashlib.sha256(copied[0].read_bytes()).hexdigest() == outcome["delivery"]["source_sha256"]
    )
    local_hashes_after = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in local_job_root.iterdir()
        if path.is_file() and path.name != "job.json"
    }
    assert all(
        local_hashes_after[name] == digest
        for name, digest in local_hashes_before.items()
        if name != "job.json"
    )
    progress = outcome["progress"]
    assert progress["completed_session_numbers"] == [1]
    assert progress["next_session_number"] == 2
    assert progress["next_session_unlocked"] is True
    assert progress["next_session_generation_started"] is False
    assert progress["generation_started_session_numbers"] == []
    assert len(queue.json()["queue"]["entries"]) == 1
    assert {record["event_type"] for record in notifications.json()["notifications"]} >= {
        "readiness",
        "delivery",
    }
    complete = result.json()
    for field in (
        "episode",
        "script",
        "transcript",
        "transformation_report",
        "validation",
        "provider_provenance",
        "cost",
        "m4a",
        "deliveries",
        "progress",
        "trace_url",
    ):
        assert field in complete
    assert all(segment["page_references"] for segment in complete["transcript"]["segments"])
    assert complete["offline_retention_verified"] is False
    assert trace.status_code == 200
    assert trace.json()["manifest"]["run_id"] in complete["trace_url"]


def cast_dict(value: object) -> dict[str, object]:
    """Narrow one JSON-like object for strict test typing without production assertions.

    Inputs:
        value: Candidate mapping returned by decoded HTTP JSON.
    Functionality:
        Requires a dictionary and returns it with a broad object value type.
    Outputs:
        The unchanged dictionary.
    Failures:
        Raises AssertionError when the decoded value is not a dictionary.
    """
    assert isinstance(value, dict)
    return value


@pytest.mark.asyncio
async def test_delivery_failure_retry_and_idempotency_never_regenerate_episode(
    tmp_path: Path,
) -> None:
    """Break the destination, recover it, and repeat delivery without regenerating.

    Inputs:
        tmp_path: Pytest-owned isolated data/destination parent.
    Functionality:
        Removes an approved empty destination before copy, inspects actionable failure/local
        integrity, recreates it, retries successfully, and repeats an idempotent third request.
    Outputs:
        None; passes when all attempts are traced and the same job/M4A remain current.
    Failures:
        Fails if failure destroys readiness, retry regenerates, or same-byte delivery conflicts.
    """
    app_root = tmp_path / "app"
    destination = tmp_path / "approved-output"
    destination.mkdir()
    app = create_app(app_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, plan = await create_multisession_plan(client)
        generated = await generate_local_provider_episode(client, workspace_id, plan)
        episode = cast_dict(generated["episode"])
        episode_id = str(episode["episode_id"])
        job_id = str(cast_dict(generated["job"])["job_id"])
        await client.put(
            "/api/delivery-configuration",
            json={"destination": str(destination), "notification_mode": "in_app"},
        )
        destination.rmdir()
        failed = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        retained_after_failure = await client.get(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}"
        )
        destination.mkdir()
        retried = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        repeated = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        complete = await client.get(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/result"
        )
        queue = await client.get("/api/generation-queue")
        notifications = await client.get("/api/notifications")

    assert failed.status_code == 422
    assert failed.json()["error"]["code"] == "invalid_delivery_destination"
    assert retained_after_failure.status_code == 200
    assert retained_after_failure.json()["episode"]["status"] == "ready"
    assert retained_after_failure.json()["episode"]["current_job_id"] == job_id
    assert retried.status_code == 201, retried.text
    assert retried.json()["delivery"]["idempotent"] is False
    assert repeated.status_code == 201
    assert repeated.json()["delivery"]["idempotent"] is True
    assert repeated.json()["episode"]["current_job_id"] == job_id
    statuses = [attempt["status"] for attempt in complete.json()["deliveries"]]
    assert statuses == ["failed", "delivered", "delivered"]
    assert len(queue.json()["queue"]["entries"]) == 1
    assert {record["event_type"] for record in notifications.json()["notifications"]} >= {
        "failure",
        "delivery",
    }


@pytest.mark.asyncio
async def test_conflicting_target_is_not_overwritten_and_local_result_stays_ready(
    tmp_path: Path,
) -> None:
    """Place different bytes at the delivery name and prove copy refuses overwrite.

    Inputs:
        tmp_path: Pytest-owned isolated data/destination parent.
    Functionality:
        Derives the fixed delivery name from a first successful copy, replaces destination bytes,
        retries, and verifies both conflicting bytes and complete local M4A remain unchanged.
    Outputs:
        None; passes when target conflict is actionable and non-destructive.
    Failures:
        Fails if delivery overwrites external content or mutates/removes local evidence.
    """
    app_root = tmp_path / "app"
    destination = tmp_path / "approved-output"
    destination.mkdir()
    app = create_app(app_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, plan = await create_multisession_plan(client)
        generated = await generate_local_provider_episode(client, workspace_id, plan)
        episode_id = str(cast_dict(generated["episode"])["episode_id"])
        await client.put(
            "/api/delivery-configuration",
            json={"destination": str(destination), "notification_mode": "in_app"},
        )
        first = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        target = destination / first.json()["delivery"]["delivered_filename"]
        target.write_bytes(b"different external content")
        conflict = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/deliveries"
        )
        result = await client.get(
            f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/result"
        )

    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "delivery_target_conflict"
    assert target.read_bytes() == b"different external content"
    assert result.json()["episode"]["status"] == "ready"
    assert result.json()["m4a"]["sha256"] == first.json()["delivery"]["source_sha256"]


@pytest.mark.asyncio
async def test_notification_collection_covers_trust_states_without_source_content(
    tmp_path: Path,
) -> None:
    """Exercise review, paid approval, readiness, failure, and delivery notification categories.

    Inputs:
        tmp_path: Pytest-owned isolated data root.
    Functionality:
        Triggers review, provider approval, readiness/delivery, and failed configuration paths,
        then inspects source-free in-app notification records.
    Outputs:
        None; passes when required status categories are visible and omit source/credentials.
    Failures:
        Fails if asynchronous states are silent or notification content leaks book text/secrets.
    """
    app_root = tmp_path / "app"
    destination = tmp_path / "approved-output"
    destination.mkdir()
    app = create_app(app_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, plan = await create_multisession_plan(client)
        inject_source_warning(
            app_root,
            workspace_id,
            {"source_index_id": plan["source_index_sha256"]},
            severity="review_required",
            code="page_furniture_candidate",
        )
        await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        paid = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 2,
                "text_route": "local_llama",
                "speech_route": "hosted_openai_tts",
            },
        )
        assert paid.status_code == 409
        notifications = await client.get("/api/notifications")

    records = notifications.json()["notifications"]
    types = {record["event_type"] for record in records}
    assert {"review", "paid_approval"} <= types
    serialized = json.dumps(records).casefold()
    assert "faithful source evidence" not in serialized
    assert "api_key" not in serialized
    assert "bearer " not in serialized


@pytest.mark.asyncio
async def test_delivery_configuration_and_browser_contract_reject_unsafe_paths(
    tmp_path: Path,
) -> None:
    """Challenge relative/symlink destinations and inspect complete delivery browser wiring.

    Inputs:
        tmp_path: Pytest-owned isolated data root.
    Functionality:
        Submits relative and symlink paths, then checks complete-result, copy, offline-claim,
        progress, notification, configuration, and callback controls in the private browser.
    Outputs:
        None; passes when unsafe paths fail and Ticket 07 remains fully operable through HTTP/UI.
    Failures:
        Fails if copy can escape approval or any trust/delivery control is absent.
    """
    app = create_app(tmp_path / "app")
    real_destination = tmp_path / "real-output"
    real_destination.mkdir()
    link_destination = tmp_path / "linked-output"
    link_destination.symlink_to(real_destination, target_is_directory=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        relative = await client.put(
            "/api/delivery-configuration",
            json={"destination": "relative/output", "notification_mode": "in_app"},
        )
        linked = await client.put(
            "/api/delivery-configuration",
            json={"destination": str(link_destination), "notification_mode": "in_app"},
        )
        page = await client.get("/")

    assert relative.status_code == 422
    assert linked.status_code == 422
    for control_id in (
        "delivery-destination",
        "notification-mode",
        "approve-delivery-destination",
        "complete-episode",
        "inspect-complete-result",
        "deliver-episode",
        "delivery-status",
        "complete-result",
        "notification-result",
    ):
        assert f'id="{control_id}"' in page.text
    assert "/api/delivery-configuration" in page.text
    assert "/deliveries" in page.text
    assert "/result" in page.text
    assert "offline_retention_claim" in page.text
    assert "submitEpisodeDelivery" in page.text
    assert "inspectCompleteEpisode" in page.text
