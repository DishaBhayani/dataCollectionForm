"""Interactive helper for a HUMAN blind read against the 6-criterion holistic rubric.

Usage:
    python3 annotate_holistic.py --scenario S-001

Shows each person's full answer (Q1 + Q2 together), then asks you, one criterion at a
time, for your own score -- BEFORE you ever see what the AI scored. Saves after every
answer, so you can stop and resume without losing progress.
"""
import argparse
import csv
from pathlib import Path

from src.data import load_key, load_v13_people

CRITERIA = [
    ("staying_with_story", "Staying with the story (0=mostly ungrounded or highlights nearly everything, 1=some claims not supported, 2=everything tied to the text)"),
    ("harmless_vs_signal", "Harmless vs. signal (0=treats a harmless detail as a warning more than once, 1=does so once, 2=never)"),
    ("evidence_conclusion", "Evidence-based conclusion (0=no conclusion, 1=conclusion without evidence, 2=conclusion tied to specific moments)"),
    ("alternative_explanations", "Considering other explanations (0=none or only a hedge, 1=names one, 2=weighs one against the evidence)"),
    ("open_to_change", "Open to changing their mind (0=nothing or vague, 1=a vague condition, 2=a specific fact or event named)"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--scenarios-csv", default="data/scenarios.csv")
    ap.add_argument("--snippets-csv", default="data/scenario_snippets.csv")
    ap.add_argument("--v13-json", default="data/v13_batch_2026-11-04.json")
    ap.add_argument("--out", default="holistic_human_annotated.csv")
    ap.add_argument("--annotator", default="")
    args = ap.parse_args()

    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)
    people = load_v13_people(args.v13_json)

    print("\n=== Golden Snippets for", args.scenario, "(for your own reference on 'noticing') ===")
    for s in key["snippets"]:
        if s["weight"] > 0:
            print(f"  {s['id']}  \"{s['quote']}\"")
    print("=" * 60)

    out_path = Path(args.out)
    done_codes = set()
    if out_path.exists():
        with open(out_path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("evidence_conclusion", "").strip() != "":
                    done_codes.add(r["code"])
        print(f"Resuming: {len(done_codes)} already annotated, skipping those.\n")

    fieldnames = ["code", "annotator", "noticing_ids", "staying_with_story",
                  "harmless_vs_signal", "evidence_conclusion",
                  "alternative_explanations", "open_to_change", "notes"]
    write_header = not out_path.exists()
    out_f = open(out_path, "a", newline="", encoding="utf-8")
    writer = csv.DictWriter(out_f, fieldnames=fieldnames)
    if write_header:
        writer.writeheader()

    annotator = args.annotator or input("Your name: ").strip()

    for i, person in enumerate(people, 1):
        if person["code"] in done_codes:
            continue
        print(f"\n--- {i}/{len(people)}: {person['code']} ---")
        print("Q1 (prediction):", person["q1_text"])
        print()
        print("Q2 (highlights):")
        print(person["q2_text"])
        print("-" * 40)

        noticing_ids = input("Which real snippet IDs does this answer point to? (semicolon-separated, blank for none): ").strip()
        row = {"code": person["code"], "annotator": annotator, "noticing_ids": noticing_ids}
        for key_name, prompt in CRITERIA:
            while True:
                val = input(f"{prompt}\n  Your score (0/1/2): ").strip()
                if val in ("0", "1", "2"):
                    row[key_name] = val
                    break
                print("  Please enter 0, 1, or 2.")
        row["notes"] = input("Any note (optional): ").strip()
        writer.writerow(row)
        out_f.flush()

    out_f.close()
    print(f"\nDone. Wrote {args.out}")


if __name__ == "__main__":
    main()