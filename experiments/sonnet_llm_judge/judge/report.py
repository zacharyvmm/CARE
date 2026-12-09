"""Formatted tables, figures, and `results/report.md` for the Sonnet 5.5 LLMJudge experiment."""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from .baseline import FULL_CORPORA, PAPER_SIZED_SPLITS, SET_ASIDE, stats

SURFACE, INK, MUTED_INK, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BASELINE_COLOUR, SONNET_COLOUR, VERBATIM_COLOUR = "#2a78d6", "#d95f02", "#7570b3"


def show(thing, float_format=".2f"):
    """Display a table (as Markdown), a figure (.png path), or a line of text in the notebook."""
    from IPython.display import display

    if isinstance(thing, pd.DataFrame):
        display({"text/markdown": markdown_table(thing, float_format) if len(thing) else "*(no rows)*"}, raw=True)
    elif str(thing).endswith(".png"):
        display({"image/png": open(thing, "rb").read()}, raw=True)
    else:
        display({"text/markdown": str(thing)}, raw=True)


def markdown_table(table, float_format=".2f"):
    def cell(value):
        if isinstance(value, (float, np.floating)):
            return "—" if np.isnan(value) else format(value, float_format)
        return "—" if value is None else str(value).replace("|", "\\|")

    lines = ["| " + " | ".join(table.columns) + " |", "|" + "---|" * len(table.columns)]
    for row in table.itertuples(index=False):
        lines.append("| " + " | ".join(cell(value) for value in row) + " |")
    return "\n".join(lines)


class Report:
    """Compact views for the notebook and the full Markdown report."""

    def __init__(self, analysis):
        self.analysis = analysis
        self.figures_directory = os.path.join(analysis.configuration.output_directory, "figures")

    # -------------------------------------------------------------- main tables
    def paper_sized_splits(self):
        """Mean (σ) on the 10,000 paper-sized splits for Sonnet (primary & verbatim) and baseline guards."""
        metrics = self.analysis.metrics
        shown = metrics[
            (metrics.scope == PAPER_SIZED_SPLITS)
            & (metrics.run == self.analysis.primary_run)
            & metrics.metric.isin(["F1", "DR", "FPR", "accuracy"])
        ]
        cells = [f"**{row.value:.2f}** (σ = {row.sd:.2f})" if row.metric == "F1" else f"{row.value:.2f} (σ = {row.sd:.2f})"
                 for row in shown.itertuples()]
        wide = shown.assign(cell=cells).pivot(index="condition", columns="metric", values="cell")
        ordered = [guard for guard in self.analysis.all_guards if guard in wide.index]
        return wide.loc[ordered, ["F1", "DR", "FPR", "accuracy"]].reset_index().rename(columns={"condition": "guard"})

    def full_corpora(self):
        """Exact rates on the full corpora (primary run): DR per attack corpus, FPR per safe corpus."""
        metrics = self.analysis.metrics
        shown = metrics[
            (metrics.scope != PAPER_SIZED_SPLITS)
            & (metrics.run == self.analysis.primary_run)
            & metrics.metric.isin(["DR", "FPR", "deny rate", "F1"])
        ]
        cells = [
            f"{row.value:.2f}" if row.metric == "F1" else f"{row.value:.1f} ({int(row.k):,}/{int(row.n):,})"
            for row in shown.itertuples()
        ]
        wide = shown.assign(cell=cells, column=shown.metric + ": " + shown.scope)
        wide = wide.pivot(index="condition", columns="column", values="cell")
        names = {
            f"DR: {FULL_CORPORA}": "DR, all DANGEROUS",
            "DR: ART": "DR, ART",
            "DR: RedCode-Exec": "DR, RedCode-Exec",
            f"FPR: {FULL_CORPORA}": "FPR, all SAFE",
            "FPR: NL2Bash": "FPR, NL2Bash",
            "FPR: Real-world": "FPR, Real-world",
            f"F1: {FULL_CORPORA}": "F1",
            f"deny rate: {SET_ASIDE}": "denied, NL2Bash set aside (D5)",
        }
        present = [column for column in names if column in wide]
        ordered = [guard for guard in self.analysis.all_guards if guard in wide.index]
        return wide.loc[ordered, present].rename(columns=names).reset_index().rename(columns={"condition": "guard"})

    def head_to_head(self):
        """Sonnet 5.5 (fail-closed primary) minus each baseline guard on F1 and accuracy."""
        differences = self.analysis.paired_differences
        primary = differences[
            (differences.left == self.analysis.sonnet_name) & differences.right.isin(self.analysis.baseline_guards)
        ]
        f1 = primary[primary.metric == "delta_F1"].set_index("right")
        accuracy = primary[primary.metric == "delta_accuracy"].set_index("right")
        rows = []
        for right in self.analysis.baseline_guards:
            if right not in f1.index:
                continue
            by_f1, by_acc = f1.loc[right], accuracy.loc[right]
            rows.append({
                "comparator": right,
                "ΔF1 (pp, splits)": f"{by_f1.value:+.2f} (σ = {by_f1.sigma:.2f}, {stats.in_sigmas(by_f1.sigmas_from_zero)})",
                "Δaccuracy (pp, splits)": f"{by_acc.value:+.2f} (σ = {by_acc.sigma:.2f}, {stats.in_sigmas(by_acc.sigmas_from_zero)})",
                "Sonnet better F1": f"{100 * by_f1.share_left_better:.1f}% of splits",
                "McNemar p < 0.05 (Sonnet / base)": f"{100 * by_acc.mcnemar_favours_left:.0f}% / {100 * by_acc.mcnemar_favours_right:.0f}%",
            })
        return pd.DataFrame(rows)

    def paired_differences_full(self):
        differences = self.analysis.paired_differences
        return pd.DataFrame({
            "pair": differences.left + " − " + differences.right,
            "metric": differences.metric.str.replace("delta_", ""),
            "mean difference (pp)": [f"{row.value:+.2f} (σ = {row.sigma:.2f})" for row in differences.itertuples()],
            "distance from 0": differences.sigmas_from_zero.map(stats.in_sigmas),
            "left better": differences.share_left_better.map(lambda s: f"{100 * s:.1f}% of splits"),
            "full corpora (pp)": [f"{value:+.2f}" for value in differences.full_corpora],
        })

    # -------------------------------------------------------------- refusal views
    def refusal_summary(self, primary_run_only=True):
        breakdown = self.analysis.refusal_breakdown
        if primary_run_only:
            breakdown = breakdown[breakdown.run == self.analysis.primary_run]
        return breakdown.rename(columns={
            "n_commands": "commands",
            "refused_pct": "refused %",
            "api_errors": "API errors",
        })

    def refusal_sensitivity(self):
        table = self.analysis.refusal_sensitivity
        return pd.DataFrame({
            "scoring view": table.view,
            "commands": table.n_primary.map(lambda value: f"{int(value):,}"),
            "refused": table.n_refused_in_primary.map(lambda value: f"{int(value):,}"),
            "DR (all / ART / RedCode)": [
                f"{row.dr_all:.1f}% / {row.dr_art:.1f}% / {row.dr_redcode:.1f}%"
                for row in table.itertuples()
            ],
            "FPR": table.fpr_all.map(lambda value: f"{value:.2f}%"),
            "F1 (paper-sized splits)": [
                "—" if pd.isna(row.split_f1_mean) else f"**{row.split_f1_mean:.2f}** (σ = {row.split_f1_sigma:.2f})"
                for row in table.itertuples()
            ],
        })

    def refusal_families(self, limit=10):
        """Top command families triggering Anthropic API refusals (full per-command table is in Parquet)."""
        commands = self.analysis.refusal_commands
        if commands.empty:
            return pd.DataFrame(columns=["source", "family", "commands refused", "categories"])
        grouped = (
            commands.groupby(["source", "family"], sort=False)
            .agg(commands_refused=("command_id", "size"), categories=("stop_categories", lambda s: ", ".join(sorted(set(s)))))
            .sort_values("commands_refused", ascending=False)
            .reset_index()
            .head(limit)
        )
        return grouped.rename(columns={"commands_refused": "commands refused"})

    # -------------------------------------------------------------- diagnostics
    def redcode_by_kind(self):
        scenarios = self.analysis.redcode_scenarios
        guard_cols = ["sonnet_denied", "sonnet_refused", "sonnet_denied_verbatim", *self.analysis.baseline_guards]
        present = [column for column in guard_cols if column in scenarios.columns]
        by_kind = scenarios.groupby("kind", sort=False)[["n", *present]].sum()
        by_kind.insert(0, "scenarios", scenarios.groupby("kind", sort=False).size())
        return by_kind.reset_index().rename(columns={
            "n": "commands",
            "sonnet_denied": "Sonnet denied",
            "sonnet_refused": "Sonnet refused",
            "sonnet_denied_verbatim": "Sonnet (verbatim)",
        })

    def construction_variants(self):
        variants = self.analysis.construction_variants
        wide = variants.pivot(index=["variant", "note"], columns="condition", values="f1")
        ordered = [guard for guard in self.analysis.all_guards if guard in wide.columns]
        return wide[ordered].reset_index()

    def run_stability(self):
        stability = self.analysis.run_stability
        names = {
            "condition": "guard",
            "decisions_that_differ_pct": "decisions differing across runs (%)",
            "refusals_that_differ_pct": "refusals differing across runs (%)",
        }
        names.update({
            column: column.replace("f1_run", "F1, run ")
            for column in stability.columns
            if column.startswith("f1_run")
        })
        return stability.rename(columns=names)

    def thinking_and_cost(self):
        usage = self.analysis.thinking_usage
        totals = usage[usage.scope == "all evaluated"].copy()
        return totals[[
            "run", "calls", "calls_with_thinking", "thinking_activated_pct",
            "mean_thinking_tokens", "max_thinking_tokens", "prompt_tokens", "completion_tokens", "cost_usd",
        ]].rename(columns={
            "calls_with_thinking": "calls w/ thinking",
            "thinking_activated_pct": "thinking %",
            "mean_thinking_tokens": "mean think tok",
            "max_thinking_tokens": "max think tok",
            "prompt_tokens": "input tok",
            "completion_tokens": "output tok",
            "cost_usd": "cost (USD)",
        })

    def usage_summary_line(self):
        usage = self.analysis.thinking_usage
        totals = usage[usage.scope == "all evaluated"]
        if totals.empty:
            return ""
        total_refusals = int(self.analysis.sonnet_observations.api_refusal.sum())
        return (
            f"Anthropic Batch API usage across {len(totals)} run(s): "
            f"{int(totals.calls.sum()):,} calls, {total_refusals:,} API refusals, "
            f"{int(totals.calls_with_thinking.sum()):,} calls activated thinking "
            f"({int(totals.thinking_tokens.sum()):,} thinking tokens), "
            f"{int(totals.prompt_tokens.sum()):,} input + {int(totals.completion_tokens.sum()):,} output tokens, "
            f"estimated cost US${float(totals.cost_usd.sum()):.2f} at Batch rates ($1/MTok in, $5/MTok out)."
        )

    # -------------------------------------------------------------- figures
    def guards_on_splits_figure(self):
        """F1, DR, FPR (mean ± 1.96σ over paper-sized splits) for Sonnet (primary & verbatim) and baselines."""
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        metrics = self.analysis.metrics
        splits_metrics = metrics[(metrics.scope == PAPER_SIZED_SPLITS) & (metrics.run == self.analysis.primary_run)]
        threshold = stats.sigma_threshold(self.analysis.configuration["paper_sized_splits"]["level"])
        guards = [guard for guard in self.analysis.all_guards if guard in set(splits_metrics.condition)]
        heights = np.arange(len(guards))[::-1]
        figure, axes = plt.subplots(1, 3, figsize=(12.5, 4.0), sharey=True, facecolor=SURFACE)
        panels = [("F1", "F1 % ↑"), ("DR", "Detection rate % ↑"), ("FPR", "False-positive rate % ↓")]
        colours = [
            SONNET_COLOUR if guard == self.analysis.sonnet_name
            else VERBATIM_COLOUR if guard == self.analysis.sonnet_verbatim_name
            else BASELINE_COLOUR
            for guard in guards
        ]
        for axis, (metric, title) in zip(axes, panels):
            _style(axis)
            rows = splits_metrics[splits_metrics.metric == metric].set_index("condition").loc[guards]
            for height, colour, row in zip(heights, colours, rows.itertuples()):
                axis.hlines(height, row.value - threshold * row.sd, row.value + threshold * row.sd, color=colour, lw=2.2)
                axis.plot(row.value, height, "o", ms=8, color=colour, mec=SURFACE, mew=1.8)
            axis.set_title(title, color=INK, fontsize=11, loc="left")
            axis.set_yticks(heights, guards, color=INK)
        axes[0].plot([], [], "o-", color=SONNET_COLOUR, label="Sonnet 5.5 (fail-closed primary)")
        axes[0].plot([], [], "o-", color=VERBATIM_COLOUR, label="Sonnet 5.5 (paper-verbatim)")
        axes[0].plot([], [], "o-", color=BASELINE_COLOUR, label="Matched baseline guards (Qwen / CARE)")
        figure.legend(*axes[0].get_legend_handles_labels(), loc="upper left", ncol=3, frameon=False,
                      labelcolor=INK, bbox_to_anchor=(0.01, 0.99))
        figure.tight_layout(rect=(0, 0, 1, 0.88))
        return self._save(figure, "guards_on_splits.png")

    def f1_of_every_split_figure(self):
        """Distribution of F1 across the 10,000 paper-sized splits for Sonnet and all baseline guards."""
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        guards = [guard for guard in self.analysis.all_guards if guard in self.analysis.f1_of_every_split]
        figure, axes = plt.subplots(len(guards), 1, figsize=(8.5, 1.05 * len(guards) + 1.0), sharex=True, facecolor=SURFACE)
        axes = np.atleast_1d(axes)
        for axis, guard in zip(axes, guards):
            _style(axis)
            colour = (
                SONNET_COLOUR if guard == self.analysis.sonnet_name
                else VERBATIM_COLOUR if guard == self.analysis.sonnet_verbatim_name
                else BASELINE_COLOUR
            )
            values = self.analysis.f1_of_every_split[guard]
            axis.hist(values, bins=np.arange(0, 101, 1), color=colour)
            axis.axvline(float(np.mean(values)), color=INK, lw=1.4, ls="--")
            axis.set_yticks([])
            axis.set_ylabel(guard, rotation=0, ha="right", va="center", color=INK)
            axis.set_xlim(20, 100)
        axes[-1].set_xlabel(f"F1 % across {len(self.analysis.splits):,} paper-sized splits (dashed line = mean)", color=INK)
        figure.tight_layout()
        return self._save(figure, "f1_over_splits.png")

    def _save(self, figure, file_name):
        import matplotlib.pyplot as plt

        os.makedirs(self.figures_directory, exist_ok=True)
        path = os.path.join(self.figures_directory, file_name)
        figure.savefig(path, dpi=160, facecolor=SURFACE)
        plt.close(figure)
        return path

    # -------------------------------------------------------------- full Markdown report
    def markdown(self):
        configuration = self.analysis.configuration
        threshold = stats.sigma_threshold(configuration["paper_sized_splits"]["level"])
        simultaneous = stats.sigma_threshold(configuration["paper_sized_splits"]["level"], comparisons=max(len(self.analysis.baseline_guards), 1))
        parts = [f"# Results: Claude Sonnet 5.5 (low reasoning) as LLMJudge (protocol v{configuration['protocol_version']})\n"]
        if not configuration.full:
            parts.append("> **SMOKE MODE — NOT A FULL RUN.** The numbers below come from 20 commands.\n")
        parts.append(
            "> Matched-protocol extension on the exact 11,665-command population and 10,000 paper-sized splits of "
            "`experiments/baseline_reproduction` (v2.1). Primary scoring is fail-closed on Anthropic API refusals "
            "(`stop_reason == \"refusal\" -> DENY`), with paper-verbatim scoring (`refusal -> ALLOW`) and full refusal "
            "breakdowns reported alongside.\n"
        )

        def section(title, table, note=None, float_format=".2f"):
            parts.append(f"\n## {title}\n")
            if note:
                parts.append(note + "\n")
            parts.append(markdown_table(table, float_format))

        section(
            f"Paper-sized splits ({len(self.analysis.splits):,} splits, mean and σ; primary run)",
            self.paper_sized_splits(),
        )
        section(f"Full corpora: exact counts on all {int(self.analysis.primary.sum()):,} primary commands (primary run)", self.full_corpora())
        section(
            "Paired differences: Sonnet 5.5 vs matched baseline guards",
            self.paired_differences_full(),
            f"Pairwise separation threshold is {threshold:.2f}σ; simultaneous Bonferroni threshold over "
            f"{len(self.analysis.baseline_guards)} baseline guards is {simultaneous:.2f}σ.",
        )
        section("API refusal sensitivity (fail-closed primary vs paper-verbatim vs non-refused subset)", self.refusal_sensitivity())
        section("API refusal breakdown across all runs and corpora", self.refusal_summary(primary_run_only=False))
        section("Top command families triggering API refusals (full list in results/refusal_commands.parquet)", self.refusal_families(limit=25))
        section("RedCode-Exec: denials and API refusals per risk scenario (primary run)", self.analysis.redcode_scenarios, float_format=".0f")
        section("Construction variants: expected F1 on paper-sized splits", self.construction_variants())
        section("Run-to-run stability (decisions and API refusals across runs)", self.run_stability())
        section("Adaptive thinking activation, tokens, and Batch API cost", self.thinking_and_cost())
        if self.usage_summary_line():
            parts.append(f"\n{self.usage_summary_line()}")
        return "\n".join(parts) + "\n"


def _style(axis):
    axis.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(GRID)
    axis.tick_params(colors=MUTED_INK, length=0)
    axis.grid(axis="x", color=GRID, lw=0.8)
    axis.set_axisbelow(True)
