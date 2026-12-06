# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Render manuscript figures from the public study records (Matplotlib and Graphviz)."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def save(fig, path):
    for fmt in ("pdf", "png"):
        fig.savefig(path.with_suffix("." + fmt), dpi=190, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)


def charts(research, output):
    pilot = json.loads((research / "paired-sql-agents/results.json").read_text())
    complete = [(pilot["all_actor_names"][key], arm) for key, arm in
                pilot["all_actor_summary"].items() if arm["complete"]]
    fig, ax = plt.subplots(figsize=(7.1, 2.85))
    for i, (name, arm) in enumerate(complete):
        ax.barh(i, arm["phase1"], color="#b6d6d4", height=.66)
        ax.barh(i, arm["first"], color="#146564", height=.66)
        ax.text(arm["phase1"] + .09, i, f'{arm["first"]} first / {arm["phase1"]} total', va="center", fontsize=9)
    ax.set_yticks(range(len(complete)), [n for n, _ in complete])
    ax.invert_yaxis()
    ax.set(xlim=(0, 7), xticks=range(6), xlabel="Correct questions out of 12")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    save(fig, output / "model-screen")

    with (research / "deepseek-recovery/episodes.csv").open() as stream:
        episodes = list(csv.DictReader(stream))
    counts = Counter((r["baseline"] == "True", r["phase1"] == "True") for r in episodes)
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.1, 3.05), gridspec_kw={"width_ratios": [1, 1.65]})
    for i, (a, b) in enumerate([(True, True), (False, True), (True, False), (False, False)]):
        rows, cols = divmod(i, 2)
        left.text(cols, rows, counts[a, b], ha="center", va="center", fontsize=23,
                  color=["#144d4c", "#144d4c", "#8d382b", "#363d45"][i], weight="bold")
    left.set(xticks=[0, 1], xticklabels=["Passed", "Failed"], yticks=[0, 1], yticklabels=["Passed", "Failed"],
             xlabel="Earlier DeepSeek run", ylabel="Revised run", xlim=(-.5, 1.5), ylim=(1.5, -.5))
    left.axhline(.5, color="#b9c9c8", lw=1)
    left.axvline(.5, color="#b9c9c8", lw=1)
    left.set_title("Paired outcomes · 410 tasks", loc="left", fontsize=10, weight="bold")
    modes = Counter(r["final_diagnosis"] for r in episodes if r["phase1"] == "False")
    labels = {"values":"Values / tuples", "projection_width":"Column count", "row_set_size":"Distinct row count",
              "execution_error":"Execution error", "no_submission":"No submission", "order_only":"Ordering only",
              "reference_execution":"Reference error", "empty_candidate":"Empty output"}
    for i, (key, value) in enumerate(modes.most_common()):
        right.barh(i, value, color="#467879", height=.62)
        right.text(value+2, i, str(value), va="center", fontsize=8)
    right.set_yticks(range(len(modes)), [labels[k] for k, _ in modes.most_common()], fontsize=8)
    right.invert_yaxis()
    right.set(xlim=(0, 135), xlabel="Questions")
    right.set_title("Final observation · 328 failures", loc="left", fontsize=10, weight="bold")
    right.spines[["top", "right", "left"]].set_visible(False)
    right.tick_params(axis="y", length=0)
    fig.subplots_adjust(wspace=1)
    save(fig, output / "paired-full")


def diagrams(sources, output):
    for path in sorted(sources.glob("*.dot")):
        for fmt in ("pdf", "png"):
            subprocess.run(["dot", "-T" + fmt, "-Gdpi=170", str(path),
                            "-o", str(output / (path.stem + "." + fmt))], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path, help="directory with the public JSON and CSV studies")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    charts(args.research, args.output)
    diagrams(args.research / "methodology", args.output)
