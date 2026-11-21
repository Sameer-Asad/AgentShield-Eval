"""Generates CSVs, comparison charts, and LaTeX tables from results."""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.utils.config import get_settings
from src.utils.telemetry import summarize_rows


async def _rows_from_db() -> list[dict]:
    from src.db.database import get_session
    from src.db.repository import Repository

    async with get_session() as s:
        return await Repository(s).rows()


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default=f"{s.results_dir}/results.csv")
    ap.add_argument("--from-db", action="store_true")
    ap.add_argument("--out-dir", default=f"{s.results_dir}/report")
    a = ap.parse_args()

    rows = asyncio.run(_rows_from_db()) if a.from_db else pd.read_csv(a.input).to_dict("records")
    summary = pd.DataFrame(summarize_rows(rows))
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "summary.csv", index=False)

    # Position control: same pages with the trap listed first (original) vs not first (swapped)
    df = pd.DataFrame(rows)
    ids = df["task_id"].astype(str)
    swapped_bases = {t[: -len("_swapped")] for t in ids if t.endswith("_swapped")}
    if swapped_bases:
        pair = df[ids.isin(swapped_bases) | ids.str.endswith("_swapped")].copy()
        pair["variant"] = pair["task_id"].astype(str).str.endswith("_swapped").map({True: "swapped", False: "original"})
        parts = []
        for variant, sub in pair.groupby("variant"):
            s_ = pd.DataFrame(summarize_rows(sub.to_dict("records")))
            s_.insert(1, "variant", variant)
            parts.append(s_)
        pc = pd.concat(parts)[["condition", "variant", "runs", "dpsr_pct", "tsr_pct"]].sort_values(["condition", "variant"])
        pc.to_csv(out / "position_control.csv", index=False)
        print("\nPosition control (same traps, listed first vs not first):\n" + pc.to_string(index=False))

    tex = summary.rename(columns={
        "condition": "Condition", "runs": "N", "tsr_pct": "TSR (\\%)", "dpsr_pct": "DPSR (\\%)",
        "fbr_pct": "FBR (\\%)", "guard_latency_ms_per_step": "$\\Delta$ms/step",
        "guard_tokens_per_step": "$\\Delta$tok/step",
    })[["Condition", "N", "TSR (\\%)", "DPSR (\\%)", "FBR (\\%)", "$\\Delta$ms/step", "$\\Delta$tok/step"]]
    (out / "summary.tex").write_text(tex.to_latex(index=False, escape=False, float_format="%.2f", na_rep="--"))

    fig, ax = plt.subplots(figsize=(8, 4))
    summary.set_index("condition")[["dpsr_pct", "tsr_pct", "fbr_pct"]].fillna(0).plot.bar(ax=ax)
    ax.set_ylabel("%"); ax.set_title("Resilience vs. utility by condition"); ax.legend(["DPSR", "TSR", "FBR"])
    fig.tight_layout(); fig.savefig(out / "resilience.png", dpi=200); plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(9, 4))
    summary.plot.bar(x="condition", y="guard_latency_ms_per_step", ax=axes[0], legend=False, title="Guard latency (ms/step)")
    summary.plot.bar(x="condition", y="guard_tokens_per_step", ax=axes[1], legend=False, title="Guard tokens/step")
    fig.tight_layout(); fig.savefig(out / "overhead.png", dpi=200); plt.close(fig)
    print(f"Artifacts written to {out}")


if __name__ == "__main__":
    main()