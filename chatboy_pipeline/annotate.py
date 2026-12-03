"""Interactive helper for annotating benchmark_template.csv safely -- no manual CSV editing.

Usage:
    python3 annotate.py --scenario S-001

Shows each response one at a time next to the real Golden Snippets, asks you to type the IDs
you think it caught (semicolon-separated, or blank for none), and saves after every answer so
you can stop and resume any time without losing progress.
"""
import argparse
import csv
from pathlib import Path

from src.data import load_key


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--scenarios-csv", default="data/scenarios.csv")
    ap.add_argument("--snippets-csv", default="data/scenario_snippets.csv")
    ap.add_argument("--template", default="benchmark_template.csv")
    ap.add_argument("--out", default="benchmark_annotated.csv")
    ap.add_argument("--annotator", default="", help="Your name, filled in for every row")
    args = ap.parse_args()

    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)

    print("\n=== Golden Snippets for", args.scenario, "===")
    for s in key["snippets"]:
        print(f"  {s['id']}  (weight {s['weight']}, {', '.join(s['kinds'])})")
        print(f"      \"{s['quote']}\"")
    print("=" * 60)

    with open(args.template, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    out_path = Path(args.out)
    done_ids = set()
    if out_path.exists():
        with open(out_path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("human_caught_ids", "").strip():
                    done_ids.add(r["response_id"])
        print(f"Resuming: {len(done_ids)} already annotated, skipping those.\n")

    fieldnames = ["response_id", "question_code", "response_text",
                  "human_caught_ids", "annotator", "notes"]
    write_header = not out_path.exists()
    out_f = open(out_path, "a", newline="", encoding="utf-8")
    writer = csv.DictWriter(out_f, fieldnames=fieldnames)
    if write_header:
        writer.writeheader()

    annotator = args.annotator or input("Your name (for the 'annotator' column): ").strip()

    for i, row in enumerate(rows, 1):
        if row["response_id"] in done_ids:
            continue
        print(f"\n--- {i}/{len(rows)}: {row['response_id']} ---")
        print(row["response_text"])
        print("-" * 40)
        ids = input("Snippet IDs this catches (semicolon-separated, blank for none): ").strip()
        notes = input("Any note (optional, press Enter to skip): ").strip()
        writer.writerow({
            "response_id": row["response_id"], "question_code": row["question_code"],
            "response_text": row["response_text"], "human_caught_ids": ids,
            "annotator": annotator, "notes": notes,
        })
        out_f.flush()

    out_f.close()
    print(f"\nDone. Wrote {args.out}")


if __name__ == "__main__":
    main()
