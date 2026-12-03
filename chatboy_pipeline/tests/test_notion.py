import os
import unittest
from unittest import mock

from src import notion_source as ns
from src.prompts import QUESTIONS


def rich(text):
    # Notion splits long text into segments; join must rebuild it exactly
    mid = len(text) // 2
    return [{"plain_text": text[:mid]}, {"plain_text": text[mid:]}]


def response_page(title, text, version_id, source="Real user", evidence="Development", code="P01"):
    return {"id": "page-" + title, "properties": {
        "Response": {"type": "title", "title": [{"plain_text": title}]},
        "Participant code": {"type": "rich_text", "rich_text": rich(code)},
        "Response text": {"type": "rich_text", "rich_text": rich(text)},
        "Test version": {"type": "relation", "relation": [{"id": version_id}] if version_id else []},
        "Source": {"type": "select", "select": {"name": source} if source else None},
        "Evidence set": {"type": "select", "select": {"name": evidence} if evidence else None},
    }}


def version_page(pid, title, question):
    return {"id": pid, "properties": {
        "Test version": {"type": "title", "title": [{"plain_text": title}]},
        "The question": {"type": "rich_text", "rich_text": rich(question)},
    }}


VERSIONS = {
    "v1": {"title": "T1 S-002: What do you notice", "question": QUESTIONS["Q1"]},
    "v7": {"title": "T7 S-002 what can we figure out", "question": QUESTIONS["Q13"]},
    "vx": {"title": "T99 odd", "question": "A question we never wrote"},
}


class NotionParsingTests(unittest.TestCase):
    def test_matches_question_by_wording(self):
        self.assertEqual(ns.question_code_for(QUESTIONS["Q1"]), "Q1")
        self.assertEqual(ns.question_code_for("  " + QUESTIONS["Q13"].upper() + " "), "Q13")
        self.assertIsNone(ns.question_code_for("A question we never wrote"))
        self.assertIsNone(ns.question_code_for(""))

    def test_builds_dataframe_in_row_order_and_keeps_text_exact(self):
        text = "Line one.\n\nLine two with \u2019 curly quote."
        pages = [response_page("S-002 R10", "second", "v7", code="P02"),
                 response_page("S-002 R02", text, "v1", code="P01")]
        df, notes = ns.responses_from_pages(pages, VERSIONS, "S-002")
        self.assertEqual(notes, [])
        self.assertEqual(df["response_id"].tolist(), ["S-002 R02", "S-002 R10"])  # numeric, not alphabetical
        self.assertEqual(df["response_text"].iloc[0], text)
        self.assertEqual(df["question_code"].tolist(), ["Q1", "Q13"])
        self.assertEqual(df["layer"].tolist(), ["A", "B"])
        self.assertEqual(df["evidence_set"].iloc[0], "Development")

    def test_other_scenarios_and_blank_rows_are_ignored(self):
        pages = [response_page("S-001 R01", "round one", "v1"),
                 response_page("", "", None),
                 response_page("S-002 R01", "keep me", "v1")]
        df, _ = ns.responses_from_pages(pages, VERSIONS, "S-002")
        self.assertEqual(df["response_id"].tolist(), ["S-002 R01"])

    def test_problem_rows_are_skipped_with_a_reason(self):
        pages = [response_page("S-002 R01", "", "v1"),
                 response_page("S-002 R02", "no version", None),
                 response_page("S-002 R03", "unknown version", "missing"),
                 response_page("S-002 R04", "odd question", "vx"),
                 response_page("S-002 R05", "fine", "v1")]
        df, notes = ns.responses_from_pages(pages, VERSIONS, "S-002")
        self.assertEqual(df["response_id"].tolist(), ["S-002 R05"])
        self.assertEqual(len(notes), 4)

    def test_only_source_filter(self):
        pages = [response_page("S-002 R01", "real", "v1", source="Real user"),
                 response_page("S-002 R02", "dummy", "v1", source="Written by the team")]
        df, _ = ns.responses_from_pages(pages, VERSIONS, "S-002", only_source="Real user")
        self.assertEqual(df["response_text"].tolist(), ["real"])

    def test_missing_property_error_names_what_exists(self):
        page = {"id": "x", "properties": {"Other": {"type": "title", "title": []}}}
        with self.assertRaises(KeyError) as cm:
            ns.get_title(page, "Response")
        self.assertIn("Other", str(cm.exception))

    def test_pagination_collects_every_page(self):
        calls = []

        def fake_post(path, token, body):
            calls.append(body.get("start_cursor"))
            if body.get("start_cursor") is None:
                return {"results": [{"id": "a"}], "has_more": True, "next_cursor": "c2"}
            return {"results": [{"id": "b"}], "has_more": False}

        with mock.patch.object(ns, "_post", fake_post), mock.patch.object(ns.time, "sleep", lambda s: None):
            out = ns.query_all("db", "tok")
        self.assertEqual([p["id"] for p in out], ["a", "b"])
        self.assertEqual(calls, [None, "c2"])

    def test_missing_environment_variables_give_a_clear_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ns.NotionError) as cm:
                ns.load_responses_notion("S-002")
        self.assertIn("NOTION_TOKEN", str(cm.exception))

    def test_load_end_to_end_with_fake_api(self):
        v_pages = [version_page("v1", "T1 S-002: What do you notice", QUESTIONS["Q1"])]
        r_pages = [response_page("S-002 R01", "hello world", "v1")]

        def fake_query(db, token):
            return v_pages if db == "VERS" else r_pages

        env = {"NOTION_TOKEN": "t", "NOTION_RESPONSES_DB": "RESP", "NOTION_TEST_VERSIONS_DB": "VERS"}
        with mock.patch.dict(os.environ, env), mock.patch.object(ns, "query_all", fake_query):
            df = ns.load_responses_notion("S-002")
        self.assertEqual(df["question_code"].tolist(), ["Q1"])


if __name__ == "__main__":
    unittest.main()
