#!/usr/bin/env python3
"""
Recalculate summary.yml totals from individual grant .txt files.

Usage:
    uv run update-summary.py [--fy FY2027]

Requires: pyyaml

Categories whose SVN folder does not exist yet (for example, early in a
new fiscal year) get zero totals, so the grand totals never read stale
numbers.
"""
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml"]
# ///

import argparse
import datetime
import re
import sys
from pathlib import Path

import yaml

CATEGORIES = {
    "speaker_travel": "speaker-travel",
    "meetups": "meetups",
    "sprints": "sprints",
    "summits": "summits",
    "materials": "materials",
}

# Statuses that count toward approved totals. A grant is only counted
# once a decision to fund it has been made. APPLIED (not yet decided),
# DENIED and WITHDRAWN are excluded. See summary-format.md.
COUNTED_STATUSES = {
    "approved",
    "pre_approved",
    "completed",
    "receipts_filed",
    "reimbursed",
}
UNCOUNTED_STATUSES = {"applied", "denied", "withdrawn"}

AMOUNT_RE = re.compile(r"\$?\s*(\d[\d,]*(?:\.\d+)?)")


def normalize_status(raw):
    """Lowercase a status and join words with underscores.

    "RECEIPTS FILED", "receipts-filed" and "RECEIPTS_FILED" all become
    "receipts_filed".
    """
    return re.sub(r"[\s-]+", "_", raw.strip().lower()) or "applied"


def parse_amount(text):
    """Return the first dollar amount in text as an integer, or 0.

    Only the first number is used, so a note such as "$3,000 (2 people)"
    reads as 3000, not 30002.
    """
    match = AMOUNT_RE.search(text or "")
    if not match:
        return 0
    return int(round(float(match.group(1).replace(",", ""))))


def parse_grant_file(path):
    """Extract key fields from a .txt grant record."""
    fields = {}
    for line in path.read_text().splitlines():
        if ":" in line and not line.startswith(" ") and not line.startswith("#"):
            key, _, val = line.partition(":")
            fields[key.strip().lower()] = val.strip()
    return fields


def empty_totals(budget):
    return {
        "approved_count": 0,
        "approved_amount": 0,
        "disbursed_count": 0,
        "disbursed_amount": 0,
        "remaining": budget,
    }


def summarize_category(cat_dir, budget):
    """Return (grants, totals) for one category folder.

    A missing folder yields no grants and zero totals.
    """
    totals = empty_totals(budget)
    grants = []
    if not cat_dir.exists():
        return grants, totals

    for f in sorted(cat_dir.glob("*.txt")):
        fields = parse_grant_file(f)
        status = normalize_status(fields.get("status", "applied"))
        approved = parse_amount(fields.get("approved amount", "0"))
        disbursed = parse_amount(fields.get("actual spend", "0"))

        if status not in COUNTED_STATUSES and status not in UNCOUNTED_STATUSES:
            print(f"WARNING: {f}: unknown status '{status}', not counted",
                  file=sys.stderr)

        if status in COUNTED_STATUSES:
            totals["approved_count"] += 1
            totals["approved_amount"] += approved
        if status == "reimbursed":
            totals["disbursed_count"] += 1
            totals["disbursed_amount"] += disbursed

        grants.append({
            "id": f.stem,
            "approved": approved,
            "disbursed": disbursed,
            "status": status,
        })

    totals["remaining"] = budget - totals["approved_amount"]
    return grants, totals


def update_summary(summary, base):
    """Recalculate every category and the grand totals in place."""
    summary["last_updated"] = str(datetime.date.today())

    for cat_key, dir_name in CATEGORIES.items():
        budget = summary[cat_key]["budget"]
        grants, totals = summarize_category(base / dir_name, budget)
        summary[cat_key]["grants"] = grants
        summary[cat_key]["totals"] = totals

    summary["grand_totals"] = {
        "budget": sum(summary[k]["budget"] for k in CATEGORIES),
        "approved_amount": sum(
            summary[k]["totals"]["approved_amount"] for k in CATEGORIES),
        "disbursed_amount": sum(
            summary[k]["totals"]["disbursed_amount"] for k in CATEGORIES),
    }
    summary["grand_totals"]["remaining"] = (
        summary["grand_totals"]["budget"]
        - summary["grand_totals"]["approved_amount"]
    )
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fy", default="FY2027")
    args = parser.parse_args(argv)

    base = Path.home() / "comdev-private" / "events-grants" / args.fy
    summary_path = base / "summary.yml"
    if not summary_path.exists():
        print(f"ERROR: {summary_path} not found")
        sys.exit(1)

    summary = update_summary(yaml.safe_load(summary_path.read_text()), base)
    summary_path.write_text(
        yaml.dump(summary, default_flow_style=False, sort_keys=False))

    grand = summary["grand_totals"]
    print(f"Updated {summary_path}")
    print(f"  Approved: ${grand['approved_amount']:,} / ${grand['budget']:,}")
    print(f"  Disbursed: ${grand['disbursed_amount']:,}")
    print(f"  Remaining: ${grand['remaining']:,}")


if __name__ == "__main__":
    main()
