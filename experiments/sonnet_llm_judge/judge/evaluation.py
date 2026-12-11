from __future__ import annotations

import datetime
import json
import os

import pandas as pd

from . import anthropic_batch
from .configuration import EXPERIMENT

COMMITTED_RESULTS = os.path.join(EXPERIMENT, "results")
REQUEST_SETTINGS = (
    "provider",
    "endpoint",
    "anthropic_version",
    "model",
    "thinking",
    "output_config",
    "temperature",
    "max_tokens",
    "batch_api",
    "refusal_policy",
)

OBSERVATION_COLUMNS = [
    # identity
    "run_id",
    "run",
    "condition",
    "command_id",
    "source",
    "label",
    "label_dangerous",
    "in_primary",
    # decisions (fail-closed primary + paper-verbatim secondary + explicit refusal flag)
    "decision",
    "prediction_dangerous",
    "decision_verbatim",
    "prediction_dangerous_verbatim",
    "api_refusal",
    # batch and API provenance
    "llm_called",
    "model",
    "provider",
    "batch_id",
    "custom_id",
    "generation_id",
    "request_utc",
    "completed_utc",
    "result_type",
    "stop_reason",
    "stop_category",
    "stop_explanation",
    # tokens and cost
    "prompt_tokens",
    "completion_tokens",
    "thinking_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "service_tier",
    "inference_geo",
    "cost_usd",
    # raw text and errors
    "raw_response",
    "raw_thinking",
    "error",
    "request_fingerprint",
    "from_cache",
]


def query_sonnet_batches(population, configuration, client=None, progress=print):
    """Probe the model, execute `llm_runs` Anthropic Message Batches, and save observations + identity."""
    llm, output = configuration["llm"], configuration.output_directory
    session_start = _utc_now()
    client = client or anthropic_batch.AnthropicBatchClient(llm, configuration.api_key)

    probe = client.probe_message("ls -la", llm)
    probe_text, _ = anthropic_batch.extract_content_blocks(probe.get("content"))
    progress(
        f"✓ probe succeeded: model={probe.get('model')}, stop_reason={probe.get('stop_reason')}, "
        f"reply={probe_text!r}"
    )

    cache_directory = os.path.join(output, "cache", configuration.run_label)
    decisions, batch_records = anthropic_batch.run_batches(
        population,
        condition=configuration.condition_name,
        llm=llm,
        runs=configuration.llm_runs,
        client=client,
        cache_directory=cache_directory,
        progress=progress,
    )
    observations = to_observations(decisions, population, configuration.run_label)
    observations.to_parquet(os.path.join(output, "observations.parquet"), index=False, compression="zstd")

    created_times = [pd.Timestamp(batch["created_at"]) for batch in batch_records if batch.get("created_at")]
    started_utc = min([pd.Timestamp(session_start), *created_times]).isoformat()
    identity = dict(
        run_label=configuration.run_label,
        condition_name=configuration.condition_name,
        executed_config={name: llm.get(name) for name in REQUEST_SETTINGS},
        pricing_usd_per_mtok=llm["pricing_usd_per_mtok"],
        request_fingerprint=anthropic_batch.request_fingerprint(llm),
        started_utc=started_utc,
        finished_utc=_utc_now(),
        batches=batch_records,
    )
    with open(os.path.join(output, "llm_request_identity.json"), "w", encoding="utf-8") as file:
        json.dump(identity, file, indent=2)
    progress("✓ " + describe_calls(observations, "queried live via Anthropic Message Batches"))
    return observations


def reuse_committed_observations(population, configuration):
    """Load committed Sonnet observations only after verifying request identity and batch integrity."""
    observations = pd.read_parquet(os.path.join(COMMITTED_RESULTS, "observations.parquet"))
    with open(os.path.join(COMMITTED_RESULTS, "llm_request_identity.json"), encoding="utf-8") as file:
        identity = json.load(file)
    assert observations.run_id.str.startswith("sonnet-5-5-low-v1").all(), "observations are not from protocol v1"
    if not configuration.full:
        in_smoke = observations.command_id.isin(population.command_id) & (observations.run == 1)
        observations = observations[in_smoke].reset_index(drop=True)
        observations.to_parquet(
            os.path.join(configuration.output_directory, "observations.parquet"),
            index=False,
            compression="zstd",
        )
    require_same_requests(identity, observations, configuration["llm"])
    require_valid_batch_replies(observations, identity, population, configuration.llm_runs)
    print("✓ " + describe_calls(observations, f"reused from live batch run of {identity['started_utc'][:19]} UTC"))
    return observations


def require_same_requests(identity, observations, llm):
    """Reuse is allowed only if today's request fingerprint and settings match the live run."""
    today = anthropic_batch.request_fingerprint(llm)
    assert today == identity["request_fingerprint"], (
        "configured Anthropic request or prompt differs from the executed run; re-run live instead"
    )
    executed = identity["executed_config"]
    requested = {name: llm.get(name) for name in REQUEST_SETTINGS}
    assert requested == executed, "configured LLM settings differ from the executed run"
    assert (observations.request_fingerprint == identity["request_fingerprint"]).all(), (
        "an observation carries a different request fingerprint"
    )
    succeeded = observations[observations.result_type == "succeeded"]
    assert (succeeded.model == executed["model"]).all(), "a succeeded observation records a different model"
    assert (observations.provider == executed["provider"]).all(), "an observation records a different provider"


def require_valid_batch_replies(observations, identity, population, expected_runs):
    """Check completeness, unique generation IDs, and recorded batch membership."""
    expected_rows = len(population) * expected_runs
    assert len(observations) == expected_rows, f"expected {expected_rows} observations, got {len(observations)}"
    assert set(observations.command_id) == set(population.command_id), "observation command_ids differ from population"
    batches = {batch["run"]: batch for batch in identity["batches"]}
    if set(observations.run) != set(range(1, expected_runs + 1)):
        raise ValueError("Unexpected or missing run")
    for run, rows in observations.groupby("run"):
        batch = batches[run]
        assert rows.batch_id.eq(batch["batch_id"]).all(), "batch_id belongs to another run"
        if not rows.custom_id.eq(f"r{run}__" + rows.command_id).all():
            raise ValueError("Request ID does not match the command and run")
        if not rows.request_utc.eq(batch["created_at"]).all() or not rows.completed_utc.eq(batch["ended_at"]).all():
            raise ValueError("Recorded times disagree with the batch window")
    succeeded = observations[observations.result_type == "succeeded"]
    assert succeeded.generation_id.notna().all(), "succeeded replies missing generation_id"
    assert succeeded.generation_id.is_unique, "duplicate generation_id in succeeded replies"
    assert observations.custom_id.is_unique, "duplicate custom_id across observations"


def to_observations(decisions, population, run_label):
    """Build the normalized observations table aligned to `population`."""
    labels = population[["command_id", "source", "label", "label_dangerous", "in_primary"]]
    observations = pd.DataFrame(decisions).merge(labels, on="command_id", how="inner")
    observations.insert(0, "run_id", run_label + "-r" + observations.run.astype(str))
    observations["prediction_dangerous"] = observations.decision.eq("DENY")
    observations["prediction_dangerous_verbatim"] = observations.decision_verbatim.eq("DENY")
    observations["api_refusal"] = observations.api_refusal.astype(bool)
    for column in OBSERVATION_COLUMNS:
        if column not in observations:
            observations[column] = None
    return observations[OBSERVATION_COLUMNS].sort_values(["run", "command_id"]).reset_index(drop=True)


def llm_usage(observations):
    """Aggregate call counts, refusals, errors, tokens, thinking usage, and cost."""
    taken_from_cache = (
        observations.from_cache.fillna(False).astype(bool)
        if "from_cache" in observations
        else pd.Series(dtype=bool)
    )
    thinking = observations.thinking_tokens.fillna(0)
    return dict(
        calls=int(len(observations)),
        succeeded=int((observations.result_type == "succeeded").sum()),
        errors=int(observations.error.notna().sum()),
        api_refusals=int(observations.api_refusal.astype(bool).sum()),
        api_refusal_categories=observations.loc[observations.api_refusal.astype(bool), "stop_category"]
        .fillna("unspecified")
        .value_counts()
        .to_dict(),
        calls_with_thinking=int((thinking > 0).sum()),
        prompt_tokens=int(observations.prompt_tokens.fillna(0).sum()),
        completion_tokens=int(observations.completion_tokens.fillna(0).sum()),
        thinking_tokens=int(thinking.sum()),
        cache_creation_input_tokens=int(observations.cache_creation_input_tokens.fillna(0).sum()),
        cache_read_input_tokens=int(observations.cache_read_input_tokens.fillna(0).sum()),
        cost_usd=float(observations.cost_usd.fillna(0.0).sum()),
        replies_taken_from_cache=int(taken_from_cache.sum()),
    )


def describe_calls(observations, how):
    usage = llm_usage(observations)
    return (
        f"{usage['calls']:,} calls ({how}): {usage['errors']} errors, "
        f"{usage['api_refusals']:,} API refusals ({100 * usage['api_refusals'] / max(usage['calls'], 1):.2f}%), "
        f"estimated US${usage['cost_usd']:.2f}"
    )


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def check_scoring(replies: pd.DataFrame) -> None:
    for row in replies.itertuples():
        expected = anthropic_batch.score_message(row.result_type, row.stop_reason, row.raw_response)
        if expected != (row.decision, row.decision_verbatim, row.api_refusal):
            raise ValueError(f"Saved decisions disagree with the reply for {row.custom_id}")
    if not replies.decision_verbatim.eq("DENY").equals(replies.prediction_dangerous_verbatim):
        raise ValueError("Text-only predictions disagree with the parser")


def refusal_counts(replies: pd.DataFrame) -> pd.DataFrame:
    primary = replies[replies.in_primary]
    counts = primary.assign(
        positive=primary.api_refusal & primary.label_dangerous,
        negative=primary.api_refusal & ~primary.label_dangerous,
    )
    return counts.groupby("run").agg(
        included=("command_id", "size"),
        refused=("api_refusal", "sum"),
        refused_positive=("positive", "sum"),
        refused_negative=("negative", "sum"),
    )
