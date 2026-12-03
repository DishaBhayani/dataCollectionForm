import unittest

from src.prompts import fia_prompt
from src.validate import check_fia_rubric

KEY = {
    "scenario_text": "He said just trust me. He also mentioned he works in tech.",
    "snippets": [
        {"id": "S-001-SN0001", "quote": "just trust me", "weight": 2, "kinds": ["Behavioral Red Flag"]},
        {"id": "S-001-SN0002", "quote": "works in tech", "weight": 0, "kinds": ["Cultural/Demographic Information"]},
        {"id": "S-001-SN0003", "quote": "quiet life would kill him", "weight": 1, "kinds": ["Internal Red Flag"]},
    ],
}

Q1 = "I think he's insecure and that's why he controls her."
Q2 = "just trust me -> sounds controlling"


def full_reply(**overrides):
    base = {
        "measure1_partner_behaviour": {"level": 2, "quote": "he's insecure and that's why he controls her"},
        "measure2_narrator_response": {"level": "NF", "quote": ""},
        "measure3_pattern_recognition": {"level": 2, "quote": "sounds controlling"},
        "measure4_clues_highlighted": {"matched_ids": ["S-001-SN0001"]},
        "measure5_feelings": {
            "partner": [{"quote": "he's insecure", "reading": "explained on his behalf"}],
            "narrator": [],
        },
        "measure6_reasoning": {"level": 1, "quote": "he's insecure and that's why he controls her"},
        "measure7_circumstances": {"level": 1, "quote": ""},
    }
    base.update(overrides)
    return base


class FiaPromptTests(unittest.TestCase):
    def test_prompt_embeds_scenario_key_and_both_answers(self):
        cfg = {"prompts": {"fia_system": "SYS", "fia_user": "{scenario_text}|{snippet_list}|{q1_text}|{q2_text}"}}
        system, user = fia_prompt(cfg, KEY, "MY Q1", "MY Q2")
        self.assertEqual(system, "SYS")
        self.assertIn(KEY["scenario_text"], user)
        self.assertIn("S-001-SN0001", user)
        self.assertIn("MY Q1", user)
        self.assertIn("MY Q2", user)


class FiaValidateTests(unittest.TestCase):
    def test_full_valid_reply_is_ok(self):
        r = check_fia_rubric(full_reply(), KEY, Q1, Q2)
        self.assertTrue(r["ok"])

    def test_nf_is_accepted_on_measures_1_and_2_with_no_quote_required(self):
        r = check_fia_rubric(full_reply(), KEY, Q1, Q2)
        self.assertEqual(r["measures"]["measure2_narrator_response"]["level"], "NF")

    def test_nf_is_rejected_on_measure_3_which_has_no_nf_code(self):
        reply = full_reply(measure3_pattern_recognition={"level": "NF", "quote": ""})
        r = check_fia_rubric(reply, KEY, Q1, Q2)
        self.assertIsNone(r["measures"]["measure3_pattern_recognition"]["level"])
        self.assertEqual(r["measures"]["measure3_pattern_recognition"]["error"],
                          "level is neither a valid number nor NF")

    def test_level_without_matching_quote_is_withheld_not_guessed(self):
        reply = full_reply(measure6_reasoning={"level": 5, "quote": "something never actually written"})
        r = check_fia_rubric(reply, KEY, Q1, Q2)
        self.assertIsNone(r["measures"]["measure6_reasoning"]["level"])
        self.assertTrue(r["measures"]["measure6_reasoning"]["unsupported"])

    def test_measure4_counts_only_real_ids_and_tracks_invented_separately(self):
        reply = full_reply(measure4_clues_highlighted={"matched_ids": ["S-001-SN0001", "S-001-SN9999"]})
        r = check_fia_rubric(reply, KEY, Q1, Q2)
        m4 = r["measures"]["measure4_clues_highlighted"]
        self.assertEqual(m4["count"], 1)
        self.assertEqual(m4["invented_ids"], ["S-001-SN9999"])
        self.assertEqual(m4["max_count"], 3)  # all 3 keyed snippets count, weight included

    def test_measure5_has_no_numeric_score_ever(self):
        r = check_fia_rubric(full_reply(), KEY, Q1, Q2)
        m5 = r["measures"]["measure5_feelings"]
        self.assertNotIn("score", m5)
        self.assertNotIn("level", m5)

    def test_measure5_unsupported_quote_is_flagged_not_silently_dropped(self):
        reply = full_reply(measure5_feelings={
            "partner": [{"quote": "a line that was never written", "reading": "x"}],
            "narrator": [],
        })
        r = check_fia_rubric(reply, KEY, Q1, Q2)
        m5 = r["measures"]["measure5_feelings"]
        self.assertEqual(m5["partner"], [])
        self.assertIn("a line that was never written", m5["unsupported_quotes"])

    def test_one_malformed_measure_does_not_block_the_others(self):
        reply = full_reply(measure7_circumstances="not a dict at all")
        r = check_fia_rubric(reply, KEY, Q1, Q2)
        self.assertFalse(r["ok"])
        self.assertIn("measure7_circumstances", r["error"])
        # measure 1 is still readable even though measure 7 broke
        self.assertEqual(r["measures"]["measure1_partner_behaviour"]["level"], 2)

    def test_not_a_dict_is_an_error(self):
        r = check_fia_rubric(["not", "a", "dict"], KEY, Q1, Q2)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "reply was not the expected JSON")


if __name__ == "__main__":
    unittest.main()