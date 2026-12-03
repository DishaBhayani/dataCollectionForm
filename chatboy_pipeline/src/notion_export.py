"""Read the responses from CSV files you export by hand from Notion. Needs no Notion permissions.

How to export (each table separately):
  open the table -> ... menu -> Export -> format "Markdown & CSV", Include subpages OFF -> unzip -> use the .csv inside.
You need two tables: Responses and Test Versions.

Notion writes a linked cell as the linked page's title followed by its web address in brackets, for example
  T1 S-002: What do you notice (https://www.notion.so/...)
so those addresses are stripped before matching.
"""
from __future__ import annotations

import re
import sys

import pandas as pd

from .data import layer_of
from .notion_source import (EVIDENCE_SET, PARTICIPANT, RESPONSE_TEXT, RESPONSE_TITLE, SOURCE,
                            TEST_VERSION_REL, VERSION_QUESTION, VERSION_TITLE, question_code_for)

URL_IN_BRACKETS = re.compile(r"\s*\(https?://[^)]*\)")


def clean_link(cell: str) -> str:
    return URL_IN_BRACKETS.sub("", cell or "").strip()


def _read(path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def _need(df: pd.DataFrame, cols: list[str], what: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"The {what} CSV has no column(s) {missing}. It has: {list(df.columns)}")


def _row_number(title: str) -> int:
    m = re.search(r"R(\d+)\s*$", title.strip())
    return int(m.group(1)) if m else 10**9


def load_responses_export(responses_csv, versions_csv, prefix: str,
                          only_source: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    resp, vers = _read(responses_csv), _read(versions_csv)
    _need(resp, [RESPONSE_TITLE, PARTICIPANT, RESPONSE_TEXT, TEST_VERSION_REL, EVIDENCE_SET, SOURCE], "Responses")
    _need(vers, [VERSION_TITLE, VERSION_QUESTION], "Test Versions")
    question_of = {clean_link(t): q for t, q in zip(vers[VERSION_TITLE], vers[VERSION_QUESTION])}

    rows, notes = [], []
    for _, r in resp.iterrows():
        title = r[RESPONSE_TITLE].strip()
        if not title.startswith(prefix + " "):
            continue
        text = r[RESPONSE_TEXT].strip()
        if not text:
            notes.append(f"{title}: no response text, skipped")
            continue
        if only_source and r[SOURCE].strip() != only_source:
            continue
        link = clean_link(r[TEST_VERSION_REL])
        if not link or re.search(r",\s*T\d+\b", link):
            notes.append(f"{title}: expected exactly one Test version, found {link!r}, skipped")
            continue
        wording = question_of.get(link)
        if wording is None:
            notes.append(f"{title}: Test version {link!r} is not in the Test Versions CSV, skipped")
            continue
        q = question_code_for(wording)
        if q is None:
            notes.append(f"{title}: the question text of {link!r} matches no known question, skipped")
            continue
        rows.append({
            "response_id": title, "participant_code": r[PARTICIPANT].strip(), "question_code": q,
            "layer": layer_of(q), "evidence_set": r[EVIDENCE_SET].strip(), "group": "", "timestamp": "",
            "csv_scenario_id": title.split()[0], "response_text": text, "source": r[SOURCE].strip(),
            "test_version": link,
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["_n"] = df["response_id"].map(_row_number)
        df = df.sort_values("_n", kind="stable").drop(columns="_n").reset_index(drop=True)
        df["n_words"] = df["response_text"].str.split().str.len()
    return df, notes


def load_for_cli(responses_csv, versions_csv, prefix: str, only_source: str | None) -> pd.DataFrame:
    df, notes = load_responses_export(responses_csv, versions_csv, prefix, only_source)
    for n in notes:
        print("NOTION EXPORT:", n, file=sys.stderr)
    if df.empty:
        raise ValueError(f"No usable responses with titles starting '{prefix} ' in {responses_csv}.")
    print(f"Read {len(df)} responses titled '{prefix} ...' from the Notion export.")
    return df
