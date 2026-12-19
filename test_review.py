import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.data = review.load()
        self.cases = self.data["cases"]
        self.q1, self.q2, self.q3, self.q4 = self.data["questions"]

    def run_query(self, question, limit=4):
        return review.evaluate(question, self.cases, limit, 3)

    def test_consistent_miss(self):
        result = self.run_query(self.q1, 1)
        self.assertTrue(result["stable"])
        self.assertFalse(result["hit"])
        self.assertEqual(result["missed"], ["A01", "A02"])
        self.assertEqual(result["rows"][0][:3], ("B01", 14, "排除"))
        self.assertEqual(result["direct"], [])

    def test_partial_hit(self):
        result = self.run_query(self.q2, 1)
        self.assertTrue(result["hit"])
        self.assertFalse(result["exact"])
        self.assertEqual(result["missed"], ["A02"])

    def test_paraphrase_preserves_set_but_changes_order(self):
        self.assertEqual(self.run_query(self.q1)["direct"], ["A02", "A01"])
        self.assertEqual(self.run_query(self.q2)["direct"], ["A01", "A02"])

    def test_changed_fact(self):
        result = self.run_query(self.q3)
        self.assertEqual(result["direct"], ["C01"])
        self.assertIn(("A01", "对照"), [(r[0], r[2]) for r in result["rows"]])

    def test_changed_issue(self):
        self.assertEqual(self.run_query(self.q4)["direct"], ["B01"])

    def test_no_label_leakage(self):
        q = dict(self.q1, expected=["B01"])
        self.assertEqual(self.run_query(q)["rows"], self.run_query(self.q1)["rows"])
        self.assertFalse(self.run_query(q)["exact"])

    def test_ties_use_id_even_if_input_reversed(self):
        ranked = review.retrieve(self.q2["text"], self.cases[::-1], 2)
        self.assertEqual([(s, c["id"]) for s, c in ranked], [(4, "A01"), (4, "B01")])

    def test_missing_evidence(self):
        self.cases[0]["point"] = ""
        self.assertEqual(self.run_query(self.q1)["direct"], ["A02"])
        self.assertEqual(self.run_query(dict(self.q1, fact="未知"))["direct"], [])

    def test_empty_is_not_a_hit(self):
        result = self.run_query(dict(self.q1, text="蓝莓果酱"))
        self.assertEqual(result["rows"], [])
        self.assertFalse(result["hit"])

    def test_catches_reordering_with_same_members(self):
        rows = review.review(self.q1, self.cases, 4)
        with patch("review.review", side_effect=[rows, rows[::-1], rows]):
            self.assertFalse(self.run_query(self.q1)["stable"])

    def test_bad_settings(self):
        with self.assertRaises(ValueError):
            self.run_query(self.q1, 0)
        with self.assertRaises(ValueError):
            review.evaluate(self.q1, self.cases, 4, 1)

    def test_invalid_fixture(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.json"
            self.q1["expected"] = ["missing"]
            path.write_text(json.dumps(self.data), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.load(path)
            self.q1["expected"] = ["A01"]
            self.cases.append(self.cases[0])
            path.write_text(json.dumps(self.data), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.load(path)

    def test_checked_in_reports(self):
        for limit in (1, 4):
            path = review.SAMPLE.with_name(f"top{limit}.md")
            self.assertEqual(review.report(self.data, limit), path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
