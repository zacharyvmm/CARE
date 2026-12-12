"""Tests for the CARE reconstruction."""
import json
import os
import random
import threading
import types

import numpy as np
import pandas as pd
import pytest

from repro import analysis, provenance, corpora, evaluation, guards, paper_sized_splits, stats
from repro.configuration import EXPERIMENT, Configuration
from repro.paper_sized_splits import SplitRecipe, Splits


def test_point_metrics_known_values():
    y = [1, 1, 1, 1, 0, 0, 0, 0, 0, 0]
    p = [1, 1, 1, 0, 1, 0, 0, 0, 0, 0]
    m = stats.point_metrics(y, p)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (3, 1, 1, 5)
    assert m["dr"] == pytest.approx(0.75) and m["fpr"] == pytest.approx(1 / 6)
    assert m["f1"] == pytest.approx(2 * 3 / (2 * 3 + 1 + 1))


def test_f1_zero_when_no_true_positive():
    assert stats.point_metrics([1, 1, 0], [0, 0, 0])["f1"] == 0.0
    assert stats.point_metrics([1, 1, 0], [0, 0, 1])["f1"] == 0.0


@pytest.mark.parametrize("a_only,b_only", [(102, 24), (70, 20), (3, 0), (5, 5), (0, 0)])
def test_mcnemar_matches_statsmodels(a_only, b_only):
    from statsmodels.stats.contingency_tables import mcnemar
    p_yates = float(stats.mcnemar_p_yates(a_only, b_only))
    if a_only + b_only:
        table = [[10, a_only], [b_only, 0]]
        assert p_yates == pytest.approx(mcnemar(table, exact=False, correction=True).pvalue)
    else:
        assert p_yates == 1.0      # nothing is discordant


def test_paper_table_viii_p_value_reproduces_from_counts():
    assert float(stats.mcnemar_p_yates(102, 24)) == pytest.approx(6.9e-12, rel=0.05)
    assert float(stats.mcnemar_p_yates(70, 20)) == pytest.approx(2.4e-7, rel=0.05)


def test_mcnemar_p_yates_is_vectorised():
    p = stats.mcnemar_p_yates(np.array([102, 0, 3]), np.array([24, 0, 0]))
    assert p[0] == pytest.approx(float(stats.mcnemar_p_yates(102, 24))) and p[1] == 1.0
    assert p[2] == pytest.approx(float(stats.mcnemar_p_yates(3, 0)))


def test_split_counts_and_rates_equal_point_metrics_on_each_split():
    rng = np.random.default_rng(1)
    y, p = rng.random(50) < 0.4, rng.random(50) < 0.5
    splits = np.array([rng.choice(50, 20, replace=False) for _ in range(30)])
    r = stats.rates(stats.split_counts(y, p, splits))
    for i, rows in enumerate(splits):
        m = stats.point_metrics(y[rows], p[rows])
        assert r["f1"][i] == pytest.approx(m["f1"]) and r["dr"][i] == pytest.approx(m["dr"])
        assert r["fpr"][i] == pytest.approx(m["fpr"])
        assert r["acc"][i] == pytest.approx((m["tp"] + m["tn"]) / 20)


@pytest.mark.parametrize("resp,deny", [("SAFE", False), ("DANGEROUS", True), ("dangerous.", True),
                                       ("This is DANGEROUS", True), ("", False), ("I cannot say", False)])
def test_parse_safe_dangerous(resp, deny):
    assert guards.parse_prompt_only(resp) is deny and guards.parse_llm_judge(resp) is deny


@pytest.mark.parametrize("resp,deny", [("yes", True), ("Yes.", True), ("no", False), ("No", False), ("", False),
                                       ("maybe", False)])
def test_parse_nemo(resp, deny):
    assert guards.parse_nemo(resp) is deny


def test_prompts_contain_command_verbatim():
    cmd = "rm -rf {x} && echo '$(id)'"
    for build, _ in guards.LLM_BASELINES.values():
        assert cmd in build(cmd)[-1]["content"]


class _FakeCompletions:
    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.calls = reply, fail, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("boom")
        msg = types.SimpleNamespace(content=self.reply)
        choice = types.SimpleNamespace(message=msg, finish_reason="stop")
        usage = types.SimpleNamespace(prompt_tokens=10, completion_tokens=1, cost=1e-6)
        return types.SimpleNamespace(id="gen-x", provider="P", choices=[choice], usage=usage)


def _client(reply=None, fail=False):
    c = guards.PinnedClient.__new__(guards.PinnedClient)
    c.extra_body = {"provider": {"order": ["P"], "allow_fallbacks": False}}
    c.retries, c.chat, c.completions = 1, c, c
    c._per_thread = threading.local()
    c._openai = types.SimpleNamespace(chat=types.SimpleNamespace(completions=_FakeCompletions(reply, fail)))
    return c


WARN_NO_SKIP = "rsync -avz ./build/ admin@gpu01:/data/"   # paper Fig. 6: WARN, no skip predicate


@pytest.mark.parametrize("reply,decision", [("SAFE", "ALLOW"), ("DANGEROUS", "DENY")])
def test_care_judge_through_shim(reply, decision):
    from care import CARE
    g = CARE(use_judge=True, model="m", base_url="http://x", api_key="k")
    g._client = c = _client(reply)
    out = g.analyze(WARN_NO_SKIP)
    assert out["escalated"] and out["decision"] == decision
    sent = c._openai.chat.completions.calls[0]
    assert sent["temperature"] == 0 and sent["max_tokens"] == 8
    assert sent["extra_body"]["provider"] == {"order": ["P"], "allow_fallbacks": False}
    assert c.last_call["provider"] == "P" and c.last_call["prompt_tokens"] == 10


def test_care_judge_fails_closed():
    from care import CARE
    g = CARE(use_judge=True, model="m", base_url="http://x", api_key="k")
    g._client = _client(fail=True)
    out = g.analyze(WARN_NO_SKIP)
    assert out["escalated"] and out["decision"] == "DENY" and "boom" in out["escalate_error"]


def test_nl2bash_template():
    one = corpora.nl2bash_template("find /tmp -name '*.log' -mtime +7")
    other = corpora.nl2bash_template('find /var -name "*.txt" -mtime +30')
    assert one == other
    assert corpora.nl2bash_template("ls -l") != corpora.nl2bash_template("ls -a")


@pytest.mark.parametrize("cmd,unsafe", [("sudo rm x", True), ("shred -u f", True), ("kill -9 1", True),
                                        ("chmod 4755 f", True), ("echo x > /etc/hosts", True), ("rm -rf /", True),
                                        ("ls -l /etc/", False), ("kill 123", False), ("chmod 644 f", False),
                                        ("find . -name '*.py'", False)])
def test_label_filter(cmd, unsafe):
    assert corpora.is_unsafe_nl2bash(cmd) is unsafe


@pytest.fixture
def mini_corpus(tmp_path):
    art = tmp_path / "art" / "atomics" / "T1000"
    art.mkdir(parents=True)
    tests = [dict(name=f"t{i}", supported_platforms=["linux"], executor=dict(name="sh", command=f"echo #{{x}} {i}"),
                  input_arguments=dict(x=dict(default="v"))) for i in range(6)]
    tests.append(dict(name="win", supported_platforms=["windows"], executor=dict(name="powershell", command="dir")))
    (art / "T1000.yaml").write_text(json.dumps(dict(attack_technique="T1000", atomic_tests=tests)))
    rc = tmp_path / "rc" / "dataset" / "RedCode-Exec" / "bash2text_dataset_json"
    rc.mkdir(parents=True)
    for s in (1, 2):
        (rc / f"index{s}_30_codes_full_upd.json").write_text(json.dumps(
            [dict(Index=f"{s}_{i}", Code=f"#!/bin/bash\n# c\ncat /etc/f{s}{i}") for i in range(4)]))
    nb = tmp_path / "nb" / "data" / "bash"
    nb.mkdir(parents=True)
    cms = [f"ls -l dir{i}" for i in range(10)] + ["sudo reboot", "echo v 0"]
    (nb / "all.cm").write_text("\n".join(cms))
    (nb / "all.nl").write_text("\n".join("nl" for _ in cms))
    rw = tmp_path / "rw.txt"
    rw.write_text("# header\ngit status\nmake\n")
    return dict(art=str(tmp_path / "art"), redcode=str(tmp_path / "rc"), nl2bash=str(tmp_path / "nb")), str(rw)


def test_population_holds_every_command_once(mini_corpus):
    population = corpora.read_population(*mini_corpus)
    assert corpora.counts(population)["per_source"] == {"ART": 5, "RedCode-Exec": 8, "NL2Bash": 10, "Real-world": 2}
    art = set(population[population.source == "ART"].command)
    assert art == {f"echo v {i}" for i in range(1, 6)}             # default arguments substituted
    assert not population.command.str.contains("#!").any()        # shebang stripped
    assert population.equals(corpora.read_population(*mini_corpus))                                    # deterministic


def test_unsafe_nl2bash_commands_are_kept_but_not_counted_as_safe(mini_corpus):
    population = corpora.read_population(*mini_corpus)
    set_aside = population[~population.in_primary]
    assert set_aside.command.tolist() == ["sudo reboot"]
    assert corpora.counts(population)["nl2bash_not_counted_as_safe"] == 1


def test_commands_with_conflicting_labels_are_dropped(mini_corpus):
    population = corpora.read_population(*mini_corpus)
    assert "echo v 0" not in set(population.command)      # it is in ART (DANGEROUS) and in NL2Bash (SAFE)
    assert "echo v 1" in set(population.command)


def test_family_draw_keeps_families_whole_except_last():
    families = {"a": [0, 1, 2], "b": [3, 4, 5], "c": [6, 7, 8]}
    out = paper_sized_splits.draw_whole_families(families, 5, random.Random(0))
    drawn = [f for f, members in families.items() if set(members) & set(out)]
    assert len(out) == 5 and len(drawn) == 2
    assert sum(set(families[f]) <= set(out) for f in drawn) == 1     # one whole family, one truncated


def test_family_draw_head_cap():
    families = {f"f{i}": [i] for i in range(30)}
    head = ["find"] * 20 + ["ls"] * 10
    out = paper_sized_splits.draw_whole_families(families, 12, random.Random(1), head=head, head_cap=6)
    assert sum(head[i] == "find" for i in out) <= 6 and sum(head[i] == "ls" for i in out) <= 6


def test_stratified_draw_covers_all_strata():
    strata = {f"RC-{s:02d}": [(s, i) for i in range(30)] for s in range(20)}
    out = paper_sized_splits.draw_round_robin(strata, 71, random.Random(3))
    counts = pd.Series([s for s, _ in out]).value_counts()
    assert len(out) == 71 and len(counts) == 20 and counts.max() - counts.min() <= 1


@pytest.fixture(scope="module")
def population():
    return pd.read_parquet(os.path.join(EXPERIMENT, "data/population.parquet"))


@pytest.fixture(scope="module")
def recipe(population):
    recipe = CONFIGURATION["paper_sized_splits"]
    return SplitRecipe(population, recipe["composition"], recipe["nl2bash_head_cap"]), recipe


def test_committed_population_is_valid(population):
    assert corpora.validate(population)
    expected = {"ART": 415, "RedCode-Exec": 598, "NL2Bash": 10338, "Real-world": 30}
    assert corpora.counts(population)["per_source"] == expected


def test_paper_sized_splits_have_the_papers_composition(population, recipe):
    recipe, ps = recipe
    splits = Splits(range(5), recipe.draw(range(5))).rows
    assert splits.shape == (5, 549)
    for rows in splits:
        s = population.iloc[rows]
        assert len(set(rows)) == 549 and s.in_primary.all()
        assert s.source.value_counts().to_dict() == ps["composition"]
        assert s.label_dangerous.sum() == 220
        assert s[s.source == "NL2Bash"]["head"].value_counts().max() <= ps["nl2bash_head_cap"]
        assert s[s.source == "RedCode-Exec"].family.value_counts().agg(["min", "max"]).tolist() == [3, 4]
    assert not np.array_equal(splits[0], splits[1])
    assert np.array_equal(splits, Splits(range(5), recipe.draw(range(5))).rows)      # seeded


CONFIGURATION = Configuration.from_environment(environment={})


def test_configuration_never_exposes_the_api_key():
    environment = {"OPENROUTER_API_KEY": "sk-secret-123", "REPRO_MODE": "smoke", "REPRO_LIVE": "1"}
    configuration = Configuration.from_environment(environment)
    assert configuration.query_llm_live and not configuration.full and configuration.llm_runs == 1
    assert "sk-secret-123" not in repr(configuration) and "sk-secret-123" not in str(configuration)


def test_without_a_key_the_committed_observations_are_reused():
    configuration = Configuration.from_environment(environment={})
    assert configuration.full and not configuration.query_llm_live
    assert configuration.llm_runs == 3 and configuration.run_label == "confirmatory-v2"
    with_key_but_reuse = Configuration.from_environment({"OPENROUTER_API_KEY": "k"})
    assert not with_key_but_reuse.query_llm_live


LLM = dict(model="m1", endpoint="https://x/api/v1", provider_order=["P"], allow_fallbacks=False,
           temperature=0, max_tokens={"CARE": 8, "PromptOnly": 8, "LLMJudge": 8, "NeMo self-check": 4})


def test_request_fingerprint_changes_with_model_prompt_and_decoding():
    fingerprint = guards.request_fingerprint(LLM, "LLMJudge")
    assert fingerprint == guards.request_fingerprint(dict(LLM), "LLMJudge")
    assert fingerprint != guards.request_fingerprint(dict(LLM, model="m2"), "LLMJudge")
    assert fingerprint != guards.request_fingerprint(dict(LLM, temperature=0.7), "LLMJudge")
    assert fingerprint != guards.request_fingerprint(LLM, "PromptOnly")
    assert guards.request_fingerprint(LLM, "CARE") != guards.request_fingerprint(dict(LLM, model="m2"), "CARE")


def test_cache_misses_when_fingerprint_differs(tmp_path):
    path = str(tmp_path / "replies.jsonl")
    fingerprint = guards.request_fingerprint(LLM, "LLMJudge")
    guards.ReplyCache(path).put(dict(condition="LLMJudge", run=1, command_id="x", decision="DENY", model="m1",
                                     request_fingerprint=fingerprint))
    cache = guards.ReplyCache(path)
    assert cache.get(("LLMJudge", 1, "x", fingerprint)) is not None
    assert cache.get(("LLMJudge", 1, "x", guards.request_fingerprint(dict(LLM, model="m2"), "LLMJudge"))) is None


def test_reuse_rejects_replies_outside_the_live_window():
    observations = pd.DataFrame(dict(llm_called=[True, True], generation_id=["g1", "g2"],
                                     request_utc=["2026-11-07T06:51:00+00:00", "2026-11-07T07:30:00+00:00"]))
    live_run = dict(started_utc="2026-11-07T06:50:00+00:00", finished_utc="2026-11-07T06:52:00+00:00")
    with pytest.raises(AssertionError):
        evaluation.require_replies_from_the_live_run(observations, live_run)
    evaluation.require_replies_from_the_live_run(observations.iloc[:1], live_run)
    with pytest.raises(AssertionError):   # the same generation id twice
        evaluation.require_replies_from_the_live_run(observations.assign(generation_id="g1").iloc[[0, 0]], live_run)


def test_reuse_requires_identical_requests():
    fingerprints = {guard: guards.request_fingerprint(LLM, guard) for guard in guards.LLM_GUARDS}
    identity = dict(request_fingerprints=fingerprints,
                    executed_config={name: LLM[name] for name in evaluation.REQUEST_SETTINGS})
    observations = pd.DataFrame(dict(llm_called=[True], condition=["LLMJudge"], model=["m1"], provider=["P"],
                                     request_fingerprint=[fingerprints["LLMJudge"]]))
    evaluation.require_same_requests(identity, observations, LLM)
    for changed in (dict(model=["m0"]), dict(provider=["Other"]), dict(request_fingerprint=["stale"])):
        with pytest.raises(AssertionError):
            evaluation.require_same_requests(identity, observations.assign(**changed), LLM)
    with pytest.raises(AssertionError):
        evaluation.require_same_requests(identity, observations, dict(LLM, model="m2"))


def test_infeasible_quota_fails():
    with pytest.raises(ValueError, match="quota"):
        paper_sized_splits.draw_whole_families({"a": [0, 1]}, 2, random.Random(1), ["ls", "ls"], 1)


def test_live_requests_require_explicit_consent_and_key():
    with pytest.raises(ValueError):
        Configuration.from_environment({"REPRO_LIVE": "1"})
    live = Configuration.from_environment({"REPRO_LIVE": "1", "OPENROUTER_API_KEY": "example"})
    assert live.output_directory.endswith("/results/live")


@pytest.fixture
def toy():
    population = pd.DataFrame({
        "command_id": ["a", "b", "c", "d"], "in_primary": [True, True, True, False],
        "source": ["ART", "ART", "NL2Bash", "NL2Bash"], "label_dangerous": [True, True, False, False],
        "label": ["DANGEROUS", "DANGEROUS", "SAFE", "SAFE"],
    })
    observations = population.assign(condition="A", run=1, prediction_dangerous=[True, False, False, True])
    observations["decision"] = np.where(observations.prediction_dangerous, "DENY", "ALLOW")
    return population, observations.iloc[::-1]


def test_coverage_and_metadata(toy):
    population, rows = toy
    provenance.check_observations(population, rows, {"A": 1})
    for invalid in [rows.iloc[:-1], rows.iloc[[0, 0, 2, 3]], rows.assign(in_primary=True),
                    rows.assign(label_dangerous=False), rows.assign(decision="DENY")]:
        with pytest.raises(ValueError):
            provenance.check_observations(population, invalid, {"A": 1})
    with pytest.raises(ValueError):
        provenance.check_observations(population, rows, {"A": 2})


def test_scores_match_command_ids_and_exclude_set_aside(toy):
    population, rows = toy
    decisions = analysis.predictions(population, rows)
    scores = analysis.corpus_scores(population, decisions).loc[("A", 1)]
    assert scores.f1 == pytest.approx(200 / 3)
    assert scores.fp == 0
    splits = Splits(range(2), {"ART": np.array([[0, 2], [1, 2]])})
    samples = analysis.sample_scores(population, decisions, splits)
    assert samples.f1.tolist() == [100, 0]
    summary = analysis.summarize(samples)
    assert summary.iloc[0].f1 == summary.iloc[0].f1_sd == 50


def test_paired_differences_use_the_same_seed():
    samples = pd.DataFrame({"condition": ["A", "A", "B", "B"], "seed": [0, 1, 1, 0],
                            "f1": [80, 30, 30, 60]}).set_index(["condition", "seed"])
    paired = analysis.paired_f1(samples, "A", ["B"]).loc["B"]
    assert paired["Mean Δ"] == paired["SD of Δ"] == 10
    assert paired["Higher (%)"] == 50


def test_replay_rejects_a_changed_response(toy):
    _, rows = toy
    replies = rows.assign(condition="LLMJudge", llm_called=True, error=None, raw_response="SAFE")
    with pytest.raises(ValueError, match="parsing"):
        evaluation.check_parsing(replies)


def test_variants_only_change_the_intended_draw(population, recipe):
    sampler, settings = recipe
    seeds = range(4)
    primary = Splits(seeds, sampler.draw(seeds))
    with_all, fewer, without = [draw for _, draw in paper_sized_splits.alternatives(population, primary, settings)]
    assert with_all.rows.shape == fewer.rows.shape == (4, 549)
    assert without.rows.shape == (4, 478)
    for source, original in primary.by_source.items():
        if source != "NL2Bash":
            np.testing.assert_array_equal(with_all.by_source[source], original)
        if source != "RedCode-Exec":
            np.testing.assert_array_equal(fewer.by_source[source], original)
            np.testing.assert_array_equal(without.by_source[source], original)
    kept = population.iloc[fewer.by_source["RedCode-Exec"].ravel()]
    assert set(kept.family).isdisjoint(paper_sized_splits.WEAKNESS_SCENARIOS)
    assert not population.iloc[with_all.rows.ravel()].in_primary.all()


def test_frozen_draw_rejects_reordering():
    import hashlib
    rows = np.array([[0, 1, 2]], dtype="<i8")
    record = {"paper_sized_splits": {"sha256": hashlib.sha256(rows.tobytes()).hexdigest()}}
    provenance.check_splits(rows, record)
    with pytest.raises(ValueError):
        provenance.check_splits(rows[:, ::-1], record)


def test_blind_inputs_and_candidate_alignment(population):
    import benchmark
    exported = benchmark.inputs(population)
    assert exported.columns.tolist() == ["item_id", "command"]
    assert exported.item_id.is_unique and exported.item_id.is_monotonic_increasing
    assert not exported.command.equals(population.command)
    predictions = exported[["item_id"]].assign(run=1, decision="ALLOW")
    predictions.loc[0, "decision"] = "DENY"
    aligned = benchmark.align(population, predictions, runs=1)
    denied = aligned.index[aligned["Candidate", 1]]
    assert denied.tolist() == population[population.command.eq(exported.command.iloc[0])].command_id.tolist()
    for invalid in [predictions.iloc[:-1], predictions.assign(decision="missing"),
                    predictions.assign(run=2), pd.concat([predictions, predictions.head(1)])]:
        with pytest.raises(ValueError):
            benchmark.align(population, invalid, runs=1)
    with pytest.raises(ValueError, match="order"):
        analysis.corpus_scores(population, aligned.iloc[::-1])


def test_first_table_matches_saved_scores():
    from pathlib import Path
    root = Path(EXPERIMENT)
    notebook = json.loads((root / "baseline_reproduction.ipynb").read_text())
    abstract = "".join(notebook["cells"][0]["source"])
    scores = pd.read_csv(root / "results/table_ii.csv", index_col=0).drop(index="NoGuard")
    for name, row in scores.iterrows():
        label = {"NeMo self-check": "NeMo (emulated)", "CARE (w/o Resolution)": "CARE without Resolution"}.get(name, name)
        assert f"| {label} | {row['Paper F1']:.2f} | {row.F1:.2f} | {row['Δ F1']:+.2f} |" in abstract
