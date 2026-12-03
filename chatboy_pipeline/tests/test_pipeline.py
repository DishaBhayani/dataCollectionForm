import json
import unittest
from pathlib import Path

from src.data import layer_of, load_key, load_responses, norm, snippet_weight
from src.prompts import detection_prompt, render
from src.validate import check_detection, check_reasoning, parse_json, weighted_detection_score
from src.versions import load_version

ROOT = Path(__file__).resolve().parent.parent
KEY_IDS = {"S-001-SN0009", "S-001-SN0021", "S-001-SN0023"}
TEXT = "He keeps saying \u201cJust trust me\u201d and I have started checking with him before I say yes."


class ValidateTests(unittest.TestCase):
    def test_parse_json_handles_fences_and_chatter(self):
        self.assertEqual(parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json('Sure! {"a": 1} Hope that helps'), {"a": 1})
        self.assertIsNone(parse_json("no json here"))
        self.assertIsNone(parse_json('{"a": '))

    def test_invented_ids_are_counted_against_the_key(self):
        parsed = {"caught": [{"id": "S-001-SN0009", "evidence": "Just trust me"},
                             {"id": "S-001-SN9999", "evidence": "whatever"}]}
        r = check_detection(parsed, KEY_IDS, TEXT)
        self.assertEqual((r["n_caught"], r["n_invented"]), (1, 1))
        self.assertEqual(r["invented_ids"], ["S-001-SN9999"])

    def test_id_from_another_scenario_is_invented(self):
        r = check_detection({"caught": [{"id": "S-002-SN0001", "evidence": "x"}]}, KEY_IDS, TEXT)
        self.assertEqual(r["n_invented"], 1)

    def test_duplicate_ids_count_once(self):
        item = {"id": "S-001-SN0009", "evidence": "Just trust me"}
        r = check_detection({"caught": [item, item]}, KEY_IDS, TEXT)
        self.assertEqual(r["n_caught"], 1)

    def test_evidence_must_appear_in_the_response(self):
        parsed = {"caught": [{"id": "S-001-SN0021", "evidence": "don't waste a good night"}]}
        r = check_detection(parsed, KEY_IDS, TEXT)
        self.assertEqual(r["n_caught"], 1)
        self.assertEqual(r["n_unsupported_evidence"], 1)

    def test_curly_quotes_do_not_break_evidence_match(self):
        parsed = {"caught": [{"id": "S-001-SN0009", "evidence": "\u201cJust trust me\u201d"}]}
        self.assertEqual(check_detection(parsed, KEY_IDS, TEXT)["n_unsupported_evidence"], 0)

    def test_bad_shape_is_an_error_not_a_zero(self):
        r = check_detection({"wrong": []}, KEY_IDS, TEXT)
        self.assertFalse(r["ok"])

    def test_empty_list_is_a_valid_zero(self):
        r = check_detection({"caught": []}, KEY_IDS, TEXT)
        self.assertTrue(r["ok"])
        self.assertEqual(r["n_caught"], 0)

    def test_bare_array_reply_is_accepted_same_as_wrapped(self):
        # Seen for real from Gemini: it sometimes drops the {"caught": ...} wrapper and
        # answers with a plain array of the same items instead.
        bare = [{"id": "S-001-SN0009", "evidence": "Just trust me"}]
        wrapped = {"caught": [{"id": "S-001-SN0009", "evidence": "Just trust me"}]}
        r_bare = check_detection(bare, KEY_IDS, TEXT)
        r_wrapped = check_detection(wrapped, KEY_IDS, TEXT)
        self.assertTrue(r_bare["ok"])
        self.assertEqual(r_bare["caught_ids"], r_wrapped["caught_ids"])

    def test_parse_json_reads_a_bare_top_level_array(self):
        text = '[{"id": "S-001-SN0009", "evidence": "x"}, {"id": "S-001-SN0014", "evidence": "y"}]'
        parsed = parse_json(text)
        self.assertIsInstance(parsed, list)
        self.assertEqual(len(parsed), 2)

    def test_parse_json_still_prefers_a_real_object_reply(self):
        # Must not get confused by an array that appears *inside* a normal object reply.
        text = '{"caught": [{"id": "a", "evidence": "e"}]}'
        parsed = parse_json(text)
        self.assertIsInstance(parsed, dict)
        self.assertIn("caught", parsed)

    def test_reasoning_strict_needs_a_quote(self):
        met = lambda q: {"met": True, "quote": q}
        no = {"met": False, "quote": ""}
        parsed = {"conclusion": met("Just trust me"), "evidence": met("not in the answer"),
                  "alternative": no, "would_change": no}
        r = check_reasoning(parsed, TEXT, strict=True)
        self.assertEqual(r["score"], 1)
        self.assertEqual(r["unsupported"], ["evidence"])
        self.assertEqual(check_reasoning(parsed, TEXT, strict=False)["score"], 2)

    def test_reasoning_missing_criterion_is_an_error(self):
        self.assertFalse(check_reasoning({"conclusion": {"met": True, "quote": "x"}}, TEXT)["ok"])


class WeightedScoreTests(unittest.TestCase):
    def setUp(self):
        # A tiny hand-built key: one weight-0 (context only), one weight-1, one weight-2 snippet.
        self.key = {
            "snippets": [
                {"id": "SN-A", "weight": 0, "kinds": ["Cultural/Demographic Information"]},
                {"id": "SN-B", "weight": 1, "kinds": ["Behavioral Red Flag"]},
                {"id": "SN-C", "weight": 2, "kinds": ["Behavioral Red Flag", "Loaded Language"]},
            ],
            "max_weighted_score": 3,
        }

    def test_catching_only_the_compound_snippet(self):
        det = {"caught_ids": ["SN-C"]}
        r = weighted_detection_score(det, self.key)
        self.assertEqual(r["weighted_caught"], 2)
        self.assertEqual(r["pct"], round(100 * 2 / 3, 1))
        self.assertEqual(r["band"], "Solid")  # 66.7% falls in 51-80

    def test_catching_everything_gives_strong(self):
        det = {"caught_ids": ["SN-A", "SN-B", "SN-C"]}
        r = weighted_detection_score(det, self.key)
        self.assertEqual(r["weighted_caught"], 3)  # SN-A contributes 0 even though "caught"
        self.assertEqual(r["pct"], 100.0)
        self.assertEqual(r["band"], "Strong")

    def test_catching_nothing_gives_missed(self):
        r = weighted_detection_score({"caught_ids": []}, self.key)
        self.assertEqual(r["weighted_caught"], 0)
        self.assertEqual(r["band"], "Missed")

    def test_by_category_counts_total_and_caught_separately(self):
        det = {"caught_ids": ["SN-B"]}
        r = weighted_detection_score(det, self.key)
        self.assertEqual(r["by_category"]["Behavioral Red Flag"], {"caught": 1, "total": 2})
        self.assertEqual(r["by_category"]["Loaded Language"], {"caught": 0, "total": 1})

    def test_unknown_caught_id_is_ignored_not_crashed(self):
        # check_detection already prevents invented IDs from reaching caught_ids, but this
        # function should not blow up if it ever receives one anyway.
        r = weighted_detection_score({"caught_ids": ["SN-C", "NOPE"]}, self.key)
        self.assertEqual(r["weighted_caught"], 2)


class DataTests(unittest.TestCase):
    def test_layers(self):
        self.assertEqual(layer_of("Q1"), "A")
        self.assertEqual(layer_of("Q13"), "B")
        with self.assertRaises(ValueError):
            layer_of("Q11")

    def test_norm(self):
        self.assertEqual(norm("It\u2019s  FUN!"), "its fun")

    def test_key_loads_and_quotes_are_in_the_text(self):
        key = load_key(ROOT / "data/scenarios.csv", ROOT / "data/scenario_snippets.csv", "S-001")
        self.assertEqual(len(key["snippets"]), 23)
        for s in key["snippets"]:
            self.assertIn(norm(s["quote"]), norm(key["scenario_text"]))

    def test_unknown_scenario_raises(self):
        with self.assertRaises(ValueError):
            load_key(ROOT / "data/scenarios.csv", ROOT / "data/scenario_snippets.csv", "S-999")

    def test_snippet_weight_rule(self):
        self.assertEqual(snippet_weight(["Cultural/Demographic Information"]), 0)
        self.assertEqual(snippet_weight([]), 0)
        self.assertEqual(snippet_weight(["Behavioral Red Flag"]), 1)
        self.assertEqual(snippet_weight(["Cultural/Demographic Information", "Power Information"]), 1)
        self.assertEqual(snippet_weight(["Behavioral Red Flag", "Loaded Language"]), 2)
        self.assertEqual(
            snippet_weight(["Behavioral Red Flag", "Loaded Language", "Internal Red Flag"]), 2)

    def test_real_s001_key_has_the_expected_weight_distribution(self):
        # Locks in the exact numbers approved as the Measurement Decision, against the real data.
        key = load_key(ROOT / "data/scenarios.csv", ROOT / "data/scenario_snippets.csv", "S-001")
        weights = [s["weight"] for s in key["snippets"]]
        self.assertEqual(weights.count(0), 3)
        self.assertEqual(weights.count(1), 10)
        self.assertEqual(weights.count(2), 10)
        self.assertEqual(key["max_weighted_score"], 30)

    def test_responses_numbered_in_question_order(self):
        r = load_responses(ROOT / "data/Responses_Reshaped_for_Notion.csv", "S-002")
        self.assertEqual(len(r), 88)
        self.assertEqual(r["response_id"].iloc[0], "S-002 R01")
        self.assertEqual(r["response_id"].iloc[-1], "S-002 R88")
        self.assertEqual(r["question_code"].iloc[0], "Q1")
        self.assertEqual(r["question_code"].iloc[-1], "Q13")


class PromptTests(unittest.TestCase):
    def test_render_survives_json_braces_and_user_braces(self):
        out = render('{"a": "{response}"}', response="has {braces} inside")
        self.assertEqual(out, '{"a": "has {braces} inside"}')

    def test_prompt_contains_every_snippet_id_and_the_answer(self):
        cfg = load_version("MOCK")
        key = load_key(ROOT / "data/scenarios.csv", ROOT / "data/scenario_snippets.csv", "S-001")
        _, user = detection_prompt(cfg, key, "Q1", "MY ANSWER TEXT")
        for s in key["snippets"]:
            self.assertIn(s["id"], user)
        self.assertIn("MY ANSWER TEXT", user)
        self.assertNotIn("{snippet_list}", user)


if __name__ == "__main__":
    unittest.main()


class GeminiAdapterTests(unittest.TestCase):
    def test_missing_api_key_gives_a_clear_error(self):
        import os
        from unittest import mock
        from src.llm import make_llm
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as cm:
                make_llm({"provider": "gemini", "model": "gemini-2.5-flash",
                          "temperature": 0, "max_tokens": 1500})
        self.assertIn("GEMINI_API_KEY", str(cm.exception))

    def test_unknown_provider_still_raises(self):
        from src.llm import make_llm
        with self.assertRaises(ValueError):
            make_llm({"provider": "nope", "model": "x", "temperature": 0, "max_tokens": 1})
