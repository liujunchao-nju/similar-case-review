import unittest

import review
from replay import replay


class RankingTests(unittest.TestCase):
    def test_all_example_runs(self):
        data = review.load()
        for question in data["questions"]:
            for k in range(1, 7):
                result = review.evaluate(question, data["cases"], k, 2)
                self.assertEqual(result["metrics"], replay(result["run"]))

    def test_partial(self):
        s = review.score_ranking(["a", "b"], ["a"], ["a"], 1)
        self.assertEqual((s["precision_at_k"], s["recall_at_k"]), (1, .5))
        self.assertEqual(s["retrieval_misses"], ["b"])

    def test_rerank_losses(self):
        s = review.score_ranking(["a", "b"], ["c", "a"], ["c"], 4)
        self.assertEqual(s["review_losses"], ["a"])
        self.assertEqual(s["unexpected_direct"], ["c"])
        self.assertEqual(s["reciprocal_rank_at_k"], .5)
        self.assertEqual(s["precision_at_k"], .25)

    def test_empty(self):
        self.assertEqual(review.score_ranking(["a"], [], [], 3)["recall_at_k"], 0)

    def test_invalid_rankings(self):
        for args in ((["a", "a"], [], 2), ([], ["a"], 1), ([], [], 0), ([], [], True)):
            with self.assertRaises(ValueError):
                review.score_ranking(["a"], *args)

    def test_reject_changed_target(self):
        with self.assertRaises(ValueError):
            replay(dict(question="Q1", expected=["B01"], ranked=["B01"], direct=["B01"], k=1))

class OmissionExperiment(unittest.TestCase):
    def test_same_ranked_list_different_final_set(self):
        data = review.load()
        question = data["questions"][1]
        run = review.evaluate(question, data["cases"], 4, 2)["run"]
        dropped = dict(run, direct=run["direct"][1:])
        self.assertEqual(replay(run)["recall_at_k"], replay(dropped)["recall_at_k"])
        self.assertEqual(replay(dropped)["review_losses"], [run["direct"][0]])
        self.assertFalse(replay(dropped)["retrieval_misses"])
