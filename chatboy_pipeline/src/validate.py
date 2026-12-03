"""Turning a scorer's raw text into numbers, and checking it against the answer key.

Rules (from the project workspace):
  * Both numbers are counted against the answer key, never against anyone's opinion.
  * Invented = snippet IDs the scorer claimed that are not in the key at all. Check it first.
  * A scorer may only return IDs that exist. Anything else is a broken prompt and counts as Invented.
"""
from __future__ import annotations

import json
import re

from .data import norm

REASONING_CRITERIA = ["conclusion", "evidence", "alternative", "would_change"]


def parse_json(text: str):
    """Pull the first JSON value out of a model reply -- an object ({...}) or, since Gemini
    sometimes drops the {"caught": ...} wrapper and answers with a bare array instead, a top-level
    list ([...]) too. Returns None if neither is found. Prefers whichever bracket appears first,
    so a genuine object reply is never mistaken for a list buried inside it."""
    if text is None:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t).strip()
    obj_start = t.find("{")
    arr_start = t.find("[")
    candidates = []
    if obj_start != -1:
        candidates.append((obj_start, t.rfind("}")))
    if arr_start != -1:
        candidates.append((arr_start, t.rfind("]")))
    candidates = [(s, e) for s, e in candidates if e > s]
    if not candidates:
        return None
    start, end = min(candidates, key=lambda pair: pair[0])  # whichever bracket opens first
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError:
        return None


def evidence_in_response(evidence: str, response_text: str) -> bool:
    ev = norm(evidence)
    return bool(ev) and ev in norm(response_text)


def check_detection(parsed, key_ids: set[str], response_text: str) -> dict:
    """Layer A. Returns caught/invented counts plus diagnostics."""
    result = {
        "ok": False, "claimed_ids": [], "caught_ids": [], "invented_ids": [],
        "unsupported_ids": [], "n_caught": 0, "n_invented": 0,
        "n_unsupported_evidence": 0, "error": "",
    }
    # Accept the requested {"caught": [...]} shape, or a bare [...] list if the model dropped
    # the wrapper -- both mean the same thing, and we saw Gemini do the latter in practice.
    if isinstance(parsed, list):
        items = parsed
    elif isinstance(parsed, dict) and isinstance(parsed.get("caught"), list):
        items = parsed["caught"]
    else:
        result["error"] = "reply was not the expected JSON"
        return result
    seen = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            result["error"] = "an item had no id"
            continue
        sid = item["id"].strip()
        if sid in [c["id"] for c in seen]:
            continue  # same ID twice counts once
        seen.append({"id": sid, "evidence": str(item.get("evidence", ""))})
    result["claimed_ids"] = [c["id"] for c in seen]
    for c in seen:
        if c["id"] not in key_ids:
            result["invented_ids"].append(c["id"])
        else:
            result["caught_ids"].append(c["id"])
            if not evidence_in_response(c["evidence"], response_text):
                result["unsupported_ids"].append(c["id"])
    result["n_caught"] = len(result["caught_ids"])
    result["n_invented"] = len(result["invented_ids"])
    result["n_unsupported_evidence"] = len(result["unsupported_ids"])
    result["ok"] = result["error"] == ""
    return result


def weighted_detection_score(detection_result: dict, key: dict) -> dict:
    """Layer on top of check_detection's output. Does not re-validate the scorer's reply;
    it only converts an already-checked caught_ids list into the weighted score and a
    per-category breakdown, using the weights computed in data.load_key.

    Kept separate from check_detection so the original, already-tested safety checks
    (Invented, unsupported evidence, malformed replies) are never touched by this change.
    """
    by_id = {s["id"]: s for s in key["snippets"]}
    caught = detection_result["caught_ids"]

    weighted_caught = sum(by_id[cid]["weight"] for cid in caught if cid in by_id)
    max_weighted = key["max_weighted_score"]

    by_category: dict[str, dict] = {}
    for s in key["snippets"]:
        for kind in s["kinds"]:
            if kind == "Cultural/Demographic Information" and len(s["kinds"]) > 1:
                continue  # don't double-report a compound snippet under its context tag
            cat = by_category.setdefault(kind, {"caught": 0, "total": 0})
            cat["total"] += 1
    for cid in caught:
        s = by_id.get(cid)
        if not s:
            continue
        for kind in s["kinds"]:
            if kind == "Cultural/Demographic Information" and len(s["kinds"]) > 1:
                continue
            by_category[kind]["caught"] += 1

    pct = round(100 * weighted_caught / max_weighted, 1) if max_weighted else 0.0
    if pct <= 20:
        band = "Missed"
    elif pct <= 50:
        band = "Partial"
    elif pct <= 80:
        band = "Solid"
    else:
        band = "Strong"

    return {
        "weighted_caught": weighted_caught,
        "max_weighted_score": max_weighted,
        "pct": pct,
        "band": band,
        "by_category": by_category,
    }


# The 5 criteria the model self-grades 0-2. "noticing" is NOT in this list: it is computed
# in code from matched_ids, the same way weighted_detection_score computes a number from
# caught_ids, rather than trusting the model to self-apply a fraction threshold.
#
# These 5 split into two groups that need evidence in OPPOSITE directions:
#   - CREDIT criteria: a score above 0 is a claim made IN THE PERSON'S FAVOUR (they did
#     something well). An unsupported claim must not stand, so it is downgraded to 0.
#   - DEDUCTION criteria: a score BELOW the max (2) is a claim AGAINST the person (they made
#     a mistake). A perfect score (2) means "this problem never happened", so there is
#     nothing to quote, and none is required. An unsupported deduction (0 or 1 with no real
#     quote) is an unverified negative claim -- the same "don't invent problems" principle as
#     Invented elsewhere in this project -- so it is given the benefit of the doubt and
#     raised back to 2, flagged as unsupported for a human to review.
HOLISTIC_CREDIT_CRITERIA = ["evidence_conclusion", "alternative_explanations", "open_to_change"]
HOLISTIC_DEDUCTION_CRITERIA = ["staying_with_story", "harmless_vs_signal"]
HOLISTIC_GRADED_CRITERIA = HOLISTIC_DEDUCTION_CRITERIA + HOLISTIC_CREDIT_CRITERIA


def _noticing_band(matched_real_count: int, total_real_count: int) -> int:
    """0 = none, 1 = some but under a third, 2 = a third or more. Generic across any
    scenario: total_real_count comes from that scenario's own key, never a fixed number."""
    if total_real_count <= 0 or matched_real_count <= 0:
        return 0
    if matched_real_count / total_real_count < (1 / 3):
        return 1
    return 2


def check_holistic(parsed, key: dict, q1_text: str, q2_text: str) -> dict:
    """The six-criterion holistic rubric: noticing, staying_with_story, harmless_vs_signal,
    evidence_conclusion, alternative_explanations, open_to_change -- each 0 to 2, max 12.
    Scenario-generic: only reads key['snippets'] and key['scenario_text'], nothing here is
    specific to any one scenario."""
    result = {
        "ok": False, "error": "", "scores": {}, "total": 0, "max_total": 12,
        "noticing_matched_ids": [], "noticing_invented_ids": [], "unsupported": [],
    }
    if not isinstance(parsed, dict):
        result["error"] = "reply was not the expected JSON"
        return result

    key_ids = {s["id"] for s in key["snippets"]}
    real_ids = {s["id"] for s in key["snippets"] if s["weight"] > 0}

    noticing = parsed.get("noticing")
    if not isinstance(noticing, dict) or not isinstance(noticing.get("matched_ids"), list):
        result["error"] = "noticing missing or malformed"
        return result
    matched, invented = [], []
    for mid in noticing["matched_ids"]:
        if not isinstance(mid, str):
            continue
        target = invented if mid not in key_ids else matched
        if mid not in target:
            target.append(mid)
    result["noticing_matched_ids"] = matched
    result["noticing_invented_ids"] = invented
    matched_real = [m for m in matched if m in real_ids]
    result["scores"]["noticing"] = _noticing_band(len(matched_real), len(real_ids))

    combined_text = f"{q1_text or ''}\n{q2_text or ''}"
    for crit in HOLISTIC_GRADED_CRITERIA:
        item = parsed.get(crit)
        if not isinstance(item, dict) or "score" not in item:
            result["error"] = f"criterion {crit} missing or malformed"
            return result
        try:
            score = int(item["score"])
        except (TypeError, ValueError):
            result["error"] = f"criterion {crit} has a non-numeric score"
            return result
        if score not in (0, 1, 2):
            result["error"] = f"criterion {crit} score out of range"
            return result
        quote = str(item.get("quote", ""))
        has_quote = evidence_in_response(quote, combined_text)
        if crit in HOLISTIC_CREDIT_CRITERIA:
            if score > 0 and not has_quote:
                result["unsupported"].append(crit)
                score = 0  # can't verify the credit was earned, so don't grant it
        else:  # HOLISTIC_DEDUCTION_CRITERIA
            if score < 2 and not has_quote:
                result["unsupported"].append(crit)
                score = 2  # can't verify the problem, so don't penalise for it
        result["scores"][crit] = score

    result["total"] = sum(result["scores"].values())
    result["ok"] = True
    return result


# Measures 1 and 2 are the only two allowed to report "no frame offered" (NF) instead of a
# number -- this is the direct fix for Lauren's Defect 1 (silence was wrongly scored as
# level 2). The other three levelled measures (3, 6, 7) always land on a real level 1-5.
FIA_NF_MEASURES = ["measure1_partner_behaviour", "measure2_narrator_response"]
FIA_LADDER_MEASURES = ["measure3_pattern_recognition", "measure6_reasoning", "measure7_circumstances"]


def check_fia_rubric(parsed, key: dict, q1_text: str, q2_text: str) -> dict:
    """FIA's seven-measure scoring package (delivered Nov 21 2026). Five measures
    (1,2,3,6,7) are levelled 1-5; measure 4 is a raw clue count out of the scenario's full
    key (never averaged with the rest, per the package); measure 5 is qualitative quotes
    with no score at all. Deliberately produces no composite -- that is Lauren's own design
    decision, not an omission here.

    Each of the 7 measures is validated independently: one malformed measure is recorded as
    a fault and does not block the others from being read. An unsupported claim (a level
    above 1 with no matching quote) is withheld entirely (level -> None, unsupported ->
    True) rather than guessed down to a number -- the same "don't invent it" principle as
    Invented elsewhere in this project, just applied to a claim instead of a detection."""
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "reply was not the expected JSON", "measures": {}}

    result = {"ok": True, "error": "", "measures": {}}
    combined_text = f"{q1_text or ''}\n{q2_text or ''}"
    bad_measures = []

    for crit in FIA_NF_MEASURES + FIA_LADDER_MEASURES:
        item = parsed.get(crit)
        if not isinstance(item, dict) or "level" not in item:
            bad_measures.append(crit)
            continue
        raw_level = item["level"]
        quote = str(item.get("quote", ""))
        entry = {"level": None, "quote": quote, "unsupported": False}
        if raw_level == "NF":
            if crit in FIA_NF_MEASURES:
                entry["level"] = "NF"
            else:
                entry["error"] = "level is neither a valid number nor NF"
        else:
            try:
                lvl = int(raw_level)
            except (TypeError, ValueError):
                lvl = None
            if lvl not in (1, 2, 3, 4, 5):
                entry["error"] = "level is neither a valid number nor NF"
            elif lvl > 1 and not evidence_in_response(quote, combined_text):
                entry["unsupported"] = True  # can't verify it, so withhold it -- not a guess
            else:
                entry["level"] = lvl
        result["measures"][crit] = entry

    m4 = parsed.get("measure4_clues_highlighted")
    if not isinstance(m4, dict) or not isinstance(m4.get("matched_ids"), list):
        bad_measures.append("measure4_clues_highlighted")
    else:
        key_ids = {s["id"] for s in key["snippets"]}
        matched, invented = [], []
        for mid in m4["matched_ids"]:
            if not isinstance(mid, str):
                continue
            target = invented if mid not in key_ids else matched
            if mid not in target:
                target.append(mid)
        result["measures"]["measure4_clues_highlighted"] = {
            "count": len(matched), "max_count": len(key["snippets"]),
            "matched_ids": matched, "invented_ids": invented,
        }

    m5 = parsed.get("measure5_feelings")
    if not isinstance(m5, dict):
        bad_measures.append("measure5_feelings")
    else:
        feelings, unsupported_quotes = {}, []
        for char_key in ("partner", "narrator"):
            entries = m5.get(char_key)
            kept = []
            if isinstance(entries, list):
                for e in entries:
                    if not isinstance(e, dict):
                        continue
                    q = str(e.get("quote", ""))
                    if evidence_in_response(q, combined_text):
                        kept.append({"quote": q, "reading": str(e.get("reading", ""))})
                    else:
                        unsupported_quotes.append(q)
            feelings[char_key] = kept
        feelings["unsupported_quotes"] = unsupported_quotes
        result["measures"]["measure5_feelings"] = feelings

    if bad_measures:
        result["ok"] = False
        result["error"] = f"malformed or missing: {', '.join(bad_measures)}"

    return result


def check_reasoning(parsed, response_text: str, strict: bool = True) -> dict:
    """Layer B. Four criteria worth one point each (0-4).

    strict=True: a criterion only counts if the scorer also quotes exact words from the answer.
    A criterion marked met without a findable quote is flagged and not counted.
    """
    result = {"ok": False, "flags": {}, "unsupported": [], "score": 0, "error": ""}
    if not isinstance(parsed, dict):
        result["error"] = "reply was not the expected JSON"
        return result
    for crit in REASONING_CRITERIA:
        item = parsed.get(crit)
        if not isinstance(item, dict) or not isinstance(item.get("met"), bool):
            result["error"] = f"criterion {crit} missing or malformed"
            return result
        met = item["met"]
        if met and strict and not evidence_in_response(str(item.get("quote", "")), response_text):
            result["unsupported"].append(crit)
            met = False
        result["flags"][crit] = met
    result["score"] = sum(result["flags"].values())
    result["ok"] = True
    return result


# ---------------------------------------------------------------- FIA PDF-only rubric
# A third FIA variant: uses ONLY FIA-rubric-and-visuals.pdf's exact wording, with three
# real differences from the earlier fia_v1/fia_v2 variants, all requested directly:
#   1. Measures 1 and 2 can carry MULTIPLE levels at once (e.g. the person offered two
#      explanations) -- "levels" is a list, not a single value.
#   2. Every evidence quote must come from the READER'S OWN WORDS (their prediction and
#      their comments on each highlight) and never from the highlighted STORY TEXT itself.
#      The two are kept in separate strings on purpose so this is actually enforceable,
#      not just an instruction the model might ignore.
#   3. Measure 4 (clues highlighted) is computed ENTIRELY IN CODE from the person's real
#      highlighted passages, matched against the key by simple text containment in both
#      directions -- the model is never asked for it and never trusted with it, which also
#      satisfies "don't count things only mentioned in the comments" by construction.
FIA_PDF_NF_MEASURES = ["measure1_partner_behaviour", "measure2_narrator_response"]
FIA_PDF_SINGLE_MEASURES = ["measure3_pattern_recognition", "measure6_reasoning", "measure7_circumstances"]
FIA_PDF_STANCES = {"empathy", "concern", "judgement", "contempt", "unclear"}


def _fia_pdf_clue_matches(key: dict, highlight_quotes: list[str]) -> dict:
    """Measure 4, computed in code. A key snippet counts if its quote appears inside a
    highlight, or the highlight appears inside it (both directions, per the project's
    existing matching rule) -- never from anything the person only wrote in a comment."""
    matched = []
    norm_highlights = [norm(h) for h in (highlight_quotes or []) if h]
    for s in key["snippets"]:
        nq = norm(s["quote"])
        if not nq:
            continue
        for nh in norm_highlights:
            if nh and (nq in nh or nh in nq):
                if s["id"] not in matched:
                    matched.append(s["id"])
                break
    return {"count": len(matched), "max_count": len(key["snippets"]), "matched_ids": matched}


def check_fia_rubric_pdf(parsed, key: dict, q1_text: str, explanations_text: str,
                          highlight_quotes: list[str]) -> dict:
    """FIA-rubric-and-visuals.pdf, word for word, nothing from the longer scoring package
    or the example pages. See the module docstring above for the three real differences
    from the earlier FIA variants."""
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "reply was not the expected JSON", "measures": {}}

    result = {"ok": True, "error": "", "measures": {}}
    own_words = f"{q1_text or ''}\n{explanations_text or ''}"
    bad_measures = []

    for crit in FIA_PDF_NF_MEASURES:
        item = parsed.get(crit)
        if not isinstance(item, dict) or not isinstance(item.get("levels"), list) or not item["levels"]:
            bad_measures.append(crit)
            continue
        kept = []
        for entry in item["levels"]:
            if not isinstance(entry, dict) or "level" not in entry:
                continue
            raw_level = entry["level"]
            quote = str(entry.get("quote", ""))
            if raw_level == "NF":
                kept.append({"level": "NF", "quote": "", "unsupported": False})
                continue
            try:
                lvl = int(raw_level)
            except (TypeError, ValueError):
                continue
            if lvl not in (1, 2, 3, 4, 5):
                continue
            unsupported = lvl > 1 and not evidence_in_response(quote, own_words)
            kept.append({"level": (None if unsupported else lvl), "quote": quote, "unsupported": unsupported})
        if not kept:
            bad_measures.append(crit)
            continue
        result["measures"][crit] = {"entries": kept}

    for crit in FIA_PDF_SINGLE_MEASURES:
        item = parsed.get(crit)
        if not isinstance(item, dict) or "level" not in item:
            bad_measures.append(crit)
            continue
        quote = str(item.get("quote", ""))
        try:
            lvl = int(item["level"])
        except (TypeError, ValueError):
            bad_measures.append(crit)
            continue
        if lvl not in (1, 2, 3, 4, 5):
            bad_measures.append(crit)
            continue
        unsupported = lvl > 1 and not evidence_in_response(quote, own_words)
        result["measures"][crit] = {
            "level": (1 if unsupported else lvl), "quote": quote, "unsupported": unsupported,
        }

    m5 = parsed.get("measure5_feelings")
    if not isinstance(m5, dict):
        bad_measures.append("measure5_feelings")
    else:
        feelings, unsupported_quotes = {}, []
        for char_key in ("partner", "narrator"):
            entries = m5.get(char_key)
            kept = []
            if isinstance(entries, list):
                for e in entries:
                    if not isinstance(e, dict):
                        continue
                    q = str(e.get("quote", ""))
                    stance = str(e.get("stance", "")).strip().lower()
                    if stance not in FIA_PDF_STANCES:
                        stance = "unclear"
                    if evidence_in_response(q, own_words):
                        kept.append({"quote": q, "stance": stance})
                    else:
                        unsupported_quotes.append(q)
            feelings[char_key] = kept
        feelings["unsupported_quotes"] = unsupported_quotes
        result["measures"]["measure5_feelings"] = feelings

    # Never from the model -- computed directly from the person's real highlighted text.
    result["measures"]["measure4_clues_highlighted"] = _fia_pdf_clue_matches(key, highlight_quotes)

    if bad_measures:
        result["ok"] = False
        result["error"] = f"malformed or missing: {', '.join(bad_measures)}"

    return result