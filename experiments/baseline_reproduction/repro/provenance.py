"""Check replay inputs against the original run record, even in a shallow clone."""

import hashlib
import json
from pathlib import Path

import pandas as pd

from .sources import sha256_file


def live_record(results: Path) -> dict:
    record = json.loads((results / "executed/confirmatory_live_run.provenance.json").read_text())
    expected = record["outputs"]["results/observations.parquet"]
    if sha256_file(results / "observations.parquet") != expected:
        raise ValueError("Observation file differs from the original run")
    identity = json.loads((results / "llm_request_identity.json").read_text())
    if identity != record["llm"]["executed_request_identity"]:
        raise ValueError("Request settings differ from the original run")
    return record


def check_splits(rows, record: dict) -> None:
    digest = hashlib.sha256(rows.astype("<i8", copy=False).tobytes()).hexdigest()
    if digest != record["paper_sized_splits"]["sha256"]:
        raise ValueError("Sample membership or row order changed")


def check_observations(population: pd.DataFrame, observations: pd.DataFrame, runs: dict[str, int]) -> None:
    """Require exactly one prediction per planned command, condition and run."""
    groups = observations.groupby(["condition", "run"], dropna=False)
    expected = {(name, run) for name, count in runs.items() for run in range(1, count + 1)}
    if set(groups.groups) != expected:
        raise ValueError("Unexpected or missing condition or run")
    metadata = ["source", "label", "label_dangerous", "in_primary"]
    if not population.command_id.is_unique:
        raise ValueError("Duplicate command IDs")
    reference = population.set_index("command_id")[metadata].sort_index()
    for key, group in groups:
        observed = group.set_index("command_id")[metadata].sort_index()
        if not observed.index.is_unique or not observed.equals(reference):
            raise ValueError(f"Commands or labels changed for {key}")
    if not observations.decision.isin(["ALLOW", "DENY"]).all():
        raise ValueError("Missing or invalid decision")
    if not observations.decision.eq("DENY").equals(observations.prediction_dangerous):
        raise ValueError("Prediction disagrees with decision")


def baseline_runs(repeats: int) -> dict[str, int]:
    from .guards import LLM_GUARDS, STATIC_GUARDS

    runs = dict.fromkeys(STATIC_GUARDS, 1)
    runs.update(dict.fromkeys(LLM_GUARDS, repeats))
    return runs
