"""Paired held-out comparison using the same controller clock and observation interface."""
import argparse
import csv
from pathlib import Path

import numpy as np

from aquaprobe import BRANCHES, Episode, LABELS, response_bank, scenario

POLICIES = ("passive", "fixed", "gain", "risk")
HORIZON = 60.


def save(path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def episode_row(bank, seed, index, policy):
    case = scenario(index, np.random.default_rng(seed), varied=True)
    ep = Episode(bank, case, seed + 40000, policy)
    while ep.state not in ep.TERMINAL:
        ep.tick(.125)
    elapsed, loss = ep.time, ep.loss
    remaining = ep.plant.result["evaluation"]["LEAK_LPM"]
    ep.tick(max(0., HORIZON-elapsed))
    p = ep.belief.hypotheses
    prediction = LABELS[int(np.argmax(p))]
    decision, target = ep.final
    correct = decision == "Isolate" and ep.verified and target == case.label
    estimate = ep.belief.estimate()[0]
    return dict(policy=policy, seed=seed, scenario=case.label, prediction=prediction,
                decision=decision, target=target, true_branch=case.label in BRANCHES,
                localized=case.label in BRANCHES and prediction == case.label and decision != "Abstain",
                correct_isolation=correct, false_isolation=decision == "Isolate" and not correct,
                attempted_isolation=any(state == "ISOLATING" for _, state, _, _ in ep.history),
                verified=ep.verified, probes=ep.probes, seconds=elapsed,
                initial_leak_lpm=ep.initial_leak, remaining_lpm=remaining, estimated_leak_lpm=estimate,
                absolute_error_lpm=abs(ep.initial_leak-estimate), disrupted_l=ep.disrupted,
                investigation_loss_l=loss, sixty_second_loss_l=ep.loss,
                saved_l=ep.initial_leak * HORIZON/60. - ep.loss,
                brier=np.sum((p-np.eye(len(LABELS))[LABELS.index(case.label)])**2),
                **{f"p_{label}": p[i] for i, label in enumerate(LABELS)})


def aggregate(rows, policy):
    n = len(rows)
    branches = sum(r["true_branch"] for r in rows)
    isolated = sum(r["decision"] == "Isolate" for r in rows)
    covered = [r for r in rows if r["decision"] != "Abstain"]
    attempts = sum(r["attempted_isolation"] for r in rows)

    def ratio(top, bottom):
        return top/bottom if bottom else None

    def mean(key, omit_nan=False):
        values = [r[key] for r in rows if not omit_nan or np.isfinite(r[key])]
        return float(np.mean(values)) if values else None

    return dict(policy=policy, n=n, branch_episodes=branches, isolation_decisions=isolated,
                isolation_attempts=attempts,
                localization=ratio(sum(r["localized"] for r in rows), branches),
                correct_isolation=ratio(sum(r["correct_isolation"] for r in rows), branches),
                false_per_episode=mean("false_isolation"),
                false_per_isolation=ratio(sum(r["false_isolation"] for r in rows), isolated),
                abstention=1-len(covered)/n, coverage=len(covered)/n,
                accuracy_covered=ratio(sum(r["scenario"] == r["prediction"] for r in covered), len(covered)),
                probes=mean("probes"), diagnostic_seconds=mean("seconds"),
                leak_mae_lpm=mean("absolute_error_lpm", True),
                disrupted_l=mean("disrupted_l"), investigation_loss_l=mean("investigation_loss_l"),
                sixty_second_loss_l=mean("sixty_second_loss_l"), saved_l=mean("saved_l"),
                verification=ratio(sum(r["verified"] for r in rows), attempts),
                brier=mean("brier"))


def charts(destination, rows, comparison):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    destination.mkdir(exist_ok=True)
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout="constrained")
    names = ["Passive", "Fixed", "Gain-only", "Risk-aware"]
    for ax, (key, title) in zip(axes.flat, (
        ("localization", "Branch localization (fraction)"), ("abstention", "Abstention (fraction)"),
        ("probes", "Mean valve probes"), ("sixty_second_loss_l", "Water lost over 60 s (L)"),
        ("disrupted_l", "Disrupted service over 60 s (L)"), ("brier", "Multiclass Brier score"),
    )):
        ax.bar(names, [r[key] for r in comparison], color=["#587891", "#697f94", "#3092a1", "#145483"])
        ax.set_title(title)
        ax.grid(axis="y", alpha=.18)
    fig.suptitle(f"AquaProbe 2.0 · {len(rows)//len(POLICIES)} paired episodes per policy")
    fig.savefig(destination / "baseline_comparison.png", dpi=150)
    plt.close(fig)
    selected = [r for r in rows if r["policy"] == "risk"]
    predicted = (*LABELS, "Abstained")
    matrix = np.zeros((len(LABELS), len(predicted)), dtype=int)
    for r in selected:
        guess = "Abstained" if r["decision"] == "Abstain" else r["prediction"]
        matrix[LABELS.index(r["scenario"]), predicted.index(guess)] += 1
    fig, ax = plt.subplots(figsize=(10, 7), layout="constrained")
    image = ax.imshow(matrix, cmap="Blues")
    ax.set_xticks(range(len(predicted)), predicted, rotation=35)
    ax.set_yticks(range(len(LABELS)), LABELS)
    ax.set(xlabel="Reported diagnosis", ylabel="Injected episode type", title="Risk-aware decisions on held-out cases")
    for (y, x), v in np.ndenumerate(matrix):
        ax.text(x, y, str(v), ha="center", va="center", color="white" if v > matrix.max()/2 else "black")
    fig.colorbar(image)
    fig.savefig(destination / "confusion_matrix.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=6500)
    args = parser.parse_args()
    if args.repeats < 1 or args.seed < 0:
        parser.error("repeats must be positive and seed must be nonnegative")
    bank = response_bank()
    rows = [episode_row(bank, args.seed+9*j+i, i, policy)
            for policy in POLICIES for j in range(args.repeats) for i in range(9)]
    summary = [aggregate([r for r in rows if r["policy"] == policy], policy) for policy in POLICIES]
    target = Path(__file__).resolve().parent / "results"
    target.mkdir(exist_ok=True)
    save(target / "evaluation_results.csv", rows)
    save(target / "evaluation_summary.csv", summary)
    charts(target / "charts", rows, summary)
    for row in summary:
        print(row)


if __name__ == "__main__":
    main()
