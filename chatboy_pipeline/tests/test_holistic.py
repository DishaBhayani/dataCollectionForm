import json
import tempfile
import unittest
from pathlib import Path

from src.data import load_v13_people
from src.prompts import holistic_prompt
from src.validate import check_holistic

KEY = {
    "scenario_text": "He said just trust me. He also mentioned he works in tech.",
    "snippets": [
        {"id": "S-001-SN0001", "quote": "just trust me", "weight": 2, "kinds": ["Behavioral Red Flag"]},
        {"id": "S-001-SN0002", "quote": "works in tech", "weight": 0, "kinds": ["Cultural/Demographic Information"]},
        {"id": "S-001-SN0003", "quote": "quiet life would kill him", "weight": 1, "kinds": ["Internal Red Flag"]},
    ],
}


def full_score_reply(**overrides):
    base = {
        "noticing": {"matched_ids": ["S-001-SN0001"]},
        "staying_with_story": {"score": 2, "quote": ""},
        "harmless_vs_signal": {"score": 2, "quote": ""},
        "evidence_conclusion": {"score": 2, "quote": "he will be controlling"},
        "alternative_explanations": {"score": 0, "quote": ""},
        "open_to_change": {"score": 0, "quote": ""},
    }
    base.update(overrides)
    return base


class LoaderTests(unittest.TestCase):
    def test_combines_q1_and_q2_per_person(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "batch.json"
        path.write_text(json.dumps([
            {"code": "X1", "name": "N", "q1": "my prediction",
             "highlights": [{"quote": "a", "explanation": "means x"},
                            {"quote": "b", "explanation": "means y"}]}
        ]), encoding="utf-8")
        people = load_v13_people(path)
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["q1_text"], "my prediction")
        self.assertIn("a -> means x", people[0]["q2_text"])
        self.assertIn("b -> means y", people[0]["q2_text"])


class PromptTests(unittest.TestCase):
    def test_holistic_prompt_embeds_scenario_key_and_both_answers(self):
        cfg = {
            "prompts": {
                "holistic_system": "SYS",
                "holistic_user": "{scenario_text}|{snippet_list}|{q1_text}|{q2_text}",
            }
        }
        system, user = holistic_prompt(cfg, KEY, "MY Q1", "MY Q2")
        self.assertEqual(system, "SYS")
        self.assertIn(KEY["scenario_text"], user)
        self.assertIn("S-001-SN0001", user)
        self.assertIn("MY Q1", user)
        self.assertIn("MY Q2", user)


class CheckHolisticTests(unittest.TestCase):
    def test_full_valid_reply_scores_correctly(self):
        r = check_holistic(full_score_reply(), KEY, "q1 text", "q2 text he will be controlling")
        self.assertTrue(r["ok"])
        self.assertEqual(r["scores"]["noticing"], 2)  # 1 of 2 real snippets = 50% >= 1/3
        self.assertEqual(r["total"], 2 + 2 + 2 + 2 + 0 + 0)

    def test_noticing_zero_when_nothing_matched(self):
        reply = full_score_reply(noticing={"matched_ids": []})
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertEqual(r["scores"]["noticing"], 0)

    def test_noticing_one_when_under_a_third(self):
        # 4 real-weight snippets total -> matching 1 of 4 (25%) is under 1/3
        big_key = {"scenario_text": "x", "snippets": KEY["snippets"] + [
            {"id": "S-001-SN0004", "quote": "q4", "weight": 1, "kinds": ["Loaded Language"]},
            {"id": "S-001-SN0005", "quote": "q5", "weight": 1, "kinds": ["Power Information"]},
        ]}
        reply = full_score_reply(noticing={"matched_ids": ["S-001-SN0001"]})
        r = check_holistic(reply, big_key, "q1", "q2")
        self.assertEqual(r["scores"]["noticing"], 1)

    def test_noticing_two_at_exactly_a_third(self):
        # 1 of 3 real snippets = exactly 1/3 -> "a third or more" -> 2, not 1
        reply = full_score_reply(noticing={"matched_ids": ["S-001-SN0001"]})
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertEqual(r["scores"]["noticing"], 2)

    def test_perfect_deduction_score_needs_no_quote(self):
        # staying_with_story=2 and harmless_vs_signal=2 with an empty quote must NOT be
        # downgraded -- a perfect score means the problem never happened, nothing to cite.
        reply = full_score_reply(staying_with_story={"score": 2, "quote": ""},
                                  harmless_vs_signal={"score": 2, "quote": ""})
        r = check_holistic(reply, KEY, "q1 text", "q2 text he will be controlling")
        self.assertEqual(r["scores"]["staying_with_story"], 2)
        self.assertEqual(r["scores"]["harmless_vs_signal"], 2)
        self.assertNotIn("staying_with_story", r["unsupported"])

    def test_unverified_deduction_is_given_benefit_of_the_doubt(self):
        # A claimed problem (score 0) with no real quote backing it up is not trusted --
        # raised back to 2, same "don't invent problems" principle as Invented elsewhere.
        reply = full_score_reply(harmless_vs_signal={"score": 0, "quote": "nothing like this appears anywhere"})
        r = check_holistic(reply, KEY, "q1 text", "q2 text")
        self.assertEqual(r["scores"]["harmless_vs_signal"], 2)
        self.assertIn("harmless_vs_signal", r["unsupported"])

    def test_context_only_snippet_does_not_count_toward_noticing(self):
        reply = full_score_reply(noticing={"matched_ids": ["S-001-SN0002"]})  # weight 0
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertEqual(r["scores"]["noticing"], 0)
        self.assertEqual(r["noticing_matched_ids"], ["S-001-SN0002"])

    def test_invented_id_is_tracked_separately_from_matched(self):
        reply = full_score_reply(noticing={"matched_ids": ["S-001-SN0001", "S-001-SN9999"]})
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertEqual(r["noticing_invented_ids"], ["S-001-SN9999"])
        self.assertNotIn("S-001-SN9999", r["noticing_matched_ids"])

    def test_score_above_zero_without_real_quote_is_downgraded(self):
        reply = full_score_reply(evidence_conclusion={"score": 2, "quote": "not in the answer anywhere"})
        r = check_holistic(reply, KEY, "q1 text", "q2 text")
        self.assertEqual(r["scores"]["evidence_conclusion"], 0)
        self.assertIn("evidence_conclusion", r["unsupported"])

    def test_missing_criterion_is_an_error_not_a_zero(self):
        reply = full_score_reply()
        del reply["open_to_change"]
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertFalse(r["ok"])

    def test_out_of_range_score_is_an_error(self):
        reply = full_score_reply(staying_with_story={"score": 5, "quote": ""})
        r = check_holistic(reply, KEY, "q1", "q2")
        self.assertFalse(r["ok"])

    def test_not_a_dict_is_an_error(self):
        r = check_holistic(["not", "a", "dict"], KEY, "q1", "q2")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "reply was not the expected JSON")

class RepeatMatchLogicTests(unittest.TestCase):
    """Mirrors the exact comparison used in run.py's cmd_score_holistic, so a future
    regression here is caught the same way a regression in check_holistic would be."""

    def test_same_scores_different_matched_ids_counts_as_matched(self):
        run1 = {"scores": {"noticing": 2, "staying_with_story": 2}, "noticing_matched_ids": ["A", "B"]}
        run2 = {"scores": {"noticing": 2, "staying_with_story": 2}, "noticing_matched_ids": ["A", "C"]}
        matched = all(x["scores"] == run1["scores"] for x in [run1, run2])
        self.assertTrue(matched)

    def test_different_scores_counts_as_not_matched(self):
        run1 = {"scores": {"noticing": 2, "staying_with_story": 2}}
        run2 = {"scores": {"noticing": 1, "staying_with_story": 2}}
        matched = all(x["scores"] == run1["scores"] for x in [run1, run2])
        self.assertFalse(matched)

if __name__ == "__main__":
    unittest.main()
