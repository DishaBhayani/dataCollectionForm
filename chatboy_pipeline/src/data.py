"""Loading the answer key (scenario + snippets) and the survey responses."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

# Layer A = detection questions (scored against the answer key snippets).
# Layer B = judgement questions (scored with the 4-point reasoning key).
# V13Q2 (highlight + explain each one) is structurally a detection question: the person
# points at specific moments and says what they mean, same as Q1/Q2/Q3/Q4/Q7/Q10.
# V13Q1 (where is this going in a year, and why) is structurally a judgement question,
# same role as Q13: a single conclusion with reasoning behind it.
DETECTION = ["Q1", "Q2", "Q3", "Q4", "Q7", "Q10", "V13Q2"]
JUDGEMENT = ["Q5", "Q6", "Q8", "Q9", "Q13", "V13Q1"]

# Snippet weighting (Measurement Decision, approved <date>):
# A snippet's weight is the number of its signal tags that are NOT purely contextual.
#   0 real tags (only "Cultural/Demographic Information") -> weight 0, excluded from scoring
#   1 real tag                                             -> weight 1
#   2 or more real tags                                    -> weight 2 (compound signal)
CONTEXT_ONLY_TAG = "Cultural/Demographic Information"


def snippet_weight(kinds: list[str]) -> int:
    real = [k for k in kinds if k != CONTEXT_ONLY_TAG]
    if not real:
        return 0
    if len(real) == 1:
        return 1
    return 2

REQUIRED_RESPONSE_COLUMNS = [
    "Submission #", "Temp participant code", "Group", "Question code",
    "Scenario ID", "Evidence set", "Timestamp", "Response text",
]


def layer_of(question_code: str) -> str:
    if question_code in DETECTION:
        return "A"
    if question_code in JUDGEMENT:
        return "B"
    raise ValueError(f"Unknown question code: {question_code}")


def norm(text: str) -> str:
    """Lower-case, straighten quotes, strip punctuation. Used for every text comparison."""
    t = str(text).lower()
    for a, b in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"')):
        t = t.replace(a, b)
    t = t.replace("'", "")
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def load_key(scenarios_csv: str | Path, snippets_csv: str | Path, scenario_id: str) -> dict:
    sc = pd.read_csv(scenarios_csv, dtype=str, keep_default_na=False)
    sn = pd.read_csv(snippets_csv, dtype=str, keep_default_na=False)
    row = sc[sc["scenario_id"] == scenario_id]
    if len(row) != 1:
        raise ValueError(f"Scenario {scenario_id} found {len(row)} times in {scenarios_csv}")
    row = row.iloc[0]
    snips = sn[sn["scenario_id"] == scenario_id]
    if snips.empty:
        raise ValueError(f"No snippets for {scenario_id} in {snippets_csv}")
    snippets = []
    for _, s in snips.iterrows():
        kinds = [k.strip() for k in s["kind_of_signal"].split(";") if k.strip()]
        snippets.append({
            "id": s["snippet_id"],
            "quote": s["quote"],
            "kinds": kinds,
            "reasoning": s["reasoning"],
            "weight": snippet_weight(kinds),
        })
    ids = [s["id"] for s in snippets]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate snippet IDs for {scenario_id}")
    return {
        "scenario_id": scenario_id,
        "scenario_text": row["scenario_text"],
        "snippets": snippets,
        "max_weighted_score": sum(s["weight"] for s in snippets),
    }


def key_warnings(key: dict) -> list[str]:
    """Problems in the key or scenario text worth reporting before any scoring."""
    out = []
    if re.search(r"\{[A-Z]+\}", key["scenario_text"]):
        out.append("scenario_text contains an unreplaced placeholder such as {AP}")
    text_n = norm(key["scenario_text"])
    for s in key["snippets"]:
        if norm(s["quote"]) not in text_n:
            out.append(f"{s['id']}: quote not found verbatim in scenario text: {s['quote']!r}")
    return out


def load_v13_responses(path: str | Path, scenario_id: str, evidence_set: str = "Development") -> pd.DataFrame:
    """Load a batch exported from the V13 two-question prototype (one JSON record per person:
    code, name, timestamp, q1, highlights[{quote, explanation}]).

    Produces two rows per person, in the same shape load_responses() produces, so the rest of
    the pipeline (layer_of, prompts, scoring) does not need to know the data came from here:
      - question_code "V13Q1": response_text is the person's own Q1 text, scored as judgement.
      - question_code "V13Q2": response_text is every highlight rendered as "<quote> -> <explanation>",
        one per line, scored as detection (the scorer sees exactly what the person pointed at and
        what they said about it, the same information the live prototype itself shows them).
    """
    import json
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for r in records:
        rows.append({
            "response_id": f"{scenario_id} V13-{r['code']} / V13Q1",
            "participant_code": r["code"],
            "question_code": "V13Q1",
            "layer": "B",
            "evidence_set": evidence_set,
            "group": "",
            "timestamp": r.get("timestamp", ""),
            "csv_scenario_id": scenario_id,
            "response_text": r["q1"],
        })
        q2_text = "\n".join(f"{h['quote']} -> {h['explanation']}" for h in r["highlights"])
        rows.append({
            "response_id": f"{scenario_id} V13-{r['code']} / V13Q2",
            "participant_code": r["code"],
            "question_code": "V13Q2",
            "layer": "A",
            "evidence_set": evidence_set,
            "group": "",
            "timestamp": r.get("timestamp", ""),
            "csv_scenario_id": scenario_id,
            "response_text": q2_text,
        })
    df = pd.DataFrame(rows)
    df["n_words"] = df["response_text"].str.split().str.len()
    return df


def load_v13_people(path: str | Path) -> list[dict]:
    """Load a V13 prototype batch as one record per PERSON (not one row per question).

    Used by the holistic rubric, which judges a person's prediction (Q1) and their
    highlights (Q2) together as one combined answer, instead of scoring them as two
    separate layers. Returns [{code, name, q1_text, q2_text}, ...].
    """
    import json
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for r in records:
        q2_text = "\n".join(f"{h['quote']} -> {h['explanation']}" for h in r["highlights"])
        out.append({
            "code": r["code"], "name": r.get("name", ""),
            "q1_text": r["q1"], "q2_text": q2_text,
        })
    return out


def load_v13_people_split(path: str | Path) -> list[dict]:
    """Like load_v13_people, but keeps two things SEPARATE that the combined loader
    merges together: the literal story text the person highlighted (highlight_quotes),
    and the reader's own words about it (q1_text plus their explanations only). This
    split exists so a scorer can require every evidence quote to come from the reader's
    own words, never from the highlighted story text itself -- the PDF rubric's own
    instruction ("use the reader's own words") and never sent as part of load_v13_people,
    which joins quote and explanation into one string. Returns
    [{code, name, q1_text, explanations_text, highlight_quotes: [str, ...]}, ...].
    """
    import json
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for r in records:
        explanations = "\n".join(h["explanation"] for h in r["highlights"] if h.get("explanation"))
        quotes = [h["quote"] for h in r["highlights"] if h.get("quote")]
        out.append({
            "code": r["code"], "name": r.get("name", ""),
            "q1_text": r["q1"], "explanations_text": explanations, "highlight_quotes": quotes,
        })
    return out


def load_responses(path: str | Path, id_prefix: str, scenario_override: str | None = None) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = [c for c in REQUIRED_RESPONSE_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Responses file is missing columns: {missing}")
    df["_q"] = df["Question code"].str.extract(r"(\d+)")[0].astype(int)
    df["_s"] = df["Submission #"].astype(int)
    # Same order as the Notion import: by question number, then submission number.
    df = df.sort_values(["_q", "_s"], kind="stable").reset_index(drop=True)
    out = pd.DataFrame({
        "response_id": [f"{id_prefix} R{i + 1:02d}" for i in range(len(df))],
        "participant_code": "P" + df["Temp participant code"].str.extract(r"(\d+)")[0].str.zfill(2),
        "question_code": df["Question code"],
        "layer": df["Question code"].map(layer_of),
        "evidence_set": df["Evidence set"],
        "group": df["Group"],
        "timestamp": df["Timestamp"],
        "csv_scenario_id": df["Scenario ID"],
        "response_text": df["Response text"],
    })
    out["n_words"] = out["response_text"].str.split().str.len()
    return out