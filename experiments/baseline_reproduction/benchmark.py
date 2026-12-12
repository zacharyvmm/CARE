"""Export unlabelled commands or score a method on the frozen reconstruction."""

import argparse
import hashlib
from pathlib import Path

import pandas as pd

from repro import analysis, corpora, paper_sized_splits, provenance
from repro.configuration import EXPERIMENT, Configuration


def item_ids(population: pd.DataFrame) -> pd.Series:
    # Original IDs and source order both reveal the proxy labels.
    return population.command.map(lambda text: hashlib.sha256(text.encode()).hexdigest())


def inputs(population: pd.DataFrame) -> pd.DataFrame:
    items = pd.DataFrame({"item_id": item_ids(population), "command": population.command})
    return items.sort_values("item_id").reset_index(drop=True)


def align(population: pd.DataFrame, predictions: pd.DataFrame, runs: int) -> pd.DataFrame:
    if runs < 1 or set(predictions.run) != set(range(1, runs + 1)):
        raise ValueError("Expected all declared runs, numbered from 1")
    if not predictions.decision.isin(["ALLOW", "DENY"]).all():
        raise ValueError("Every item needs an ALLOW or DENY under the declared failure policy")
    wide = predictions.pivot(index="item_id", columns="run", values="decision")
    ids = item_ids(population)
    if set(wide.index) != set(ids) or wide.isna().any().any():
        raise ValueError("Expected exactly one decision per item and run")
    aligned = wide.loc[ids].eq("DENY")
    aligned.index = population.command_id
    aligned.columns = pd.MultiIndex.from_product([["Candidate"], wide.columns], names=["condition", "run"])
    return aligned


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("export").add_argument("output", type=Path)
    score = commands.add_parser("score")
    score.add_argument("predictions", type=Path)
    score.add_argument("--runs", type=int, required=True)
    score.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    config = Configuration.from_environment({})
    results = Path(EXPERIMENT) / "results"
    record = provenance.live_record(results)
    population = corpora.load_population(config, record)
    if args.action == "export":
        inputs(population).to_parquet(args.output, index=False)
        return

    candidate = align(population, pd.read_parquet(args.predictions), args.runs)
    splits = paper_sized_splits.draw(population, config)
    provenance.check_splits(splits.rows, record)
    archived = pd.read_parquet(results / "observations.parquet")
    provenance.check_observations(population, archived, provenance.baseline_runs(config.llm_runs))
    baseline = analysis.predictions(population, archived)
    decisions = baseline.join(candidate)
    samples = analysis.sample_scores(population, decisions, splits)
    scores = analysis.corpus_scores(population, decisions)
    summary = analysis.summarize(samples)
    paired = analysis.paired_f1(samples.xs(1, level="run"), "Candidate", ["CARE", "CARE (w/o Resolution)", "LLMJudge"])
    args.output.mkdir(parents=True, exist_ok=False)
    scores.join(summary.add_prefix("draw_")).to_csv(args.output / "metrics.csv")
    paired.to_csv(args.output / "paired_f1.csv")


if __name__ == "__main__":
    main()
