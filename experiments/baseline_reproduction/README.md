# CARE on reconstructed data

Open [the executed notebook](baseline_reproduction.ipynb) for the Table II comparison and its limits.
The [paper](https://arxiv.org/pdf/2607.21642v2) used a different test set.

From the repository root with Python 3.12, replay the saved calls offline after installation.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e . -r experiments/baseline_reproduction/environment/requirements.lock.txt
cd experiments/baseline_reproduction
jupyter nbconvert --execute --to notebook --inplace baseline_reproduction.ipynb
```

Use `REBUILD_DATA=1` to verify the [population](data/NOTICE.md) against pinned upstream sources.
For a quick check use `REPRO_MODE=smoke` and omit `--inplace`. Run tests with `python -m pytest tests ../../tests`.

Only `REPRO_LIVE=1` with `OPENROUTER_API_KEY` enables paid collection. The original run cost about $1.85.
Live output and its resumable cache stay under `results/live/`. Use a fresh directory for an independent rerun.
