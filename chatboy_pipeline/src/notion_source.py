"""Read the responses straight from the Notion databases (read only).

Setup (once):
  1. notion.so/my-integrations -> New integration -> copy the "Internal Integration Secret".
  2. Open the Responses database in Notion -> ... menu -> Connections -> add your integration.
     Do the same for the Test Versions database.
  3. Copy each database ID from its URL: the 32 characters before the "?" in
     https://www.notion.so/<workspace>/<DATABASE_ID>?v=...
  4. In the terminal set:  NOTION_TOKEN, NOTION_RESPONSES_DB, NOTION_TEST_VERSIONS_DB

Nothing here writes to Notion.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

import pandas as pd

from .data import layer_of, norm
from .prompts import QUESTIONS

API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"

# Property names exactly as they appear in the Team 2 databases
RESPONSE_TITLE = "Response"
PARTICIPANT = "Participant code"
RESPONSE_TEXT = "Response text"
TEST_VERSION_REL = "Test version"
EVIDENCE_SET = "Evidence set"
SOURCE = "Source"
VERSION_TITLE = "Test version"
VERSION_QUESTION = "The question"


class NotionError(RuntimeError):
    pass


def _post(path: str, token: str, body: dict) -> dict:
    data = json.dumps(body).encode("utf-8")
    for attempt in range(5):
        req = urllib.request.Request(
            API + path, data=data, method="POST",
            headers={"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION,
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            if e.code == 429:  # rate limited: wait and retry
                time.sleep(float(e.headers.get("Retry-After", "1")) + 0.5)
                continue
            if e.code in (401, 403):
                raise NotionError("Notion refused the request. Check NOTION_TOKEN, and that the database is "
                                  f"shared with your integration (Connections). Detail: {detail[:200]}")
            if e.code == 404:
                raise NotionError("Database not found. Check the database ID, and that it is shared with your "
                                  f"integration (Connections). Detail: {detail[:200]}")
            raise NotionError(f"Notion error {e.code}: {detail[:300]}")
    raise NotionError("Notion kept rate limiting the request. Try again in a minute.")


def query_all(db_id: str, token: str) -> list[dict]:
    pages, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        out = _post(f"/databases/{db_id}/query", token, body)
        pages.extend(out["results"])
        if not out.get("has_more"):
            return pages
        cursor = out["next_cursor"]
        time.sleep(0.35)  # stay under Notion's rate limit


# ----- reading properties from one page ------------------------------------
def _prop(page: dict, name: str) -> dict:
    props = page["properties"]
    if name not in props:
        raise KeyError(f"Property {name!r} not found. This database has: {sorted(props)}")
    return props[name]


def _plain(rich: list) -> str:
    return "".join(x.get("plain_text", "") for x in rich)


def get_title(page: dict, name: str) -> str:
    return _plain(_prop(page, name).get("title", []))


def get_text(page: dict, name: str) -> str:
    return _plain(_prop(page, name).get("rich_text", []))


def get_select(page: dict, name: str) -> str:
    sel = _prop(page, name).get("select")
    return sel["name"] if sel else ""


def get_relation_ids(page: dict, name: str) -> list[str]:
    return [x["id"] for x in _prop(page, name).get("relation", [])]


# ----- turning pages into the DataFrame the pipeline uses ------------------
def question_code_for(wording: str) -> str | None:
    """Match a Test Versions 'The question' text to a question code by its wording."""
    w = norm(wording)
    if not w:
        return None
    for code, text in QUESTIONS.items():
        if norm(text) == w:
            return code
    for code, text in QUESTIONS.items():  # tolerate a small edit at either end
        t = norm(text)
        if t in w or w in t:
            return code
    return None


def load_versions(token: str, db_id: str) -> dict[str, dict]:
    out = {}
    for page in query_all(db_id, token):
        out[page["id"]] = {"title": get_title(page, VERSION_TITLE),
                           "question": get_text(page, VERSION_QUESTION)}
    return out


def _row_number(title: str) -> int:
    m = re.search(r"R(\d+)\s*$", title.strip())
    return int(m.group(1)) if m else 10**9


def responses_from_pages(pages: list[dict], versions: dict[str, dict], prefix: str,
                         only_source: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    rows, notes = [], []
    for page in pages:
        title = get_title(page, RESPONSE_TITLE).strip()
        if not title.startswith(prefix + " "):
            continue  # another scenario's rows, or the empty rows at the top of the table
        text = get_text(page, RESPONSE_TEXT).strip()
        if not text:
            notes.append(f"{title}: no response text, skipped")
            continue
        src = get_select(page, SOURCE)
        if only_source and src != only_source:
            continue
        rel = get_relation_ids(page, TEST_VERSION_REL)
        if len(rel) != 1:
            notes.append(f"{title}: expected exactly one Test version, found {len(rel)}, skipped")
            continue
        version = versions.get(rel[0])
        if version is None:
            notes.append(f"{title}: its Test version is not in the Test Versions database you gave, skipped")
            continue
        q = question_code_for(version["question"])
        if q is None:
            notes.append(f"{title}: the question text of {version['title']!r} matches no known question, skipped")
            continue
        rows.append({
            "response_id": title, "participant_code": get_text(page, PARTICIPANT).strip(),
            "question_code": q, "layer": layer_of(q), "evidence_set": get_select(page, EVIDENCE_SET),
            "group": "", "timestamp": "", "csv_scenario_id": title.split()[0],
            "response_text": text, "source": src, "test_version": version["title"],
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["_n"] = df["response_id"].map(_row_number)
        df = df.sort_values("_n", kind="stable").drop(columns="_n").reset_index(drop=True)
        df["n_words"] = df["response_text"].str.split().str.len()
    return df, notes


def load_responses_notion(prefix: str, only_source: str | None = None) -> pd.DataFrame:
    token = os.environ.get("NOTION_TOKEN")
    resp_db = os.environ.get("NOTION_RESPONSES_DB")
    ver_db = os.environ.get("NOTION_TEST_VERSIONS_DB")
    missing = [n for n, v in (("NOTION_TOKEN", token), ("NOTION_RESPONSES_DB", resp_db),
                              ("NOTION_TEST_VERSIONS_DB", ver_db)) if not v]
    if missing:
        raise NotionError("Set these environment variables first: " + ", ".join(missing) +
                          ". See the setup steps at the top of src/notion_source.py or in the README.")
    versions = load_versions(token, ver_db)
    pages = query_all(resp_db, token)
    df, notes = responses_from_pages(pages, versions, prefix, only_source)
    for n in notes:
        print("NOTION:", n, file=sys.stderr)
    if df.empty:
        raise NotionError(f"No usable responses with titles starting '{prefix} '. Read {len(pages)} pages in total.")
    print(f"Read {len(pages)} pages from Notion, using {len(df)} responses titled '{prefix} ...'.")
    return df
