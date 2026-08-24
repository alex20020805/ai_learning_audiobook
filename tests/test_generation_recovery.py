from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from test_episode_generation import create_confirmed_generation_plan

from ai_learning_audiobook import generation_service
from ai_learning_audiobook.app import create_app


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stage",
    ["queued", "extracting", "scripting", "synthesizing", "assembling", "validating"],
)
async def test_cancellation_at_every_durable_stage_never_publishes_partial_episode(
    tmp_path: Path, stage: str
) -> None:
    """Challenge cancellation after each atomic stage checkpoint through public HTTP.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
        stage: Durable lifecycle boundary at which generation deliberately returns control.
    Functionality:
        Starts a checkpoint-paused job, cancels it, reloads its job/queue/Episode state, and
        checks that completed files remain explainable but unpublished.
    Outputs:
        None; passes when cancellation is terminal, consistent, traced, and publication-free.
    Failures:
        Fails if cancellation loses artifacts/checkpoints, leaves active work, or publishes.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        started = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "pause_after_stage": stage,
            },
        )
        assert started.status_code == 202, started.text
        job_id = started.json()["job"]["job_id"]
        cancelled = await client.post(
            f"/api/generation-jobs/{job_id}/actions", json={"action": "cancel"}
        )
        inspected = await client.get(f"/api/generation-jobs/{job_id}")
        queue = await client.get("/api/generation-queue")
        episodes = await client.get(f"/api/book-workspaces/{workspace_id}/episodes")
        trace = await client.get(f"/api/runs/{cancelled.json()['run_id']}")

    assert cancelled.status_code == 200, cancelled.text
    job = inspected.json()["job"]
    assert job["status"] == "cancelled"
    assert [transition["to"] for transition in job["transitions"]][-2:] == [
        "cancel_requested",
        "cancelled",
    ]
    assert job["checkpoints"][-1]["stage"] == stage
    assert set(job["artifact_dispositions"].values()) <= {"retained_not_published"}
    assert job["cost"]["total_usd"] == 0.0
    assert job["terminal"]["reason"]
    assert queue.json()["queue"]["active_job_count"] == 0
    assert episodes.json()["episodes"] == []
    events = trace.json()["events"]
    assert any(event["event_type"] == "generation_terminal_state" for event in events)
    assert not (
        tmp_path
        / "book-workspaces"
        / workspace_id
        / "episodes"
        / job["episode_id"]
        / "episode.json"
    ).exists()


@pytest.mark.asyncio
async def test_compatible_ready_retry_reuses_complete_checkpoint_chain(tmp_path: Path) -> None:
    """Verify an exact retry creates a new version without repeating model or speech work.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Generates a ready Episode, retries the exact job, compares hashes and checkpoint IDs,
        and inspects the recovery trace for absence of synthesis calls.
    Outputs:
        None; passes when complete compatible checkpoints are reused and remain distinguishable.
    Failures:
        Fails if retry overwrites the parent, changes bytes, or silently recomputes synthesis.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        first = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        first_payload = first.json()
        retried = await client.post(
            f"/api/generation-jobs/{first_payload['job']['job_id']}/actions",
            json={"action": "retry"},
        )
        trace = await client.get(f"/api/runs/{retried.json()['run_id']}")

    assert retried.status_code == 201, retried.text
    outcome = retried.json()
    assert outcome["compatibility"]["compatible"] is True
    assert outcome["compatibility"]["changed_fields"] == []
    assert outcome["job"]["job_id"] != first_payload["job"]["job_id"]
    assert outcome["job"]["version"] == 2
    assert outcome["job"]["recovery_parent_job_id"] == first_payload["job"]["job_id"]
    assert outcome["job"]["reused_checkpoint_ids"] == [
        checkpoint["checkpoint_id"] for checkpoint in first_payload["job"]["checkpoints"]
    ]
    assert {name: evidence["sha256"] for name, evidence in outcome["job"]["artifacts"].items()} == {
        name: evidence["sha256"] for name, evidence in first_payload["job"]["artifacts"].items()
    }
    assert outcome["episode"]["current_job_id"] == outcome["job"]["job_id"]
    events = trace.json()["events"]
    assert any(event["event_type"] == "generation_checkpoint_reused" for event in events)
    assert not any(
        event.get("function") == "synthesize_fake_speech"
        for event in events
        if event["event_type"] == "function_started"
    )


@pytest.mark.asyncio
async def test_incompatible_retry_marks_obsolete_queued_work_stale(tmp_path: Path) -> None:
    """Verify changed duration/plan pins invalidate queued work instead of reusing it.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Pauses one plan in queued state, creates a changed duration-policy plan through HTTP,
        retries toward it, and inspects both immutable job versions and compatibility evidence.
    Outputs:
        None; passes when old work is stale and only fresh replacement work becomes current.
    Failures:
        Fails if incompatible checkpoints are reused or obsolete queued work publishes.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, first_plan = await create_confirmed_generation_plan(client)
        queued = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={
                "plan_id": first_plan["plan_id"],
                "session_number": 1,
                "pause_after_stage": "queued",
            },
        )
        changed = await client.post(
            f"/api/book-workspaces/{workspace_id}/plans",
            json={
                "heading_index": 0,
                "start_physical_page": 1,
                "end_physical_page": 4,
                "minimum_minutes": 6.0,
                "maximum_minutes": 11.0,
                "allow_cross_chapter": False,
                "approve_short_tail": False,
                "boundary_note": "Changed duration policy for staleness QA.",
            },
        )
        assert changed.status_code == 201, changed.text
        second_plan = changed.json()["plan"]
        retried = await client.post(
            f"/api/generation-jobs/{queued.json()['job']['job_id']}/actions",
            json={"action": "retry", "plan_id": second_plan["plan_id"], "session_number": 1},
        )
        old = await client.get(f"/api/generation-jobs/{queued.json()['job']['job_id']}")
        queue = await client.get("/api/generation-queue")

    assert retried.status_code == 201, retried.text
    assert retried.json()["compatibility"]["compatible"] is False
    assert "plan_id" in retried.json()["compatibility"]["changed_fields"]
    assert "duration_policy_version" in retried.json()["compatibility"]["changed_fields"]
    assert old.json()["job"]["status"] == "stale"
    assert old.json()["job"]["artifact_dispositions"]
    assert retried.json()["job"]["recovery_parent_job_id"] == old.json()["job"]["job_id"]
    assert retried.json()["episode"]["plan_id"] == second_plan["plan_id"]
    assert [entry["status"] for entry in queue.json()["queue"]["entries"]] == ["stale", "ready"]


@pytest.mark.asyncio
async def test_running_supersession_cannot_publish_old_job_or_be_replayed(tmp_path: Path) -> None:
    """Verify replacement terminalizes running work before publishing the new version.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Pauses after synthesis, supersedes the job with the same current selection, then tries
        an out-of-order cancellation against the old job and inspects retained current state.
    Outputs:
        None; passes when only the replacement is current and old artifacts stay distinguishable.
    Failures:
        Fails if superseded work can resume, overwrite current state, or disappear from history.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        running = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "pause_after_stage": "synthesizing",
            },
        )
        old_job_id = running.json()["job"]["job_id"]
        replaced = await client.post(
            f"/api/generation-jobs/{old_job_id}/actions",
            json={"action": "supersede"},
        )
        replay = await client.post(
            f"/api/generation-jobs/{old_job_id}/actions", json={"action": "cancel"}
        )
        retained = await client.get(
            f"/api/book-workspaces/{workspace_id}/episodes/{replaced.json()['episode']['episode_id']}"
        )
        old = await client.get(f"/api/generation-jobs/{old_job_id}")

    assert replaced.status_code == 201, replaced.text
    assert replaced.json()["superseded_job"]["status"] == "superseded"
    assert replaced.json()["job"]["recovery_parent_job_id"] == old_job_id
    assert retained.json()["episode"]["current_job_id"] == replaced.json()["job"]["job_id"]
    assert old.json()["job"]["status"] == "superseded"
    assert old.json()["job"]["artifact_dispositions"]["audio_chunks"] == ("retained_not_published")
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "job_not_cancellable"


@pytest.mark.asyncio
async def test_failed_validation_retains_error_cost_checkpoints_and_dispositions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Force a zero-tolerance validation failure and inspect its durable terminal evidence.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
        monkeypatch: Pytest fixture used to make the deterministic validator reject output.
    Functionality:
        Runs generation through the HTTP boundary with one failed validation check, then reads
        queue, job, Episode collection, artifacts, costs, errors, and causal trace state.
    Outputs:
        None; passes when failed work is fully explainable and cannot publish.
    Failures:
        Fails if a validation defect strands active work or loses partial cost/artifact evidence.
    """

    def reject_validation(*args: object, **kwargs: object) -> dict[str, object]:
        """Return one deterministic failed validation result for the public-boundary test.

        Inputs:
            args: Positional production validation inputs intentionally ignored by this fixture.
            kwargs: Keyword production validation inputs intentionally ignored by this fixture.
        Functionality:
            Simulates a zero-tolerance coverage failure after prior atomic stages completed.
        Outputs:
            Minimal schema-compatible failed validation mapping.
        Failures:
            Does not raise.
        """
        return {
            "schema_version": "1",
            "passed": False,
            "checks": {"source_coverage_complete": False},
            "validated_at": "fixture",
        }

    monkeypatch.setattr(generation_service, "validate_ready_episode", reject_validation)
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        failed = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        queue = await client.get("/api/generation-queue")
        job_id = queue.json()["queue"]["entries"][0]["job_id"]
        job_response = await client.get(f"/api/generation-jobs/{job_id}")
        episodes = await client.get(f"/api/book-workspaces/{workspace_id}/episodes")

    assert failed.status_code == 409
    assert failed.json()["error"]["code"] == "episode_validation_failed"
    job = job_response.json()["job"]
    assert job["status"] == "failed"
    assert job["terminal"]["error"]["code"] == "episode_validation_failed"
    assert job["errors"][-1]["checks"]["source_coverage_complete"] is False
    assert job["cost"]["total_usd"] == 0.0
    assert job["checkpoints"][-1]["stage"] == "assembling"
    assert job["artifact_dispositions"]["validation"] == "retained_not_published"
    assert queue.json()["queue"]["active_job_count"] == 0
    assert episodes.json()["episodes"] == []


@pytest.mark.asyncio
async def test_recovery_boundary_rejects_malformed_actions_and_exposes_browser_controls(
    tmp_path: Path,
) -> None:
    """Challenge strict recovery inputs and verify the browser exposes durable actions.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Sends unknown/extra actions and inspects the self-contained browser contract for stage,
        job, action, status, and public endpoint wiring.
    Outputs:
        None; passes when malformed work is rejected and all recovery controls are reachable.
    Failures:
        Fails if request coercion occurs, unknown fields pass, or UI recovery wiring disappears.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        queued = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "pause_after_stage": "queued",
            },
        )
        job_id = queued.json()["job"]["job_id"]
        unknown = await client.post(
            f"/api/generation-jobs/{job_id}/actions", json={"action": "publish_old"}
        )
        extra = await client.post(
            f"/api/generation-jobs/{job_id}/actions",
            json={"action": "cancel", "unexpected": True},
        )
        invalid_pause = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1, "pause_after_stage": "ready"},
        )
        page = await client.get("/")

    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "invalid_job_action"
    assert extra.status_code == 422
    assert invalid_pause.status_code == 422
    assert invalid_pause.json()["error"]["code"] == "invalid_pause_stage"
    for control_id in (
        "pause-after-stage",
        "recovery-job",
        "recovery-action",
        "apply-recovery-action",
        "recovery-status",
    ):
        assert f'id="{control_id}"' in page.text
    assert "/api/generation-jobs/${recoveryJobInput.value}/actions" in page.text
    assert "submitGenerationJobAction" in page.text
    assert "if (payload.job?.job_id) recoveryJobInput.value = payload.job.job_id" in page.text
    assert "payload.episode === null ? null" in page.text
