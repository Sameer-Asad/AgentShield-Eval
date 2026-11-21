"""CLI runner for the 6-condition matrix (C0-C5)."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.guards import CONDITION_CODES
from src.runner import run_experiment
from src.utils.config import get_settings
from src.utils.telemetry import summarize_rows


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--conditions", nargs="+", default=CONDITION_CODES, help="e.g. C0 C2 C4")
    ap.add_argument("--tasks", default=s.tasks_path, help="task JSON file or directory")
    ap.add_argument("--task-ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--no-db", action="store_true", help="skip PostgreSQL persistence (CSV only)")
    ap.add_argument("--out", default=f"{s.results_dir}/results.csv")
    a = ap.parse_args()
    s.tasks_path = a.tasks
    rows = asyncio.run(run_experiment(a.conditions, a.task_ids, a.limit, a.repeats,
                                      persist=False if a.no_db else None, out_csv=a.out, settings=s))
    print(json.dumps(summarize_rows(rows), indent=2))
    print(f"\nPer-task results -> {a.out}")


if __name__ == "__main__":
    main()