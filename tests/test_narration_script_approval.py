import json
import os
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from httpx import ASGITransport, AsyncClient
from test_episode_generation import create_confirmed_generation_plan

import ai_learning_audiobook.narration_service as narration_service
from ai_learning_audiobook.app import create_app
from ai_learning_audiobook.narration_service import (
    DEFAULT_LLAMA_MODEL_SHA256,
    NarrationRejected,
)


def successful_local_text_runtime(request: dict[str, Any]) -> dict[str, Any]:
    """Return one source-complete result at the external text-runtime test boundary.

    Inputs:
        request: Provider-neutral narration request containing ordered source segments.
    Functionality:
        Echoes the source wording as a valid model result while supplying fixed independent
        runtime evidence; application behavior remains exercised only through public HTTP.
    Outputs:
        Qualified local-runtime result with one output for every requested source node.
    Failures:
        Raises KeyError if the public flow sends an incomplete provider request.
    """
    return {
        "provider_kind": "local_llama",
        "requested_model": "Qwen3.5-9B-Q6_K.gguf",
        "reported_model": "Qwen3.5-9B-Q6_K.gguf",
        "runtime_version": "b10090-7347430f4",
        "model_sha256": DEFAULT_LLAMA_MODEL_SHA256,
        "started_at": "2026-08-27T12:00:00+00:00",
        "finished_at": "2026-08-27T12:00:01+00:00",
        "latency_ms": 1000.0,
        "settings": {
            "temperature": 0,
            "max_output_tokens": 4096,
            "schema_enforced": True,
            "tools_enabled": False,
            "thinking_enabled": False,
        },
        "usage": {"prompt_tokens": 100, "completion_tokens": 80, "total_tokens": 180},
        "actual_cost_usd": 0.0,
        "network_used": False,
        "loopback_used": True,
        "validation_attempts": 1,
        "validated_output": {
            "segments": [
                {"node_id": segment["node_id"], "replacements": []}
                for segment in request["source_packet"]
            ]
        },
        "warnings": [],
    }


def incomplete_local_text_runtime(request: dict[str, Any]) -> dict[str, Any]:
    """Return a provenance-complete result that omits most requested source units.

    Inputs:
        request: Provider-neutral narration request containing ordered source segments.
    Functionality:
        Reuses the known-good boundary evidence but deliberately returns only the first segment.
    Outputs:
        Structurally shaped but source-incomplete provider result.
    Failures:
        Raises KeyError if no source packet was supplied.
    """
    result = successful_local_text_runtime(request)
    result["validated_output"] = {
        "segments": cast(dict[str, Any], result["validated_output"])["segments"][:1]
    }
    return result


@pytest.mark.asyncio
async def test_learner_approves_one_retained_source_grounded_narration_candidate(
    tmp_path: Path,
) -> None:
    """Generate, inspect, approve, repeat, and reload one narration candidate via HTTP.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Creates the existing validated Episode prerequisite, invokes the injected external text
        boundary, approves its candidate twice, challenges a conflicting decision, and restarts.
    Outputs:
        None; passes when one immutable source-linked script remains approved after reload.
    Failures:
        Fails for missing provenance, weak validation, mutable approval, speech activity, or loss.
    """
    app = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode_response = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        assert episode_response.status_code == 201, episode_response.text
        episode_id = episode_response.json()["episode"]["episode_id"]
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode_id,
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        assert generated.status_code == 201, generated.text
        candidate = generated.json()["candidate"]
        inspected = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/"
            f"{candidate['candidate_id']}"
        )
        approved = await client.post(
            f"/api/narration-candidates/{candidate['candidate_id']}/decisions",
            json={"approve": True, "supersede": False},
        )
        repeated = await client.post(
            f"/api/narration-candidates/{candidate['candidate_id']}/decisions",
            json={"approve": True, "supersede": False},
        )
        conflicting = await client.post(
            f"/api/narration-candidates/{candidate['candidate_id']}/decisions",
            json={"approve": False, "supersede": False},
        )

    assert candidate["status"] == "ready_for_review"
    assert candidate["validation"]["passed"] is True
    assert all(candidate["validation"]["checks"].values())
    assert candidate["speech_synthesis_attempted"] is False
    assert candidate["provider_attempt"]["network_used"] is False
    assert candidate["provider_attempt"]["loopback_used"] is True
    assert candidate["provider_attempt"]["actual_cost_usd"] == 0
    assert candidate["provider_attempt"]["validation_attempts"] == 1
    assert candidate["script"]["segments"]
    assert all(segment["page_references"] for segment in candidate["script"]["segments"])
    assert inspected.status_code == 200
    assert inspected.json()["candidate"] == candidate
    assert approved.status_code == 200
    assert approved.json()["decision"]["status"] == "approved"
    assert approved.json()["approved_script"]["script_sha256"] == candidate["script_sha256"]
    assert repeated.status_code == 200
    assert repeated.json()["decision"] == approved.json()["decision"]
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "candidate_already_decided"

    restarted = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(
        transport=ASGITransport(app=restarted), base_url="http://test"
    ) as client:
        retained = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/"
            f"{candidate['candidate_id']}"
        )
        candidates = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates"
        )
        approved_script = await client.get(
            f"/api/book-workspaces/{workspace_id}/approved-narration-script"
        )

    assert retained.status_code == 200
    assert retained.json()["decision"] == approved.json()["decision"]
    assert candidates.status_code == 200
    assert candidates.json()["candidates"] == [
        {
            "candidate_id": candidate["candidate_id"],
            "episode_id": candidate["episode_id"],
            "status": "approved",
            "created_at": candidate["created_at"],
            "script_sha256": candidate["script_sha256"],
            "validation_passed": True,
        }
    ]
    assert approved_script.status_code == 200
    assert approved_script.json()["approved_script"] == approved.json()["approved_script"]


@pytest.mark.asyncio
async def test_incomplete_model_output_is_retained_as_rejected_and_cannot_be_approved(
    tmp_path: Path,
) -> None:
    """Retain invalid real-model evidence without offering it as an approvable script.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Generates the Ready prerequisite, submits an incomplete external model result, follows
        the returned candidate identity, and attempts to approve the rejected evidence.
    Outputs:
        None; passes when source coverage fails visibly and no approved script is created.
    Failures:
        Fails if incomplete text disappears, becomes reviewable, or can reach Speech Synthesis.
    """
    app = create_app(tmp_path, narration_text_runner=incomplete_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode_response = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        episode_id = episode_response.json()["episode"]["episode_id"]
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode_id,
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        assert generated.status_code == 409
        candidate_id = generated.json()["error"]["details"]["candidate_id"]
        retained = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/{candidate_id}"
        )
        approval = await client.post(
            f"/api/narration-candidates/{candidate_id}/decisions",
            json={"approve": True, "supersede": False},
        )
        approved_script = await client.get(
            f"/api/book-workspaces/{workspace_id}/approved-narration-script"
        )

    assert generated.json()["error"]["code"] == "narration_source_coverage_failed"
    assert retained.status_code == 200
    assert retained.json()["candidate"]["status"] == "rejected"
    assert retained.json()["candidate"]["validation"]["passed"] is False
    assert retained.json()["candidate"]["provider_attempt"]["validation_attempts"] == 1
    assert retained.json()["candidate"]["provider_attempt"]["output_sha256"]
    assert retained.json()["candidate"]["speech_synthesis_attempted"] is False
    assert approval.status_code == 409
    assert approval.json()["error"]["code"] == "narration_candidate_not_approvable"
    assert approved_script.status_code == 404


@pytest.mark.asyncio
async def test_browser_exposes_text_only_generation_review_and_approval_controls(
    tmp_path: Path,
) -> None:
    """Verify the narration workflow is operable through the private browser page.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Loads the public HTML and checks the Ready Episode selector, explicit local action,
        candidate inspection, decision, supersession, reload, and HTTP resource wiring.
    Outputs:
        None; passes when Ticket 01 is not limited to internal Python functions.
    Failures:
        Fails when any learner-visible control or public endpoint wiring is absent.
    """
    app = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/")

    assert page.status_code == 200
    for control_id in (
        "narration-episode",
        "confirm-real-narration",
        "generate-narration-candidate",
        "narration-candidate",
        "inspect-narration-candidate",
        "narration-result",
        "narration-decision",
        "supersede-narration",
        "apply-narration-decision",
        "refresh-narration-candidates",
    ):
        assert f'id="{control_id}"' in page.text
    assert "/narration-candidates" in page.text
    assert "/api/narration-candidates/${activeNarrationCandidateId}/decisions" in page.text
    assert "/approved-narration-script" in page.text
    assert "scripts/start_local_qwen.sh" in page.text
    assert "AI_AUDIOBOOK_LLAMA_API_KEY" in page.text


@pytest.mark.asyncio
async def test_narration_prerequisites_reject_before_any_real_runtime_invocation(
    tmp_path: Path,
) -> None:
    """Challenge malformed, unsupported, and unconfirmed requests before private text leaves.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Creates one Ready prerequisite, then submits absent consent, unknown route, unsafe identity,
        and extra-field requests while counting calls at the external text-runtime boundary.
    Outputs:
        None; passes when every request fails safely without invoking or retaining a candidate.
    Failures:
        Fails if validation happens after provider activity or returns unstable error contracts.
    """
    calls = 0

    def counted_runtime(request: dict[str, Any]) -> dict[str, Any]:
        """Count an unexpected external invocation and otherwise return valid output.

        Inputs:
            request: Provider-neutral narration request.
        Functionality:
            Increments the enclosing counter only if unsafe validation reaches the boundary.
        Outputs:
            Known-good local result.
        Failures:
            Propagates known-good fixture failures.
        """
        nonlocal calls
        calls += 1
        return successful_local_text_runtime(request)

    app = create_app(tmp_path, narration_text_runner=counted_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode_response = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        episode_id = episode_response.json()["episode"]["episode_id"]
        base = {
            "episode_id": episode_id,
            "text_route": "local_llama",
            "run_mode": "real_evaluation",
            "operator_action": True,
        }
        absent_consent = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={**base, "operator_action": False},
        )
        unknown_route = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={**base, "text_route": "remote-arbitrary"},
        )
        unsafe_identity = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={**base, "episode_id": "../private"},
        )
        extra_field = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={**base, "command": "run-anything"},
        )
        candidates = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates"
        )

    assert absent_consent.status_code == 409
    assert absent_consent.json()["error"]["code"] == "real_narration_action_required"
    assert unknown_route.status_code == 409
    assert unknown_route.json()["error"]["code"] == "unsupported_narration_text_route"
    assert unsafe_identity.status_code == 404
    assert unsafe_identity.json()["error"]["code"] == "invalid_episode_id"
    assert extra_field.status_code == 422
    assert candidates.json()["candidates"] == []
    assert calls == 0


@pytest.mark.asyncio
async def test_unqualified_runtime_failure_is_retained_without_source_text_in_trace(
    tmp_path: Path,
) -> None:
    """Retain runtime qualification failure while keeping private source out of trace events.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Raises a stable build mismatch at the external boundary, follows the rejected candidate,
        and reads the correlated public Execution Trace.
    Outputs:
        None; passes when the failure is recoverable evidence and trace metadata is source-free.
    Failures:
        Fails if runtime failure vanishes, becomes approvable, or leaks source/model output text.
    """

    def unqualified_runtime(request: dict[str, Any]) -> dict[str, Any]:
        """Raise the exact production-style runtime qualification rejection.

        Inputs:
            request: Provider-neutral narration request, intentionally unused.
        Functionality:
            Simulates a running model whose build or model hash does not match the pilot pin.
        Outputs:
            Never returns.
        Failures:
            Always raises NarrationRejected with the stable qualification code.
        """
        del request
        raise NarrationRejected(
            "local_text_runtime_unqualified",
            "The running local text runtime leaked-sensitive-provider-text.",
            status_code=409,
            details={"provider_output": "faithful source evidence remains complete"},
        )

    app = create_app(tmp_path, narration_text_runner=unqualified_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode_response = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode_response.json()["episode"]["episode_id"],
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        candidate_id = generated.json()["error"]["details"]["candidate_id"]
        retained = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/{candidate_id}"
        )
        trace = await client.get(f"/api/runs/{generated.json()['run_id']}")

    assert generated.status_code == 409
    assert generated.json()["error"]["code"] == "local_text_runtime_unqualified"
    assert "leaked-sensitive-provider-text" not in generated.text
    assert "faithful source evidence remains complete" not in generated.text
    assert retained.json()["candidate"]["status"] == "rejected"
    failed_attempt = retained.json()["candidate"]["provider_attempt"]
    assert failed_attempt["requested_model"] == "Qwen3.5-9B-Q6_K.gguf"
    assert failed_attempt["started_at"]
    assert failed_attempt["finished_at"]
    assert failed_attempt["latency_ms"] >= 0
    assert failed_attempt["actual_cost_usd"] == 0
    assert failed_attempt["validation_attempts"] == 0
    assert failed_attempt["output_sha256"]
    assert "leaked-sensitive-provider-text" not in json.dumps(failed_attempt)
    assert "faithful source evidence remains complete" not in json.dumps(failed_attempt)
    trace_text = json.dumps(trace.json())
    assert "faithful source evidence remains complete" not in trace_text
    assert '"type": "private_content"' in trace_text


@pytest.mark.asyncio
async def test_new_candidate_requires_explicit_supersession_of_approved_script(
    tmp_path: Path,
) -> None:
    """Keep prior approval immutable while requiring consent to replace its active pointer.

    Inputs:
        tmp_path: Pytest-owned isolated application data root.
    Functionality:
        Generates two valid candidates, approves the first, challenges ordinary second approval,
        then explicitly supersedes and verifies both historical decisions remain inspectable.
    Outputs:
        None; passes when only explicit supersession changes the approved script pointer.
    Failures:
        Fails if approval silently changes, prior evidence mutates, or supersession is not retained.
    """
    app = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode_response = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        request = {
            "episode_id": episode_response.json()["episode"]["episode_id"],
            "text_route": "local_llama",
            "run_mode": "real_evaluation",
            "operator_action": True,
        }
        first = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates", json=request
        )
        second = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates", json=request
        )
        first_id = first.json()["candidate"]["candidate_id"]
        second_id = second.json()["candidate"]["candidate_id"]
        first_approval = await client.post(
            f"/api/narration-candidates/{first_id}/decisions",
            json={"approve": True, "supersede": False},
        )
        conflict = await client.post(
            f"/api/narration-candidates/{second_id}/decisions",
            json={"approve": True, "supersede": False},
        )
        superseded = await client.post(
            f"/api/narration-candidates/{second_id}/decisions",
            json={"approve": True, "supersede": True},
        )
        retained_first = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/{first_id}"
        )
        active = await client.get(
            f"/api/book-workspaces/{workspace_id}/approved-narration-script"
        )
        replayed_first = await client.post(
            f"/api/narration-candidates/{first_id}/decisions",
            json={"approve": True, "supersede": False},
        )

    assert first_approval.status_code == 200
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "approved_narration_script_conflict"
    assert superseded.status_code == 200
    assert superseded.json()["approved_script"]["candidate_id"] == second_id
    assert superseded.json()["approved_script"]["supersedes_candidate_id"] == first_id
    assert retained_first.json()["decision"] == first_approval.json()["decision"]
    assert active.json()["approved_script"]["candidate_id"] == second_id
    assert replayed_first.json()["approved_script"]["candidate_id"] == first_id


@pytest.mark.asyncio
async def test_fabricated_or_schema_invalid_transformations_never_reach_approval(
    tmp_path: Path,
) -> None:
    """Reject additions and loose provider output at the provider-neutral boundary."""

    def fabricated_runtime(request: dict[str, Any]) -> dict[str, Any]:
        result = successful_local_text_runtime(request)
        segments = cast(dict[str, Any], result["validated_output"])["segments"]
        source_text = request["source_packet"][0]["source_text"]
        segments[0]["replacements"] = [
            {"source_text": source_text, "spoken_text": f"{source_text} Invented explanation."}
        ]
        return result

    app = create_app(tmp_path, narration_text_runner=fabricated_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        payload = {
            "episode_id": episode.json()["episode"]["episode_id"],
            "text_route": "local_llama",
            "run_mode": "real_evaluation",
            "operator_action": True,
        }
        fabricated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates", json=payload
        )

    assert fabricated.status_code == 409
    assert fabricated.json()["error"]["code"] == "narration_fidelity_failed"

    def loose_schema_runtime(request: dict[str, Any]) -> dict[str, Any]:
        result = successful_local_text_runtime(request)
        result["unexpected"] = True
        result["error"] = "private-malformed-result-marker"
        result["settings"] = {
            **request["settings"],
            "batching": "private-malformed-result-marker",
            "batch_count": 999,
            "max_source_items_per_batch": 10,
            "max_source_characters_per_batch": 2000,
            "max_output_tokens_per_batch": 2048,
        }
        segments = cast(dict[str, Any], result["validated_output"])["segments"]
        segments[0]["replacements"] = [{"source_text": 42, "spoken_text": "42"}]
        return result

    second_root = tmp_path / "loose-schema"
    app = create_app(second_root, narration_text_runner=loose_schema_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        invalid = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={**payload, "episode_id": episode.json()["episode"]["episode_id"]},
        )
        retained_invalid = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/"
            f"{invalid.json()['error']['details']['candidate_id']}"
        )

    assert invalid.status_code == 409
    assert invalid.json()["error"]["code"] == "invalid_narration_result"
    assert "private-malformed-result-marker" not in invalid.text
    assert "private-malformed-result-marker" not in retained_invalid.text


@pytest.mark.asyncio
async def test_approval_revalidates_candidate_hashes_before_freezing(
    tmp_path: Path,
) -> None:
    """Refuse a persisted candidate whose script bytes changed after validation."""
    app = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode.json()["episode"]["episode_id"],
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        candidate = generated.json()["candidate"]
        candidate_path = (
            tmp_path
            / "book-workspaces"
            / workspace_id
            / "narration-candidates"
            / candidate["candidate_id"]
            / "candidate.json"
        )
        tampered = json.loads(candidate_path.read_text(encoding="utf-8"))
        tampered["script"]["segments"][0]["spoken_text"] += " fabricated"
        candidate_path.write_text(json.dumps(tampered), encoding="utf-8")
        approval = await client.post(
            f"/api/narration-candidates/{candidate['candidate_id']}/decisions",
            json={"approve": True, "supersede": False},
        )

    assert approval.status_code == 409
    assert approval.json()["error"]["code"] == "narration_candidate_integrity_failed"


def test_local_qwen_launcher_qualifies_cli_version_before_model_bytes(tmp_path: Path) -> None:
    """Keep the CLI-version format pin exercised without starting llama.cpp."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    runtime = fake_bin / "llama-server"
    shasum = fake_bin / "shasum"
    model = tmp_path / "Qwen3.5-9B-Q6_K.gguf"
    model.write_bytes(b"not-the-pinned-model")
    launcher = Path(__file__).parents[1] / "scripts" / "start_local_qwen.sh"
    environment = {
        **os.environ,
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "AI_AUDIOBOOK_LLAMA_API_KEY": "test-private-key",
    }
    runtime.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = \"--version\" ]; then\n"
        "  printf 'version: 10090 (7347430f4)\\n'\n"
        "else\n"
        "  printf '%s\\n' \"$@\"\n"
        "fi\n",
        encoding="utf-8",
    )
    runtime.chmod(0o700)
    shasum.write_text(
        "#!/bin/sh\n"
        f"printf '{DEFAULT_LLAMA_MODEL_SHA256}  %s\\n' \"$3\"\n",
        encoding="utf-8",
    )
    shasum.chmod(0o700)
    accepted_build = subprocess.run(
        [str(launcher), str(model)],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )
    runtime.write_text("#!/bin/sh\nprintf 'version: 10090 (wrong)\\n'\n", encoding="utf-8")
    rejected_build = subprocess.run(
        [str(launcher), str(model)],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert accepted_build.returncode == 0
    assert "--api-key\ntest-private-key" in accepted_build.stdout
    assert rejected_build.returncode == 2
    assert "does not match pinned version: 10090 (7347430f4)" in rejected_build.stderr


@pytest.mark.asyncio
async def test_local_adapter_batches_large_source_and_retains_later_truncation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the output-budget regression through HTTP with a fake loopback runtime."""
    model_path = tmp_path / "Qwen3.5-9B-Q6_K.gguf"
    model_path.write_bytes(b"qualified-by-isolated-hash-seam")
    completion_calls = 0

    def fake_loopback(
        base_url: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        api_key: str,
    ) -> Any:
        """Return qualified metadata, then truncate the second structured-output batch.

        Inputs:
            base_url: Loopback origin already validated by the production adapter.
            path: Fixed llama.cpp resource requested by the adapter.
            payload: Optional chat-completion request with one bounded source batch.
            api_key: Private loopback credential required before any request.
        Functionality:
            Simulates qualified health/props and a later output-budget exhaustion.
        Outputs:
            llama.cpp-shaped JSON evidence for the selected endpoint.
        Failures:
            Raises AssertionError if the adapter violates its fixed loopback contract.
        """
        del base_url
        assert api_key == "test-private-key"
        if path == "/health":
            return {"status": "ok"}
        if path == "/props":
            return {
                "build_info": "b10090-7347430f4",
                "model_path": str(model_path),
            }
        assert path == "/v1/chat/completions"
        assert payload is not None
        nonlocal completion_calls
        completion_calls += 1
        batch = json.loads(payload["messages"][1]["content"])
        return {
            "model": "Qwen3.5-9B-Q6_K.gguf",
            "choices": [
                {
                    "finish_reason": "length" if completion_calls == 2 else "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "segments": [
                                    {"node_id": segment["node_id"], "replacements": []}
                                    for segment in batch
                                ]
                            }
                        )
                    },
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        }

    monkeypatch.setenv("AI_AUDIOBOOK_LLAMA_API_KEY", "test-private-key")
    monkeypatch.setattr(narration_service, "_loopback_json", fake_loopback)
    monkeypatch.setattr(
        narration_service,
        "_model_file_sha256",
        lambda path_value, size, modified_ns: DEFAULT_LLAMA_MODEL_SHA256,
    )
    app = create_app(tmp_path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode.json()["episode"]["episode_id"],
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        candidate_id = generated.json()["error"]["details"]["candidate_id"]
        retained = await client.get(
            f"/api/book-workspaces/{workspace_id}/narration-candidates/{candidate_id}"
        )

    assert completion_calls == 2
    assert generated.status_code == 409
    assert generated.json()["error"]["code"] == "local_text_output_truncated"
    assert retained.json()["candidate"]["status"] == "rejected"
    assert retained.json()["candidate"]["provider_attempt"]["validation_attempts"] == 0
    assert retained.json()["candidate"]["provider_attempt"]["runtime_version"] == (
        "b10090-7347430f4"
    )
    assert retained.json()["candidate"]["provider_attempt"]["model_sha256"] == (
        DEFAULT_LLAMA_MODEL_SHA256
    )


@pytest.mark.asyncio
async def test_approved_script_digest_is_rechecked_on_reload_and_replay(tmp_path: Path) -> None:
    """Reject changed frozen-script bytes before display or downstream reuse."""
    app = create_app(tmp_path, narration_text_runner=successful_local_text_runtime)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id, _, plan = await create_confirmed_generation_plan(client)
        episode = await client.post(
            f"/api/book-workspaces/{workspace_id}/episodes",
            json={"plan_id": plan["plan_id"], "session_number": 1},
        )
        generated = await client.post(
            f"/api/book-workspaces/{workspace_id}/narration-candidates",
            json={
                "episode_id": episode.json()["episode"]["episode_id"],
                "text_route": "local_llama",
                "run_mode": "real_evaluation",
                "operator_action": True,
            },
        )
        candidate_id = generated.json()["candidate"]["candidate_id"]
        approval = await client.post(
            f"/api/narration-candidates/{candidate_id}/decisions",
            json={"approve": True, "supersede": False},
        )
        active_path = (
            tmp_path / "book-workspaces" / workspace_id / "narration" / "approved-script.json"
        )
        active_path.write_bytes(active_path.read_bytes() + b"\n")
        active = await client.get(
            f"/api/book-workspaces/{workspace_id}/approved-narration-script"
        )
        candidate_path = (
            tmp_path
            / "book-workspaces"
            / workspace_id
            / "narration-candidates"
            / candidate_id
            / "approved-script.json"
        )
        candidate_path.write_bytes(candidate_path.read_bytes() + b"\n")
        replay = await client.post(
            f"/api/narration-candidates/{candidate_id}/decisions",
            json={"approve": True, "supersede": False},
        )

    assert approval.status_code == 200
    assert active.status_code == 409
    assert active.json()["error"]["code"] == "approved_narration_script_integrity_failed"
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "approved_narration_script_integrity_failed"
