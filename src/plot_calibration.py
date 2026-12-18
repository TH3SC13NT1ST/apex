"""Step 3b: draw the calibration table as a chart."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # save to a file instead of opening a window
import matplotlib.pyplot as plt

from calibration import calibration_table, load_rows

OUT = Path("reports/calibration.png")


def main() -> None:
    rows = load_rows()
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.plot([0, 1], [0, 1], linestyle="--", color="gray", label="perfect calibration")
    for h, color in [(24, "tab:orange"), (1, "tab:blue")]:
        table = calibration_table([r for r in rows if r["horizon_h"] == h])
        xs = [t["avg_forecast"] for t in table]
        ys = [t["observed"] for t in table]
        sizes = [t["n"] * 2 for t in table]  # bigger dot = more markets in that bucket
        ax.plot(xs, ys, color=color, alpha=0.6)
        ax.scatter(xs, ys, s=sizes, color=color, label=f"Kalshi T-{h}h")
    ax.set_xlabel("Kalshi price (forecast probability)")
    ax.set_ylabel("How often it actually happened")
    ax.set_title("Kalshi CPI markets: calibration")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.legend(loc="upper left")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=150, bbox_inches="tight")
    print(f"saved -> {OUT}")


if __name__ == "__main__":
    main()
