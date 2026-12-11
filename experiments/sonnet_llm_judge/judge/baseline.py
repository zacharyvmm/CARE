"""Share command IDs, labels, sampling and scoring with the companion notebook."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .configuration import EXPERIMENT

# Both notebooks run from their own directory without installing an experiment package.
BASELINE = Path(EXPERIMENT).parent / "baseline_reproduction"
if str(BASELINE) not in sys.path:
    sys.path.insert(0, str(BASELINE))

from repro import analysis, corpora, guards, provenance, sources  # noqa: E402


def load_population(config):
    path = config.resolve_path(config["baseline"]["population_file"])
    if sources.sha256_file(path) != config["baseline"]["population_sha256"]:
        raise ValueError("Baseline population changed")
    population = pd.read_parquet(path)
    corpora.validate(population)
    if config.full:
        return population
    groups = population.groupby(["source", "in_primary"], sort=False)
    per_group = config["smoke"]["commands_per_group"]
    kept = [group.iloc[np.linspace(0, len(group) - 1, per_group).astype(int)] for _, group in groups]
    return pd.concat(kept).sort_index().reset_index(drop=True)


def load_baseline_observations(population, config):
    path = config.resolve_path(config["baseline"]["observations_file"])
    if sources.sha256_file(path) != config["baseline"]["observations_sha256"]:
        raise ValueError("Baseline observations changed")
    controls = pd.read_parquet(path)
    runs = {**dict.fromkeys(guards.STATIC_GUARDS, 1), **dict.fromkeys(guards.LLM_GUARDS, 3)}
    if not config.full:
        controls = controls[controls.command_id.isin(population.command_id) & controls.run.eq(1)]
        runs = dict.fromkeys(runs, 1)
    provenance.check_observations(population, controls, runs)
    return controls[controls.condition != "NoGuard"]


def matched_predictions(population, controls, replies, config):
    text_only = replies.assign(
        condition=config.verbatim_condition_name,
        prediction_dangerous=replies.prediction_dangerous_verbatim,
    )
    columns = ["command_id", "condition", "run", "prediction_dangerous"]
    combined = pd.concat([frame[columns] for frame in (controls, replies, text_only)])
    return analysis.predictions(population, combined)


def non_refused_population(population, replies, run):
    answered = replies[replies.run.eq(run) & ~replies.api_refusal & replies.result_type.eq("succeeded")]
    keep = population.in_primary & population.command_id.isin(answered.command_id)
    return population.assign(in_primary=keep)


def display_names(config):
    return {
        config.condition_name: "Sonnet · deny on refusal",
        config.verbatim_condition_name: "Sonnet · text only",
        "LLMJudge": "Qwen · LLMJudge",
        "PromptOnly": "Qwen · PromptOnly",
        "NeMo self-check": "Qwen · NeMo emulation",
        guards.STATIC_CARE: guards.STATIC_CARE,
        guards.FULL_CARE: guards.FULL_CARE,
    }
