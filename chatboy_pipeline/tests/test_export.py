import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src import notion_export as ne
from src.prompts import QUESTIONS

URL = " (https://www.notion.so/T1-S-002-abc123?pvs=21)"


def write(path, df):
    df.to_csv(path, index=False, encoding="utf-8-sig")


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.vers = pd.DataFrame({
            "Test version": ["T1 S-002: What do you notice", "T7 S-002 what can we figure out"],
            "The question": [QUESTIONS["Q1"], QUESTIONS["Q13"]],
            "Why this wording": ["", ""],
        })
        write(self.tmp / "v.csv", self.vers)

    def responses(self, rows):
        cols = ["Response", "Notes", "Participant code", "Response text", "Scores", "Source",
                "Test version", "Entered by", "Evidence set"]
        df = pd.DataFrame(rows, columns=cols)
        write(self.tmp / "r.csv", df)

    def load(self, **kw):
        return ne.load_responses_export(self.tmp / "r.csv", self.tmp / "v.csv", "S-002", **kw)

    def test_strips_notion_urls_and_maps_questions(self):
        self.responses([
            ["S-002 R02", "", "P02", "second\n\nparagraph \u2019", "", "Real user",
             "T7 S-002 what can we figure out" + URL, "", "Development"],
            ["S-002 R01", "", "P01", "first", "", "Real user", "T1 S-002: What do you notice" + URL, "", "Development"],
        ])
        df, notes = self.load()
        self.assertEqual(notes, [])
        self.assertEqual(df["response_id"].tolist(), ["S-002 R01", "S-002 R02"])
        self.assertEqual(df["question_code"].tolist(), ["Q1", "Q13"])
        self.assertEqual(df["response_text"].iloc[1], "second\n\nparagraph \u2019")

    def test_other_scenarios_blank_rows_and_problem_rows(self):
        self.responses([
            ["S-001 R01", "", "P01", "round one", "", "Real user", "T1 S-002: What do you notice", "", "Development"],
            ["", "", "", "", "", "", "", "", ""],
            ["S-002 R01", "", "P01", "", "", "Real user", "T1 S-002: What do you notice", "", "Development"],
            ["S-002 R02", "", "P02", "no link", "", "Real user", "", "", "Development"],
            ["S-002 R03", "", "P03", "two links", "", "Real user",
             "T1 S-002: What do you notice" + URL + ", T7 S-002 what can we figure out" + URL, "", "Development"],
            ["S-002 R04", "", "P04", "unknown", "", "Real user", "T9 nope", "", "Development"],
            ["S-002 R05", "", "P05", "fine", "", "Real user", "T1 S-002: What do you notice", "", "Development"],
        ])
        df, notes = self.load()
        self.assertEqual(df["response_id"].tolist(), ["S-002 R05"])
        self.assertEqual(len(notes), 4)

    def test_only_source(self):
        self.responses([
            ["S-002 R01", "", "P01", "real", "", "Real user", "T1 S-002: What do you notice", "", "Development"],
            ["S-002 R02", "", "P02", "dummy", "", "Written by the team", "T1 S-002: What do you notice", "", "Development"],
        ])
        df, _ = self.load(only_source="Real user")
        self.assertEqual(df["response_text"].tolist(), ["real"])

    def test_missing_column_error_lists_what_exists(self):
        write(self.tmp / "r.csv", pd.DataFrame({"Wrong": ["x"]}))
        with self.assertRaises(ValueError) as cm:
            self.load()
        self.assertIn("Wrong", str(cm.exception))

    def test_clean_link(self):
        self.assertEqual(ne.clean_link("T1 S-002: What do you notice" + URL), "T1 S-002: What do you notice")


if __name__ == "__main__":
    unittest.main()
