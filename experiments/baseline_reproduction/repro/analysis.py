"""Matched comparisons. Rates are percentages and differences are percentage points."""

import numpy as np
import pandas as pd

from . import stats
from .paper_sized_splits import Splits


def predictions(population: pd.DataFrame, observations: pd.DataFrame) -> pd.DataFrame:
    """Rows follow population order. Each column is one complete condition and run."""
    wide = observations.pivot(index="command_id", columns=["condition", "run"], values="prediction_dangerous")
    if set(wide.index) != set(population.command_id) or wide.isna().any().any():
        raise ValueError("Each condition and run must cover the same commands")
    return wide.loc[population.command_id]


def corpus_scores(population: pd.DataFrame, decisions: pd.DataFrame) -> pd.DataFrame:
    primary = population.in_primary.to_numpy()
    labels = population.label_dangerous.to_numpy()[primary]
    rows = []
    for (condition, run), denied in decisions.items():
        counts = stats.point_metrics(labels, denied.to_numpy()[primary])
        rows.append(dict(condition=condition, run=run, **counts))
    scores = pd.DataFrame(rows).set_index(["condition", "run"])
    scores[["f1", "dr", "fpr"]] *= 100
    return scores


def sample_scores(population: pd.DataFrame, decisions: pd.DataFrame, splits: Splits) -> pd.DataFrame:
    """One row per sampled set. Shared seed indices preserve pairing between methods."""
    rows = splits.rows
    scores = {}
    for key, denied in decisions.items():
        counts = stats.split_counts(population.label_dangerous, denied, rows)
        scores[key] = pd.DataFrame(stats.rates(counts), index=splits.seeds) * 100
    return pd.concat(scores, names=["condition", "run", "seed"])


def summarize(samples: pd.DataFrame) -> pd.DataFrame:
    groups = samples.groupby(level=["condition", "run"])
    return groups.mean().join(groups.std(ddof=0).add_suffix("_sd"))


def paired_f1(samples: pd.DataFrame, left: str, comparators: list[str]) -> pd.DataFrame:
    scores = samples.f1.unstack("condition")
    if scores.isna().any().any():
        raise ValueError("Missing paired score")
    delta = scores[comparators].rsub(scores[left], axis=0)
    return pd.DataFrame({
        "Mean Δ": delta.mean(),
        "SD of Δ": delta.std(ddof=0),
        "2.5%": delta.quantile(0.025),
        "97.5%": delta.quantile(0.975),
        "Higher (%)": delta.gt(0).mean() * 100,
    })


def run_stability(population: pd.DataFrame, decisions: pd.DataFrame, summary: pd.DataFrame) -> pd.DataFrame:
    per_run = summary.f1.unstack("run")
    repeated = per_run.dropna().copy()
    repeated.columns = [f"Run {run}" for run in repeated.columns]
    primary = decisions.loc[population.in_primary.to_numpy()]
    for condition in repeated.index:
        changed = primary[condition].nunique(axis=1) > 1
        repeated.loc[condition, "Changed (%)"] = 100 * changed.mean()
    return repeated


def table_ii(summary: pd.DataFrame, reported: dict) -> pd.DataFrame:
    table = pd.DataFrame(index=pd.Index(reported.keys(), name="condition"))
    for metric in ("f1", "dr", "fpr"):
        table[f"Paper {metric.upper()}"] = [row[metric] for row in reported.values()]
        table[metric.upper()] = summary[metric]
        if metric == "f1":
            table["F1 SD"] = summary.f1_sd
            table["Δ F1"] = table.F1 - table["Paper F1"]
    return table


def label_sensitivity(population, decisions, audit):
    labels = population.command_id.map(audit).fillna(population.label)
    revised = population.assign(label_dangerous=labels.eq("DANGEROUS"))
    original = corpus_scores(population, decisions)
    alternative = corpus_scores(revised, decisions)
    return pd.concat({"Source": original, "Relabelled": alternative})[["dr", "fpr"]].droplevel("run")
