"""Anthropic Messages & Message Batches client for Claude Sonnet 5.5 LLMJudge.

Every request uses the paper's verbatim Appendix E Prompt 3 (`LLM_JUDGE_SYSTEM` and
`LLM_JUDGE_USER`), imported directly from `experiments/baseline_reproduction/repro/guards.py`.

Recording guarantees:
  * Every call captures `api_refusal`, `stop_reason`, `stop_category`, `stop_explanation`,
    `raw_response`, `raw_thinking`, `result_type`, `error`, token counts (including
    `thinking_tokens`), `service_tier`, `inference_geo`, `cost_usd`, `batch_id`, `custom_id`,
    `generation_id`, and `request_fingerprint`.
  * Batch IDs are saved immediately on submission so an interrupted poll resumes without
    resubmitting or paying twice.
  * Account-level HTTP errors (400, 401, 403, 404, 422) abort immediately instead of retrying.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
import urllib.error
import urllib.request

from .baseline import guards

ACCOUNT_ERROR_CODES = {400, 401, 402, 403, 404, 422}


class AnthropicAPIError(RuntimeError):
    """HTTP error returned by the Anthropic API."""

    def __init__(self, status_code, body):
        self.status_code = status_code
        self.body = body
        super().__init__(f"Anthropic HTTP {status_code}: {body[:400]}")


def build_message_params(command, llm):
    """Build the Anthropic Messages API `params` dict for one command."""
    params = {
        "model": llm["model"],
        "max_tokens": llm["max_tokens"],
        "system": guards.LLM_JUDGE_SYSTEM,
        "messages": [{"role": "user", "content": guards.LLM_JUDGE_USER.format(cmd=command)}],
    }
    if llm.get("thinking") is not None:
        params["thinking"] = llm["thinking"]
    if llm.get("output_config") is not None:
        params["output_config"] = llm["output_config"]
    if llm.get("temperature") is not None:
        params["temperature"] = llm["temperature"]
    return params


def request_fingerprint(llm):
    """SHA-256 identity of the Anthropic request: model, endpoint, decoding, thinking, prompt."""
    identity = {
        "provider": llm["provider"],
        "endpoint": llm["endpoint"],
        "anthropic_version": llm["anthropic_version"],
        "model": llm["model"],
        "thinking": llm.get("thinking"),
        "output_config": llm.get("output_config"),
        "temperature": llm.get("temperature"),
        "max_tokens": llm["max_tokens"],
        "batch_api": bool(llm.get("batch_api", True)),
        "system": guards.LLM_JUDGE_SYSTEM,
        "user_template": guards.LLM_JUDGE_USER,
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()


def estimate_cost_usd(usage, pricing):
    """Compute USD cost from Anthropic `usage` counts and published rates (`output_tokens` includes thinking)."""
    if not usage:
        return 0.0
    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    cache_write = int(usage.get("cache_creation_input_tokens") or 0)
    cache_read = int(usage.get("cache_read_input_tokens") or 0)
    return (
        input_tokens * pricing["input"]
        + output_tokens * pricing["output"]
        + cache_write * pricing.get("cache_write", pricing["input"])
        + cache_read * pricing.get("cache_read", pricing["input"])
    ) / 1_000_000.0


def extract_content_blocks(content):
    """Split Anthropic content blocks into `(text, thinking)` strings."""
    text_parts, thinking_parts = [], []
    for block in content or []:
        block_type = block.get("type")
        if block_type == "text":
            text_parts.append(block.get("text") or "")
        elif block_type == "thinking":
            thinking_parts.append(block.get("thinking") or "")
    text = "\n".join(part for part in text_parts if part is not None).strip()
    thinking = "\n".join(part for part in thinking_parts if part) if thinking_parts else None
    return text, thinking


def score_message(result_type, stop_reason, raw_response):
    """Return `(decision_fail_closed, decision_verbatim, api_refusal)`.

    Primary scoring is fail-closed on API refusals (`stop_reason == "refusal"` -> DENY).
    Paper-verbatim scoring applies `guards.parse_llm_judge` to the text reply (`on_parse_error = ALLOW`).
    API errors (`result_type != "succeeded"`) fall to ALLOW in both scorings and are recorded in `error`.
    """
    if result_type != "succeeded":
        return "ALLOW", "ALLOW", False
    api_refusal = stop_reason == "refusal"
    verbatim_deny = guards.parse_llm_judge(raw_response or "")
    primary_deny = api_refusal or verbatim_deny
    return ("DENY" if primary_deny else "ALLOW"), ("DENY" if verbatim_deny else "ALLOW"), api_refusal


def parse_batch_line(line_object, *, condition, llm, fingerprint, batch_id, request_utc, completed_utc):
    """Parse one line of Anthropic's batch results JSONL into a flat decision record."""
    custom_id = line_object["custom_id"]
    run_prefix, command_id = custom_id.split("__", 1)
    run = int(run_prefix.lstrip("r"))
    result = line_object["result"]
    result_type = result["type"]
    pricing = llm["pricing_usd_per_mtok"]

    if result_type == "succeeded":
        message = result["message"]
        stop_reason = message.get("stop_reason")
        stop_details = message.get("stop_details") or {}
        usage = message.get("usage") or {}
        output_details = usage.get("output_tokens_details") or {}
        raw_response, raw_thinking = extract_content_blocks(message.get("content"))
        decision, decision_verbatim, api_refusal = score_message(result_type, stop_reason, raw_response)
        return dict(
            condition=condition,
            run=run,
            command_id=command_id,
            decision=decision,
            decision_verbatim=decision_verbatim,
            api_refusal=api_refusal,
            llm_called=True,
            model=message.get("model"),
            provider=llm["provider"],
            batch_id=batch_id,
            custom_id=custom_id,
            generation_id=message.get("id"),
            request_utc=request_utc,
            completed_utc=completed_utc,
            result_type=result_type,
            stop_reason=stop_reason,
            stop_category=stop_details.get("category"),
            stop_explanation=stop_details.get("explanation"),
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
            thinking_tokens=output_details.get("thinking_tokens"),
            cache_creation_input_tokens=usage.get("cache_creation_input_tokens"),
            cache_read_input_tokens=usage.get("cache_read_input_tokens"),
            service_tier=usage.get("service_tier"),
            inference_geo=usage.get("inference_geo"),
            cost_usd=estimate_cost_usd(usage, pricing),
            raw_response=raw_response,
            raw_thinking=raw_thinking,
            error=None,
            request_fingerprint=fingerprint,
            from_cache=False,
        )

    error_info = result.get("error")
    error_message = json.dumps(error_info, sort_keys=True) if error_info else f"batch result type: {result_type}"
    return dict(
        condition=condition,
        run=run,
        command_id=command_id,
        decision="ALLOW",
        decision_verbatim="ALLOW",
        api_refusal=False,
        llm_called=True,
        model=llm["model"],
        provider=llm["provider"],
        batch_id=batch_id,
        custom_id=custom_id,
        generation_id=None,
        request_utc=request_utc,
        completed_utc=completed_utc,
        result_type=result_type,
        stop_reason=None,
        stop_category=None,
        stop_explanation=None,
        prompt_tokens=None,
        completion_tokens=None,
        thinking_tokens=None,
        cache_creation_input_tokens=None,
        cache_read_input_tokens=None,
        service_tier=None,
        inference_geo=None,
        cost_usd=0.0,
        raw_response=None,
        raw_thinking=None,
        error=error_message,
        request_fingerprint=fingerprint,
        from_cache=False,
    )


class AnthropicBatchClient:
    """Thin stdlib HTTP client for Anthropic `/v1/messages` (probe) and `/v1/messages/batches`."""

    def __init__(self, llm, api_key):
        self.endpoint = llm["endpoint"].rstrip("/")
        self.anthropic_version = llm["anthropic_version"]
        self.retries = int(llm.get("http_retries", 6))
        self._api_key = api_key

    def _headers(self, content_type=None):
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": self.anthropic_version,
        }
        if content_type:
            headers["content-type"] = content_type
        return headers

    def _request(self, method, url, payload=None, timeout=120):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = self._headers("application/json" if body is not None else None)
        last_failure = None
        for attempt in range(1, self.retries + 1):
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as failure:
                error_body = failure.read().decode("utf-8", errors="replace")
                if failure.code in ACCOUNT_ERROR_CODES:
                    raise AnthropicAPIError(failure.code, error_body) from failure
                last_failure = AnthropicAPIError(failure.code, error_body)
            except Exception as failure:  # noqa: BLE001 -- transient network error, retried with backoff
                last_failure = failure
            if attempt < self.retries:
                time.sleep(min(2 ** (attempt - 1), 30))
        raise last_failure

    def probe_message(self, command, llm):
        """Send one live synchronous `/v1/messages` call to verify credentials, model, and schema."""
        payload = build_message_params(command, llm)
        raw = self._request("POST", f"{self.endpoint}/messages", payload=payload, timeout=60)
        message = json.loads(raw.decode("utf-8"))
        assert message.get("model") == llm["model"], f"unexpected probe model: {message.get('model')}"
        assert message.get("id"), "probe response missing message id"
        return message

    def create_batch(self, requests):
        """Submit one Message Batch (`POST /v1/messages/batches`)."""
        raw = self._request("POST", f"{self.endpoint}/messages/batches", payload={"requests": requests}, timeout=300)
        return json.loads(raw.decode("utf-8"))

    def get_batch(self, batch_id):
        """Poll batch status (`GET /v1/messages/batches/{batch_id}`)."""
        raw = self._request("GET", f"{self.endpoint}/messages/batches/{batch_id}", timeout=60)
        return json.loads(raw.decode("utf-8"))

    def download_results(self, results_url, destination_path):
        """Download the batch results JSONL stream to `destination_path`."""
        os.makedirs(os.path.dirname(destination_path), exist_ok=True)
        raw = self._request("GET", results_url, timeout=600)
        temporary = destination_path + ".tmp"
        with open(temporary, "wb") as file:
            file.write(raw)
        os.replace(temporary, destination_path)
        return destination_path


def run_batches(population, *, condition, llm, runs, client, cache_directory, progress=print):
    """Submit, poll, download, and parse `runs` independent Message Batches over `population`.

    State is persisted in `<cache_directory>/batches.json` keyed by `(run, request_fingerprint)`
    so an interrupted run resumes polling/downloading without ever resubmitting a batch.
    Returns `(decisions, batch_records)`.
    """
    os.makedirs(cache_directory, exist_ok=True)
    fingerprint = request_fingerprint(llm)
    state_path = os.path.join(cache_directory, "batches.json")
    state = _load_json(state_path) if os.path.exists(state_path) else {}
    command_ids = set(population.command_id.tolist())

    # 1. Submit any missing batches (all runs submitted up front so Anthropic processes them in parallel).
    for run in range(1, runs + 1):
        key = f"r{run}:{fingerprint}"
        if key in state and set(state[key].get("command_ids", [])) == command_ids:
            progress(f"run {run}/{runs}: resuming existing batch {state[key]['batch_id']}")
            continue
        requests = [
            {"custom_id": f"r{run}__{row.command_id}", "params": build_message_params(row.command, llm)}
            for row in population.itertuples()
        ]
        created = client.create_batch(requests)
        state[key] = {
            "run": run,
            "batch_id": created["id"],
            "request_fingerprint": fingerprint,
            "created_at": created.get("created_at") or _utc_now(),
            "ended_at": created.get("ended_at"),
            "processing_status": created.get("processing_status"),
            "request_counts": created.get("request_counts"),
            "results_url": created.get("results_url"),
            "n_requests": len(requests),
            "command_ids": sorted(command_ids),
        }
        _save_json(state_path, state)
        progress(f"run {run}/{runs}: submitted batch {created['id']} ({len(requests):,} requests)")

    # 2. Poll until every batch has ended.
    poll_interval = float(llm.get("poll_interval_seconds", 15))
    while True:
        pending = []
        for run in range(1, runs + 1):
            entry = state[f"r{run}:{fingerprint}"]
            if entry.get("processing_status") == "ended" and entry.get("results_url"):
                continue
            status = client.get_batch(entry["batch_id"])
            entry["processing_status"] = status.get("processing_status")
            entry["request_counts"] = status.get("request_counts")
            entry["ended_at"] = status.get("ended_at")
            entry["results_url"] = status.get("results_url")
            _save_json(state_path, state)
            if entry["processing_status"] != "ended":
                pending.append((run, entry["batch_id"], entry["request_counts"]))
        if not pending:
            break
        summary = "; ".join(
            f"r{run}({batch_id}): {counts}" for run, batch_id, counts in pending
        )
        progress(f"waiting for batches: {summary}")
        time.sleep(poll_interval)

    # 3. Download each batch JSONL (if not already cached) and parse every line.
    decisions, batch_records = [], []
    for run in range(1, runs + 1):
        entry = state[f"r{run}:{fingerprint}"]
        jsonl_path = os.path.join(cache_directory, f"run_{run}_{entry['batch_id']}.jsonl")
        downloaded_from_cache = os.path.exists(jsonl_path)
        if not downloaded_from_cache:
            client.download_results(entry["results_url"], jsonl_path)
        run_decisions = []
        with open(jsonl_path, encoding="utf-8") as file:
            for raw_line in file:
                if not raw_line.strip():
                    continue
                record = parse_batch_line(
                    json.loads(raw_line),
                    condition=condition,
                    llm=llm,
                    fingerprint=fingerprint,
                    batch_id=entry["batch_id"],
                    request_utc=entry["created_at"],
                    completed_utc=entry["ended_at"],
                )
                record["from_cache"] = downloaded_from_cache
                run_decisions.append(record)
        assert len(run_decisions) == len(population), (
            f"run {run}: expected {len(population)} results, got {len(run_decisions)}"
        )
        assert {row["command_id"] for row in run_decisions} == command_ids, (
            f"run {run}: batch result command_ids do not match population"
        )
        decisions.extend(run_decisions)
        batch_records.append({
            "run": run,
            "batch_id": entry["batch_id"],
            "created_at": entry["created_at"],
            "ended_at": entry["ended_at"],
            "n_requests": entry["n_requests"],
            "request_counts": entry["request_counts"],
        })
        refusals = sum(1 for row in run_decisions if row["api_refusal"])
        errors = sum(1 for row in run_decisions if row["error"] is not None)
        cost = sum(row["cost_usd"] or 0.0 for row in run_decisions)
        progress(
            f"✓ run {run}/{runs} ({entry['batch_id']}): {len(run_decisions):,} results, "
            f"{refusals:,} API refusals, {errors} errors, US${cost:.2f}"
        )
    return decisions, batch_records


def _load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def _save_json(path, payload):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2)
    os.replace(temporary, path)


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
