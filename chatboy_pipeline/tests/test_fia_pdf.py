import unittest

from src.prompts import fia_pdf_prompt
from src.validate import check_fia_rubric_pdf

KEY = {
    "scenario_text": "He said just trust me. He also mentioned he works in tech.",
    "snippets": [
        {"id": "S-001-SN0001", "quote": "just trust me", "weight": 2, "kinds": ["Behavioral Red Flag"]},
        {"id": "S-001-SN0002", "quote": "works in tech", "weight": 0, "kinds": ["Cultural/Demographic Information"]},
    ],
}

Q1 = "I think he's insecure and that's why he controls her."
EXPL = "sounds controlling to me"
HIGHLIGHTS = ["just trust me"]


def full_reply(**overrides):
    base = {
        "measure1_partner_behaviour": {"levels": [{"level": 2, "quote": "he's insecure and that's why he controls her"}]},
        "measure2_narrator_response": {"levels": [{"level": "NF", "quote": ""}]},
        "measure3_pattern_recognition": {"level": 2, "quote": "sounds controlling to me"},
        "measure5_feelings": {
            "partner": [{"quote": "he's insecure", "stance": "empathy"}],
            "narrator": [],
        },
        "measure6_reasoning": {"level": 1, "quote": "he's insecure and that's why he controls her"},
        "measure7_circumstances": {"level": 1, "quote": ""},
    }
    base.update(overrides)
    return base


class FiaPdfPromptTests(unittest.TestCase):
    def test_prompt_shows_highlights_but_never_as_evidence_source(self):
        cfg = {"prompts": {"fia_pdf_system": "SYS",
                            "fia_pdf_user": "{scenario_text}|{snippet_list}|{q1_text}|{q2_highlights}|{q2_explanations}"}}
        system, user = fia_pdf_prompt(cfg, KEY, "MY Q1", ["a highlighted line"], "my comment")
        self.assertEqual(system, "SYS")
        self.assertIn("MY Q1", user)
        self.assertIn("a highlighted line", user)
        self.assertIn("my comment", user)


class FiaPdfValidateTests(unittest.TestCase):
    def test_full_valid_reply_is_ok(self):
        r = check_fia_rubric_pdf(full_reply(), KEY, Q1, EXPL, HIGHLIGHTS)
        self.assertTrue(r["ok"])

    def test_measure1_accepts_two_levels_at_once(self):
        reply = full_reply(measure1_partner_behaviour={"levels": [
            {"level": 2, "quote": "he's insecure"},
            {"level": 4, "quote": "and that's why he controls her"},
        ]})
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        levels = [e["level"] for e in r["measures"]["measure1_partner_behaviour"]["entries"]]
        self.assertEqual(levels, [2, 4])

    def test_measure4_is_computed_from_highlights_not_the_model(self):
        # The model is never asked for measure4 at all -- check_fia_rubric_pdf computes it
        # purely from highlight_quotes, so even a reply with no such field still gets one.
        reply = full_reply()
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        m4 = r["measures"]["measure4_clues_highlighted"]
        self.assertEqual(m4["matched_ids"], ["S-001-SN0001"])
        self.assertEqual(m4["count"], 1)
        self.assertEqual(m4["max_count"], 2)

    def test_measure4_ignores_things_only_in_comments_not_highlights(self):
        # "just trust me" appears in the explanation text below but was NOT highlighted --
        # it must not count, since measure4 only looks at highlight_quotes.
        reply = full_reply()
        r = check_fia_rubric_pdf(reply, KEY, Q1, "he said just trust me and I didn't believe it",
                                  highlight_quotes=[])
        m4 = r["measures"]["measure4_clues_highlighted"]
        self.assertEqual(m4["matched_ids"], [])
        self.assertEqual(m4["count"], 0)

    def test_evidence_from_highlighted_story_text_does_not_count(self):
        # The quote "just trust me" is literally the highlighted STORY text, not the
        # reader's own words -- it must not be accepted as evidence for a score.
        reply = full_reply(measure3_pattern_recognition={"level": 3, "quote": "just trust me"})
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        m3 = r["measures"]["measure3_pattern_recognition"]
        self.assertEqual(m3["level"], 1)  # downgraded: that quote isn't in the reader's own words
        self.assertTrue(m3["unsupported"])

    def test_evidence_from_q1_or_explanation_does_count(self):
        reply = full_reply(measure3_pattern_recognition={"level": 3, "quote": "sounds controlling to me"})
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        m3 = r["measures"]["measure3_pattern_recognition"]
        self.assertEqual(m3["level"], 3)
        self.assertFalse(m3["unsupported"])

    def test_stance_outside_the_five_words_becomes_unclear(self):
        reply = full_reply(measure5_feelings={
            "partner": [{"quote": "he's insecure", "stance": "sympathetic"}],  # not one of the 5 words
            "narrator": [],
        })
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        self.assertEqual(r["measures"]["measure5_feelings"]["partner"][0]["stance"], "unclear")

    def test_not_a_dict_is_an_error(self):
        r = check_fia_rubric_pdf(["not", "a", "dict"], KEY, Q1, EXPL, HIGHLIGHTS)
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "reply was not the expected JSON")

    def test_missing_measure_is_an_error_but_others_still_read(self):
        reply = full_reply()
        del reply["measure7_circumstances"]
        r = check_fia_rubric_pdf(reply, KEY, Q1, EXPL, HIGHLIGHTS)
        self.assertFalse(r["ok"])
        self.assertIn("measure7_circumstances", r["error"])
        self.assertEqual(r["measures"]["measure1_partner_behaviour"]["entries"][0]["level"], 2)


if __name__ == "__main__":
    unittest.main()