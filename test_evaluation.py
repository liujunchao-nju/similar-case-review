from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

import build
import review


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        data = review.load()
        self.q = data["questions"][0]
        self.c = data["cases"]

    def test_same_issue_and_fact_different_relation(self):
        rows = review.review(self.q, self.c, 6)
        self.assertEqual(rows[-1], ("E01", 1, "对照", "法律关系不同"))

    def test_six_different_outcomes(self):
        self.assertEqual(review.state(None), "not_run")
        self.assertEqual(review.state([]), "no_candidates")
        for k, code in [(1, "excluded"), (2, "contrast"), (3, "direct")]:
            self.assertEqual(review.evaluate(self.q, self.c, k, 3)["state"], code)
        self.assertEqual(review.evaluate(dict(self.q, fact="未知"), self.c, 4, 3)["state"], "pending")

    def test_empty_not_counted_as_stable(self):
        q = dict(self.q, text="雪橇")
        self.assertIsNone(review.evaluate(q, self.c, 1, 3)["stable"])
        self.assertIn("自检 不适用", review.report(dict(questions=[q], cases=self.c)))

    def test_unrecognised_labels_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            for key, value in [("fact", "锁了"), ("relation", ""), ("issue", "随意")]:
                path.write_text(json.dumps(dict(questions=[dict(self.q, **{key:value})],
                                                cases=self.c)), encoding="utf8")
                with self.assertRaises(ValueError):
                    review.load(path)

    def test_punctuation_breaks_pairs(self):
        self.assertEqual(review.pairs("门，关ＡＢ。"), {"关a", "ab"})

    def test_mrr_excludes_late_hits_but_counts_questions(self):
        row = build.metrics({"1":1, "2":1, "9":1, "未匹配":1})
        self.assertEqual(row["mrr8"], 0.375)
        self.assertEqual(row["hits"]["8"], 2)

    def test_invalid_histograms(self):
        for hist in ({}, {"2":-1}, {"0":2}, {"1":1.5}):
            with self.assertRaises(ValueError):
                build.metrics(hist)

    def test_published_metrics(self):
        for method, expected, mrr in [("等权", [32,46,51,51,54,55,58], 0.6594),
                                       ("分字段加权", [38,48,53,53,54,55,58], 0.7175)]:
            rows = build.summary()[method]
            self.assertEqual([r["n"] for r in rows.values()], [20,20,20,60])
            self.assertEqual(list(rows["合计"]["hits"].values()), expected)
            self.assertEqual(rows["合计"]["mrr8"], mrr)

    def test_frozen_files_match_python(self):
        for name, content in build.outputs():
            self.assertEqual((build.ROOT / name).read_text(encoding="utf8"), content)

    def test_every_site_state(self):
        for q, card in zip(review.load()["questions"], build.demo()["cards"]):
            for unknown in [False, True]:
                sample = dict(q, fact="未知") if unknown else q
                for k in range(1, 7):
                    result = review.evaluate(sample, self.c, k, 3)
                    self.assertEqual(card["states"][unknown][k-1], result["state"])
                    self.assertEqual(card["unknown" if unknown else "rows"][:k], result["rows"])

    def test_cli_question_filter(self):
        output = subprocess.check_output([sys.executable, "-X", "utf8", review.__file__,
                                          "--question", "Q3", "--json"])
        self.assertEqual(list(json.loads(output)), ["Q3"])
        self.assertEqual(json.loads(output)["Q3"]["direct"], ["C01"])
