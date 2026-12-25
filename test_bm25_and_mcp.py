import json
import time
import unittest

import mcp_server
import review


class BenchmarkAndMcpTests(unittest.TestCase):
    def setUp(self):
        self.data = review.load()

    def test_ndcg_at_k_math(self):
        self.assertEqual(review.ndcg_at_k(["A01", "A02"], ["A01", "A02", "B01"], 3), 1.0)
        self.assertEqual(review.ndcg_at_k(["A01"], ["B01", "C01"], 2), 0.0)
        val = review.ndcg_at_k(["A01"], ["B01", "A01"], 2)
        self.assertAlmostEqual(val, 1.0 / 1.5849625, places=4)

    def test_inverted_bm25_beats_linear_scan_at_scale(self):
        base_cases = self.data["cases"]
        big = [{**c, "id": f"{c['id']}_{i}"} for i in range(2000) for c in base_cases]
        idx = review.SearchIndex(big)
        q = self.data["questions"][0]["text"]
        t0 = time.perf_counter()
        for _ in range(5):
            hits = review.retrieve_bm25(q, idx, 4)
        avg_ms = (time.perf_counter() - t0) * 1000 / 5
        self.assertEqual(len(hits), 4)
        self.assertLess(avg_ms, 50.0, f"BM25 倒排索引 12k 案例查询偏慢: {avg_ms:.2f}ms")

    def test_compare_methods_returns_all_strategies(self):
        res = review.compare_methods(self.data, limit=4)
        self.assertEqual(set(res["methods"].keys()), {"bigram", "bm25", "hybrid"})
        for m in res["methods"].values():
            self.assertIn("ndcg_at_k", m)
            self.assertIn("mrr_at_k", m)
            self.assertIn("failure_counts", m)

    def test_mcp_server_compact_json_and_tools(self):
        init = mcp_server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        call = mcp_server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "scr_compare_methods", "arguments": {"limit": 4}}})
        self.assertFalse(call["result"]["isError"])
        txt = call["result"]["content"][0]["text"]
        self.assertNotIn("\n  ", txt)
        self.assertEqual(json.loads(txt)["questions"], 4)


if __name__ == "__main__":
    unittest.main()
