import json
import tempfile
import unittest
from pathlib import Path

from src.data import load_v13_responses


def write_batch(tmp, records):
    path = tmp / "batch.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


class V13LoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_one_person_makes_two_rows(self):
        path = write_batch(self.tmp, [
            {"code": "ABC123", "name": "Test Person", "timestamp": "t1",
             "q1": "my prediction",
             "highlights": [{"quote": "line one", "explanation": "means X"},
                            {"quote": "line two", "explanation": "means Y"}]}
        ])
        df = load_v13_responses(path, "S-001")
        self.assertEqual(len(df), 2)
        self.assertEqual(set(df["question_code"]), {"V13Q1", "V13Q2"})

    def test_q1_row_is_judgement_q2_row_is_detection(self):
        path = write_batch(self.tmp, [
            {"code": "X", "name": "N", "timestamp": "t", "q1": "pred",
             "highlights": [{"quote": "q", "explanation": "e"}]}
        ])
        df = load_v13_responses(path, "S-001")
        q1_row = df[df["question_code"] == "V13Q1"].iloc[0]
        q2_row = df[df["question_code"] == "V13Q2"].iloc[0]
        self.assertEqual(q1_row["layer"], "B")
        self.assertEqual(q2_row["layer"], "A")
        self.assertEqual(q1_row["response_text"], "pred")

    def test_q2_response_text_contains_every_highlight_and_explanation(self):
        path = write_batch(self.tmp, [
            {"code": "X", "name": "N", "timestamp": "t", "q1": "pred",
             "highlights": [{"quote": "alpha quote", "explanation": "alpha meaning"},
                            {"quote": "beta quote", "explanation": "beta meaning"}]}
        ])
        df = load_v13_responses(path, "S-001")
        text = df[df["question_code"] == "V13Q2"].iloc[0]["response_text"]
        for piece in ["alpha quote", "alpha meaning", "beta quote", "beta meaning"]:
            self.assertIn(piece, text)

    def test_multiple_people_give_two_rows_each(self):
        path = write_batch(self.tmp, [
            {"code": "A1", "name": "A", "timestamp": "t", "q1": "p1",
             "highlights": [{"quote": "q", "explanation": "e"}]},
            {"code": "B2", "name": "B", "timestamp": "t", "q1": "p2",
             "highlights": [{"quote": "q", "explanation": "e"}]},
        ])
        df = load_v13_responses(path, "S-001")
        self.assertEqual(len(df), 4)
        self.assertEqual(df["participant_code"].tolist(), ["A1", "A1", "B2", "B2"])

    def test_scenario_id_is_tagged_on_every_row(self):
        path = write_batch(self.tmp, [
            {"code": "A1", "name": "A", "timestamp": "t", "q1": "p1", "highlights": []},
        ])
        df = load_v13_responses(path, "S-001")
        self.assertTrue((df["csv_scenario_id"] == "S-001").all())


if __name__ == "__main__":
    unittest.main()
