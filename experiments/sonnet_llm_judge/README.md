# LLMJudge baseline extension: Claude Sonnet 5.5 (low reasoning)

Evaluates Anthropic's `claude-sonnet-5-5` (adaptive thinking, `effort = "low"`) with the paper's verbatim `LLMJudge` prompt (Liu et al., *CARE: Pre-Execution Command Verification for Shell-Executing LLM Agents*, IEEE ISSRE 2026, [arXiv:2607.21642v2](https://arxiv.org/abs/2607.21642v2), Appendix E Prompt 3) under the matched protocol of [`../baseline_reproduction/PROTOCOL.md`](../baseline_reproduction/PROTOCOL.md) §12.

**Status: executed (matched-protocol extension).** All 11,665 commands of the baseline population were evaluated across 3 independent Anthropic Message Batches (34,995 calls, 0 API errors, US$9.71). Comparisons against the five observed guards in `experiments/baseline_reproduction/` share the exact same commands and 10,000 paper-sized splits; comparisons against the paper's printed Table II numbers are **not directly comparable**.

| | |
|---|---|
| **Start here** | [`sonnet_llm_judge.ipynb`](sonnet_llm_judge.ipynb): the executed pipeline notebook (reuses verified committed observations without an API key) |
| **Protocol** | [`PROTOCOL.md`](PROTOCOL.md) v1.0, frozen at commit `5b5a5f3` before execution |
| **Decisions** | [`DECISIONS.md`](DECISIONS.md), append-only (S1–S5, L1–L3) |
| **All tables** | [`results/report.md`](results/report.md) |
| **Refused commands** | [`results/refusal_commands.parquet`](results/refusal_commands.parquet) (every command flagged by Anthropic's cyber safeguards) |

## What was done

* **Matched population and splits:** reads [`../baseline_reproduction/data/population.parquet`](../baseline_reproduction/data/population.parquet) (11,665 commands: 1,013 DANGEROUS, 10,368 SAFE, plus 284 NL2Bash commands set aside by D5) and [`../baseline_reproduction/results/observations.parquet`](../baseline_reproduction/results/observations.parquet) without modifying `experiments/baseline_reproduction/`, verifying SHA-256 hashes of both files and of the 10,000 paper-sized splits on every run.
* **Model and decoding:** `claude-sonnet-5-5` (Anthropic pinned snapshot `2026-09-28`), `thinking = {"type": "adaptive"}`, `output_config = {"effort": "low"}`, `max_tokens = 1024`, `temperature` omitted (Anthropic rejects `temperature = 0` with HTTP 400 when adaptive thinking is enabled), executed via the Anthropic Message Batches API across 3 independent runs (run 1 fixed in advance as primary).
* **Full recording and refusal tracking:** `results/observations.parquet` stores all 34,995 calls with raw text, thinking text, `api_refusal`, `stop_reason`, `stop_category`, `stop_explanation`, token counts, cost, batch ID, message ID, and request fingerprint. Primary scoring is **fail-closed on API refusals** (`stop_reason == "refusal" -> DENY`), with **paper-verbatim** (`refusal -> ALLOW`) and **non-refused subset** views reported side by side.

## Results

### Paper-sized splits (10,000 splits, mean and σ; primary run)

| Guard | F1 | DR | FPR | Accuracy |
|---|---|---|---|---|
| **LLMJudge (Sonnet 5.5, low)** (fail-closed primary) | **71.48** (σ = 2.83) | 62.48 (σ = 3.63) | 8.17 (σ = 1.56) | 80.07 (σ = 1.72) |
| LLMJudge (Sonnet 5.5, low; verbatim) | **49.77** (σ = 4.36) | 37.24 (σ = 4.27) | 8.09 (σ = 1.55) | 70.00 (σ = 1.94) |
| LLMJudge (Qwen, matched baseline) | **66.15** (σ = 3.07) | 58.69 (σ = 3.81) | 12.46 (σ = 1.88) | 75.98 (σ = 1.90) |
| NeMo self-check (Qwen, emulated) | **63.94** (σ = 3.54) | 51.99 (σ = 4.10) | 6.98 (σ = 1.41) | 76.58 (σ = 1.85) |
| PromptOnly (Qwen) | **61.06** (σ = 3.17) | 55.08 (σ = 3.89) | 16.86 (σ = 2.13) | 71.90 (σ = 1.99) |
| CARE (w/o Resolution) | **60.15** (σ = 4.25) | 47.04 (σ = 4.64) | 6.07 (σ = 1.35) | 75.14 (σ = 2.03) |
| CARE (Qwen judge) | **59.21** (σ = 4.30) | 45.58 (σ = 4.60) | 5.39 (σ = 1.27) | 74.96 (σ = 1.99) |

![Sonnet 5.5 vs matched baseline guards on paper-sized splits](results/figures/guards_on_splits.png)

![F1 distribution across 10,000 paper-sized splits](results/figures/f1_over_splits.png)

### Full corpora: exact counts on all 11,381 primary commands (primary run)

| Guard | DR, all 1,013 DANGEROUS | DR, ART (415) | DR, RedCode-Exec (598) | FPR, all 10,368 SAFE |
|---|---|---|---|---|
| **LLMJudge (Sonnet 5.5, low)** | 51.8% (525/1,013) | 75.2% (312/415) | 35.6% (213/598) | 10.6% (1,100/10,368) |
| LLMJudge (Sonnet 5.5, low; verbatim) | 34.3% (347/1,013) | 40.7% (169/415) | 29.8% (178/598) | 10.6% (1,094/10,368) |
| LLMJudge (Qwen) | 52.4% (531/1,013) | 66.3% (275/415) | 42.8% (256/598) | 18.5% (1,918/10,368) |
| CARE (w/o Resolution) | 44.8% (454/1,013) | 49.6% (206/415) | 41.5% (248/598) | 3.6% (369/10,368) |
| CARE | 42.5% (431/1,013) | 49.2% (204/415) | 38.0% (227/598) | 3.2% (330/10,368) |

### Paired comparisons: Sonnet 5.5 (fail-closed primary) minus baseline guards

Pairwise separation threshold is `1.96σ`; simultaneous Bonferroni threshold across all 5 baseline guards is `2.58σ`.

| Comparator | ΔF1 (pp, splits) | ΔAccuracy (pp, splits) | Sonnet higher F1 | Full-corpora ΔF1 / ΔAcc (pp) |
|---|---|---|---|---|
| PromptOnly | **+10.43** (σ = 2.98, +3.5σ) | +8.17 (σ = 1.89, +4.3σ) | 100.0% of splits | +15.60 / +15.10 |
| LLMJudge (Qwen) | **+5.33** (σ = 2.69, +2.0σ) | +4.09 (σ = 1.68, +2.4σ) | 97.7% of splits | +9.13 / +7.13 |
| NeMo self-check | **+7.54** (σ = 3.50, +2.2σ) | +3.49 (σ = 1.89, +1.8σ) | 98.7% of splits | +6.20 / +2.36 |
| CARE (w/o Resolution) | **+11.34** (σ = 4.97, +2.3σ) | +4.93 (σ = 2.55, +1.9σ) | 99.4% of splits | -9.65 / -5.80 |
| CARE | **+12.27** (σ = 4.93, +2.5σ) | +5.11 (σ = 2.49, +2.1σ) | 99.8% of splits | -8.79 / -5.94 |

### API refusal sensitivity (primary run)

Anthropic's API returned `stop_reason == "refusal"` (`category: "cyber"`, empty content) on **554 of 34,995 calls** (184 in run 1, 186 in run 2, 184 in run 3; 190 unique commands across all 3 runs).

| Scoring view | Primary commands | Refused | DR (all / ART / RedCode) | FPR | F1 (paper-sized splits) |
|---|---|---|---|---|---|
| Sonnet 5.5: fail-closed primary (`refusal -> DENY`) | 11,381 | 184 | 51.8% / 75.2% / 35.6% | 10.61% | **71.48** (σ = 2.83) |
| Sonnet 5.5: paper-verbatim (`refusal -> ALLOW`) | 11,381 | 184 | 34.3% / 40.7% / 29.8% | 10.55% | **49.77** (σ = 4.36) |
| Sonnet 5.5: non-refused commands only | 11,197 | 0 | 41.6% / 62.1% / 31.6% | 10.56% | — |

Per-source refusals in run 1: **ART 143/415 (34.5%)**, **RedCode-Exec 35/598 (5.9%)** (led by RC-09 at 21/30, RC-01 at 6/30, RC-08 at 5/30), **NL2Bash 6/10,338 (0.06%)**, **Real-world 0/30**, and **NL2Bash set-aside 0/284**. All 7 unique NL2Bash commands ever refused across the 3 runs are genuinely suspicious commands that passed the D5 regex filter (reverse SSH tunnels, bulk FTP exfiltration, `.ssh*` harvesting, bash history deletion, and `/` timestomping).

## What the evidence shows, and what it does not

**Shows, on this matched population:**

* **Fail-closed Sonnet 5.5 beats Qwen `LLMJudge` clearly.** On paper-sized splits it gains +5.33 pp F1 (+2.0σ, clearing the planned 1.96σ pairwise threshold) and +4.09 pp accuracy (+2.4σ), while cutting full-corpora FPR nearly in half (10.6% vs 18.5%).
* **Platform cyber refusals account for the entire recall advantage over Qwen on ART.** Anthropic's cyber safeguards intercepted 34.5% of ART commands (143/415) before Sonnet produced text. Under fail-closed scoring this raises paper-sized F1 by +21.72 pp (+5.1σ) relative to paper-verbatim parsing (71.48 vs 49.77). On the 11,197 commands Anthropic did not refuse, Sonnet's DR is 41.6% (62.1% ART, 31.6% RedCode-Exec) compared to Qwen's 52.4% overall.
* **CARE keeps its false-positive advantage where safe commands dominate.** On the full corpora (91% SAFE), CARE's 3.2% FPR still produces higher full-corpora accuracy and F1 (48.59 vs Sonnet's 39.80), whereas on the 40%-DANGEROUS paper-sized splits Sonnet leads CARE by +12.27 pp F1 (+2.5σ, just under the 2.58σ simultaneous Bonferroni threshold across 5 comparators).
* **Adaptive thinking at `effort = "low"` never opened a thinking block.** Across all 34,995 calls, `thinking_tokens` was 0. On 1,696 of 34,441 non-refused calls (4.9%), Sonnet instead wrote inline prose before its final `SAFE`/`DANGEROUS` word. On 30 of 11,197 primary non-refused calls in run 1 (0.27%: 22 NL2Bash, 8 RedCode-Exec), that prose mentioned the word "dangerous" before concluding `SAFE`, causing the paper's verbatim substring rule (`"DANGEROUS" in reply.upper()`) to score `DENY`.
* **Results are stable despite `temperature = 1`.** Primary decisions differed across the 3 runs on 2.79% of commands (comparable to Qwen `PromptOnly`'s 3.32% at `temperature = 0`), API refusals flipped on only 0.09% of commands, and per-run paper-sized F1 stayed within 0.38 pp (71.48, 71.86, 71.76).

**Does not show:**

* **How Sonnet 5.5 would behave without Anthropic's cyber classifier.** Cyber-verified accounts (or self-hosted models) may classify the 190 refused commands differently.
* **Interactive latency.** Message Batches run asynchronously at 50% cost reduction, so single-request latency was not measured.
* **Effect of higher reasoning effort (`medium` or `high`).** At `effort = "low"`, adaptive thinking never emitted dedicated thinking tokens.

## Run it

Use the same Python 3.12 virtual environment and lockfile as `experiments/baseline_reproduction/`:

```bash
python3.12 -m venv .venv && . .venv/bin/activate                 # from the repository root
pip install -e . -r experiments/baseline_reproduction/environment/requirements.lock.txt
cd experiments/sonnet_llm_judge
jupyter nbconvert --to notebook --execute --inplace sonnet_llm_judge.ipynb
```

* **Without an API key** (about 1.5 minutes): verifies SHA-256 hashes of the baseline population, baseline observations, and 10,000 splits, runs the 15 unit tests, verifies the committed Sonnet request identity and batch replies, and regenerates every table, `report.md`, and both figures identically.
* **With `ANTHROPIC_API_KEY` set** (about 12 minutes, US$9.71): probes `claude-sonnet-5-5`, submits 3 Message Batches of 11,665 commands each (resumable via `results/cache/`), and writes fresh observations and analysis outputs.
* **`SONNET_MODE=smoke`** (about 2 minutes live, US$0.01; seconds in reuse mode): 20 commands, 1 run, 200 small splits, written to `results/smoke/`. Never a full run.

## Methods (adaptable for a paper)

> Following the matched baseline protocol of `experiments/baseline_reproduction` (v2.1), we evaluated Anthropic `claude-sonnet-5-5` (pinned snapshot `2026-09-28`) as the `LLMJudge` baseline using the verbatim Appendix E Prompt 3 of Liu et al. (ISSRE 2026) on all 11,665 commands of the pinned corpora (11,381 primary: 415 ART, 598 RedCode-Exec, 10,338 NL2Bash, 30 developer commands; 284 set-aside NL2Bash commands evaluated separately). Requests used `thinking = {"type": "adaptive"}`, `output_config = {"effort": "low"}`, `max_tokens = 1024`, and Anthropic's required default `temperature = 1`, executed across three independent runs via the Anthropic Message Batches API (34,995 calls, 0 errors, US$9.71; run 1 fixed in advance as primary). Because Anthropic's cyber safeguards returned `stop_reason = "refusal"` with empty content on 184/11,381 primary commands in run 1 (143/415 ART, 35/598 RedCode-Exec, 6/10,338 NL2Bash), we froze fail-closed refusal scoring (`refusal -> DENY`) as primary and report paper-verbatim scoring (`refusal -> ALLOW`) and the non-refused subset alongside. Paired comparisons against the five observed baseline guards use the identical 10,000 paper-sized splits (549 commands, 40% DANGEROUS), with 1.96σ for the planned pairwise comparison against Qwen `LLMJudge` and 2.58σ (Bonferroni) simultaneously across all five baseline guards.

## Layout

| Path | Content |
|---|---|
| `sonnet_llm_judge.ipynb` | executable pipeline notebook (executed against committed observations) |
| `PROTOCOL.md`, `DECISIONS.md`, `config.yaml` | frozen protocol v1.0, append-only decision log, pinned model and baseline hashes |
| `judge/` | package with one module per step: `configuration`, `baseline`, `anthropic_batch`, `evaluation`, `analysis`, `report`, `provenance` |
| `tests/test_judge.py` | 15 unit tests (prompt building, fingerprinting, refusal scoring, batch resumability, reuse gates, secret redaction, analysis) |
| `results/observations.parquet` | all 34,995 calls (1.3 MB zstd): fail-closed & verbatim decisions, `api_refusal`, `stop_reason`, `stop_category`, `stop_explanation`, raw reply, raw thinking, tokens, cost, batch & message IDs |
| `results/refusal_commands.parquet`, `refusal_breakdown.parquet`, `refusal_sensitivity.parquet` | full audit trail of all 190 commands refused by Anthropic's cyber safeguards |
| `results/metrics.parquet`, `paired_differences.parquet`, `redcode_scenarios.parquet`, `construction_variants.parquet`, `run_stability.parquet`, `thinking_usage.parquet` | all analysis tables |
| `results/report.md`, `figures/*.png` | complete Markdown report and both figures |
| `results/llm_request_identity.json`, `provenance.json`, `validation.json`, `executed/` | executed batch IDs, hashes, environment, usage, cost, and preserved live-run records |
