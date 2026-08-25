import json
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from ai_learning_audiobook.app import create_app
from ai_learning_audiobook.evaluation_service import COMPARISON_GATES, PIPELINE_GATES

WORKSPACE_ID = "a" * 64
INPUT_SHA256 = "b" * 64


def create_reference_workspace(data_root: Path) -> str:
    """Create the minimum retained identity for the authorized 409-page reference fixture.

    Inputs:
        data_root: Isolated application root owned by one test.
    Functionality:
        Persists a structurally valid Book Workspace record without copying copyrighted content.
    Outputs:
        Fixed safe workspace identity.
    Failures:
        Propagates isolated directory or JSON write failures.
    """
    workspace_root = data_root / "book-workspaces" / WORKSPACE_ID
    workspace_root.mkdir(parents=True)
    workspace = {
        "workspace_id": WORKSPACE_ID,
        "source_document": {
            "filename": "authorized-reference.pdf",
            "sha256": WORKSPACE_ID,
            "page_count": 500,
            "document_title": "Private authorized reference",
            "edition_of": None,
            "artifact_ref": "private/source.pdf",
        },
        "structural_scan": {"status": "complete", "headings": []},
        "validation": {"outcome": "accepted", "warnings": []},
    }
    (workspace_root / "workspace.json").write_text(json.dumps(workspace), encoding="utf-8")
    return WORKSPACE_ID


def complete_gold_manifest() -> list[dict[str, Any]]:
    """Build complete hash-only two-pass gold evidence for exact slices A, B, and C.

    Inputs:
        None.
    Functionality:
        Uses exact accepted physical spans and one digest per rendered page without source text.
    Outputs:
        Three complete JSON-compatible gold records.
    Failures:
        Does not raise under fixed fixture constants.
    """
    spans = {"A": (393, 409), "B": (240, 252), "C": (252, 266)}
    return [
        {
            "slice_id": slice_id,
            "start_physical_page": start,
            "end_physical_page": end,
            "start_boundary": {
                "A": "Design Your Evaluation Pipeline",
                "B": "Understanding Language Modeling Metrics",
                "C": "Exact Evaluation",
            }[slice_id],
            "end_boundary": {
                "A": "Summary",
                "B": "immediately before Exact Evaluation",
                "C": "before Introduction to Embedding",
            }[slice_id],
            "gold_artifact_ref": f"private/gold/{slice_id}.json",
            "rendered_page_sha256s": [f"{page:064x}" for page in range(start, end + 1)],
            "atomic_unit_count": 12,
            "technical_terms_sha256": "c" * 64,
            "pronunciations_sha256": "d" * 64,
            "valid_boundaries": True,
            "creator_review_complete": True,
            "second_pass_complete": True,
            "disagreements_reconciled": True,
        }
        for slice_id, (start, end) in spans.items()
    ]


def pinned_runtime_configuration() -> dict[str, str]:
    """Build complete version and contract pins for a reproducible blind comparison.

    Inputs:
        None.
    Functionality:
        Names both candidates per stage and every shared prompt/schema/encoder evidence ref.
    Outputs:
        JSON-compatible runtime configuration.
    Failures:
        Does not raise under fixed fixture constants.
    """
    return {
        "local_text": "llama.cpp-build-1/qwen-model-hash",
        "hosted_text": "codex-subscription/snapshot-1",
        "local_speech": "kokoro-build-1/af-heart-hash",
        "hosted_speech": "openai-tts/marin/snapshot-1",
        "prompt_version": "faithful-verbatim-v1",
        "schema_version": "1",
        "speech_chunking_version": "1",
        "aac_encoder_version": "imageio-ffmpeg-build-1",
        "documentation_contract_ref": "tests/test_documentation_contract.py",
        "trace_contract_ref": "runs/http-contract-v1",
    }


def evaluation_run(
    slice_id: str,
    stage: str,
    *,
    blind_label: str | None = None,
    input_sha256: str = INPUT_SHA256,
    cost_usd: float = 0.01,
    failures: list[dict[str, Any]] | None = None,
    attempt: int = 1,
) -> dict[str, Any]:
    """Build one complete evaluation run request for pipeline or blinded comparison QA.

    Inputs:
        slice_id: Accepted A, B, or C selection.
        stage: Pipeline, text comparison, or speech comparison.
        blind_label: Required candidate label for comparison stages.
        input_sha256: Exact shared stage-input identity.
        cost_usd: Recorded run cost.
        failures: Optional structured trust failures.
        attempt: Independent attempt number used to produce distinct retained trace evidence.
    Functionality:
        Selects stage gates and attaches metrics, reviewer notes, and retained evidence refs.
    Outputs:
        JSON-compatible strict run request.
    Failures:
        Does not validate deliberately invalid arguments; the public API under test must do so.
    """
    gates = PIPELINE_GATES if stage == "pipeline" else COMPARISON_GATES
    return {
        "slice_id": slice_id,
        "stage": stage,
        "blind_label": blind_label,
        "input_sha256": input_sha256,
        "metrics": {"coverage": 1.0, "listening_effort": 1},
        "gates": {gate: True for gate in gates},
        "artifact_ref": f"artifacts/{slice_id}/{stage}/{blind_label or 'pipeline'}/{attempt}",
        "provenance_ref": f"provenance/{slice_id}/{stage}",
        "trace_ref": f"runs/{slice_id}/{stage}/{blind_label or 'pipeline'}/{attempt}",
        "cost_usd": cost_usd,
        "reviewer_notes": "Deliberately checked joins, boundaries, omissions, and effort.",
        "failures": failures or [],
        "verified_regression_case_refs": [],
    }


async def freeze_packet(client: AsyncClient, workspace_id: str) -> tuple[str, str]:
    """Freeze one complete packet through its public HTTP boundary.

    Inputs:
        client: Async HTTP client bound to the isolated application.
        workspace_id: Existing reference Book Workspace identity.
    Functionality:
        Submits complete hash-only gold/runtime evidence and asserts publication.
    Outputs:
        Packet UUID and request trace UUID.
    Failures:
        Fails the calling test with response evidence when freezing rejects.
    """
    response = await client.post(
        f"/api/book-workspaces/{workspace_id}/evaluation-packets",
        json={
            "gold_manifest": complete_gold_manifest(),
            "runtime_configuration": pinned_runtime_configuration(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["packet"]["packet_id"], response.headers["x-run-id"]


async def submit_complete_automated_matrix(client: AsyncClient, packet_id: str) -> None:
    """Submit all pipeline gates and two identical-input runs per blind candidate and slice.

    Inputs:
        client: Async HTTP client bound to the isolated application.
        packet_id: Frozen packet receiving evaluation evidence.
    Functionality:
        Exercises 27 public submissions across all exact automated acceptance combinations.
    Outputs:
        None after every retained run returns HTTP 201.
    Failures:
        Fails immediately with exact response evidence on a rejected required run.
    """
    for slice_id in ("A", "B", "C"):
        pipeline = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs",
            json=evaluation_run(slice_id, "pipeline"),
        )
        assert pipeline.status_code == 201, pipeline.text
        for stage, labels in {
            "text_comparison": ("Text A", "Text B"),
            "speech_comparison": ("Voice A", "Voice B"),
        }.items():
            for label in labels:
                for attempt in (1, 2):
                    response = await client.post(
                        f"/api/evaluation-packets/{packet_id}/runs",
                        json=evaluation_run(slice_id, stage, blind_label=label, attempt=attempt),
                    )
                    assert response.status_code == 201, response.text


def complete_ratings() -> list[dict[str, Any]]:
    """Build all twelve blinded owner ratings required before identity reveal.

    Inputs:
        None.
    Functionality:
        Rates both candidates in both stages on every accepted slice with explicit notes.
    Outputs:
        Twelve JSON-compatible blinded rating records.
    Failures:
        Does not raise under fixed fixture constants.
    """
    return [
        {
            "slice_id": slice_id,
            "stage": stage,
            "blind_label": label,
            "scores": {"fidelity": 5, "usability": 4, "effort": 4},
            "accepted": True,
            "reviewer_notes": "Accepted only after blind side-by-side inspection.",
        }
        for slice_id in ("A", "B", "C")
        for stage, labels in {
            "text": ("Text A", "Text B"),
            "speech": ("Voice A", "Voice B"),
        }.items()
        for label in labels
    ]


def manual_acceptance(*, network_disabled: bool = True) -> dict[str, Any]:
    """Build explicit learner endurance and iPhone Files evidence.

    Inputs:
        network_disabled: Whether device QA actually disabled networking.
    Functionality:
        Keeps copy status separate from observed offline playback and records defect notes.
    Outputs:
        JSON-compatible manual acceptance request.
    Failures:
        Does not raise; false values deliberately exercise public rejection.
    """
    return {
        "confirmed_by": "primary learner",
        "endurance": {
            "duration_minutes": 20.0,
            "accepted": True,
            "hard_defects": [],
            "reviewer_notes": "Listened continuously for skips, repeats, truncation, and joins.",
        },
        "iphone_offline_playback": {
            "played_from_files": True,
            "network_disabled": network_disabled,
            "corruption_observed": False,
            "delivery_id": "delivery-evidence-1",
            "reviewer_notes": "Played from Files after disabling Wi-Fi and cellular data.",
        },
    }


@pytest.mark.asyncio
async def test_packet_freeze_rejects_incomplete_gold_and_hides_blind_mapping(
    tmp_path: Path,
) -> None:
    """Challenge freeze completeness, source length, mapping secrecy, and trace correlation.

    Inputs:
        tmp_path: Pytest-owned isolated application root.
    Functionality:
        Rejects an incomplete packet, freezes a complete one, inspects it before ratings, and
        reads the freeze request trace to prove bounded input/output function evidence exists.
    Outputs:
        None; passes when private provider identity is absent from every public pre-lock response.
    Failures:
        Fails if incomplete gold freezes, identities leak, or trace evidence cannot be correlated.
    """
    data_root = tmp_path / "app"
    workspace_id = create_reference_workspace(data_root)
    app = create_app(data_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        rejected = await client.post(
            f"/api/book-workspaces/{workspace_id}/evaluation-packets",
            json={
                "gold_manifest": complete_gold_manifest()[:2],
                "runtime_configuration": pinned_runtime_configuration(),
            },
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "incomplete_gold_packet"

        leaking_gold = complete_gold_manifest()
        leaking_gold[0]["source_text"] = "Source text must never enter the hash-only packet."
        leak_rejected = await client.post(
            f"/api/book-workspaces/{workspace_id}/evaluation-packets",
            json={
                "gold_manifest": leaking_gold,
                "runtime_configuration": pinned_runtime_configuration(),
            },
        )
        assert leak_rejected.status_code == 422
        assert leak_rejected.json()["error"]["code"] == "invalid_gold_fields"

        bad_hash_gold = complete_gold_manifest()
        bad_hash_gold[1]["rendered_page_sha256s"][0] = "not-a-hash"
        bad_hash = await client.post(
            f"/api/book-workspaces/{workspace_id}/evaluation-packets",
            json={
                "gold_manifest": bad_hash_gold,
                "runtime_configuration": pinned_runtime_configuration(),
            },
        )
        assert bad_hash.status_code == 422
        assert bad_hash.json()["error"]["code"] == "invalid_gold_hashes"

        unsafe_runtime = pinned_runtime_configuration()
        unsafe_runtime["api_key"] = "must-not-be-retained"
        unexpected_runtime = await client.post(
            f"/api/book-workspaces/{workspace_id}/evaluation-packets",
            json={
                "gold_manifest": complete_gold_manifest(),
                "runtime_configuration": unsafe_runtime,
            },
        )
        assert unexpected_runtime.status_code == 422
        assert unexpected_runtime.json()["error"]["details"]["unexpected"] == ["api_key"]

        packet_id, trace_id = await freeze_packet(client, workspace_id)
        inspected = await client.get(f"/api/evaluation-packets/{packet_id}")
        assert inspected.status_code == 200
        assert "revealed_mapping" not in inspected.json()["packet"]
        assert "local_text" not in inspected.text
        assert (data_root / "evaluations" / packet_id / "blind-mapping.json").is_file()

        early_reveal = await client.post(
            f"/api/evaluation-packets/{packet_id}/ratings/lock",
            json={
                "ratings": complete_ratings(),
                "routing_rule": {"text": "Text A", "speech": "Voice A"},
            },
        )
        assert early_reveal.status_code == 409
        assert early_reveal.json()["error"]["code"] == "automated_evaluation_incomplete"

        malformed_gates = evaluation_run("A", "pipeline")
        malformed_gates["gates"].pop("speech")
        missing_gate = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs", json=malformed_gates
        )
        assert missing_gate.status_code == 422
        assert missing_gate.json()["error"]["code"] == "incomplete_evaluation_gates"

        trace = await client.get(f"/api/runs/{trace_id}")
        assert trace.status_code == 200
        event_types = {event["event_type"] for event in trace.json()["events"]}
        assert {"function_started", "function_completed", "evaluation_packet_frozen"} <= event_types
        assert '"Text A": "local_text"' not in trace.text
        assert '"Text A": "hosted_text"' not in trace.text


@pytest.mark.asyncio
async def test_full_packet_waits_for_human_then_passes_only_exact_manual_checks(
    tmp_path: Path,
) -> None:
    """Exercise a complete pass while attacking ratings, reveal order, and offline claims.

    Inputs:
        tmp_path: Pytest-owned isolated application root.
    Functionality:
        Submits the automated matrix, verifies human-only blockers, rejects duplicated ratings
        and network-enabled playback, then locks valid ratings/manual evidence and recomputes pass.
    Outputs:
        None; passes only when all non-averaged evidence is present and runs lock after reveal.
    Failures:
        Fails if automated evidence self-approves human checks or incomplete evidence can pass.
    """
    data_root = tmp_path / "app"
    workspace_id = create_reference_workspace(data_root)
    app = create_app(data_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        packet_id, _ = await freeze_packet(client, workspace_id)
        await submit_complete_automated_matrix(client, packet_id)

        waiting = await client.get(f"/api/evaluation-packets/{packet_id}/decision")
        assert waiting.json()["decision"]["status"] == "awaiting_human_acceptance"
        assert waiting.json()["decision"]["blockers"] == [
            "blind_ratings_not_locked",
            "endurance_listen_not_confirmed",
            "iphone_offline_playback_not_confirmed",
        ]

        duplicate_ratings = complete_ratings() + [complete_ratings()[0]]
        rejected_ratings = await client.post(
            f"/api/evaluation-packets/{packet_id}/ratings/lock",
            json={
                "ratings": duplicate_ratings,
                "routing_rule": {"text": "Text A", "speech": "Voice A"},
            },
        )
        assert rejected_ratings.status_code == 422
        assert rejected_ratings.json()["error"]["code"] == "incomplete_blind_ratings"

        rejected_route_ratings = complete_ratings()
        next(
            rating
            for rating in rejected_route_ratings
            if rating["stage"] == "text" and rating["blind_label"] == "Text A"
        )["accepted"] = False
        rejected_route = await client.post(
            f"/api/evaluation-packets/{packet_id}/ratings/lock",
            json={
                "ratings": rejected_route_ratings,
                "routing_rule": {"text": "Text A", "speech": "Voice A"},
            },
        )
        assert rejected_route.status_code == 422
        assert rejected_route.json()["error"]["code"] == "rejected_route_selected"

        locked = await client.post(
            f"/api/evaluation-packets/{packet_id}/ratings/lock",
            json={
                "ratings": complete_ratings(),
                "routing_rule": {"text": "Text A", "speech": "Voice A"},
            },
        )
        assert locked.status_code == 200, locked.text
        assert locked.json()["selected_routing_rule"]["text"]["route"] in {
            "local_text",
            "hosted_text",
        }

        late_run = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs",
            json=evaluation_run("A", "pipeline"),
        )
        assert late_run.status_code == 409
        assert late_run.json()["error"]["code"] == "evaluation_runs_locked"

        false_offline = await client.post(
            f"/api/evaluation-packets/{packet_id}/manual-acceptance",
            json=manual_acceptance(network_disabled=False),
        )
        assert false_offline.status_code == 422
        assert false_offline.json()["error"]["code"] == "manual_acceptance_incomplete"

        accepted = await client.post(
            f"/api/evaluation-packets/{packet_id}/manual-acceptance",
            json=manual_acceptance(),
        )
        assert accepted.status_code == 200, accepted.text
        passed = await client.get(f"/api/evaluation-packets/{packet_id}/decision")
        assert passed.json()["decision"]["status"] == "passed"
        assert passed.json()["decision"]["blockers"] == []
        assert passed.json()["decision"]["total_cost_usd"] == 0.27


@pytest.mark.asyncio
async def test_zero_tolerance_failure_requires_regression_and_cost_cannot_average_away(
    tmp_path: Path,
) -> None:
    """Try to hide one critical defect behind passing gates and an otherwise small total cost.

    Inputs:
        tmp_path: Pytest-owned isolated application root.
    Functionality:
        Rejects an unregistered critical defect, accepts it only with a permanent regression ref,
        records an over-ceiling run, and confirms both conditions remain explicit blockers.
    Outputs:
        None; passes when a severe defect makes status failed regardless of favorable metrics.
    Failures:
        Fails if severity is averaged away, regression evidence is optional, or cost disappears.
    """
    data_root = tmp_path / "app"
    workspace_id = create_reference_workspace(data_root)
    app = create_app(data_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        packet_id, _ = await freeze_packet(client, workspace_id)
        negative_cost = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs",
            json=evaluation_run("A", "pipeline", cost_usd=-1.0),
        )
        assert negative_cost.status_code == 422
        assert negative_cost.json()["error"]["code"] == "invalid_run_cost"
        failure = {
            "severity": "critical",
            "failure_class": "truncation",
            "reviewer_notes": "Final sentence was missing despite favorable aggregate metrics.",
        }
        unregistered = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs",
            json=evaluation_run("A", "pipeline", failures=[failure]),
        )
        assert unregistered.status_code == 409
        assert unregistered.json()["error"]["code"] == "regression_case_required"

        failure["regression_case_ref"] = "tests/regressions/test_truncated_final_sentence"
        registered = await client.post(
            f"/api/evaluation-packets/{packet_id}/runs",
            json=evaluation_run("A", "pipeline", failures=[failure], cost_usd=1.01),
        )
        assert registered.status_code == 201, registered.text
        decision = (await client.get(f"/api/evaluation-packets/{packet_id}/decision")).json()[
            "decision"
        ]
        assert decision["status"] == "failed"
        assert decision["zero_tolerance_failure_count"] == 1
        assert decision["unresolved_zero_tolerance_failure_count"] == 1
        assert decision["registered_regression_case_count"] == 1
        assert "unresolved_critical_or_major_failure" in decision["blockers"]
        assert "cost_ceiling_exceeded_without_override" in decision["blockers"]

        verified_run = evaluation_run("A", "pipeline", cost_usd=0.01)
        verified_run["verified_regression_case_refs"] = [
            "tests/regressions/test_truncated_final_sentence"
        ]
        verified = await client.post(f"/api/evaluation-packets/{packet_id}/runs", json=verified_run)
        assert verified.status_code == 201, verified.text
        after_verification = (
            await client.get(f"/api/evaluation-packets/{packet_id}/decision")
        ).json()["decision"]
        assert after_verification["status"] == "incomplete"
        assert after_verification["unresolved_zero_tolerance_failure_count"] == 0
        assert "unresolved_critical_or_major_failure" not in after_verification["blockers"]


@pytest.mark.asyncio
async def test_candidate_input_mismatch_and_duplicate_attempt_trace_block_blind_comparison(
    tmp_path: Path,
) -> None:
    """Try to compare candidates with different inputs and replay one trace as two attempts.

    Inputs:
        tmp_path: Pytest-owned isolated application root.
    Functionality:
        Submits two labels with internally repeated hashes but different cross-label inputs, while
        initially duplicating one trace ref, and inspects the exact non-averaged blockers.
    Outputs:
        None; passes when neither replay nor an apples-to-oranges comparison can unlock ratings.
    Failures:
        Fails if submission count alone is treated as reproducibility or stage inputs may differ.
    """
    data_root = tmp_path / "app"
    workspace_id = create_reference_workspace(data_root)
    app = create_app(data_root)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        packet_id, _ = await freeze_packet(client, workspace_id)
        for label, digest in (("Text A", "b" * 64), ("Text B", "e" * 64)):
            for attempt in (1, 2):
                run = evaluation_run(
                    "A",
                    "text_comparison",
                    blind_label=label,
                    input_sha256=digest,
                    attempt=attempt,
                )
                if label == "Text A" and attempt == 2:
                    run["trace_ref"] = "runs/A/text_comparison/Text A/1"
                response = await client.post(f"/api/evaluation-packets/{packet_id}/runs", json=run)
                assert response.status_code == 201, response.text

        decision = (await client.get(f"/api/evaluation-packets/{packet_id}/decision")).json()[
            "decision"
        ]
        assert "slice_A_Text_A_two_identical_runs" in decision["blockers"]

        independent = evaluation_run(
            "A", "text_comparison", blind_label="Text A", input_sha256="b" * 64, attempt=3
        )
        response = await client.post(f"/api/evaluation-packets/{packet_id}/runs", json=independent)
        assert response.status_code == 201, response.text
        decision = (await client.get(f"/api/evaluation-packets/{packet_id}/decision")).json()[
            "decision"
        ]
        assert "slice_A_text_comparison_candidate_input_mismatch" in decision["blockers"]


@pytest.mark.asyncio
async def test_browser_exposes_complete_acceptance_controls_and_strict_routes(
    tmp_path: Path,
) -> None:
    """Inspect the website contract and attack unsafe/extra public request fields.

    Inputs:
        tmp_path: Pytest-owned isolated application root.
    Functionality:
        Loads the browser, checks every acceptance control/endpoint, and submits an extra field
        plus an unsafe packet identity to prove strict parsing and path-safe lookup.
    Outputs:
        None; passes when the website is operable and malformed boundary input is rejected.
    Failures:
        Fails if a required interaction is absent or unsafe identity reaches filesystem lookup.
    """
    app = create_app(tmp_path / "app")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/")
        for control in (
            "evaluation-packet-id",
            "gold-manifest",
            "runtime-configuration",
            "freeze-evaluation-packet",
            "evaluation-run",
            "submit-evaluation-run",
            "blind-ratings",
            "lock-blind-ratings",
            "manual-acceptance",
            "record-manual-acceptance",
            "inspect-evaluation-decision",
            "evaluation-result",
        ):
            assert f'id="{control}"' in page.text
        assert "/api/evaluation-packets/" in page.text

        unsafe = await client.get("/api/evaluation-packets/not-a-uuid")
        assert unsafe.status_code == 404
        assert unsafe.json()["error"]["code"] == "invalid_evaluation_packet_id"

        strict = await client.post(
            f"/api/book-workspaces/{WORKSPACE_ID}/evaluation-packets",
            json={"gold_manifest": [], "runtime_configuration": {}, "unexpected": True},
        )
        assert strict.status_code == 422


def test_operator_handoff_explains_how_to_run_and_play_frozen_slices() -> None:
    """Verify the tracked packet contains an executable and honest playback procedure.

    Inputs:
        None; reads the repository's tracked three-slice operator handoff.
    Functionality:
        Checks startup, exact spans, provider-mode warning, retained M4A playback, reload,
        blind-run attachment, delivery, and separate offline-device instructions.
    Outputs:
        None; passes when every operational trust boundary is present in the packet.
    Failures:
        Fails if future documentation changes omit a required run/play step or overclaim a fixture.
    """
    packet_path = (
        Path(__file__).parents[1]
        / ".scratch"
        / "pilot-implementation"
        / "acceptance"
        / "three-slice-packet.md"
    )
    handoff = packet_path.read_text(encoding="utf-8")
    required_instructions = (
        "## Run and play a frozen slice",
        "AI_AUDIOBOOK_DATA_ROOT=work/pilot-acceptance",
        "--host 127.0.0.1 --port 8765",
        "| A | 4. Evaluate AI Systems | 393 | 409 |",
        "| B | 3. Evaluation Methodology | 240 | 252 |",
        "| C | 3. Evaluation Methodology | 252 | 266 |",
        "Explicit real-provider evaluation",
        "tone-marker fixture—not narration",
        "/api/book-workspaces/<workspace_id>/episodes/<episode_id>/m4a",
        "Refreshing or reopening the browser",
        "two independently traced attempts per label",
        "disable Wi-Fi and cellular networking",
    )
    for instruction in required_instructions:
        assert instruction in handoff
