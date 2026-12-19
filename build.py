"""Recalculate public aggregate metrics and freeze the offline demo from review.py."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean

import review

ROOT = Path(__file__).resolve().parent
CUTS = (1, 3, 8, 10, 20, 30, 60)


def metrics(histogram):
    ranks = []
    for key, count in histogram.items():
        rank = 0 if key == "未匹配" else int(key)
        if type(count) is not int or count < 1 or (key != "未匹配" and rank < 1):
            raise ValueError("排名与频数必须为正整数")
        ranks.extend([rank] * count)
    if not ranks:
        raise ValueError("空分布")
    return {"n": len(ranks),
            "hits": {str(k): sum(0 < r <= k for r in ranks) for k in CUTS},
            "mrr8": round(mean(1 / r if 0 < r <= 8 else 0 for r in ranks), 4)}


def summary():
    source = json.loads((ROOT / "examples/ranks.json").read_text(encoding="utf8"))
    results = {}
    for name, groups in source.items():
        total = Counter()
        results[name] = {}
        for label, hist in groups.items():
            total.update(hist)
            results[name][label] = metrics(hist)
        results[name]["合计"] = metrics(total)
    return results


def demo():
    data = review.load()
    cards = []
    for question in data["questions"]:
        normal = review.evaluate(question, data["cases"], 6, 3)
        unknown = review.review(dict(question, fact="未知"), data["cases"], 6)
        rows = normal["rows"]
        cards.append({**question, "rows": rows, "unknown": unknown,
                      "states": [[review.state(r[:k]) for k in range(1, 7)]
                                 for r in (rows, unknown)]})
    return {"cards": cards, "cases": {c["id"]: c for c in data["cases"]},
            "states": review.STATES, "stats": summary()}


def outputs():
    for limit in (1, 4):
        yield f"examples/top{limit}.md", review.report(review.load(), limit)
    yield "docs/data.js", "const lab = " + json.dumps(
        demo(), ensure_ascii=False, indent=2) + ";\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="更新静态演示数据和报告")
    args = parser.parse_args()
    for name, groups in summary().items():
        row = groups["合计"]
        print(name, "题数", row["n"], "各截止位命中题数", row["hits"], "MRR@8", row["mrr8"])
    if args.write:
        for path, content in outputs():
            (ROOT / path).write_text(content, encoding="utf8", newline="\n")
