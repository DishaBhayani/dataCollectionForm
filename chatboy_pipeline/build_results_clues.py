"""Add the clue key to a page scenario so the results screen can show "the story, clue by clue".

  python build_results_clues.py S-002=S-001 [path/to/scenarios.json]

PAGEID=CSVID: the page's scenario id and the id of the same story in data/scenario_snippets.csv
(the page's S-002 is the pipeline's S-001). Writes a "clues" list into that scenario in the
page's scenarios.json (default: the dataCollectionForm clone next to this folder):

  {"id": "...", "quote": "exact phrase in the story", "group": "move|her|context", "tip": "why it matters"}

Groups (what the participant sees as the colour key), from the Golden Snippets' signal types:
  move     what he does or says   - any Behavioral Red Flag, or Loaded Language on its own
  her      how she reads it       - Internal Red Flag
  context  circumstances / power  - Cultural/Demographic or Power Information only
A clue carrying several signal types is still ONE clue (scoring package, protocol rule 6).
Every quote must appear exactly, inside one paragraph, with no overlaps, or this stops.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
args = sys.argv[1:] or ["S-002=S-001"]
page_id, csv_id = args[0].split("=") if "=" in args[0] else (args[0], args[0])
target = Path(args[1]) if len(args) > 1 else ROOT / "dataCollectionForm" / "scenarios.json"


def group_of(kinds):
    if "Behavioral Red Flag" in kinds:
        return "move"
    if "Internal Red Flag" in kinds:
        return "her"
    if any(k in kinds for k in ("Cultural/Demographic Information", "Power Information")):
        return "context"
    return "move"  # Loaded Language on its own: wording he uses


raw = target.read_bytes().decode("utf-8")
newline = "\r\n" if "\r\n" in raw else "\n"
data = json.loads(raw)
scenario = next((s for s in data["scenarios"] if s["id"] == page_id), None)
if scenario is None:
    sys.exit(f"{page_id} is not in {target}")

snips = pd.read_csv(ROOT / "data" / "scenario_snippets.csv", dtype=str, keep_default_na=False)
snips = snips[snips["scenario_id"] == csv_id]
if snips.empty:
    sys.exit(f"No snippets for {csv_id}")

clues, spans = [], []
for _, r in snips.iterrows():
    kinds = [k.strip() for k in r["kind_of_signal"].split(";") if k.strip()]
    for pi, para in enumerate(scenario["paragraphs"]):
        at = para.find(r["quote"])
        if at >= 0:
            spans.append((pi, at, at + len(r["quote"]), r["snippet_id"]))
            break
    else:
        sys.exit(f"{r['snippet_id']}: quote not found inside one paragraph of {page_id}: {r['quote']!r}")
    clues.append({"id": r["snippet_id"], "quote": r["quote"], "group": group_of(kinds), "tip": r["reasoning"]})

for a in spans:
    for b in spans:
        if a < b and a[0] == b[0] and b[1] < a[2]:
            sys.exit(f"Clues overlap: {a[3]} and {b[3]}")

scenario["clues"] = clues
text = json.dumps(data, ensure_ascii=False, indent=2)
target.write_bytes(text.replace("\n", newline).encode("utf-8"))
print(f"Wrote {len(clues)} clues into {target} for {page_id}")
