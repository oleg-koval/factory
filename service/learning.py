"""Draft a regression from trusted operator receipts. Never run or publish receipt text."""

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lessons import follow_ups


def verified(db, approvals, run, fields):
    if fields.get("cohort") != "live":
        return False
    match = re.fullmatch("job:([a-f0-9]{64})", fields.get("evidence", ""))
    if not match:
        return False
    key = match[1]
    if not db.execute(
        "SELECT 1 FROM jobs WHERE id=? AND task='implement' AND state='failed'", (key,)
    ).fetchone():
        return False
    try:
        raw = (approvals / (key + ".json")).read_bytes()
    except FileNotFoundError:
        return False
    if hashlib.sha256(raw).hexdigest() != key:
        return False
    spec = json.loads(raw)
    return spec["action"] == "implement" and "runner" not in spec and spec["state"]["slug"] == run.name


def propose(case, runs, database, approvals):
    fields = ("cause", "mechanism", "prevention", "owner", "test_id", "path")
    if not all(isinstance(case.get(k), str) and case[k].strip() for k in fields):
        raise ValueError("incomplete lesson")
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:

        def eligible(run, row):
            return row["cause"] == case["cause"] and verified(db, approvals, run, row)

        for item in follow_ups(runs, eligible=eligible):
            if len(item["sources"]) >= 2:
                return {
                    "status": "needs-review",
                    "sources": item["sources"],
                    "fixture": {"input": case["input"], "expected": case["expected"]},
                    "lesson": {k: case[k] for k in fields},
                }
    raise ValueError("need two independently verified live failed runs for this cause")


def matches(draft, replay):
    fixture = draft["fixture"]
    # Preserve JSON types. Python equality alone treats true and 1 as the same result.
    return json.dumps(replay, sort_keys=True, allow_nan=False) == json.dumps(
        {"input": fixture["input"], "actual": fixture["expected"]}, sort_keys=True, allow_nan=False
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    draft = modes.add_parser("propose")
    draft.add_argument("case", type=Path)
    draft.add_argument("runs", nargs="+", type=Path)
    modes.add_parser("check").add_argument("draft", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "check":
            if not matches(json.loads(args.draft.read_text()), json.load(sys.stdin)):
                sys.exit("regression mismatch")
            print("regression matched")
        else:
            proposal = propose(
                json.loads(args.case.read_text()),
                args.runs,
                Path("/var/lib/factory-jobs/jobs.sqlite"),
                Path("/etc/factory-jobs"),
            )
            print(json.dumps(proposal, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        sys.exit(f"invalid evidence or replay: {error}")
