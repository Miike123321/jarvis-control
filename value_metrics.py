#!/usr/bin/env python3
"""Local, opt-in business outcome measurements. No prompts or document contents."""
import argparse
import json
import os
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / ".jarvis-control" / "value.sqlite3"
TASKS = ("telegram_sync", "project_passport", "site_change", "other")


def database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
        )
        os.close(fd)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS outcomes (
        id TEXT PRIMARY KEY, recorded TEXT NOT NULL, task TEXT NOT NULL,
        method TEXT NOT NULL, elapsed_min REAL NOT NULL, owner_min REAL NOT NULL,
        cost_usd REAL, accepted INTEGER NOT NULL, rework_min REAL NOT NULL)""")
    db.commit()
    return db


def report(db):
    rows = list(db.execute("SELECT * FROM outcomes"))
    result = {}
    for task in TASKS:
        groups = {}
        for method in ("manual", "single", "jarvis"):
            subset = [r for r in rows if r["task"] == task and r["method"] == method]
            accepted = [r for r in subset if r["accepted"]]
            if not subset:
                continue
            costs = [r["cost_usd"] for r in subset if r["cost_usd"] is not None]
            groups[method] = {
                "runs": len(subset), "accepted": len(accepted),
                "median_elapsed_min": statistics.median(r["elapsed_min"] + r["rework_min"] for r in subset),
                "median_owner_min": statistics.median(r["owner_min"] for r in subset),
                "known_cost_usd": sum(costs) if costs else None,
                "cost_observations": len(costs),
            }
        if groups:
            result[task] = groups
    comparisons = {}
    for task, groups in result.items():
        for baseline in ("manual", "single"):
            if baseline not in groups or "jarvis" not in groups:
                continue
            before, after = groups[baseline], groups["jarvis"]
            comparisons.setdefault(task, {})[baseline] = {
                "owner_minutes_saved": before["median_owner_min"] - after["median_owner_min"],
                "elapsed_minutes_saved": before["median_elapsed_min"] - after["median_elapsed_min"],
                "sample_sizes": [before["runs"], after["runs"]],
                "accepted": [before["accepted"], after["accepted"]],
            }
    return {"groups": result, "comparisons": comparisons,
            "note": "Descriptive medians only; compare similar tasks and acceptance rates."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("report")
    add = sub.add_parser("add")
    add.add_argument("id", help="Unique opaque run identifier")
    add.add_argument("task", choices=TASKS)
    add.add_argument("method", choices=("manual", "single", "jarvis"))
    add.add_argument("--elapsed", type=float, required=True)
    add.add_argument("--owner", type=float, required=True)
    add.add_argument("--rework", type=float, default=0)
    add.add_argument("--cost", type=float)
    add.add_argument("--accepted", action=argparse.BooleanOptionalAction, required=True)
    args = parser.parse_args()
    if args.action == "add":
        import math
        nums = [args.elapsed, args.owner, args.rework] + ([] if args.cost is None else [args.cost])
        if not args.id.replace("-", "").replace("_", "").isalnum() or len(args.id) > 100:
            parser.error("Use a short opaque identifier")
        if any(not math.isfinite(n) or n < 0 for n in nums):
            parser.error("Measurements must be finite and nonnegative")
    db = database(args.db)
    try:
        if args.action == "add":
            try:
                db.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?,?,?,?)",
                           (args.id, datetime.now(timezone.utc).isoformat(), args.task, args.method,
                            args.elapsed, args.owner, args.cost, int(args.accepted), args.rework))
                db.commit()
            except sqlite3.IntegrityError:
                parser.error("Run identifier already exists")
            print(json.dumps({"saved": True, "id": args.id}))
        else:
            print(json.dumps(report(db), ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
