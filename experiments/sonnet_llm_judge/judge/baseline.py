"""Share command IDs, labels, sampling and scoring with the companion notebook."""

import pandas as pd

from .configuration import Configuration
from repro import analysis, corpora, guards, provenance, sources


def load_population(config: Configuration):
    path = config.resolve_path(config["baseline"]["population_file"])
    if sources.sha256_file(path) != config["baseline"]["population_sha256"]:
        raise ValueError("Baseline population changed")
    population = pd.read_parquet(path)
    corpora.validate(population)
    if config.full:
        return population
    return corpora.smoke_sample(population, config["smoke"]["commands_per_group"])


def load_baseline_observations(population, config):
    path = config.resolve_path(config["baseline"]["observations_file"])
    if sources.sha256_file(path) != config["baseline"]["observations_sha256"]:
        raise ValueError("Baseline observations changed")
    controls = pd.read_parquet(path)
    runs = provenance.baseline_runs(3 if config.full else 1)
    if not config.full:
        controls = controls[controls.command_id.isin(population.command_id) & controls.run.eq(1)]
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
