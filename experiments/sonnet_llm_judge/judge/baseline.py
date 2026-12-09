"""Load and verify the matched baseline artifacts from experiments/baseline_reproduction/.

Keeps experiments/baseline_reproduction/ untouched while reusing its exact population,
committed baseline observations, paper-sized split recipe, metric formulas, and verbatim
LLMJudge prompt.
"""
from __future__ import annotations

import hashlib
import os
import sys

import numpy as np
import pandas as pd

from .configuration import EXPERIMENT

BASELINE_EXPERIMENT = os.path.normpath(os.path.join(EXPERIMENT, "..", "baseline_reproduction"))
if BASELINE_EXPERIMENT not in sys.path:
    sys.path.insert(0, BASELINE_EXPERIMENT)

from repro import corpora, guards, paper_sized_splits, sources, stats  # noqa: E402
from repro.corpora import FULL_CORPORA, SET_ASIDE, SOURCES  # noqa: E402
from repro.paper_sized_splits import PAPER_SIZED_SPLITS, SplitRecipe, Splits  # noqa: E402

BASELINE_GUARDS = ["PromptOnly", "LLMJudge", "NeMo self-check", "CARE (w/o Resolution)", "CARE"]


def load_population(configuration):
    """Read and SHA-256 verify the baseline population (11,665 commands; 20 in smoke mode)."""
    baseline = configuration["baseline"]
    path = configuration.resolve_path(baseline["population_file"])
    actual_sha = sources.sha256_file(path)
    assert actual_sha == baseline["population_sha256"], (
        f"population.parquet sha256 mismatch: expected {baseline['population_sha256']}, got {actual_sha}"
    )
    population = pd.read_parquet(path)
    corpora.validate(population)
    print(f"✓ baseline population verified: {len(population):,} commands (sha256 {actual_sha[:12]}…)")
    if not configuration.full:
        population = _smoke_subset(population, configuration["smoke"]["commands_per_group"])
        print(f"  SMOKE: continuing with {len(population)} commands")
    return population


def load_baseline_observations(population, configuration):
    """Read and SHA-256 verify the committed baseline observations, aligned to `population`."""
    baseline = configuration["baseline"]
    path = configuration.resolve_path(baseline["observations_file"])
    actual_sha = sources.sha256_file(path)
    assert actual_sha == baseline["observations_sha256"], (
        f"baseline observations.parquet sha256 mismatch: expected {baseline['observations_sha256']}, got {actual_sha}"
    )
    observations = pd.read_parquet(path)
    if not configuration.full:
        observations = observations[observations.command_id.isin(population.command_id)].reset_index(drop=True)
    guards_present = sorted(observations.condition.unique())
    print(f"✓ baseline observations verified: {len(observations):,} rows across {len(guards_present)} guards")
    return observations


def draw_splits(population, configuration):
    """Re-draw the baseline paper-sized splits and verify byte-identical split rows in full mode."""
    recipe = configuration["paper_sized_splits"]
    if not configuration.full:
        recipe = {**recipe, **configuration["smoke"]}
    first_seed, last_seed = recipe["seeds"]
    seeds = range(first_seed, last_seed + 1)
    by_source = SplitRecipe(population, recipe["composition"], recipe["nl2bash_head_cap"]).draw(seeds)
    splits = Splits(seeds, by_source)
    splits_sha = hashlib.sha256(splits.rows.tobytes()).hexdigest()
    if configuration.full:
        expected_sha = configuration["baseline"]["splits_sha256"]
        assert splits_sha == expected_sha, (
            f"paper-sized splits sha256 mismatch: expected {expected_sha}, got {splits_sha}"
        )
    dangerous = population.label_dangerous.to_numpy()[splits.rows[0]]
    print(
        f"✓ {len(splits):,} splits of {splits.rows.shape[1]} commands "
        f"({int(dangerous.sum())} DANGEROUS / {int((~dangerous).sum())} SAFE each; sha256 {splits_sha[:12]}…)"
    )
    return splits


def composition(population):
    return corpora.composition(population)


def _smoke_subset(population, per_group):
    kept = []
    for _, group in population.groupby(["source", "in_primary"], sort=False):
        positions = np.linspace(0, len(group) - 1, min(per_group, len(group))).astype(int)
        kept.append(group.iloc[positions])
    return pd.concat(kept).sort_index().reset_index(drop=True)
