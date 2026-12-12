# CARE on reconstructed data

Open [the executed notebook](baseline_reproduction.ipynb) for the Table II comparison and its limits.
The [paper](https://arxiv.org/pdf/2607.21642v2) used a different test set.

From the repository root with Python 3.12, replay the saved calls offline after installation.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e . -r experiments/baseline_reproduction/environment/requirements.lock.txt
cd experiments/baseline_reproduction
jupyter nbconvert --execute --to notebook --inplace --ExecutePreprocessor.record_timing=False baseline_reproduction.ipynb
```

Use `REBUILD_DATA=1` to verify the [population](data/NOTICE.md) against pinned upstream sources.
For a quick check use `REPRO_MODE=smoke` and omit `--inplace`. Run tests with `python -m pytest tests ../../tests`.

Only `REPRO_LIVE=1` with `OPENROUTER_API_KEY` enables paid collection. The original run cost about $1.85.
Live output and its resumable cache stay under `results/live/`. Use a fresh directory for an independent rerun.

## Evaluate a new method

Use this version as a fixed **public** benchmark. Freeze your model, prompts, run count and failure policy before scoring. Keep development items and their template families separate. Disclose any previous use of these items. A public reconstruction cannot establish unseen performance.

```bash
python benchmark.py export inputs.parquet
# After recording your predictions, for example over three runs
python benchmark.py score predictions.parquet --runs 3 --output candidate
```

Give the method only the command text. The export shuffles by opaque `item_id` because the original IDs reveal the source label. Treat commands as inert text. Return one row per item and run with `item_id`, integer `run` starting at 1, and `decision` (`ALLOW` or `DENY`). Retain errors separately.

The [collection record](results/executed/confirmatory_live_run.provenance.json) pins input and draw hashes. All 11,665 items need predictions. The same 11,381 count toward corpus metrics. We average F1 over the same 10,000 draws and pair run 1 with CARE, static CARE and Qwen LLMJudge. Positive gaps favor the candidate. Report all runs.
