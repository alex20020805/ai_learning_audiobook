import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from test_episode_generation import create_confirmed_generation_plan

from ai_learning_audiobook.app import create_app


@pytest.mark.asyncio
async def test_local_provider_contracts_publish_complete_aac_m4a_evidence(tmp_path: Path) -> None:
    """Run both selected local adapter contracts and inspect ready provider evidence.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Generates through local text/speech routes, streams M4A, reads retained detail and trace,
        and compares the canonical request identities/settings recorded for both attempts.
    Outputs:
        None; passes when provider-neutral evidence and AAC-LC delivery are complete and offline.
    Failures:
        Fails for missing provenance/settings, inconsistent requests, invalid M4A, cost, or trace.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "text_route": "local_llama",
                "speech_route": "local_kokoro",
                "run_mode": "contract_test",
                "operator_action": False,
            },
        )
        assert generated.status_code == 201, generated.text
        payload = generated.json()
        episode_id = payload["episode"]["episode_id"]
        detail = await client.get(f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}")
        m4a = await client.get(f"/api/book-workspaces/{workspace_id}/episodes/{episode_id}/m4a")
        trace = await client.get(f"/api/runs/{payload['run_id']}")

    assert payload["episode"]["delivery_audio"] == {
        "artifact_ref": payload["job"]["artifacts"]["m4a"]["artifact_ref"],
        "container": "m4a",
        "codec": "aac-lc",
    }
    attempts = payload["provider_attempts"]
    assert [attempt["provider_kind"] for attempt in attempts] == [
        "local_llama",
        "local_kokoro",
    ]
    assert [attempt["stage"] for attempt in attempts] == ["text", "speech"]
    for attempt in attempts:
        for field in (
            "requested_model",
            "reported_model",
            "runtime_version",
            "input_sha256",
            "prompt_template_version",
            "output_schema_version",
            "started_at",
            "finished_at",
            "latency_ms",
            "settings",
            "request_artifact_ref",
            "result_artifact_ref",
        ):
            assert attempt[field] not in (None, "")
        assert attempt["network_used"] is False
        assert attempt["actual_cost_usd"] == 0
    assert attempts[0]["settings"]["tools_enabled"] is False
    assert attempts[1]["settings"]["sample_rate_hz"] == 24_000
    assert attempts[1]["settings"]["voice"] == "af_heart"
    assert payload["episode"]["provider_provenance"]["network_used"] is False
    assert payload["episode"]["provider_provenance"]["paid_usage"] is False
    assert payload["episode"]["cost"]["total_usd"] == 0
    assert detail.json()["provider_provenance"] == payload["episode"]["provider_provenance"]
    assert m4a.status_code == 200
    assert m4a.headers["content-type"].startswith("audio/mp4")
    assert len(m4a.content) > 12 and m4a.content[4:8] == b"ftyp"
    events = trace.json()["events"]
    provider_events = [event for event in events if event["event_type"] == "provider_attempt"]
    assert [event["provider_kind"] for event in provider_events] == [
        "local_llama",
        "local_kokoro",
    ]
    assert "spoken_text" not in json.dumps(provider_events)


@pytest.mark.asyncio
async def test_hosted_speech_pauses_before_paid_use_and_consumes_one_approval(
    tmp_path: Path,
) -> None:
    """Verify hosted speech cannot run until one exact proposal is approved once.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Selects metered hosted speech, inspects the paused proposal and empty Episode collection,
        approves it, then attempts to replay the same approval after successful M4A generation.
    Outputs:
        None; passes when no paid use occurs early and authorization is single-use.
    Failures:
        Fails if billing starts automatically, consent lacks exact details, or replay succeeds.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        paused = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "text_route": "hosted_codex_subscription",
                "speech_route": "hosted_openai_tts",
            },
        )
        assert paused.status_code == 409, paused.text
        approval = paused.json()["approval"]
        before = await client.get(f"/api/book-workspaces/{workspace_id}/episodes")
        approved = await client.post(
            f"/api/provider-approvals/{approval['approval_id']}/decisions",
            json={"approve": True, "override_budget": False},
        )
        replay = await client.post(
            f"/api/provider-approvals/{approval['approval_id']}/decisions",
            json={"approve": True, "override_budget": False},
        )

    assert paused.json()["job"]["status"] == "awaiting_paid_approval"
    assert paused.json()["episode"] is None
    assert before.json()["episodes"] == []
    assert approval["stage"] == "speech"
    assert approval["provider"] == "openai-api"
    assert approval["route"] == "hosted_openai_tts"
    assert approval["model"] == "gpt-4o-mini-tts-2025-12-15"
    assert approval["reason"]
    assert approval["incremental_estimate_usd"] == 0.35
    assert approval["episode_projected_total_usd"] <= approval["episode_ceiling_usd"]
    assert approval["book_projected_total_usd"] <= approval["book_ceiling_usd"]
    assert approval["authorized_attempts"] == 0
    assert approved.status_code == 201, approved.text
    outcome = approved.json()
    assert outcome["approval"]["status"] == "consumed"
    assert outcome["approval"]["authorized_attempts"] == 1
    assert outcome["approval"]["authorization_status"] == "consumed"
    assert outcome["approval"]["consumed_by_job_id"] == outcome["job"]["job_id"]
    assert outcome["episode"]["provider_provenance"]["paid_usage"] is True
    assert outcome["episode"]["cost"]["total_usd"] == 0.35
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "approval_already_decided"


@pytest.mark.asyncio
async def test_decline_closes_paid_pause_without_episode_or_authorization(tmp_path: Path) -> None:
    """Verify declining a metered route closes the job without creating paid credentials.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Requests a paid text fallback, declines the exact proposal, and inspects queue and files.
    Outputs:
        None; passes when the job is cancelled and no ready Episode or authorization exists.
    Failures:
        Fails if decline spends, publishes, remains active, or fabricates authorization metadata.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        paused = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "text_route": "paid_openai_text",
                "speech_route": "local_kokoro",
            },
        )
        approval = paused.json()["approval"]
        declined = await client.post(
            f"/api/provider-approvals/{approval['approval_id']}/decisions",
            json={"approve": False, "override_budget": False},
        )
        episodes = await client.get(f"/api/book-workspaces/{workspace_id}/episodes")
        queue = await client.get("/api/generation-queue")

    assert declined.status_code == 200
    assert declined.json()["approval"]["status"] == "declined"
    assert "paid_authorization_id" not in declined.json()["approval"]
    assert declined.json()["job"]["status"] == "cancelled"
    assert episodes.json()["episodes"] == []
    assert queue.json()["queue"]["active_job_count"] == 0


@pytest.mark.asyncio
async def test_book_budget_requires_explicit_override_before_single_attempt(tmp_path: Path) -> None:
    """Challenge the US$25 book ceiling with a retained prior-cost fixture.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Seeds an isolated ready-cost record near the book ceiling, requests hosted speech,
        attempts ordinary approval, then explicitly overrides and checks the final actual total.
    Outputs:
        None; passes when the first decision remains paused and override alone authorizes once.
    Failures:
        Fails if projected over-budget work runs without explicit override or cannot be audited.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        prior_path = (
            tmp_path / "book-workspaces" / workspace_id / "episodes" / ("f" * 64) / "episode.json"
        )
        prior_path.parent.mkdir(parents=True)
        prior_path.write_text(json.dumps({"cost": {"total_usd": 24.8}}), encoding="utf-8")
        paused = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={
                "plan_id": plan["plan_id"],
                "session_number": 1,
                "text_route": "local_llama",
                "speech_route": "hosted_openai_tts",
            },
        )
        approval = paused.json()["approval"]
        blocked = await client.post(
            f"/api/provider-approvals/{approval['approval_id']}/decisions",
            json={"approve": True, "override_budget": False},
        )
        overridden = await client.post(
            f"/api/provider-approvals/{approval['approval_id']}/decisions",
            json={"approve": True, "override_budget": True},
        )

    assert approval["book_projected_total_usd"] == 25.15
    assert approval["requires_budget_override"] is True
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "budget_override_required"
    assert overridden.status_code == 201, overridden.text
    assert overridden.json()["approval"]["override_budget"] is True
    assert overridden.json()["approval"]["actual_cost_usd"] == 0.35


@pytest.mark.asyncio
async def test_real_evaluation_and_malformed_routes_fail_before_network_or_job(
    tmp_path: Path,
) -> None:
    """Attack operator gating, route allowlists, strict fields, and unconfigured runtimes.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Sends real mode without/with consent, unknown routes, and an extra secret-like field,
        then inspects the queue to prove all rejections happened before provider/job activity.
    Outputs:
        None; passes when no network-capable work or paid authorization is started implicitly.
    Failures:
        Fails if browser values select arbitrary providers or explicit real prerequisites leak.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        base = {
            "plan_id": plan["plan_id"],
            "session_number": 1,
            "text_route": "local_llama",
            "speech_route": "local_kokoro",
            "run_mode": "real_evaluation",
        }
        no_consent = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={**base, "operator_action": False},
        )
        unconfigured = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={**base, "operator_action": True},
        )
        unknown = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={**base, "run_mode": "contract_test", "text_route": "shell_command"},
        )
        extra = await client.post(
            f"/api/book-workspaces/{workspace_id}/provider-episodes",
            json={**base, "api_key": "must-not-pass"},
        )
        queue = await client.get("/api/generation-queue")

    assert no_consent.status_code == 409
    assert no_consent.json()["error"]["code"] == "operator_action_required"
    assert unconfigured.status_code == 409
    assert unconfigured.json()["error"]["code"] == "real_provider_not_configured"
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "invalid_provider_route"
    assert extra.status_code == 422
    assert queue.json()["queue"]["entries"] == []


@pytest.mark.asyncio
async def test_browser_exposes_routes_paid_evidence_and_single_use_decision(tmp_path: Path) -> None:
    """Verify provider routing and paid approval are operable through the private browser.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Loads the self-contained UI and checks routes, operator consent, approval evidence,
        explicit override, M4A player, and public endpoint wiring.
    Outputs:
        None; passes when Ticket 06 controls are present and wired to orchestrator truth.
    Failures:
        Fails if provider or consent behavior exists only behind internal Python functions.
    """
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/")

    for control_id in (
        "text-provider-route",
        "speech-provider-route",
        "provider-run-mode",
        "operator-action",
        "generate-provider-episode",
        "provider-status",
        "provider-result",
        "provider-audio",
        "paid-approval",
        "paid-approval-result",
        "approve-paid-attempt",
        "override-provider-budget",
        "apply-paid-decision",
    ):
        assert f'id="{control_id}"' in page.text
    assert "/provider-episodes" in page.text
    assert "/api/provider-approvals/${activePaidApprovalId}/decisions" in page.text
    assert "submitProviderGeneration" in page.text
    assert "submitPaidDecision" in page.text
