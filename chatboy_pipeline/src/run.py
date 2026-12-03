"""Command line for the scoring pipeline.

  python -m src.run prepare  --scenario S-001
  python -m src.run template --scenario S-001 --n 30
  python -m src.run score    --version MOCK --scenario S-001 --repeats 3
  python -m src.run evaluate --run runs/<folder> --benchmark benchmark_annotated.csv
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import versions
from .llm import make_llm
from . import notion_export, notion_source
from .data import (DETECTION, JUDGEMENT, key_warnings, load_key, load_responses, load_v13_responses,
                    load_v13_people, load_v13_people_split)
from .prompts import detection_prompt, reasoning_prompt, holistic_prompt, fia_prompt, fia_pdf_prompt
from .validate import (check_detection, check_reasoning, parse_json, weighted_detection_score,
                        check_holistic, check_fia_rubric, FIA_NF_MEASURES, FIA_LADDER_MEASURES,
                        check_fia_rubric_pdf)
ROOT = Path(__file__).resolve().parent.parent


def add_data_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--scenario", required=True, help="Scenario ID in scenarios.csv, e.g. S-001")
    p.add_argument("--scenarios-csv", default=str(ROOT / "data" / "scenarios.csv"))
    p.add_argument("--snippets-csv", default=str(ROOT / "data" / "scenario_snippets.csv"))
    p.add_argument("--responses-csv", default=str(ROOT / "data" / "Responses_Reshaped_for_Notion.csv"))
    p.add_argument("--id-prefix", default="S-002",
                   help="Prefix for response titles, to match what is already in Notion (default S-002)")
    p.add_argument("--source", choices=["csv", "export", "notion", "v13json"], default="csv",
                   help="csv = the file in data/. export = CSVs you exported from Notion by hand (needs no Notion "
                        "permissions). notion = the live Notion API (needs an integration token). "
                        "v13json = a batch exported from the V13 two-question prototype.")
    p.add_argument("--v13-json", default=str(ROOT / "data" / "v13_batch_2026-11-04.json"),
                   help="v13json mode: path to the prototype export, one JSON record per person")
    p.add_argument("--notion-responses-csv", default=str(ROOT / "data" / "notion_responses.csv"),
                   help="export mode: the Responses table exported from Notion")
    p.add_argument("--notion-versions-csv", default=str(ROOT / "data" / "notion_test_versions.csv"),
                   help="export mode: the Test Versions table exported from Notion")
    p.add_argument("--only-source", default="",
                   help="Notion only: keep rows whose Source equals this, e.g. 'Real user'")


def load_everything(args):
    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)
    if args.source == "export":
        resp = notion_export.load_for_cli(args.notion_responses_csv, args.notion_versions_csv,
                                          args.id_prefix, args.only_source or None)
    elif args.source == "notion":
        resp = notion_source.load_responses_notion(args.id_prefix, args.only_source or None)
    elif args.source == "v13json":
        resp = load_v13_responses(args.v13_json, args.scenario)
    else:
        resp = load_responses(args.responses_csv, args.id_prefix)
    mismatched = sorted(set(resp["csv_scenario_id"]) - {args.scenario})
    if mismatched:
        print(f"WARNING: the responses file labels these responses {mismatched}, but you are scoring against "
              f"{args.scenario}. Make sure that is the scenario the respondents actually read.", file=sys.stderr)
    return key, resp


# ---------------------------------------------------------------- prepare
def cmd_prepare(args) -> None:
    key, resp = load_everything(args)
    print(f"Scenario {key['scenario_id']}: {len(key['snippets'])} snippets, "
          f"{len(key['scenario_text'].split())} words")
    kinds = pd.Series([k for s in key["snippets"] for k in s["kinds"]]).value_counts()
    print("Signal types:", kinds.to_dict())
    context_only = [s["quote"] for s in key["snippets"] if s["kinds"] == ["Cultural/Demographic Information"]]
    print("Context-only snippets (not red flags):", context_only)
    warns = key_warnings(key)
    print("Key warnings:", warns if warns else "none")
    print(f"Responses: {len(resp)} rows, evidence sets {resp['evidence_set'].value_counts().to_dict()}")
    print(resp.groupby(["question_code", "layer"], sort=False).size().to_string())
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    (out / f"key_{key['scenario_id']}.json").write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote build/key_{key['scenario_id']}.json")


# ---------------------------------------------------------------- template
def cmd_template(args) -> None:
    """Blank benchmark sheet for human annotation. Contains NO scorer output, so people read first."""
    _, resp = load_everything(args)
    det = resp[resp["layer"] == "A"].copy()
    det["band"] = pd.qcut(det["n_words"].rank(method="first"), 3, labels=["thin", "middle", "rich"])
    picks = []
    groups = [g.sample(frac=1, random_state=7) for _, g in det.groupby("band", observed=True)]
    i = 0
    while len(picks) < min(args.n, len(det)):
        g = groups[i % len(groups)]
        pos = i // len(groups)
        if pos < len(g):
            picks.append(g.iloc[pos])
        i += 1
        if i > 10 * len(det):
            break
    out = pd.DataFrame(picks)[["response_id", "question_code", "response_text"]].sort_values("response_id")
    out["human_caught_ids"] = ""
    out["annotator"] = ""
    out["notes"] = ""
    path = ROOT / "benchmark_template.csv"
    out.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"Wrote {path.name} with {len(out)} responses spread across thin, middle and rich lengths.")
    print("Fill human_caught_ids with snippet IDs separated by semicolons BEFORE looking at any scorer output.")


# ---------------------------------------------------------------- score
def cmd_score(args) -> None:
    cfg = versions.load_version(args.version)
    versions.check_and_register(cfg)
    key, resp = load_everything(args)
    key_ids = {s["id"] for s in key["snippets"]}

    if args.questions:
        resp = resp[resp["question_code"].isin(args.questions.split(","))]
    if not args.allow_validation:
        held_back = (resp["evidence_set"] == "Validation").sum()
        resp = resp[resp["evidence_set"] != "Validation"]
        if held_back:
            print(f"Skipped {held_back} Validation responses (use --allow-validation only for the final run).")
    if args.limit:
        resp = resp.head(args.limit)
    if resp.empty:
        sys.exit("No responses to score.")

    llm = make_llm(cfg)
    rows, raw = [], []
    for n, (_, r) in enumerate(resp.iterrows(), 1):
        runs = []
        for k in range(args.repeats):
            if r["layer"] == "A":
                system, user = detection_prompt(cfg, key, r["question_code"], r["response_text"])
            else:
                system, user = reasoning_prompt(cfg, key, r["question_code"], r["response_text"])
            text = llm.complete(system, user, {"key": key, "response": r["response_text"], "layer": r["layer"]})
            parsed = parse_json(text)
            if r["layer"] == "A":
                res = check_detection(parsed, key_ids, r["response_text"])
            else:
                res = check_reasoning(parsed, r["response_text"], strict=cfg.get("strict_evidence", True))
            runs.append(res)
            raw.append({"response_id": r["response_id"], "run": k + 1, "raw_reply": text, "checked": res})
        first = runs[0]
        if args.repeats > 1:
            if r["layer"] == "A":
                matched = all(set(x["caught_ids"]) == set(first["caught_ids"]) and
                              set(x["invented_ids"]) == set(first["invented_ids"]) for x in runs)
            else:
                matched = all(x["flags"] == first["flags"] for x in runs)
        else:
            matched = None
        base = {"response_id": r["response_id"], "participant_code": r["participant_code"],
                "question_code": r["question_code"], "layer": r["layer"], "evidence_set": r["evidence_set"],
                "n_words": r["n_words"], "scorer_version": cfg["version"], "ok": first["ok"],
                "error": first["error"],
                "repeat_matched": "" if matched is None else ("Yes" if matched else "No")}
        if r["layer"] == "A":
            w = weighted_detection_score(first, key)
            base.update(caught=first["n_caught"], invented=first["n_invented"],
                        unsupported_evidence=first["n_unsupported_evidence"],
                        caught_ids=";".join(first["caught_ids"]), invented_ids=";".join(first["invented_ids"]),
                        reasoning_score="",
                        weighted_caught=w["weighted_caught"], max_weighted_score=w["max_weighted_score"],
                        weighted_pct=w["pct"], band=w["band"])
        else:
            base.update(caught="", invented="", unsupported_evidence=len(first["unsupported"]),
                        caught_ids="", invented_ids="", reasoning_score=first["score"] if first["ok"] else "",
                        weighted_caught="", max_weighted_score="", weighted_pct="", band="")
        rows.append(base)
        if n % 10 == 0:
            print(f"  scored {n}/{len(resp)}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "runs" / f"{cfg['version']}_{stamp}"
    out.mkdir(parents=True)
    results = pd.DataFrame(rows)
    results.to_csv(out / "results.csv", index=False, encoding="utf-8")
    with open(out / "raw.jsonl", "w", encoding="utf-8") as f:
        for item in raw:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    meta = {k: v for k, v in cfg.items() if k != "prompts"}
    meta.update(scenario=args.scenario, repeats=args.repeats, run_at=stamp, n_responses=len(resp),
                prompts=cfg["prompts"])
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    # CSV shaped for the Scores table in Notion (detection rows only: Caught and Invented)
    det = results[results["layer"] == "A"]
    pd.DataFrame({
        "Scores": det["response_id"] + " / " + det["scorer_version"],
        "Response": det["response_id"],
        "Scorer version": det["scorer_version"],
        "Caught": det["caught"],
        "Invented": det["invented"],
        "Repeat run matched": det["repeat_matched"],
    }).to_csv(out / "notion_scores.csv", index=False, encoding="utf-8-sig")

    versions.lock(cfg)
    summarise(results)
    print(f"\nWrote {out.relative_to(ROOT)}  (version {cfg['version']} is now locked)")


def _rank_corr(a: pd.Series, b: pd.Series) -> float:
    return float(a.rank().corr(b.rank()))


def summarise(results: pd.DataFrame) -> None:
    """Invented first, as the workspace rules say."""
    det = results[results["layer"] == "A"].copy()
    if not det.empty:
        det["caught"], det["invented"] = det["caught"].astype(int), det["invented"].astype(int)
        print("\nINVENTED (check this first)")
        print(f"  responses with any invented ID: {(det['invented'] > 0).sum()} of {len(det)}"
              f"   total invented: {det['invented'].sum()}")
        print(f"  claims whose evidence quote is not in the response: {det['unsupported_evidence'].astype(int).sum()}")
        print(f"  replies that were not valid: {(~det['ok']).sum()}")
        print("\nCAUGHT by question (Layer A)")
        print(det.groupby("question_code", sort=False)
                 .agg(n=("caught", "size"), mean_caught=("caught", "mean"), max_caught=("caught", "max"),
                      mean_invented=("invented", "mean")).round(2).to_string())
        det["weighted_pct"] = pd.to_numeric(det["weighted_pct"], errors="coerce")
        print("\nWEIGHTED SCORE by response (band counts)")
        print(det["band"].value_counts().reindex(["Missed", "Partial", "Solid", "Strong"]).fillna(0).astype(int).to_string())
        if det["caught"].nunique() > 1 and len(det) > 3:
            print(f"\nSanity check, not validity: rank correlation of caught with response length = "
                  f"{_rank_corr(det['n_words'], det['caught']):.2f}")
    judge = results[results["layer"] == "B"]
    if not judge.empty:
        j = judge.copy()
        j["reasoning_score"] = pd.to_numeric(j["reasoning_score"], errors="coerce")
        print("\nREASONING SCORE by question (Layer B, 0 to 4)")
        print(j.groupby("question_code", sort=False)
                .agg(n=("reasoning_score", "size"), mean=("reasoning_score", "mean"),
                     unsupported=("unsupported_evidence", "sum")).round(2).to_string())
    rep = results[results["repeat_matched"] != ""]
    if not rep.empty:
        print(f"\nREPEAT RUNS: {(rep['repeat_matched'] == 'Yes').sum()} of {len(rep)} responses scored identically every run")
        print("  If this is below 100%, fix that before looking at any other number.")


# ---------------------------------------------------------------- evaluate
def cmd_evaluate(args) -> None:
    run = Path(args.run)
    res = pd.read_csv(run / "results.csv", dtype=str, keep_default_na=False)
    bm = pd.read_csv(args.benchmark, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    bm = bm[bm["human_caught_ids"].str.strip() != ""]
    if bm.empty:
        sys.exit("The benchmark has no annotated rows (human_caught_ids is empty).")
    m = bm.merge(res[res["layer"] == "A"], on="response_id", how="inner")
    split = lambda s: {x.strip() for x in s.split(";") if x.strip()}
    rows = []
    for _, r in m.iterrows():
        human, model = split(r["human_caught_ids"]), split(r["caught_ids"])
        tp = len(human & model)
        rows.append({"response_id": r["response_id"], "human": len(human), "scorer": len(model), "both": tp,
                     "precision": tp / len(model) if model else (1.0 if not human else 0.0),
                     "recall": tp / len(human) if human else 1.0,
                     "exact_match": human == model})
    d = pd.DataFrame(rows)
    print(f"Compared {len(d)} annotated responses against {run.name}")
    print(f"  mean precision {d['precision'].mean():.2f}   mean recall {d['recall'].mean():.2f}   "
          f"exact set match {d['exact_match'].mean():.0%}")
    d.to_csv(run / "benchmark_comparison.csv", index=False)
    print(f"  wrote {run.name}/benchmark_comparison.csv")


def cmd_score_holistic(args) -> None:
    """The six-criterion holistic rubric: scores a person's Q1 + Q2 together as one
    combined answer, instead of two separate layers. Scenario-generic -- pass any
    --scenario and it reads that scenario's own text and Golden Snippets, nothing here
    is specific to one scenario."""
    cfg = versions.load_version(args.version)
    versions.check_and_register(cfg)
    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)
    people = load_v13_people(args.v13_json)
    if args.limit:
        people = people[: args.limit]
    if not people:
        sys.exit("No people to score.")

    llm = make_llm(cfg)
    rows, raw = [], []
    for n, person in enumerate(people, 1):
        runs = []
        for k in range(args.repeats):
            system, user = holistic_prompt(cfg, key, person["q1_text"], person["q2_text"])
            combined = f"{person['q1_text']}\n{person['q2_text']}"
            text = llm.complete(system, user, {"key": key, "response": combined, "layer": "HOLISTIC"})
            parsed = parse_json(text)
            res = check_holistic(parsed, key, person["q1_text"], person["q2_text"])
            runs.append(res)
            raw.append({"code": person["code"], "run": k + 1, "raw_reply": text, "checked": res})
        first = runs[0]
        if args.repeats > 1:
            matched = all(x["scores"] == first["scores"] for x in runs)
        else:
            matched = None
        row = {
            "code": person["code"], "ok": first["ok"], "error": first["error"],
            "total": first["total"], "max_total": first["max_total"],
            "noticing_invented": len(first["noticing_invented_ids"]),
            "repeat_matched": "" if matched is None else ("Yes" if matched else "No"),
        }
        row.update(first["scores"])
        rows.append(row)
        if n % 5 == 0:
            print(f"  scored {n}/{len(people)}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "runs" / f"{cfg['version']}_holistic_{stamp}"
    out.mkdir(parents=True)
    results = pd.DataFrame(rows)
    results.to_csv(out / "results.csv", index=False, encoding="utf-8")
    with open(out / "raw.jsonl", "w", encoding="utf-8") as f:
        for item in raw:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    meta = {k: v for k, v in cfg.items() if k != "prompts"}
    meta.update(scenario=args.scenario, repeats=args.repeats, run_at=stamp,
                n_people=len(people), prompts=cfg["prompts"])
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    versions.lock(cfg)

    print("\nHOLISTIC RUBRIC SUMMARY (max 12: 2 points each on 6 criteria)")
    print(f"  people scored: {len(results)}   invalid replies: {(~results['ok']).sum()}")
    print(f"  invented IDs under 'noticing' (check this first): {results['noticing_invented'].sum()}")
    cols = ["code", "noticing", "staying_with_story", "harmless_vs_signal",
            "evidence_conclusion", "alternative_explanations", "open_to_change", "total"]
    print(results[cols].to_string(index=False))
    rep = results[results["repeat_matched"] != ""]
    if not rep.empty:
        print(f"\nREPEAT RUNS: {(rep['repeat_matched'] == 'Yes').sum()} of {len(rep)} people scored identically every run")
        print("  If this is below 100%, fix that before trusting any other number.")
    print(f"\nWrote {out.relative_to(ROOT)}  (version {cfg['version']} is now locked)")


def cmd_score_fia(args) -> None:
    """Lauren's 7-measure FIA scoring package. Deliberately produces NO composite score --
    her document is explicit that averaging these columns destroys what the instrument
    measures, so this writes one row per person with every measure kept separate."""
    cfg = versions.load_version(args.version)
    versions.check_and_register(cfg)
    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)
    people = load_v13_people(args.v13_json)
    if args.limit:
        people = people[: args.limit]
    if not people:
        sys.exit("No people to score.")

    llm = make_llm(cfg)
    rows, raw = [], []
    for n, person in enumerate(people, 1):
        runs = []
        for k in range(args.repeats):
            system, user = fia_prompt(cfg, key, person["q1_text"], person["q2_text"])
            combined = f"{person['q1_text']}\n{person['q2_text']}"
            text = llm.complete(system, user, {"key": key, "response": combined, "layer": "FIA"})
            parsed = parse_json(text)
            res = check_fia_rubric(parsed, key, person["q1_text"], person["q2_text"])
            runs.append(res)
            raw.append({"code": person["code"], "run": k + 1, "raw_reply": text, "checked": res})

        first = runs[0]
        m = first["measures"]
        if args.repeats > 1:
            # Measure 5 is qualitative free text -- natural wording variation across
            # repeats is expected and is not a reliability problem, so it is left out of
            # this check. Every numbered or counted measure is compared exactly.
            def _signature(res):
                mm = res["measures"]
                sig = {}
                for name in FIA_NF_MEASURES + FIA_LADDER_MEASURES:
                    sig[name] = (mm.get(name, {}).get("level"), mm.get(name, {}).get("unsupported"))
                sig["measure4"] = (mm.get("measure4_clues_highlighted", {}).get("count"),
                                    tuple(sorted(mm.get("measure4_clues_highlighted", {}).get("invented_ids", []))))
                return sig
            first_sig = _signature(first)
            matched = all(_signature(r) == first_sig for r in runs)
        else:
            matched = None

        row = {
            "code": person["code"], "ok": first["ok"], "error": first["error"],
            "repeat_matched": "" if matched is None else ("Yes" if matched else "No"),
            "m1_level": m.get("measure1_partner_behaviour", {}).get("level"),
            "m1_unsupported": m.get("measure1_partner_behaviour", {}).get("unsupported"),
            "m2_level": m.get("measure2_narrator_response", {}).get("level"),
            "m2_unsupported": m.get("measure2_narrator_response", {}).get("unsupported"),
            "m3_level": m.get("measure3_pattern_recognition", {}).get("level"),
            "m3_unsupported": m.get("measure3_pattern_recognition", {}).get("unsupported"),
            "m4_count": m.get("measure4_clues_highlighted", {}).get("count"),
            "m4_max": m.get("measure4_clues_highlighted", {}).get("max_count"),
            "m4_invented": len(m.get("measure4_clues_highlighted", {}).get("invented_ids", [])),
            "m5_partner_quotes": len(m.get("measure5_feelings", {}).get("partner", [])),
            "m5_narrator_quotes": len(m.get("measure5_feelings", {}).get("narrator", [])),
            "m6_level": m.get("measure6_reasoning", {}).get("level"),
            "m6_unsupported": m.get("measure6_reasoning", {}).get("unsupported"),
            "m7_level": m.get("measure7_circumstances", {}).get("level"),
            "m7_unsupported": m.get("measure7_circumstances", {}).get("unsupported"),
        }
        rows.append(row)
        if n % 5 == 0:
            print(f"  scored {n}/{len(people)}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "runs" / f"{cfg['version']}_fia_{stamp}"
    out.mkdir(parents=True)
    results = pd.DataFrame(rows)
    results.to_csv(out / "results.csv", index=False, encoding="utf-8")
    with open(out / "raw.jsonl", "w", encoding="utf-8") as f:
        for item in raw:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    meta = {k: v for k, v in cfg.items() if k != "prompts"}
    meta.update(scenario=args.scenario, repeats=args.repeats, run_at=stamp,
                n_people=len(people), prompts=cfg["prompts"])
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    versions.lock(cfg)

    print("\nFIA SCORING PACKAGE SUMMARY (7 independent measures, never averaged)")
    print(f"  people scored: {len(results)}   invalid replies: {(~results['ok']).sum()}")
    print(f"  invented clue IDs under measure 4 (check this first): {results['m4_invented'].sum()}")
    print(results[["code", "m1_level", "m2_level", "m3_level", "m4_count", "m6_level", "m7_level"]].to_string(index=False))
    rep = results[results["repeat_matched"] != ""]
    if not rep.empty:
        print(f"\nREPEAT RUNS: {(rep['repeat_matched'] == 'Yes').sum()} of {len(rep)} people scored identically every run (Measure 5 excluded, it is qualitative)")
    print(f"\nWrote {out.relative_to(ROOT)}  (version {cfg['version']} is now locked)")


def cmd_score_fia_pdf(args) -> None:
    """FIA-rubric-and-visuals.pdf only, word for word. See check_fia_rubric_pdf's
    docstring for the three real differences from the earlier fia_v1/fia_v2 variants:
    multi-frame levels on measures 1/2, evidence restricted to the reader's own words,
    and measure4 computed in code from the real highlighted text."""
    cfg = versions.load_version(args.version)
    versions.check_and_register(cfg)
    key = load_key(args.scenarios_csv, args.snippets_csv, args.scenario)
    people = load_v13_people_split(args.v13_json)
    if args.limit:
        people = people[: args.limit]
    if not people:
        sys.exit("No people to score.")

    llm = make_llm(cfg)
    rows, raw = [], []
    for n, person in enumerate(people, 1):
        system, user = fia_pdf_prompt(cfg, key, person["q1_text"], person["highlight_quotes"],
                                       person["explanations_text"])
        combined = f"{person['q1_text']}\n{person['explanations_text']}"
        text = llm.complete(system, user, {"key": key, "response": combined, "layer": "FIA_PDF"})
        parsed = parse_json(text)
        res = check_fia_rubric_pdf(parsed, key, person["q1_text"], person["explanations_text"],
                                    person["highlight_quotes"])
        raw.append({"code": person["code"], "raw_reply": text, "checked": res})

        m = res["measures"]

        def _fmt_nf(crit):
            item = m.get(crit)
            if not item:
                return None
            parts = [str(e["level"]) for e in item["entries"] if e["level"] is not None]
            return ";".join(parts) if parts else None

        m4 = m.get("measure4_clues_highlighted", {})
        row = {
            "code": person["code"], "ok": res["ok"], "error": res["error"],
            "m1_level": _fmt_nf("measure1_partner_behaviour"),
            "m2_level": _fmt_nf("measure2_narrator_response"),
            "m3_level": m.get("measure3_pattern_recognition", {}).get("level"),
            "m3_unsupported": m.get("measure3_pattern_recognition", {}).get("unsupported"),
            "m4_count": m4.get("count"), "m4_max": m4.get("max_count"),
            "m5_partner_quotes": len(m.get("measure5_feelings", {}).get("partner", [])),
            "m5_narrator_quotes": len(m.get("measure5_feelings", {}).get("narrator", [])),
            "m6_level": m.get("measure6_reasoning", {}).get("level"),
            "m6_unsupported": m.get("measure6_reasoning", {}).get("unsupported"),
            "m7_level": m.get("measure7_circumstances", {}).get("level"),
            "m7_unsupported": m.get("measure7_circumstances", {}).get("unsupported"),
        }
        rows.append(row)
        if n % 5 == 0:
            print(f"  scored {n}/{len(people)}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "runs" / f"{cfg['version']}_{stamp}"
    out.mkdir(parents=True)
    results = pd.DataFrame(rows)
    results.to_csv(out / "results.csv", index=False, encoding="utf-8")
    with open(out / "raw.jsonl", "w", encoding="utf-8") as f:
        for item in raw:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    meta = {k: v for k, v in cfg.items() if k != "prompts"}
    meta.update(scenario=args.scenario, run_at=stamp, n_people=len(people), prompts=cfg["prompts"])
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    versions.lock(cfg)

    print("\nFIA PDF-ONLY RUBRIC SUMMARY (word for word from FIA-rubric-and-visuals.pdf)")
    print(f"  people scored: {len(results)}   invalid replies: {(~results['ok']).sum()}")
    print(results[["code", "m1_level", "m2_level", "m3_level", "m4_count", "m6_level", "m7_level"]].to_string(index=False))
    print(f"\nWrote {out.relative_to(ROOT)}  (version {cfg['version']} is now locked)")


def cmd_compare_fia(args) -> None:
    """Lauren's literal ask: do different scorers (different models, or a human) reach the
    same result. Loads two or more score-fia runs and reports, per measure, how often they
    agreed -- this is the actual reliability check her document says was never finished."""
    runs = []
    for path in args.runs.split(","):
        df = pd.read_csv(ROOT / path / "results.csv", dtype=str, keep_default_na=False)
        runs.append(df.set_index("code"))

    common_codes = set(runs[0].index)
    for r in runs[1:]:
        common_codes &= set(r.index)
    if not common_codes:
        sys.exit("No codes in common across the given runs -- did they score the same people?")

    ladder_cols = ["m1_level", "m2_level", "m3_level", "m6_level", "m7_level"]
    print(f"Comparing {len(runs)} runs across {len(common_codes)} people in common\n")
    for col in ladder_cols:
        agree = 0
        for code in common_codes:
            values = {r.loc[code, col] for r in runs}
            if len(values) == 1:
                agree += 1
        print(f"  {col}: {agree}/{len(common_codes)} runs agreed exactly ({agree / len(common_codes):.0%})")

    agree = 0
    for code in common_codes:
        values = {r.loc[code, "m4_count"] for r in runs}
        if len(values) == 1:
            agree += 1
    print(f"  m4_count: {agree}/{len(common_codes)} runs agreed exactly ({agree / len(common_codes):.0%})")
    print("\nMeasure 5 is qualitative and is not compared here -- compare its quotes by hand.")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare"); add_data_args(p); p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("template"); add_data_args(p); p.add_argument("--n", type=int, default=30); p.set_defaults(fn=cmd_template)
    p = sub.add_parser("score"); add_data_args(p)
    p.add_argument("--version", required=True, help="Scorer version name, e.g. V1")
    p.add_argument("--repeats", type=int, default=1, help="Runs per response; 3 or more checks reproducibility")
    p.add_argument("--questions", default="", help="Comma list, e.g. Q1,Q13. Default: all")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--allow-validation", action="store_true", help="Also score Validation responses")
    p.set_defaults(fn=cmd_score)
    p = sub.add_parser("score-holistic")
    p.add_argument("--scenario", required=True, help="Scenario ID in scenarios.csv, e.g. S-001")
    p.add_argument("--scenarios-csv", default=str(ROOT / "data" / "scenarios.csv"))
    p.add_argument("--snippets-csv", default=str(ROOT / "data" / "scenario_snippets.csv"))
    p.add_argument("--v13-json", default=str(ROOT / "data" / "v13_batch_2026-11-04.json"))
    p.add_argument("--version", required=True, help="A version file with holistic_system/holistic_user prompts")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(fn=cmd_score_holistic)
    p = sub.add_parser("score-fia")
    p.add_argument("--scenario", required=True, help="Scenario ID in scenarios.csv, e.g. S-001")
    p.add_argument("--scenarios-csv", default=str(ROOT / "data" / "scenarios.csv"))
    p.add_argument("--snippets-csv", default=str(ROOT / "data" / "scenario_snippets.csv"))
    p.add_argument("--v13-json", default=str(ROOT / "data" / "v13_batch_2026-11-04.json"))
    p.add_argument("--version", required=True, help="A version file with fia_system/fia_user prompts")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(fn=cmd_score_fia)
    p = sub.add_parser("score-fia-pdf")
    p.add_argument("--scenario", required=True, help="Scenario ID in scenarios.csv, e.g. S-001")
    p.add_argument("--scenarios-csv", default=str(ROOT / "data" / "scenarios.csv"))
    p.add_argument("--snippets-csv", default=str(ROOT / "data" / "scenario_snippets.csv"))
    p.add_argument("--v13-json", default=str(ROOT / "data" / "v13_batch_2026-11-04.json"))
    p.add_argument("--version", required=True, help="A version file with fia_pdf_system/fia_pdf_user prompts")
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(fn=cmd_score_fia_pdf)
    p = sub.add_parser("compare-fia")
    p.add_argument("--runs", required=True, help="Comma-separated run folder names under runs/, e.g. V1-fia-gemini_fia_...,V1-fia-anthropic_fia_...")
    p.set_defaults(fn=cmd_compare_fia)
    p = sub.add_parser("evaluate")
    p.add_argument("--run", required=True); p.add_argument("--benchmark", required=True); p.set_defaults(fn=cmd_evaluate)
    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except notion_source.NotionError as e:
        sys.exit(f"Notion problem: {e}")
    except (FileNotFoundError, ValueError) as e:
        sys.exit(f"Problem: {e}")


if __name__ == "__main__":
    main()