"""Real text-model narration candidates and immutable learner approval."""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from time import monotonic
from typing import Any, cast
from uuid import UUID, uuid4

from ai_learning_audiobook.generation_service import (
    GenerationRejected,
    persist_json_artifact,
    read_retained_episode,
    relative_artifact_ref,
    validate_content_id,
)
from ai_learning_audiobook.planning_service import atomic_write_json, stable_json_hash
from ai_learning_audiobook.tracing import current_run, record_artifact, traced

NARRATION_SCHEMA_VERSION = "1"
NARRATION_PROMPT_VERSION = "faithful-listening-adaptation-v1"
NARRATION_OUTPUT_SCHEMA_VERSION = "source-grounded-narration-v1"
DEFAULT_LLAMA_BASE_URL = "http://127.0.0.1:8080"
DEFAULT_LLAMA_BUILD = "b10090-7347430f4"
DEFAULT_LLAMA_MODEL_NAME = "Qwen3.5-9B-Q6_K.gguf"
DEFAULT_LLAMA_MODEL_SHA256 = "91898433cf5ce0a8f45516a4cc3e9343b6e01d052d01f684309098c66a326c59"

NarrationTextRunner = Callable[[dict[str, Any]], dict[str, Any]]


class NarrationRejected(GenerationRejected):
    """Carry a stable narration-candidate rejection through the HTTP adapter."""


def narration_now() -> str:
    """Return an ISO-8601 UTC timestamp for durable narration evidence.

    Inputs:
        None.
    Functionality:
        Reads the system clock only at candidate, runtime, and decision boundaries.
    Outputs:
        Timezone-aware timestamp string.
    Failures:
        Propagates platform clock failures.
    """
    return datetime.now(UTC).isoformat()


def narration_output_schema() -> dict[str, Any]:
    """Return the strict portable schema accepted from a narration text runtime.

    Inputs:
        None.
    Functionality:
        Defines one ordered node identity and bounded exact phrase replacements per source unit.
    Outputs:
        JSON Schema mapping suitable for llama.cpp structured output.
    Failures:
        None.
    """
    return _replacement_plan_schema()


def _replacement_plan_schema(
    *, node_ids: list[str] | None = None, exact_count: int | None = None
) -> dict[str, Any]:
    """Build the one canonical sparse-replacement schema, optionally pinned to a batch.

    Inputs:
        node_ids: Optional exact source identities allowed in one provider batch.
        exact_count: Optional exact number of output segments required for that batch.
    Functionality:
        Derives portable and runtime-specific schemas from one strict replacement contract.
    Outputs:
        JSON Schema mapping with bounded strings, arrays, and no unexpected properties.
    Failures:
        None; callers provide already validated node identities and counts.
    """
    node_id_schema: dict[str, Any] = {"type": "string", "minLength": 1}
    segment_array: dict[str, Any] = {
        "type": "array",
        "minItems": 1 if exact_count is None else exact_count,
    }
    if exact_count is not None:
        segment_array["maxItems"] = exact_count
    if node_ids is not None:
        node_id_schema = {"type": "string", "enum": node_ids}
    segment_array["items"] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["node_id", "replacements"],
        "properties": {
            "node_id": node_id_schema,
            "replacements": {
                "type": "array",
                "maxItems": 6,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["source_text", "spoken_text"],
                    "properties": {
                        "source_text": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 120,
                        },
                        "spoken_text": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 160,
                        },
                    },
                },
            },
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["segments"],
        "properties": {"segments": segment_array},
    }


def build_narration_request(retained: dict[str, Any]) -> dict[str, Any]:
    """Build the exact source-bearing request for one retained Ready Episode.

    Inputs:
        retained: Complete retained Episode evidence loaded through the generation domain.
    Functionality:
        Pins the source script, page identities, prompt, output schema, and zero-temperature
        settings while excluding all deterministic audio from the text-model request.
    Outputs:
        Provider-neutral request with a canonical input hash.
    Failures:
        Raises NarrationRejected when the retained Episode is not validated and Ready.
    """
    episode = cast(dict[str, Any], retained["episode"])
    validation = cast(dict[str, Any], retained["validation"])
    if episode.get("status") != "ready" or validation.get("passed") is not True:
        raise NarrationRejected(
            "episode_not_validated",
            "Generate and validate the selected Episode before creating narration text.",
            status_code=409,
        )
    source_script = cast(dict[str, Any], retained["script"])
    source_packet = [
        {
            "node_id": str(segment["node_id"]),
            "source_text": str(segment["spoken_text"]),
            "source_text_sha256": str(segment["spoken_text_sha256"]),
            "source_node_sha256": str(segment["source_node_sha256"]),
            "page_references": segment["page_references"],
        }
        for segment in cast(list[dict[str, Any]], source_script["segments"])
    ]
    request = {
        "contract_version": NARRATION_SCHEMA_VERSION,
        "task_kind": "source_grounded_narration",
        "episode_id": episode["episode_id"],
        "source_script_sha256": source_script["full_text_sha256"],
        "source_packet": source_packet,
        "prompt_template_version": NARRATION_PROMPT_VERSION,
        "output_schema_version": NARRATION_OUTPUT_SCHEMA_VERSION,
        "output_schema": narration_output_schema(),
        "runtime_qualification": {
            "provider_kind": "local_llama",
            "runtime_version": os.environ.get(
                "AI_AUDIOBOOK_LLAMA_EXPECTED_BUILD", DEFAULT_LLAMA_BUILD
            ),
            "model_name": os.environ.get(
                "AI_AUDIOBOOK_LLAMA_EXPECTED_MODEL_NAME", DEFAULT_LLAMA_MODEL_NAME
            ),
            "model_sha256": os.environ.get(
                "AI_AUDIOBOOK_LLAMA_EXPECTED_MODEL_SHA256", DEFAULT_LLAMA_MODEL_SHA256
            ),
        },
        "settings": {
            "temperature": 0,
            "max_output_tokens": 4096,
            "schema_enforced": True,
            "tools_enabled": False,
            "thinking_enabled": False,
        },
    }
    request["input_sha256"] = stable_json_hash(request)
    return request


def _loopback_json(
    base_url: str, path: str, payload: dict[str, Any] | None = None, *, api_key: str
) -> Any:
    """Read one bounded JSON response from the explicitly loopback-only llama.cpp service.

    Inputs:
        base_url: Validated HTTP loopback origin with no path, query, or credentials.
        path: Fixed llama.cpp resource path chosen by the adapter.
        payload: Optional JSON body; absence selects GET and presence selects POST.
        api_key: Non-empty shared loopback credential configured for this private runtime.
    Functionality:
        Uses the standard-library HTTP client with a finite timeout and bounded response size.
    Outputs:
        Decoded JSON value returned by the local runtime.
    Failures:
        Raises NarrationRejected for connection, timeout, HTTP, size, or JSON failures.
    """
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{base_url}{path}",
        data=body,
        headers=headers,
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:  # noqa: S310
            content = response.read(4_000_001)
    except (OSError, TimeoutError, urllib.error.URLError) as error:
        raise NarrationRejected(
            "local_text_runtime_unavailable",
            "The pinned local Qwen runtime is unavailable on loopback.",
            status_code=409,
            details={"endpoint": path},
        ) from error
    if len(content) > 4_000_000:
        raise NarrationRejected(
            "local_text_response_too_large",
            "The local text runtime returned more evidence than the candidate contract permits.",
            status_code=409,
        )
    try:
        return json.loads(content)
    except json.JSONDecodeError as error:
        raise NarrationRejected(
            "invalid_local_text_response",
            "The local text runtime did not return valid JSON.",
            status_code=409,
        ) from error


def _validated_loopback_origin(value: str) -> str:
    """Restrict a configured text runtime to an uncredentialed loopback HTTP origin.

    Inputs:
        value: Candidate base URL from explicit local configuration.
    Functionality:
        Rejects remote hosts, TLS proxies, credentials, paths, queries, and fragments.
    Outputs:
        Normalized loopback origin without a trailing slash.
    Failures:
        Raises NarrationRejected when the value could send private source text off-device.
    """
    parsed = urllib.parse.urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.port is None
    ):
        raise NarrationRejected(
            "unsafe_local_text_runtime",
            "Configure an explicit uncredentialed HTTP loopback origin for local text.",
            status_code=409,
        )
    return value.rstrip("/")


@lru_cache(maxsize=4)
def _model_file_sha256(path_value: str, size: int, modified_ns: int) -> str:
    """Hash one exact local model file with cache invalidation by size and modification time.

    Inputs:
        path_value: Absolute model path reported by llama.cpp.
        size: File size included in the cache key.
        modified_ns: Nanosecond modification time included in the cache key.
    Functionality:
        Streams the model bytes without retaining them in memory.
    Outputs:
        Lowercase SHA-256 digest.
    Failures:
        Propagates model-file read failures.
    """
    del size, modified_ns
    digest = hashlib.sha256()
    with Path(path_value).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_batches(
    source_packet: list[dict[str, Any]], *, max_items: int = 10, max_characters: int = 2000
) -> list[list[dict[str, Any]]]:
    """Partition ordered source units into context-safe structured-output requests.

    Inputs:
        source_packet: Complete ordered source units from one immutable narration request.
        max_items: Maximum source nodes in one runtime call.
        max_characters: Approximate maximum source text characters in one runtime call.
    Functionality:
        Preserves order and keeps an oversized individual unit intact as its own batch.
    Outputs:
        Non-empty ordered batches whose concatenation exactly equals the source packet.
    Failures:
        Raises NarrationRejected for empty input or non-positive batching limits.
    """
    if not source_packet or max_items < 1 or max_characters < 1:
        raise NarrationRejected(
            "invalid_narration_source_packet",
            "Narration batching requires non-empty source and positive limits.",
            status_code=409,
        )
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_characters = 0
    for segment in source_packet:
        segment_characters = len(str(segment.get("source_text", "")))
        if current and (
            len(current) >= max_items
            or current_characters + segment_characters > max_characters
        ):
            batches.append(current)
            current = []
            current_characters = 0
        current.append(segment)
        current_characters += segment_characters
    if current:
        batches.append(current)
    return batches


def _qualified_runtime_rejection(
    error: NarrationRejected,
    *,
    model_name: str,
    runtime_version: str,
    model_sha256: str,
    started_at: str,
    started: float,
    settings: dict[str, Any],
    usage: dict[str, int],
) -> NarrationRejected:
    """Attach already observed local-runtime identity to a later provider failure.

    Inputs:
        error: Stable adapter rejection raised after runtime qualification.
        model_name: Qualified local model filename.
        runtime_version: Qualified llama.cpp API build identity.
        model_sha256: Digest of the qualified model bytes.
        started_at: Provider-attempt start timestamp.
        started: Monotonic start used for trustworthy elapsed time.
        settings: Exact bounded request and batching settings.
        usage: Token usage accumulated before failure.
    Functionality:
        Wraps the error with private partial-attempt evidence for durable retention.
    Outputs:
        Equivalent NarrationRejected carrying qualified identity and timing evidence.
    Failures:
        None.
    """
    return NarrationRejected(
        error.code,
        error.message,
        status_code=error.status_code,
        details={
            **error.details,
            "qualified_attempt": {
                "provider_kind": "local_llama",
                "requested_model": model_name,
                "reported_model": model_name,
                "runtime_version": runtime_version,
                "model_sha256": model_sha256,
                "started_at": started_at,
                "finished_at": narration_now(),
                "latency_ms": round((monotonic() - started) * 1000, 3),
                "settings": settings,
                "usage": usage,
                "actual_cost_usd": 0.0,
                "network_used": False,
                "loopback_used": True,
                "validation_attempts": 0,
            },
        },
    )


def invoke_local_qwen(request: dict[str, Any]) -> dict[str, Any]:
    """Invoke and qualify the pinned Qwen3.5 runtime through llama.cpp loopback HTTP.

    Inputs:
        request: Exact provider-neutral narration request containing private source text.
    Functionality:
        Health-checks the runtime, verifies build and model bytes, requests strict JSON with
        thinking/tools disabled, and normalizes response and usage evidence for validation.
    Outputs:
        Provider-neutral real-runtime attempt mapping.
    Failures:
        Raises NarrationRejected for unsafe configuration, qualification mismatch, or bad output.
    """
    base_url = _validated_loopback_origin(
        os.environ.get("AI_AUDIOBOOK_LLAMA_BASE_URL", DEFAULT_LLAMA_BASE_URL)
    )
    api_key = os.environ.get("AI_AUDIOBOOK_LLAMA_API_KEY", "")
    if not api_key:
        raise NarrationRejected(
            "local_text_api_key_required",
            "Configure the same private llama.cpp API key for the runtime and application.",
            status_code=409,
        )
    health = _loopback_json(base_url, "/health", api_key=api_key)
    props = _loopback_json(base_url, "/props", api_key=api_key)
    if not isinstance(health, dict) or health.get("status") != "ok" or not isinstance(props, dict):
        raise NarrationRejected(
            "local_text_runtime_unqualified",
            "The local text runtime did not pass its health and identity checks.",
            status_code=409,
        )
    expected_build = os.environ.get("AI_AUDIOBOOK_LLAMA_EXPECTED_BUILD", DEFAULT_LLAMA_BUILD)
    expected_model_name = os.environ.get(
        "AI_AUDIOBOOK_LLAMA_EXPECTED_MODEL_NAME", DEFAULT_LLAMA_MODEL_NAME
    )
    expected_model_sha = os.environ.get(
        "AI_AUDIOBOOK_LLAMA_EXPECTED_MODEL_SHA256", DEFAULT_LLAMA_MODEL_SHA256
    )
    model_path = Path(str(props.get("model_path", "")))
    build = str(props.get("build_info", ""))
    if (
        build != expected_build
        or model_path.name != expected_model_name
        or not model_path.is_file()
    ):
        raise NarrationRejected(
            "local_text_runtime_unqualified",
            "The running llama.cpp build or Qwen model does not match the pinned pilot runtime.",
            status_code=409,
            details={"reported_build": build, "reported_model": model_path.name},
        )
    stat = model_path.stat()
    model_sha = _model_file_sha256(str(model_path), stat.st_size, stat.st_mtime_ns)
    if model_sha != expected_model_sha:
        raise NarrationRejected(
            "local_text_model_mismatch",
            "The running Qwen model bytes do not match the pinned pilot model.",
            status_code=409,
        )
    system_prompt = (
        "Create a Faithful Track narration script. Preserve every substantive fact and source "
        "unit. Return a sparse edit plan, not a rewritten passage. For each node_id, use an empty "
        "replacements array unless an exact phrase must be expanded for unambiguous speech. Each "
        "source_text replacement must occur exactly once in that node and spoken_text must be its "
        "literal audible replacement. Do not paraphrase, summarize, omit, or add explanations, "
        "examples, introductions, conclusions, or outside knowledge. Return exactly one segment "
        "for each node_id in original order using only the requested JSON schema."
    )
    batches = _source_batches(cast(list[dict[str, Any]], request["source_packet"]))
    output_segments: list[dict[str, Any]] = []
    aggregate_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    reported_model = ""
    started_at = narration_now()
    started = monotonic()
    settings = {
        **cast(dict[str, Any], request["settings"]),
        "batching": "ordered-source-packet-v1",
        "batch_count": len(batches),
        "max_source_items_per_batch": 10,
        "max_source_characters_per_batch": 2000,
        "max_output_tokens_per_batch": 2048,
    }
    for batch in batches:
        source_json = json.dumps(batch, ensure_ascii=False, separators=(",", ":"))
        batch_schema = _replacement_plan_schema(
            node_ids=[str(segment["node_id"]) for segment in batch],
            exact_count=len(batch),
        )
        payload = {
            "model": expected_model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": source_json},
            ],
            "temperature": 0,
            "max_tokens": 2048,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "source_grounded_narration",
                    "strict": True,
                    "schema": batch_schema,
                },
            },
        }
        try:
            response = _loopback_json(
                base_url, "/v1/chat/completions", payload, api_key=api_key
            )
            choice = cast(dict[str, Any], cast(list[Any], response["choices"])[0])
            if choice.get("finish_reason") != "stop":
                raise NarrationRejected(
                    "local_text_output_truncated",
                    "A local narration batch exhausted its output budget before valid completion.",
                    status_code=409,
                )
            content = cast(dict[str, Any], choice["message"])["content"]
            batch_output = json.loads(str(content))
            batch_segments = batch_output["segments"]
            if not isinstance(batch_segments, list):
                raise TypeError("segments must be a list")
            output_segments.extend(cast(list[dict[str, Any]], batch_segments))
            reported_model = Path(str(response["model"])).name
            usage = cast(dict[str, Any], response.get("usage", {}))
            for key in aggregate_usage:
                aggregate_usage[key] += int(usage.get(key, 0))
        except NarrationRejected as error:
            raise _qualified_runtime_rejection(
                error,
                model_name=expected_model_name,
                runtime_version=build,
                model_sha256=model_sha,
                started_at=started_at,
                started=started,
                settings=settings,
                usage=aggregate_usage,
            ) from error
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
            malformed = NarrationRejected(
                "invalid_local_text_response",
                "A local narration batch did not satisfy the structured-output envelope.",
                status_code=409,
            )
            raise _qualified_runtime_rejection(
                malformed,
                model_name=expected_model_name,
                runtime_version=build,
                model_sha256=model_sha,
                started_at=started_at,
                started=started,
                settings=settings,
                usage=aggregate_usage,
            ) from error
    latency_ms = round((monotonic() - started) * 1000, 3)
    return {
        "provider_kind": "local_llama",
        "requested_model": expected_model_name,
        "reported_model": reported_model,
        "runtime_version": build,
        "model_sha256": model_sha,
        "started_at": started_at,
        "finished_at": narration_now(),
        "latency_ms": latency_ms,
        "settings": settings,
        "usage": aggregate_usage,
        "actual_cost_usd": 0.0,
        "network_used": False,
        "loopback_used": True,
        "validation_attempts": 1,
        "validated_output": {"segments": output_segments},
        "warnings": [],
    }


def _token_retention(source: str, spoken: str) -> float:
    """Measure source-token multiset retention without trusting model self-report.

    Inputs:
        source: Canonical normalized source wording.
        spoken: Candidate narration wording.
    Functionality:
        Case-folds alphanumeric tokens and measures how many source occurrences remain present.
    Outputs:
        Ratio from zero to one, with empty source treated as zero.
    Failures:
        None.
    """
    source_tokens = re.findall(r"[\w]+", source.casefold())
    spoken_tokens = re.findall(r"[\w]+", spoken.casefold())
    if not source_tokens:
        return 0.0
    overlap = Counter(source_tokens) & Counter(spoken_tokens)
    return sum(overlap.values()) / len(source_tokens)


def _speech_characters(value: str) -> str:
    """Canonicalize wording to alphanumeric characters for reversible speech formatting.

    Inputs:
        value: Source or proposed spoken phrase.
    Functionality:
        Case-folds and removes punctuation and spacing without translating content.
    Outputs:
        Comparable alphanumeric character sequence.
    Failures:
        None.
    """
    return "".join(character for character in value.casefold() if character.isalnum())


def _validate_provider_result_contract(
    request: dict[str, Any], result: dict[str, Any]
) -> list[dict[str, Any]]:
    """Enforce the provider-neutral result schema independently of any adapter.

    Inputs:
        request: Application-owned request containing the pinned runtime qualification.
        result: Untrusted mapping returned by an injected or production text adapter.
    Functionality:
        Checks exact fields, values, types, timestamps, settings, usage, and output envelope.
    Outputs:
        Strictly shaped list of proposed narration segments.
    Failures:
        Raises NarrationRejected when any schema or provenance value is invalid.
    """
    required = {
        "provider_kind",
        "requested_model",
        "reported_model",
        "runtime_version",
        "model_sha256",
        "started_at",
        "finished_at",
        "latency_ms",
        "settings",
        "usage",
        "actual_cost_usd",
        "network_used",
        "loopback_used",
        "validation_attempts",
        "validated_output",
        "warnings",
    }
    if set(result) != required:
        raise NarrationRejected(
            "invalid_narration_result",
            "The text runtime result does not match the provider-neutral contract.",
            status_code=409,
            details={
                "missing": sorted(required - set(result)),
                "unexpected": sorted(set(result) - required),
            },
        )
    settings = result["settings"]
    usage = result["usage"]
    output = result["validated_output"]
    warnings = result["warnings"]
    expected_settings = {
        "temperature",
        "max_output_tokens",
        "schema_enforced",
        "tools_enabled",
        "thinking_enabled",
    }
    batch_settings = {
        "batching",
        "batch_count",
        "max_source_items_per_batch",
        "max_source_characters_per_batch",
        "max_output_tokens_per_batch",
    }
    qualification = cast(dict[str, Any], request["runtime_qualification"])
    scalar_contract_valid = (
        result["provider_kind"] == qualification["provider_kind"]
        and result["requested_model"] == qualification["model_name"]
        and result["reported_model"] == qualification["model_name"]
        and result["runtime_version"] == qualification["runtime_version"]
        and result["model_sha256"] == qualification["model_sha256"]
        and isinstance(result["started_at"], str)
        and isinstance(result["finished_at"], str)
        and isinstance(result["latency_ms"], (int, float))
        and not isinstance(result["latency_ms"], bool)
        and result["latency_ms"] >= 0
        and result["actual_cost_usd"] == 0.0
        and result["network_used"] is False
        and result["loopback_used"] is True
        and isinstance(result["validation_attempts"], int)
        and not isinstance(result["validation_attempts"], bool)
        and result["validation_attempts"] >= 1
    )
    settings_valid = (
        isinstance(settings, dict)
        and (
            set(settings) == expected_settings
            or set(settings) == expected_settings | batch_settings
        )
        and settings.get("temperature") == 0
        and settings.get("max_output_tokens") == 4096
        and settings.get("schema_enforced") is True
        and settings.get("tools_enabled") is False
        and settings.get("thinking_enabled") is False
    )
    usage_valid = (
        isinstance(usage, dict)
        and set(usage) == {"prompt_tokens", "completion_tokens", "total_tokens"}
        and all(
            isinstance(value, int) and not isinstance(value, bool) and value >= 0
            for value in usage.values()
        )
    )
    envelope_valid = (
        isinstance(output, dict)
        and set(output) == {"segments"}
        and isinstance(output.get("segments"), list)
        and isinstance(warnings, list)
        and all(isinstance(warning, str) for warning in warnings)
    )
    try:
        started = datetime.fromisoformat(result["started_at"])
        finished = datetime.fromisoformat(result["finished_at"])
        timestamps_valid = (
            started.tzinfo is not None and finished.tzinfo is not None and finished >= started
        )
    except (TypeError, ValueError):
        timestamps_valid = False
    if not all(
        (scalar_contract_valid, settings_valid, usage_valid, envelope_valid, timestamps_valid)
    ):
        raise NarrationRejected(
            "invalid_narration_result",
            "The text runtime result contains invalid provenance or envelope values.",
            status_code=409,
        )
    return cast(list[dict[str, Any]], output["segments"])


def validate_narration_result(request: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Validate real text output and derive source-owned script and Transformation Report data.

    Inputs:
        request: Exact source-bearing provider request.
        result: Provider-neutral real-runtime result proposed by the selected adapter.
    Functionality:
        Requires complete provenance, exact ordered node coverage, non-empty bounded text, high
        independent source-token retention, local-only zero-cost use, and source-owned references.
    Outputs:
        Mapping containing the candidate script, report, and explicit validation checks.
    Failures:
        Raises NarrationRejected when any candidate cannot be safely offered for human approval.
    """
    raw_segments = _validate_provider_result_contract(request, result)
    source_packet = cast(list[dict[str, Any]], request["source_packet"])
    expected_ids = [str(segment["node_id"]) for segment in source_packet]
    if any(
        not isinstance(segment, dict)
        or set(segment) != {"node_id", "replacements"}
        or not isinstance(segment.get("node_id"), str)
        for segment in raw_segments
    ):
        raise NarrationRejected(
            "invalid_narration_result",
            "A narration output segment does not match the strict portable schema.",
            status_code=409,
        )
    actual_ids = [segment["node_id"] for segment in raw_segments]
    if actual_ids != expected_ids:
        raise NarrationRejected(
            "narration_source_coverage_failed",
            "The narration candidate did not preserve every source unit in exact order.",
            status_code=409,
            details={"expected_count": len(expected_ids), "actual_count": len(actual_ids)},
        )
    script_segments: list[dict[str, Any]] = []
    transformations: list[dict[str, Any]] = []
    retained_tokens = 0.0
    source_tokens = 0
    for number, (source, proposed) in enumerate(zip(source_packet, raw_segments, strict=True), 1):
        source_text = str(source["source_text"])
        raw_replacements = proposed.get("replacements")
        if not isinstance(raw_replacements, list) or len(raw_replacements) > 6:
            raise NarrationRejected(
                "invalid_narration_segment",
                "A narration segment did not contain a bounded exact replacement plan.",
                status_code=409,
                details={"node_id": source["node_id"]},
            )
        spoken_text = source_text
        applied_replacements: list[dict[str, str]] = []
        for replacement in raw_replacements:
            if (
                not isinstance(replacement, dict)
                or set(replacement) != {"source_text", "spoken_text"}
                or not isinstance(replacement.get("source_text"), str)
                or not isinstance(replacement.get("spoken_text"), str)
            ):
                raise NarrationRejected(
                    "invalid_narration_replacement",
                    "A narration replacement is not a structured exact phrase mapping.",
                    status_code=409,
                    details={"node_id": source["node_id"]},
                )
            old = replacement["source_text"]
            new = replacement["spoken_text"]
            if (
                not old
                or not new
                or len(old) > 120
                or len(new) > 160
                or spoken_text.count(old) != 1
            ):
                raise NarrationRejected(
                    "invalid_narration_replacement",
                    "Every proposed phrase must be bounded and occur exactly once in its source.",
                    status_code=409,
                    details={"node_id": source["node_id"]},
                )
            if _speech_characters(old) != _speech_characters(new):
                raise NarrationRejected(
                    "narration_fidelity_failed",
                    "Faithful Track replacements may change speech formatting but not content.",
                    status_code=409,
                    details={"node_id": source["node_id"]},
                )
            spoken_text = spoken_text.replace(old, new, 1)
            applied_replacements.append({"source_text": old, "spoken_text": new})
        if not spoken_text or len(spoken_text) > max(400, len(source_text) * 2):
            raise NarrationRejected(
                "invalid_narration_segment",
                "Applied narration replacements exceed the faithful-review boundary.",
                status_code=409,
                details={"node_id": source["node_id"]},
            )
        token_count = len(re.findall(r"[\w]+", source_text.casefold()))
        retained_tokens += _token_retention(source_text, spoken_text) * token_count
        source_tokens += token_count
        spoken_sha = hashlib.sha256(spoken_text.encode("utf-8")).hexdigest()
        script_segments.append(
            {
                "segment_number": number,
                "node_id": source["node_id"],
                "source_text": source_text,
                "source_text_sha256": source["source_text_sha256"],
                "spoken_text": spoken_text,
                "spoken_text_sha256": spoken_sha,
                "source_node_sha256": source["source_node_sha256"],
                "page_references": source["page_references"],
            }
        )
        if spoken_sha != source["source_text_sha256"]:
            transformations.append(
                {
                    "node_id": source["node_id"],
                    "kind": "model_listening_adaptation",
                    "source_text_sha256": source["source_text_sha256"],
                    "spoken_text_sha256": spoken_sha,
                    "replacements": applied_replacements,
                    "requires_learner_review": True,
                }
            )
    retention = 0.0 if source_tokens == 0 else retained_tokens / source_tokens
    checks = {
        "runtime_provenance_complete": True,
        "source_units_complete_and_ordered": actual_ids == expected_ids,
        "page_references_complete": all(segment["page_references"] for segment in script_segments),
        "source_token_retention_at_least_90_percent": retention >= 0.9,
        "local_only": result["network_used"] is False and result["loopback_used"] is True,
        "zero_paid_usage": float(result["actual_cost_usd"]) == 0.0,
        "no_new_alphanumeric_content": all(
            _speech_characters(replacement["source_text"])
            == _speech_characters(replacement["spoken_text"])
            for entry in transformations
            for replacement in entry["replacements"]
        ),
    }
    if not all(checks.values()):
        raise NarrationRejected(
            "narration_validation_failed",
            "The narration candidate failed an automated fidelity or provenance gate.",
            status_code=409,
            details={"checks": checks, "source_token_retention": round(retention, 6)},
        )
    script = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "mode": "faithful_track_listening_adapted",
        "prompt_version": NARRATION_PROMPT_VERSION,
        "segments": script_segments,
        "full_text_sha256": hashlib.sha256(
            "\n\n".join(segment["spoken_text"] for segment in script_segments).encode("utf-8")
        ).hexdigest(),
    }
    report = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "mode": "faithful_track_listening_adapted",
        "entries": transformations,
        "outside_explanation_added": False,
        "omitted_node_ids": [],
        "human_approval_required": True,
    }
    validation = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "passed": True,
        "checks": checks,
        "source_token_retention": round(retention, 6),
    }
    return {"script": script, "transformation_report": report, "validation": validation}


def _bounded_attempt_metadata(
    request: dict[str, Any], result: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Expose only qualified, contract-shaped provider metadata from an untrusted result.

    Inputs:
        request: Application-owned request with exact qualification and setting values.
        result: Provider result that may have failed schema validation.
    Functionality:
        Allowlists exact identity, timestamps, settings, usage, cost, locality, and attempt count;
        invalid values become null plus a digest instead of crossing the public boundary.
    Outputs:
        Safe metadata mapping and field-level digests for every rejected value.
    Failures:
        Propagates JSON hashing failures only for values that could not have been persisted.
    """
    qualification = cast(dict[str, Any], request["runtime_qualification"])
    expected_identities = {
        "provider_kind": qualification["provider_kind"],
        "requested_model": qualification["model_name"],
        "reported_model": qualification["model_name"],
        "runtime_version": qualification["runtime_version"],
        "model_sha256": qualification["model_sha256"],
    }
    safe: dict[str, Any] = {}
    rejected_hashes: dict[str, str] = {}
    for key, expected in expected_identities.items():
        value = result.get(key)
        if value == expected or (key == "reported_model" and value is None):
            safe[key] = value
        else:
            safe[key] = None
            rejected_hashes[key] = stable_json_hash(value)
    for key in ("started_at", "finished_at"):
        value = result.get(key)
        try:
            parsed = datetime.fromisoformat(value) if isinstance(value, str) else None
            valid = (
                parsed is not None
                and parsed.tzinfo is not None
                and len(cast(str, value)) <= 64
            )
        except ValueError:
            valid = False
        safe[key] = value if valid else None
        if not valid:
            rejected_hashes[key] = stable_json_hash(value)
    settings = result.get("settings")
    base_settings = cast(dict[str, Any], request["settings"])
    batch_keys = {
        "batching",
        "batch_count",
        "max_source_items_per_batch",
        "max_source_characters_per_batch",
        "max_output_tokens_per_batch",
    }
    settings_valid = (
        isinstance(settings, dict)
        and all(settings.get(key) == value for key, value in base_settings.items())
        and set(settings) in (set(base_settings), set(base_settings) | batch_keys)
        and len(json.dumps(settings, sort_keys=True)) <= 1000
    )
    safe["settings"] = settings if settings_valid else None
    if not settings_valid:
        rejected_hashes["settings"] = stable_json_hash(settings)
    usage = result.get("usage")
    usage_valid = (
        isinstance(usage, dict)
        and set(usage) == {"prompt_tokens", "completion_tokens", "total_tokens"}
        and all(
            isinstance(value, int) and not isinstance(value, bool) and value >= 0
            for value in usage.values()
        )
    )
    safe["usage"] = usage if usage_valid else None
    if not usage_valid:
        rejected_hashes["usage"] = stable_json_hash(usage)
    scalar_rules: dict[str, Callable[[object], bool]] = {
        "latency_ms": lambda value: isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value >= 0,
        "actual_cost_usd": lambda value: value == 0.0,
        "network_used": lambda value: value is False,
        "loopback_used": lambda value: value is True,
        "validation_attempts": lambda value: isinstance(value, int)
        and not isinstance(value, bool)
        and value >= 0,
    }
    for key, rule in scalar_rules.items():
        value = result.get(key)
        valid = rule(value)
        safe[key] = value if valid else None
        if not valid:
            rejected_hashes[key] = stable_json_hash(value)
    return safe, rejected_hashes


def _provider_attempt_evidence(
    data_root: Path,
    request: dict[str, Any],
    result: dict[str, Any],
    request_path: Path,
    request_sha256: str,
    result_path: Path,
    result_sha256: str,
) -> dict[str, Any]:
    """Bind bounded provider metadata to exact private request/result artifacts.

    Inputs:
        data_root: Private application root used to create portable artifact references.
        request: Exact private provider request.
        result: Exact retained provider response or controlled failure result.
        request_path: Durable private request artifact path.
        request_sha256: Digest of the serialized request artifact.
        result_path: Durable private result artifact path.
        result_sha256: Digest of the serialized result artifact.
    Functionality:
        Removes full output text and adds hashes, versions, references, and bounded counts.
    Outputs:
        Provider-attempt evidence safe to embed in a candidate response.
    Failures:
        Propagates invalid artifact-reference failures.
    """
    attempt, rejected_metadata_hashes = _bounded_attempt_metadata(request, result)
    output = result.get("validated_output", {})
    segments = output.get("segments", []) if isinstance(output, dict) else []
    warnings = result.get("warnings", [])
    warning_hashes = (
        [stable_json_hash(warning) for warning in warnings[:10]]
        if isinstance(warnings, list)
        else []
    )
    error_value = result.get("error", {})
    error_code = error_value.get("code") if isinstance(error_value, dict) else None
    if not isinstance(error_code, str) or len(error_code) > 100:
        error_code = None
    attempt.update(
        {
            "input_sha256": request["input_sha256"],
            "output_sha256": stable_json_hash(output),
            "prompt_template_version": request["prompt_template_version"],
            "output_schema_version": request["output_schema_version"],
            "request_artifact_ref": relative_artifact_ref(data_root, request_path),
            "request_sha256": request_sha256,
            "result_artifact_ref": relative_artifact_ref(data_root, result_path),
            "result_sha256": result_sha256,
            "redacted_evidence": {
                "segment_count": len(segments) if isinstance(segments, list) else 0,
                "error_code": error_code,
                "warning_count": len(warnings) if isinstance(warnings, list) else 0,
                "warning_sha256": warning_hashes,
                "rejected_metadata_sha256": rejected_metadata_hashes,
            },
        }
    )
    return attempt


def _persist_rejected_candidate(
    data_root: Path,
    candidate_root: Path,
    *,
    candidate_id: str,
    workspace_id: str,
    episode_id: str,
    request: dict[str, Any],
    attempt: dict[str, Any],
    error: NarrationRejected,
) -> None:
    """Retain one non-approvable attempt with uniform evidence and trace linkage.

    Inputs:
        data_root: Private local application data root.
        candidate_root: Fixed directory allocated for the failed candidate.
        candidate_id: Exact immutable candidate identity.
        workspace_id: Source Book Workspace identity.
        episode_id: Source Ready Episode identity.
        request: Exact source-bearing provider request.
        attempt: Bounded provider evidence with artifact references and hashes.
        error: Stable rejection explaining why approval is forbidden.
    Functionality:
        Writes one rejected candidate and records its correlated terminal trace event.
    Outputs:
        None.
    Failures:
        Propagates durable-write or trace failures.
    """
    rejected_candidate = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "candidate_id": candidate_id,
        "workspace_id": workspace_id,
        "episode_id": episode_id,
        "status": "rejected",
        "created_at": narration_now(),
        "run_id": current_run().run_id,
        "trace_manifest_ref": f"runs/{current_run().run_id}/manifest.json",
        "source_script_sha256": request["source_script_sha256"],
        "script_sha256": None,
        "script": None,
        "transformation_report": None,
        "validation": {
            "schema_version": NARRATION_SCHEMA_VERSION,
            "passed": False,
            "attempts": attempt["validation_attempts"],
            "error": {
                "code": error.code,
                "details_sha256": stable_json_hash(error.details),
            },
        },
        "provider_attempt": attempt,
        "speech_synthesis_attempted": False,
    }
    persist_json_artifact(
        candidate_root / "candidate.json",
        rejected_candidate,
        media_type="application/vnd.ai-learning.narration-candidate+json",
    )
    current_run().record(
        "narration_candidate_rejected",
        candidate_id=candidate_id,
        workspace_id=workspace_id,
        episode_id=episode_id,
        error_code=error.code,
    )


@traced
def generate_narration_candidate(
    data_root: Path,
    workspace_id: str,
    *,
    episode_id: str,
    text_route: str,
    run_mode: str,
    operator_action: bool,
    text_runner: NarrationTextRunner,
) -> dict[str, Any]:
    """Generate and retain one real source-grounded narration candidate for learner review.

    Inputs:
        data_root: Private local application data root.
        workspace_id: Exact immutable Book Workspace identity.
        episode_id: Exact retained validated Episode used only as the source-script prerequisite.
        text_route: Selected allowlisted real text route; currently local Qwen only.
        run_mode: Must explicitly be real evaluation.
        operator_action: Explicit human action required before a real model invocation.
        text_runner: External text-runtime boundary supplied by production or isolated tests.
    Functionality:
        Builds, invokes, independently validates, persists, and traces an immutable candidate while
        leaving all Episode and audio artifacts unchanged.
    Outputs:
        Complete reviewable candidate mapping.
    Failures:
        Raises NarrationRejected for unsafe modes/routes, invalid prerequisites, or failed output.
    """
    validate_content_id(workspace_id, field="workspace_id")
    validate_content_id(episode_id, field="episode_id")
    if text_route != "local_llama":
        raise NarrationRejected(
            "unsupported_narration_text_route",
            "The first narration slice supports only the qualified local Qwen route.",
            status_code=409,
        )
    if run_mode != "real_evaluation" or not operator_action:
        raise NarrationRejected(
            "real_narration_action_required",
            "Select real evaluation and explicitly confirm the local text-model action.",
            status_code=409,
        )
    retained = read_retained_episode(data_root, workspace_id, episode_id)
    request = build_narration_request(retained)
    candidate_id = str(uuid4())
    candidate_root = (
        data_root
        / "book-workspaces"
        / workspace_id
        / "narration-candidates"
        / candidate_id
    )
    request_path = candidate_root / "provider-request.json"
    result_path = candidate_root / "provider-result.json"
    request_evidence = persist_json_artifact(
        request_path,
        request,
        media_type="application/vnd.ai-learning.narration-provider-request+json",
    )
    provider_started_at = narration_now()
    provider_started = monotonic()
    try:
        result = text_runner(request)
    except NarrationRejected as error:
        qualification = cast(dict[str, Any], request["runtime_qualification"])
        partial_attempt = error.details.get("qualified_attempt")
        result = {
            "provider_kind": qualification["provider_kind"],
            "requested_model": qualification["model_name"],
            "reported_model": None,
            "runtime_version": None,
            "model_sha256": None,
            "started_at": provider_started_at,
            "finished_at": narration_now(),
            "latency_ms": round((monotonic() - provider_started) * 1000, 3),
            "settings": request["settings"],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "actual_cost_usd": 0.0,
            "network_used": False,
            "loopback_used": True,
            "validation_attempts": 0,
            "warnings": [],
            "error": {"code": error.code, "message": error.message, "details": error.details},
            "validated_output": {},
        }
        if isinstance(partial_attempt, dict):
            result.update(partial_attempt)
        result_evidence = persist_json_artifact(
            result_path,
            result,
            media_type="application/vnd.ai-learning.narration-provider-result+json",
        )
        attempt = _provider_attempt_evidence(
            data_root,
            request,
            result,
            request_path,
            request_evidence["sha256"],
            result_path,
            result_evidence["sha256"],
        )
        _persist_rejected_candidate(
            data_root,
            candidate_root,
            candidate_id=candidate_id,
            workspace_id=workspace_id,
            episode_id=episode_id,
            request=request,
            attempt=attempt,
            error=error,
        )
        raise NarrationRejected(
            error.code,
            "The local text attempt failed before a reviewable candidate was produced.",
            status_code=error.status_code,
            details={"candidate_id": candidate_id},
        ) from error
    result_evidence = persist_json_artifact(
        result_path,
        result,
        media_type="application/vnd.ai-learning.narration-provider-result+json",
    )
    try:
        artifacts = validate_narration_result(request, result)
    except NarrationRejected as error:
        attempt = _provider_attempt_evidence(
            data_root,
            request,
            result,
            request_path,
            request_evidence["sha256"],
            result_path,
            result_evidence["sha256"],
        )
        _persist_rejected_candidate(
            data_root,
            candidate_root,
            candidate_id=candidate_id,
            workspace_id=workspace_id,
            episode_id=episode_id,
            request=request,
            attempt=attempt,
            error=error,
        )
        raise NarrationRejected(
            error.code,
            error.message,
            status_code=error.status_code,
            details={"candidate_id": candidate_id},
        ) from error
    script = cast(dict[str, Any], artifacts["script"])
    attempt = _provider_attempt_evidence(
        data_root,
        request,
        result,
        request_path,
        request_evidence["sha256"],
        result_path,
        result_evidence["sha256"],
    )
    candidate = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "candidate_id": candidate_id,
        "workspace_id": workspace_id,
        "episode_id": episode_id,
        "status": "ready_for_review",
        "created_at": narration_now(),
        "run_id": current_run().run_id,
        "trace_manifest_ref": f"runs/{current_run().run_id}/manifest.json",
        "source_script_sha256": request["source_script_sha256"],
        "script_sha256": script["full_text_sha256"],
        "script": script,
        "transformation_report": artifacts["transformation_report"],
        "validation": artifacts["validation"],
        "provider_attempt": attempt,
        "speech_synthesis_attempted": False,
    }
    candidate_path = candidate_root / "candidate.json"
    evidence = persist_json_artifact(
        candidate_path,
        candidate,
        media_type="application/vnd.ai-learning.narration-candidate+json",
    )
    current_run().record(
        "narration_candidate_created",
        candidate_id=candidate_id,
        workspace_id=workspace_id,
        episode_id=episode_id,
        input_sha256=request["input_sha256"],
        script_sha256=script["full_text_sha256"],
        candidate_artifact_sha256=evidence["sha256"],
        provider_kind=result["provider_kind"],
        runtime_version=result["runtime_version"],
        model_sha256=result["model_sha256"],
        actual_cost_usd=result["actual_cost_usd"],
    )
    return candidate


def _locate_candidate(data_root: Path, candidate_id: str) -> tuple[dict[str, Any], Path]:
    """Resolve one candidate UUID through fixed workspace candidate directories.

    Inputs:
        data_root: Private local application data root.
        candidate_id: Exact UUID returned by candidate creation.
    Functionality:
        Validates UUID syntax and accepts exactly one fixed candidate filename match.
    Outputs:
        Candidate mapping and its immutable artifact path.
    Failures:
        Raises NarrationRejected for invalid, absent, or ambiguous identities.
    """
    try:
        canonical = str(UUID(candidate_id))
    except ValueError as error:
        raise NarrationRejected(
            "invalid_narration_candidate_id",
            "Narration candidate identity is invalid.",
            status_code=404,
        ) from error
    matches = list(
        (data_root / "book-workspaces").glob(
            f"*/narration-candidates/{canonical}/candidate.json"
        )
    )
    if len(matches) != 1:
        raise NarrationRejected(
            "narration_candidate_not_found",
            "Narration candidate does not exist.",
            status_code=404,
        )
    return cast(dict[str, Any], json.loads(matches[0].read_text(encoding="utf-8"))), matches[0]


@traced
def read_narration_candidate(
    data_root: Path, workspace_id: str, candidate_id: str
) -> dict[str, Any]:
    """Read one retained candidate and its separate immutable decision, when present.

    Inputs:
        data_root: Private local application data root.
        workspace_id: Exact Book Workspace identity required by the public resource URL.
        candidate_id: Exact candidate UUID.
    Functionality:
        Prevents cross-workspace reads and leaves candidate evidence unchanged.
    Outputs:
        Candidate mapping plus optional approval or rejection decision.
    Failures:
        Raises NarrationRejected for invalid identities or a workspace mismatch.
    """
    validate_content_id(workspace_id, field="workspace_id")
    candidate, path = _locate_candidate(data_root, candidate_id)
    if candidate["workspace_id"] != workspace_id:
        raise NarrationRejected(
            "narration_candidate_not_found",
            "Narration candidate does not exist in this Book Workspace.",
            status_code=404,
        )
    decision_path = path.parent / "decision.json"
    decision = (
        json.loads(decision_path.read_text(encoding="utf-8")) if decision_path.is_file() else None
    )
    return {"candidate": candidate, "decision": decision}


@traced
def list_narration_candidates(data_root: Path, workspace_id: str) -> list[dict[str, Any]]:
    """List retained narration candidates as bounded reload-safe review summaries.

    Inputs:
        data_root: Private local application data root.
        workspace_id: Exact immutable Book Workspace identity.
    Functionality:
        Reads fixed candidate and optional decision files without returning copyrighted text.
    Outputs:
        Creation-ordered summaries with effective review, approval, or rejection status.
    Failures:
        Raises NarrationRejected for an unsafe workspace identity and propagates JSON corruption.
    """
    validate_content_id(workspace_id, field="workspace_id")
    root = data_root / "book-workspaces" / workspace_id / "narration-candidates"
    summaries: list[dict[str, Any]] = []
    for path in root.glob("*/candidate.json"):
        candidate = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        decision_path = path.parent / "decision.json"
        decision = (
            cast(dict[str, Any], json.loads(decision_path.read_text(encoding="utf-8")))
            if decision_path.is_file()
            else None
        )
        summaries.append(
            {
                "candidate_id": candidate["candidate_id"],
                "episode_id": candidate["episode_id"],
                "status": decision["status"] if decision is not None else candidate["status"],
                "created_at": candidate["created_at"],
                "script_sha256": candidate["script_sha256"],
                "validation_passed": cast(
                    dict[str, Any], candidate.get("validation", {})
                ).get("passed")
                is True,
            }
        )
    summaries.sort(key=lambda item: (item["created_at"], item["candidate_id"]))
    return summaries


def _validate_candidate_integrity(
    data_root: Path, candidate: dict[str, Any], candidate_path: Path
) -> None:
    """Recompute the script and artifact hash chains immediately before approval.

    Inputs:
        data_root: Private local application data root containing the original run manifest.
        candidate: Retained candidate proposed for approval.
        candidate_path: Exact candidate artifact path whose bytes must match the trace.
    Functionality:
        Rehashes source/spoken segments, full script text, and the complete candidate file.
    Outputs:
        None when every stored digest and original trace artifact digest still matches.
    Failures:
        Raises NarrationRejected for missing, corrupt, or changed candidate evidence.
    """
    script = candidate.get("script")
    if not isinstance(script, dict) or not isinstance(script.get("segments"), list):
        raise NarrationRejected(
            "narration_candidate_integrity_failed",
            "The retained narration candidate no longer matches its validated artifact.",
            status_code=409,
        )
    segments = cast(list[Any], script["segments"])
    valid_segments = bool(segments)
    spoken_parts: list[str] = []
    for segment in segments:
        if not isinstance(segment, dict):
            valid_segments = False
            break
        source_text = segment.get("source_text")
        spoken_text = segment.get("spoken_text")
        if not isinstance(source_text, str) or not isinstance(spoken_text, str):
            valid_segments = False
            break
        source_sha = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        spoken_sha = hashlib.sha256(spoken_text.encode("utf-8")).hexdigest()
        if (
            source_sha != segment.get("source_text_sha256")
            or spoken_sha != segment.get("spoken_text_sha256")
        ):
            valid_segments = False
            break
        spoken_parts.append(spoken_text)
    full_sha = hashlib.sha256("\n\n".join(spoken_parts).encode("utf-8")).hexdigest()
    manifest_path = data_root / "runs" / str(candidate.get("run_id", "")) / "manifest.json"
    artifact_hash_valid = False
    if manifest_path.is_file():
        try:
            manifest = cast(
                dict[str, Any], json.loads(manifest_path.read_text(encoding="utf-8"))
            )
            candidate_sha = hashlib.sha256(candidate_path.read_bytes()).hexdigest()
            artifact_hash_valid = any(
                isinstance(artifact, dict)
                and artifact.get("path") == str(candidate_path)
                and artifact.get("sha256") == candidate_sha
                for artifact in cast(list[Any], manifest.get("artifacts", []))
            )
        except (OSError, json.JSONDecodeError):
            artifact_hash_valid = False
    if (
        not valid_segments
        or full_sha != script.get("full_text_sha256")
        or full_sha != candidate.get("script_sha256")
        or not artifact_hash_valid
    ):
        raise NarrationRejected(
            "narration_candidate_integrity_failed",
            "The retained narration candidate no longer matches its validated artifact.",
            status_code=409,
        )


def _read_verified_approved_artifact(
    path: Path, decision: dict[str, Any]
) -> dict[str, Any]:
    """Read one frozen approved script only when its decision-bound digest still matches.

    Inputs:
        path: Candidate-specific or current approved-script artifact path.
        decision: Immutable learner decision containing the approved artifact digest.
    Functionality:
        Rehashes the exact serialized bytes before decoding the approved script.
    Outputs:
        Verified approved-script mapping.
    Failures:
        Raises NarrationRejected when the file is absent, changed, corrupt, or unbound.
    """
    expected_sha = decision.get("approved_artifact_sha256")
    try:
        content = path.read_bytes()
        actual_sha = hashlib.sha256(content).hexdigest()
        approved = json.loads(content)
    except (OSError, json.JSONDecodeError) as error:
        raise NarrationRejected(
            "approved_narration_script_integrity_failed",
            "The frozen approved narration script is missing or corrupt.",
            status_code=409,
        ) from error
    if (
        not isinstance(expected_sha, str)
        or actual_sha != expected_sha
        or not isinstance(approved, dict)
    ):
        raise NarrationRejected(
            "approved_narration_script_integrity_failed",
            "The frozen approved narration script no longer matches its learner decision.",
            status_code=409,
        )
    return cast(dict[str, Any], approved)


@traced
def decide_narration_candidate(
    data_root: Path, candidate_id: str, *, approve: bool, supersede: bool
) -> dict[str, Any]:
    """Approve or reject one immutable narration candidate exactly and durably.

    Inputs:
        data_root: Private local application data root.
        candidate_id: Exact candidate UUID under review.
        approve: Learner decision; true freezes the candidate for later Speech Synthesis.
        supersede: Explicit consent to replace a different currently approved script.
    Functionality:
        Persists a separate immutable decision, makes exact replay idempotent, rejects conflicting
        replay, and atomically updates only the approved-script pointer when permitted.
    Outputs:
        Candidate, decision, and optional approved-script mapping.
    Failures:
        Raises NarrationRejected for invalid, conflicting, or unsafe approval state.
    """
    candidate, candidate_path = _locate_candidate(data_root, candidate_id)
    if candidate.get("status") != "ready_for_review" or cast(
        dict[str, Any], candidate.get("validation", {})
    ).get("passed") is not True:
        raise NarrationRejected(
            "narration_candidate_not_approvable",
            "Only a candidate that passed every narration validation gate can be decided.",
            status_code=409,
        )
    _validate_candidate_integrity(data_root, candidate, candidate_path)
    decision_path = candidate_path.parent / "decision.json"
    if decision_path.is_file():
        decision = cast(dict[str, Any], json.loads(decision_path.read_text(encoding="utf-8")))
        if bool(decision["approve"]) != approve or bool(decision["supersede"]) != supersede:
            raise NarrationRejected(
                "candidate_already_decided",
                "This narration candidate already has a different immutable decision.",
                status_code=409,
            )
        approved = None
        if decision["status"] == "approved":
            candidate_approved_path = candidate_path.parent / "approved-script.json"
            approved = _read_verified_approved_artifact(candidate_approved_path, decision)
        return {"candidate": candidate, "decision": decision, "approved_script": approved}
    workspace_root = data_root / "book-workspaces" / str(candidate["workspace_id"])
    approved_path = workspace_root / "narration" / "approved-script.json"
    prior = (
        cast(dict[str, Any], json.loads(approved_path.read_text(encoding="utf-8")))
        if approved_path.is_file()
        else None
    )
    if approve and prior is not None and prior["candidate_id"] != candidate_id and not supersede:
        raise NarrationRejected(
            "approved_narration_script_conflict",
            "Another narration script is approved; explicitly supersede it to continue.",
            status_code=409,
            details={"approved_candidate_id": prior["candidate_id"]},
        )
    decision = {
        "schema_version": NARRATION_SCHEMA_VERSION,
        "decision_id": str(uuid4()),
        "candidate_id": candidate_id,
        "workspace_id": candidate["workspace_id"],
        "approve": approve,
        "supersede": supersede,
        "status": "approved" if approve else "rejected",
        "decided_at": narration_now(),
        "candidate_script_sha256": candidate["script_sha256"],
    }
    approved_script = None
    if approve:
        approved_script = {
            "schema_version": NARRATION_SCHEMA_VERSION,
            "candidate_id": candidate_id,
            "workspace_id": candidate["workspace_id"],
            "episode_id": candidate["episode_id"],
            "script_sha256": candidate["script_sha256"],
            "source_script_sha256": candidate["source_script_sha256"],
            "approved_at": decision["decided_at"],
            "decision_id": decision["decision_id"],
            "supersedes_candidate_id": (
                prior["candidate_id"]
                if prior is not None and prior["candidate_id"] != candidate_id
                else None
            ),
            "script": candidate["script"],
            "transformation_report": candidate["transformation_report"],
        }
        candidate_approved_path = candidate_path.parent / "approved-script.json"
        approved_evidence = persist_json_artifact(
            candidate_approved_path,
            approved_script,
            media_type="application/vnd.ai-learning.approved-narration-script+json",
        )
        decision["approved_artifact_sha256"] = approved_evidence["sha256"]
        digest = atomic_write_json(approved_path, approved_script)
        record_artifact(
            approved_path,
            media_type="application/vnd.ai-learning.approved-narration-script+json",
            sha256=digest,
        )
    persist_json_artifact(
        decision_path,
        decision,
        media_type="application/vnd.ai-learning.narration-decision+json",
    )
    current_run().record(
        "narration_candidate_decided",
        candidate_id=candidate_id,
        decision_id=decision["decision_id"],
        approve=approve,
        supersede=supersede,
        script_sha256=candidate["script_sha256"],
    )
    return {
        "candidate": candidate,
        "decision": decision,
        "approved_script": approved_script,
    }


@traced
def read_approved_narration_script(data_root: Path, workspace_id: str) -> dict[str, Any]:
    """Read the current immutable-script pointer for later Speech Synthesis.

    Inputs:
        data_root: Private local application data root.
        workspace_id: Exact immutable Book Workspace identity.
    Functionality:
        Resolves only the fixed approved-script filename inside the validated workspace.
    Outputs:
        Approved script, source link, candidate link, and learner-decision evidence.
    Failures:
        Raises NarrationRejected when no script has been approved.
    """
    validate_content_id(workspace_id, field="workspace_id")
    path = data_root / "book-workspaces" / workspace_id / "narration" / "approved-script.json"
    if not path.is_file():
        raise NarrationRejected(
            "approved_narration_script_not_found",
            "Approve a narration candidate before starting Speech Synthesis.",
            status_code=404,
        )
    try:
        pointer = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
        candidate, candidate_path = _locate_candidate(data_root, str(pointer["candidate_id"]))
        if candidate["workspace_id"] != workspace_id:
            raise KeyError("workspace mismatch")
        decision_path = candidate_path.parent / "decision.json"
        decision = cast(
            dict[str, Any], json.loads(decision_path.read_text(encoding="utf-8"))
        )
    except (KeyError, OSError, json.JSONDecodeError) as error:
        raise NarrationRejected(
            "approved_narration_script_integrity_failed",
            "The frozen approved narration script has incomplete decision evidence.",
            status_code=409,
        ) from error
    return _read_verified_approved_artifact(path, decision)
