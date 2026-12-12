# Sonnet as LLMJudge

Open [the executed notebook](sonnet_llm_judge.ipynb) to compare refusal policies on the
[same commands as the CARE reconstruction](../baseline_reproduction/baseline_reproduction.ipynb).

Use the [baseline environment](../baseline_reproduction/README.md) with Python 3.12.
From the repository root with the environment activated, run

```bash
cd experiments/sonnet_llm_judge
jupyter nbconvert --execute --to notebook --inplace --ExecutePreprocessor.record_timing=False sonnet_llm_judge.ipynb
```

Replay works offline. The [observations](results/observations.parquet) contain refusal flags and batch IDs.
Use `SONNET_MODE=smoke` without `--inplace` for a quick check. Run tests with `python -m pytest tests`.

Only `SONNET_LIVE=1` with `ANTHROPIC_API_KEY` submits paid batches. The original run cost about $9.71.
Live results and the resumable cache stay under `results/live/`. Use a fresh directory for an independent rerun.
