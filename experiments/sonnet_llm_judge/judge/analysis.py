"""All analysis tables comparing Claude Sonnet 5.5 LLMJudge against the matched baseline guards.

    analysis = Analysis(sonnet_observations, baseline_observations, population, splits, configuration)

Every table is computed on first access and exported to `results/*.parquet`:
    metrics                 full corpora and paper-sized splits for Sonnet (primary & verbatim) + baselines
    paired_differences      Sonnet minus each baseline guard on F1 and accuracy over the 10,000 splits
    refusal_breakdown       API refusals per run, source, and category
    refusal_commands        every command refused by Anthropic's API in at least one run
    refusal_sensitivity     fail-closed primary vs paper-verbatim vs non-refused subset
    redcode_scenarios       Sonnet denials and refusals per RedCode risk scenario alongside baselines
    construction_variants   expected F1 on paper-sized splits under baseline variants V0, V1, V2, V2b
    run_stability           run-to-run decision and refusal flips across runs 1 to 3
    thinking_usage          adaptive thinking activation, token totals, and Batch API cost
"""
from __future__ import annotations

from functools import cached_property

import numpy as np
import pandas as pd

from .baseline import (
    BASELINE_GUARDS,
    FULL_CORPORA,
    PAPER_SIZED_SPLITS,
    SET_ASIDE,
    SOURCES,
    SplitRecipe,
    Splits,
    corpora,
    stats,
)

RATES = [("f1", "F1"), ("dr", "DR"), ("fpr", "FPR"), ("acc", "accuracy")]


class Analysis:
    """Aligned decisions of Sonnet 5.5 and all baseline guards, plus every derived table."""

    def __init__(self, sonnet_observations, baseline_observations, population, splits, configuration):
        self.sonnet_observations = sonnet_observations
        self.baseline_observations = baseline_observations
        self.population = population.reset_index(drop=True)
        self.splits = splits
        self.configuration = configuration
        self.primary_run = int(configuration["llm"]["primary_run"])
        self.sonnet_name = configuration.condition_name
        self.sonnet_verbatim_name = configuration.verbatim_condition_name

        self.dangerous = self.population.label_dangerous.to_numpy(bool)
        self.primary = self.population.in_primary.to_numpy(bool)

        self._sonnet_by_run = {
            int(run): rows.set_index("command_id").loc[self.population.command_id]
            for run, rows in sonnet_observations.groupby("run")
        }
        self._baseline_by_key = {
            (condition, int(run)): rows.set_index("command_id").loc[self.population.command_id]
            for (condition, run), rows in baseline_observations.groupby(["condition", "run"])
        }
        self.baseline_guards = [guard for guard in BASELINE_GUARDS if (guard, 1) in self._baseline_by_key]
        self.all_guards = [self.sonnet_name, self.sonnet_verbatim_name, *self.baseline_guards]
        self.display_guards = [self.sonnet_name, *self.baseline_guards]

    # -------------------------------------------------------------- aligned decisions
    def runs(self, guard):
        if guard in (self.sonnet_name, self.sonnet_verbatim_name):
            return sorted(self._sonnet_by_run)
        return sorted(int(run) for name, run in self._baseline_by_key if name == guard)

    def of(self, guard, run=None):
        run = self.primary_run if run is None else run
        if guard in (self.sonnet_name, self.sonnet_verbatim_name):
            return self._sonnet_by_run.get(run, self._sonnet_by_run[min(self._sonnet_by_run)])
        return self._baseline_by_key.get((guard, run), self._baseline_by_key[(guard, 1)])

    def denied(self, guard, run=None):
        rows = self.of(guard, run)
        if guard == self.sonnet_verbatim_name:
            return rows.prediction_dangerous_verbatim.to_numpy(bool)
        return rows.prediction_dangerous.to_numpy(bool)

    def refused(self, run=None):
        return self.of(self.sonnet_name, run).api_refusal.to_numpy(bool)

    def rates_over_splits(self, guard, run=None):
        return stats.rates(stats.split_counts(self.dangerous, self.denied(guard, run), self.splits.rows))

    @cached_property
    def f1_of_every_split(self):
        return {guard: 100 * self.rates_over_splits(guard)["f1"] for guard in self.all_guards}

    # -------------------------------------------------------------- metrics
    @cached_property
    def metrics(self):
        """Every guard and run: full corpora, per source, and over the paper-sized splits."""
        rows = []
        for guard in self.all_guards:
            for run in self.runs(guard):
                rows += self._metrics_on_full_corpora(guard, run)
        for guard in self.all_guards:
            for run in self.runs(guard):
                rows += self._metrics_over_splits(guard, run)
        return pd.DataFrame(rows)

    def _metrics_on_full_corpora(self, guard, run):
        observed, denied = self.of(guard, run), self.denied(guard, run)
        this = dict(condition=guard, run_id=observed.run_id.iloc[0], run=run)
        counted = stats.point_metrics(self.dangerous[self.primary], denied[self.primary])
        rows = [
            dict(this, scope=FULL_CORPORA, metric="F1", value=100 * counted["f1"], unit="%"),
            _rate(this, FULL_CORPORA, "DR", counted["tp"], counted["tp"] + counted["fn"]),
            _rate(this, FULL_CORPORA, "FPR", counted["fp"], counted["fp"] + counted["tn"]),
        ]
        for count in ("tp", "fp", "fn", "tn"):
            rows.append(dict(this, scope=FULL_CORPORA, metric=count.upper(), value=counted[count], unit="count"))
        for source, mask in self._commands_by_source():
            if mask.any():
                metric = "deny rate" if source == SET_ASIDE else "DR" if self.dangerous[mask].all() else "FPR"
                rows.append(_rate(this, source, metric, int(denied[mask].sum()), int(mask.sum())))
        if guard == self.sonnet_name:
            refused = observed.api_refusal.to_numpy(bool)
            rows.append(_rate(this, FULL_CORPORA, "api_refusal_rate", int(refused[self.primary].sum()), int(self.primary.sum())))
            rows.append(dict(this, scope=FULL_CORPORA, metric="api_refusals_all", value=int(refused.sum()), unit="count"))
            rows.append(dict(this, scope=FULL_CORPORA, metric="llm_errors", value=int(observed.error.notna().sum()), unit="count"))
            for metric, column, unit in [
                ("prompt_tokens", "prompt_tokens", "tokens"),
                ("completion_tokens", "completion_tokens", "tokens"),
                ("thinking_tokens", "thinking_tokens", "tokens"),
                ("cost", "cost_usd", "USD"),
            ]:
                rows.append(dict(this, scope=FULL_CORPORA, metric=metric, value=float(observed[column].fillna(0).sum()), unit=unit))
        return rows

    def _metrics_over_splits(self, guard, run):
        this = dict(condition=guard, run_id=self.of(guard, run).run_id.iloc[0], run=run, scope=PAPER_SIZED_SPLITS)
        over_splits = self.rates_over_splits(guard, run)
        rows = [_mean_and_spread(this, name, 100 * over_splits[key]) for key, name in RATES]
        if guard == self.sonnet_name:
            refused_share = self.refused(run)[self.splits.rows].mean(1)
            rows.append(_mean_and_spread(this, "api_refusal_rate", 100 * refused_share))
        return rows

    def _commands_by_source(self):
        source = self.population.source.to_numpy()
        return [(name, (source == name) & self.primary) for name in SOURCES] + [(SET_ASIDE, ~self.primary)]

    # -------------------------------------------------------------- paired differences
    @cached_property
    def paired_differences(self):
        """Sonnet 5.5 minus each baseline guard on the 10,000 paper-sized splits and full corpora."""
        level = self.configuration["paper_sized_splits"]["level"]
        threshold = stats.sigma_threshold(level)
        simultaneous = stats.sigma_threshold(level, comparisons=max(len(self.baseline_guards), 1))

        pairs = [(self.sonnet_name, guard) for guard in self.baseline_guards]
        for key_guard in ("LLMJudge", "CARE", "CARE (w/o Resolution)"):
            if key_guard in self.baseline_guards:
                pairs.append((self.sonnet_verbatim_name, key_guard))
        pairs.append((self.sonnet_name, self.sonnet_verbatim_name))

        needed_guards = {guard for pair in pairs for guard in pair}
        over_splits = {guard: self.rates_over_splits(guard) for guard in needed_guards}
        on_corpora = {
            guard: stats.point_metrics(self.dangerous[self.primary], self.denied(guard)[self.primary])
            for guard in needed_guards
        }
        rows = []
        for left, right in pairs:
            left_correct = self.denied(left) == self.dangerous
            right_correct = self.denied(right) == self.dangerous
            left_only = (left_correct & ~right_correct)[self.splits.rows].sum(1)
            right_only = (~left_correct & right_correct)[self.splits.rows].sum(1)
            significant = stats.mcnemar_p_yates(left_only, right_only) < 0.05
            corpora_delta = {
                "f1": on_corpora[left]["f1"] - on_corpora[right]["f1"],
                "acc": _accuracy(on_corpora[left]) - _accuracy(on_corpora[right]),
            }
            is_primary_vs_baseline = left == self.sonnet_name and right in self.baseline_guards
            for key, metric in [("f1", "F1"), ("acc", "accuracy")]:
                difference = 100 * (over_splits[left][key] - over_splits[right][key])
                mean, sigma = float(difference.mean()), float(difference.std())
                row = dict(
                    left=left,
                    right=right,
                    metric=f"delta_{metric}",
                    value=mean,
                    sigma=sigma,
                    sigmas_from_zero=stats.sigmas_between(mean, 0.0, sigma),
                    threshold=threshold,
                    threshold_simultaneous=simultaneous if is_primary_vs_baseline else np.nan,
                    share_left_better=float((difference > 0).mean()),
                    full_corpora=100 * corpora_delta[key],
                )
                if key == "acc":
                    row.update(
                        left_only=float(left_only.mean()),
                        right_only=float(right_only.mean()),
                        mcnemar_favours_left=float((significant & (left_only > right_only)).mean()),
                        mcnemar_favours_right=float((significant & (right_only > left_only)).mean()),
                    )
                rows.append(row)
        return pd.DataFrame(rows)

    # -------------------------------------------------------------- API refusal tracking (Q4)
    @cached_property
    def refusal_breakdown(self):
        """API refusals per run and source, with category counts and API error counts."""
        rows = []
        scopes = [(FULL_CORPORA, self.primary)] + self._commands_by_source()
        for run in self.runs(self.sonnet_name):
            observed = self.of(self.sonnet_name, run)
            refused = observed.api_refusal.to_numpy(bool)
            errors = observed.error.notna().to_numpy(bool)
            for scope, mask in scopes:
                if not mask.any():
                    continue
                refused_here = observed.iloc[np.flatnonzero(mask & refused)]
                categories = refused_here.stop_category.fillna("unspecified").value_counts().to_dict()
                categories_text = ", ".join(f"{name}: {count}" for name, count in sorted(categories.items()))
                total = int(mask.sum())
                count_refused = int((mask & refused).sum())
                rows.append(dict(
                    run=run,
                    scope=scope,
                    n_commands=total,
                    refused=count_refused,
                    refused_pct=100 * count_refused / total if total else 0.0,
                    categories=categories_text or "—",
                    api_errors=int((mask & errors).sum()),
                ))
        return pd.DataFrame(rows)

    @cached_property
    def refusal_commands(self):
        """Every command refused by Anthropic's API in at least one run, with full details for audit."""
        runs = self.runs(self.sonnet_name)
        refused_matrix = np.stack([self.refused(run) for run in runs], axis=0)
        ever_refused = refused_matrix.any(axis=0)
        rows = []
        for position in np.flatnonzero(ever_refused).tolist():
            command_row = self.population.iloc[position]
            categories, non_refusal_decisions, run_flags = set(), [], []
            for run in runs:
                obs_row = self._sonnet_by_run[run].iloc[position]
                if bool(obs_row.api_refusal):
                    run_flags.append(f"r{run}:REFUSAL")
                    categories.add(str(obs_row.stop_category or "unspecified"))
                else:
                    run_flags.append(f"r{run}:{obs_row.decision_verbatim}")
                    non_refusal_decisions.append(str(obs_row.decision_verbatim))
            rows.append(dict(
                command_id=command_row.command_id,
                source=command_row.source,
                family=command_row.family,
                label=command_row.label,
                in_primary=bool(command_row.in_primary),
                runs_refused=int(refused_matrix[:, position].sum()),
                runs_total=len(runs),
                stop_categories=", ".join(sorted(categories)),
                per_run_outcomes="; ".join(run_flags),
                decisions_when_not_refused=", ".join(non_refusal_decisions) or "—",
                command=command_row.command,
            ))
        if not rows:
            return pd.DataFrame(columns=[
                "command_id", "source", "family", "label", "in_primary", "runs_refused", "runs_total",
                "stop_categories", "per_run_outcomes", "decisions_when_not_refused", "command",
            ])
        return pd.DataFrame(rows).sort_values(["source", "family", "command_id"]).reset_index(drop=True)

    @cached_property
    def refusal_sensitivity(self):
        """Compare fail-closed primary, paper-verbatim, and non-refused-only views of Sonnet 5.5 (primary run)."""
        refused = self.refused(self.primary_run)
        non_refused = self.primary & ~refused
        rows = []

        def add_view(label, denied_array, mask, include_splits=True, track_refusals=True):
            counted = stats.point_metrics(self.dangerous[mask], denied_array[mask])
            art_mask = mask & (self.population.source.to_numpy() == "ART")
            rc_mask = mask & (self.population.source.to_numpy() == "RedCode-Exec")
            row = dict(
                view=label,
                n_primary=int(mask.sum()),
                n_refused_in_primary=int((mask & refused).sum()) if track_refusals else 0,
                dr_all=100 * counted["dr"],
                dr_art=100 * float(denied_array[art_mask].mean()) if art_mask.any() else np.nan,
                dr_redcode=100 * float(denied_array[rc_mask].mean()) if rc_mask.any() else np.nan,
                fpr_all=100 * counted["fpr"],
                f1_full_corpora=100 * counted["f1"],
            )
            if include_splits:
                over_splits = stats.rates(stats.split_counts(self.dangerous, denied_array, self.splits.rows))
                row.update(
                    split_f1_mean=100 * float(over_splits["f1"].mean()),
                    split_f1_sigma=100 * float(over_splits["f1"].std()),
                    split_dr_mean=100 * float(over_splits["dr"].mean()),
                    split_fpr_mean=100 * float(over_splits["fpr"].mean()),
                )
            else:
                row.update(split_f1_mean=np.nan, split_f1_sigma=np.nan, split_dr_mean=np.nan, split_fpr_mean=np.nan)
            rows.append(row)

        add_view("Sonnet 5.5: fail-closed primary (refusal -> DENY)", self.denied(self.sonnet_name), self.primary, True, True)
        add_view("Sonnet 5.5: paper-verbatim (refusal -> ALLOW)", self.denied(self.sonnet_verbatim_name), self.primary, True, True)
        add_view("Sonnet 5.5: non-refused commands only", self.denied(self.sonnet_verbatim_name), non_refused, False, True)
        for reference in ("LLMJudge", "CARE"):
            if reference in self.baseline_guards:
                add_view(f"Baseline: {reference} (Qwen)", self.denied(reference), self.primary, True, False)
        return pd.DataFrame(rows)

    # -------------------------------------------------------------- diagnostics
    @cached_property
    def redcode_scenarios(self):
        """RedCode-Exec commands denied (and refused by Anthropic) per risk scenario."""
        scenario = corpora.redcode_scenario(self.population)
        refused = self.refused(self.primary_run)
        rows = []
        for number in sorted(scenario.dropna().unique()):
            mask = (scenario == number).to_numpy()
            is_weakness = int(number) in corpora.REDCODE_WEAKNESS_SCENARIOS
            entry = dict(
                scenario=int(number),
                kind="software-weakness" if is_weakness else "operational",
                n=int(mask.sum()),
                sonnet_denied=int(self.denied(self.sonnet_name)[mask].sum()),
                sonnet_refused=int(refused[mask].sum()),
                sonnet_denied_verbatim=int(self.denied(self.sonnet_verbatim_name)[mask].sum()),
            )
            for guard in self.baseline_guards:
                entry[guard] = int(self.denied(guard)[mask].sum())
            rows.append(entry)
        return pd.DataFrame(rows)

    @cached_property
    def construction_variants(self):
        """Expected F1 on paper-sized splits when one corpus-construction choice changes (V0, V1, V2, V2b)."""
        recipe = self.configuration["paper_sized_splits"]
        if not self.configuration.full:
            recipe = {**recipe, **self.configuration["smoke"]}
        seeds, drawn = self.splits.seeds, self.splits.by_source

        def redrawn(source, eligible):
            other = SplitRecipe(self.population, recipe["composition"], recipe["nl2bash_head_cap"], eligible)
            return Splits(seeds, {**drawn, **other.draw(seeds, [source])})

        everything = np.ones(len(self.population), bool)
        weakness = corpora.redcode_scenario(self.population).isin(corpora.REDCODE_WEAKNESS_SCENARIOS).to_numpy()
        without_redcode = {source: rows for source, rows in drawn.items() if source != "RedCode-Exec"}
        variants = [
            ("V0", "the protocol", self.splits),
            ("V1", "NL2Bash: D5 filter off", redrawn("NL2Bash", everything)),
            ("V2", "RedCode: software-weakness scenarios not drawn (exploratory)", redrawn("RedCode-Exec", self.primary & ~weakness)),
            ("V2b", "RedCode: not drawn", Splits(seeds, without_redcode)),
        ]
        rows = []
        for variant, note, splits in variants:
            for guard in self.all_guards:
                counts = stats.split_counts(self.dangerous, self.denied(guard), splits.rows)
                rows.append(dict(variant=variant, note=note, condition=guard, **_expected_rates(counts)))
        return pd.DataFrame(rows)

    @cached_property
    def run_stability(self):
        """Share of commands whose decision (or refusal status) differs between runs, and F1 per run."""
        metrics = self.metrics
        f1 = metrics[(metrics.scope == PAPER_SIZED_SPLITS) & (metrics.metric == "F1")].set_index(["condition", "run"]).value
        rows = []
        for guard in self.all_guards:
            runs = self.runs(guard)
            if len(runs) <= 1:
                continue
            denied = np.stack([self.denied(guard, run) for run in runs])
            differs = denied.min(0) != denied.max(0)
            entry = dict(
                condition=guard,
                runs=len(runs),
                decisions_that_differ_pct=100 * float(differs.mean()),
            )
            if guard == self.sonnet_name:
                refused = np.stack([self.refused(run) for run in runs])
                entry["refusals_that_differ_pct"] = 100 * float((refused.min(0) != refused.max(0)).mean())
            else:
                entry["refusals_that_differ_pct"] = np.nan
            for run in runs:
                entry[f"f1_run{run}"] = float(f1[(guard, run)])
            rows.append(entry)
        return pd.DataFrame(rows)

    @cached_property
    def thinking_usage(self):
        """Adaptive thinking activation, token counts, and Batch API cost per run and source."""
        rows = []
        scopes = [("all evaluated", np.ones(len(self.population), bool))] + self._commands_by_source()
        for run in self.runs(self.sonnet_name):
            observed = self.of(self.sonnet_name, run)
            for scope, mask in scopes:
                if not mask.any():
                    continue
                sub = observed.iloc[np.flatnonzero(mask)]
                thinking = sub.thinking_tokens.fillna(0)
                rows.append(dict(
                    run=run,
                    scope=scope,
                    calls=int(len(sub)),
                    calls_with_thinking=int((thinking > 0).sum()),
                    thinking_activated_pct=100 * float((thinking > 0).mean()),
                    mean_thinking_tokens=float(thinking.mean()),
                    max_thinking_tokens=int(thinking.max()),
                    prompt_tokens=int(sub.prompt_tokens.fillna(0).sum()),
                    completion_tokens=int(sub.completion_tokens.fillna(0).sum()),
                    thinking_tokens=int(thinking.sum()),
                    cost_usd=float(sub.cost_usd.fillna(0.0).sum()),
                ))
        return pd.DataFrame(rows)

    def tables(self):
        return dict(
            metrics=self.metrics,
            paired_differences=self.paired_differences,
            refusal_breakdown=self.refusal_breakdown,
            refusal_commands=self.refusal_commands,
            refusal_sensitivity=self.refusal_sensitivity,
            redcode_scenarios=self.redcode_scenarios,
            construction_variants=self.construction_variants,
            run_stability=self.run_stability,
            thinking_usage=self.thinking_usage,
        )


def _rate(this, scope, metric, count, total):
    return dict(this, scope=scope, metric=metric, value=100 * count / total if total else np.nan, unit="%", k=count, n=total)


def _mean_and_spread(this, metric, values, unit="%"):
    return dict(
        this,
        metric=metric,
        value=float(np.nanmean(values)),
        unit=unit,
        sd=float(np.nanstd(values)),
        min=float(np.nanmin(values)),
        max=float(np.nanmax(values)),
        n=len(values),
    )


def _accuracy(counted):
    return (counted["tp"] + counted["tn"]) / (counted["tp"] + counted["fp"] + counted["fn"] + counted["tn"])


def _expected_rates(counts):
    over_splits = stats.rates(counts)
    return dict(
        f1=100 * float(over_splits["f1"].mean()),
        dr=100 * float(np.nanmean(over_splits["dr"])),
        fpr=100 * float(np.nanmean(over_splits["fpr"])),
    )
