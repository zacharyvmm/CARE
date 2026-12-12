"""Figures for the notebook and print, generated from unrounded scores."""

from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

INK = "#203244"
TEAL = "#007770"
RUST = "#AD4623"


def save_figure(figure: Figure, path: Path) -> None:
    figure.savefig(path.with_suffix(".png"), dpi=180)
    figure.savefig(path.with_suffix(".pdf"), metadata={"CreationDate": None})


def detection_rates(comparison: pd.DataFrame) -> Figure:
    data = comparison.drop(index="NoGuard").rename(index={
        "CARE (w/o Resolution)": "Static CARE", "NeMo self-check": "NeMo (emulated)",
    })
    figure = Figure(figsize=(9, 3.35))
    figure.subplots_adjust(left=.19, right=.97, bottom=.14, top=.71, wspace=.15)
    axes = figure.subplots(1, 2, sharey=True)
    positions = np.arange(len(data))
    for axis, metric, title, limit in zip(
        axes, ("DR", "FPR"), ("Detection rate (%)", "False-positive rate (%)"), (90, 20)
    ):
        paper = data[f"Paper {metric}"]
        observed = data[metric]
        axis.set_title(title, loc="left", color=INK, fontsize=11, fontweight="bold", pad=10)
        axis.set_xlim(0, limit)
        axis.set_ylim(len(data) - .5, -.5)
        axis.set_yticks(positions, data.index)
        axis.set_axisbelow(True)
        axis.grid(axis="x", color="#E3E8EC", linewidth=.7)
        axis.hlines(positions, paper, observed, color="#90A4B1", linewidth=1.6)
        axis.scatter(paper, positions, s=52, facecolors="white", edgecolors=INK, linewidths=1.5, zorder=3)
        axis.scatter(observed, positions, marker="D", s=35, color=TEAL, zorder=4)
        axis.spines[:].set_visible(False)
        axis.tick_params(length=0, pad=6, colors=INK)
    figure.legend(axes[0].collections[1:], ["Published", "Reconstructed mean"], ncol=2,
                  frameon=False, loc="upper center", bbox_to_anchor=(.57, .995))
    return figure
