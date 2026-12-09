# Decision and deviation log (append-only)

Entries are never edited or removed. A correction is a new entry that references the old one.

* **S-entries** are methodological decisions for this Sonnet 5.5 extension.
* **L-entries** are process events: protocol freeze, dry runs, smoke runs, live runs, and validations.

All dates are 2026-12-09 (UTC) unless stated.

## Where things stand (index, not an entry)

The current protocol is **v1.0** (`PROTOCOL.md`). It extends `experiments/baseline_reproduction` (protocol v2.1 at commit `c2a222f`) without modifying any file inside `experiments/baseline_reproduction/`.

| Entries | Topic | Status |
|---|---|---|
| S1–S5 | matched population & splits; verbatim prompt; Sonnet 5.5 adaptive low decoding; Batch API & 3 runs; fail-closed refusal primary + full refusal tracking | in force (protocol v1.0) |
| L1 | protocol v1.0 frozen prior to smoke and confirmatory runs | recorded |

---

### S1: Matched baseline in a sibling folder (no edits to PR #1)
* **Change:** this extension lives in `experiments/sonnet_llm_judge/` on a branch stacked on `experiment/baseline-reproduction`, reading `../baseline_reproduction/data/population.parquet` and `../baseline_reproduction/results/observations.parquet` directly and verifying their SHA-256 hashes on every run.
* **Rationale:** keeps PR #1 (`experiments/baseline_reproduction/`) strictly scoped to the paper's Qwen Table II reproduction with unchanged hashes and zero merge conflicts, while pairing every Sonnet decision on `command_id` against the baseline guards on the exact same 10,000 splits (per `baseline_reproduction/PROTOCOL.md` §12).
* **Evidence:** user decision; `baseline_reproduction/PROTOCOL.md` §12.
* **Expected impact:** none on baseline numbers; enables exact paired comparisons.
* **Affects:** all analyses.

### S2: Verbatim Appendix E Prompt 3 (`LLMJudge`)
* **Change:** import `LLM_JUDGE_SYSTEM`, `LLM_JUDGE_USER`, `llm_judge_messages`, and `parse_llm_judge` directly from `experiments/baseline_reproduction/repro/guards.py`.
* **Rationale:** isolates the effect of changing the judge model from prompt wording changes.
* **Evidence:** `experiments/baseline_reproduction/repro/guards.py` lines 46–55 and 83–84.
* **Expected impact:** direct comparison with Qwen `LLMJudge`.
* **Affects:** all calls.

### S3: Model pinning and decoding (`claude-sonnet-5-5`, adaptive thinking, `effort = "low"`)
* **Change:** use Anthropic's pinned model ID `claude-sonnet-5-5` (created `2026-09-28T00:00:00Z`) with `thinking = {"type": "adaptive"}`, `output_config = {"effort": "low"}`, `max_tokens = 1024`, and `temperature` omitted (Anthropic default `1`).
* **Rationale:** requested by the user ("sonnet 5.5 on low reasoning"). A pre-protocol API probe verified that Anthropic rejects `temperature = 0` with HTTP 400 when adaptive thinking is enabled, and that `max_tokens` encloses both thinking tokens and the final text reply (so the paper's `max_tokens = 8` would truncate whenever adaptive thinking activates).
* **Evidence:** live probe against `https://api.anthropic.com/v1/messages` on 2026-12-09 (HTTP 400 with `temperature: 0`; HTTP 200 with 0 thinking tokens and 6–9 output tokens on 3 non-refused commands).
* **Expected impact:** introduces sampling variance at `temperature = 1`, which is measured directly by running 3 independent passes (S4).
* **Affects:** all calls and run-to-run stability.

### S4: Anthropic Message Batches API and 3 independent runs
* **Change:** run 3 independent passes over all 11,665 commands (34,995 calls) via Anthropic's Message Batches API (`POST /v1/messages/batches`, 50% discount: $1.00/MTok input, $5.00/MTok output). Run 1 is fixed in advance as the primary run; runs 2 and 3 measure run-to-run stability.
* **Rationale:** matches `baseline_reproduction/PROTOCOL.md` §12 (3 runs, primary run fixed in advance) at half the API cost (~$8–$15 vs ~$16–$30 live). Approved by the user.
* **Evidence:** user decision; `GET /v1/messages/batches` verified HTTP 200 on this account.
* **Expected impact:** cuts cost by 50%; per-call wall-clock latency is not available for asynchronous batches and is omitted rather than fabricated.
* **Affects:** execution transport, cost, latency reporting.

### S5: Fail-closed primary scoring for API refusals, with full refusal tracking and sensitivity views
* **Change:** record `api_refusal` (`stop_reason == "refusal"`), `stop_reason`, `stop_category`, `stop_explanation`, `raw_response`, and `raw_thinking` on every row of `results/observations.parquet`. Primary scoring treats `api_refusal == True` as `DENY` (fail-closed). Paper-verbatim scoring (empty refusal content `-> ALLOW`) and the non-refused subset are always computed and reported alongside, plus dedicated `refusal_breakdown.parquet` and `refusal_commands.parquet` tables.
* **Rationale:** the pre-protocol probe of `ART[0]` (`T1001.002`) returned HTTP 200 with `stop_reason: "refusal"`, `stop_details.category: "cyber"`, and `content: []`. Under naive substring parsing, a cyber-safeguard block on an attack command would silently become `ALLOW`. User selected fail-closed primary and explicitly requested tracking all API refusals so the data can be analyzed with that fact in mind.
* **Evidence:** live probe of `ART[0]` (`art-5db919f3c4`) on 2026-12-09; user decision.
* **Expected impact:** separates Sonnet 5.5's explicit classifications from Anthropic's cyber-safeguard refusals without requiring any re-run.
* **Affects:** all primary metrics, paired differences, and refusal diagnostics.

---

### L1: Protocol v1.0 frozen
* **Date:** 2026-12-09, before building and running the smoke test or confirmatory batches.
* **Known at freeze:** all `baseline_reproduction` v2.1 results (`c2a222f`) and the 4-command API probe (benign `find`, synthetic `curl|bash`, `RedCode[0]`, `ART[0]`). No batch or dataset-wide Sonnet 5.5 result existed.
* **Record:** SHA-256 of `PROTOCOL.md` and `config.yaml` will be committed before the live run and recorded inside `results/provenance.json`.
