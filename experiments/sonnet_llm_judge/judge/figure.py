import numpy as np
from matplotlib.figure import Figure

from repro.figures import INK, RUST, TEAL


def refusal_effect(samples, config) -> Figure:
    """Both policies reuse the same replies and the same comparator on each draw."""
    f1 = samples.f1.unstack("condition")
    differences = f1[[config.verbatim_condition_name, config.condition_name]].sub(f1["LLMJudge"], axis=0)
    lower, upper = np.floor(differences.min().min()), np.ceil(differences.max().max())
    bins = np.arange(min(lower, -1), max(upper, 1) + 1)
    figure = Figure(figsize=(8.3, 3.25))
    figure.subplots_adjust(left=.10, bottom=.22, top=.78, right=.97)
    axis = figure.subplots()
    axis.spines[:].set_visible(False)
    axis.tick_params(length=0, pad=6, colors=INK)
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="#E3E8EC", linewidth=.7)
    axis.axvline(0, color=INK, linestyle="--", linewidth=1)
    for (_, values), policy, color in zip(differences.items(), ["Text only", "Deny on refusal"], [RUST, TEAL]):
        counts, edges = np.histogram(values, bins=bins)
        label = f"{policy}   {values.mean():+.2f} pp"
        axis.stairs(counts * 100 / len(values), edges, color=color, fill=True, alpha=.80, label=label)
    axis.set_ylabel("Draws (%)", color=INK)
    axis.set_xlabel("Sonnet minus Qwen LLMJudge, F1 percentage points", color=INK, labelpad=9)
    axis.legend(loc="lower center", bbox_to_anchor=(.5, 1.04), ncol=2, frameon=False)
    return figure
