"""Replay a small fictional retrieval exercise. Only the evaluator reads labels."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import unicodedata

SAMPLE = Path(__file__).parent / "examples" / "locker.json"
STATES = {
    "not_run": "未执行。先确认检索权限和索引是否可用。",
    "no_candidates": "零候选。检索已执行，建议换用同义词补查。",
    "excluded": "全部排除。候选均未回应争点，建议扩大检索范围。",
    "pending": "尚待核实。请补查关键事实或记录要点。",
    "contrast": "仅供对照。争点相同，但关键事实不同。",
    "direct": "有直接对应的记录。仍需核对原始材料。",
}
VOCAB = {"fact": {"已锁", "未锁", "未知"}, "relation": {"租赁", "保管", "未知"},
         "issue": {"归还时间", "计费单价", "设备损坏", "未知"}}


def state(rows):
    """None denotes a skipped search, distinct from a completed empty search."""
    if rows is None:
        return "not_run"
    if not rows:
        return "no_candidates"
    grades = {row[2] for row in rows}
    for grade, code in (("直接", "direct"), ("待核", "pending"), ("对照", "contrast")):
        if grade in grades:
            return code
    return "excluded"


def load(path=SAMPLE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for group in ("cases", "questions"):
        ids = [item["id"] for item in data[group]]
        if not ids or len(ids) != len(set(ids)) or any(
                not re.fullmatch(r"[A-Za-z0-9_-]+", key) for key in ids):
            raise ValueError(f"{group} 为空或标识重复")
        for item in data[group]:
            if not item.get("text", "").strip():
                raise ValueError("缺少文本")
            for field, allowed in VOCAB.items():
                if item.get(field) not in allowed:
                    raise ValueError(f"{field} 请选用 {sorted(allowed)}")
    known = {case["id"] for case in data["cases"]}
    for q in data["questions"]:
        labels = set(q["expected"])
        if not labels or not labels <= known or len(labels) != len(q["expected"]):
            raise ValueError("目标标识缺失、重复或不在样本中")
    return data


def pairs(text):
    """Distinct adjacent characters within a word or uninterrupted phrase."""
    clean = unicodedata.normalize("NFKC", text).casefold()
    return {word[i:i+2] for word in re.findall(r"\w+", clean)
            for i in range(len(word) - 1)}


def retrieve(text, cases, limit):
    if limit < 1:
        raise ValueError("候选数必须为正")
    query = pairs(text)
    scores = [(len(query & pairs(c["text"])), c) for c in cases]
    ranked = sorted(scores, key=lambda pair: (-pair[0], pair[1]["id"]))
    return [(score, c) for score, c in ranked if score][:limit]


def _bigram_counts(text):
    clean = unicodedata.normalize("NFKC", text).casefold()
    counts = Counter()
    for word in re.findall(r"\w+", clean):
        for i in range(len(word) - 1):
            counts[word[i : i + 2]] += 1
    return counts


class SearchIndex:
    """纯标准库倒排二元索引 + BM25（IDF 与长度归一化），将大规模检索从 O(N*L) 降至亚毫秒级。"""

    def __init__(self, cases, k1=1.5, b=0.75):
        self.cases = list(cases)
        self.n_docs = len(self.cases)
        self.k1 = k1
        self.b = b
        self.postings = defaultdict(list)
        self.doc_lens = []
        for idx, case in enumerate(self.cases):
            counts = _bigram_counts(case["text"])
            dlen = sum(counts.values())
            self.doc_lens.append(dlen)
            for term, tf in counts.items():
                self.postings[term].append((idx, tf))
        self.avgdl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 1.0
        self.idf = {
            term: math.log(1.0 + (self.n_docs - len(plist) + 0.5) / (len(plist) + 0.5))
            for term, plist in self.postings.items()
        }

    def search_bm25(self, text, limit=4):
        if limit < 1:
            raise ValueError("候选数必须为正")
        if not self.n_docs:
            return []
        q_terms = pairs(text)
        scores = defaultdict(float)
        for term in q_terms:
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf[term]
            for doc_idx, tf in plist:
                dlen = self.doc_lens[doc_idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dlen / self.avgdl))
                scores[doc_idx] += idf * ((tf * (self.k1 + 1.0)) / denom)
        ranked = sorted(scores.items(), key=lambda item: (-item[1], self.cases[item[0]]["id"]))
        return [(score, self.cases[doc_idx]) for doc_idx, score in ranked[:limit]]


def retrieve_bm25(text, index_or_cases, limit=4):
    index = index_or_cases if isinstance(index_or_cases, SearchIndex) else SearchIndex(index_or_cases)
    return index.search_bm25(text, limit)


def retrieve_hybrid(text, index_or_cases, limit=4, *, issue=None, relation=None, fact=None):
    """BM25 + 结构化争点/法律关系/关键事实槽位加权。"""
    index = index_or_cases if isinstance(index_or_cases, SearchIndex) else SearchIndex(index_or_cases)
    base = {c["id"]: (s, c) for s, c in index.search_bm25(text, limit=max(limit * 3, index.n_docs))}
    if not base:
        return []
    scored = []
    for cid, (bm25_score, c) in base.items():
        boost = 0.0
        if issue and issue != "未知" and c.get("issue") == issue:
            boost += 2.0
        if relation and relation != "未知" and c.get("relation") == relation:
            boost += 1.5
        if fact and fact != "未知" and c.get("fact") == fact:
            boost += 1.0
        scored.append((bm25_score + boost, c))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return scored[:limit]


def ndcg_at_k(expected, ranked, limit):
    """计算二元相关度的 NDCG@K。"""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit 必须为正整数")
    targets = set(expected)
    if not targets:
        raise ValueError("expected 不能为空")
    dcg = sum(1.0 / math.log2(i + 1) for i, key in enumerate(ranked[:limit], 1) if key in targets)
    ideal_hits = min(len(targets), limit)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return round(dcg / idcg, 6) if idcg else 0.0


def compare_methods(data, limit=4):
    """对比 char-bigram / BM25 / hybrid 三种策略的平均查准、召回、MRR、NDCG 与四阶段归因。"""
    cases = data["cases"]
    questions = data["questions"]
    index = SearchIndex(cases)
    summary = {}
    for method in ("bigram", "bm25", "hybrid"):
        precisions, recalls, mrrs, ndcgs = [], [], [], []
        misses = Counter()
        for q in questions:
            if method == "bigram":
                hits = retrieve(q["text"], cases, limit)
            elif method == "bm25":
                hits = retrieve_bm25(q["text"], index, limit)
            else:
                hits = retrieve_hybrid(q["text"], index, limit, issue=q["issue"], relation=q["relation"], fact=q["fact"])
            ranked = [c["id"] for _, c in hits]
            direct = [c["id"] for _, c in hits if classify(q["issue"], q["fact"], q["relation"], c)[0] == "直接"]
            m = score_ranking(q["expected"], ranked, direct, limit)
            precisions.append(m["precision_at_k"])
            recalls.append(m["recall_at_k"])
            mrrs.append(m["reciprocal_rank_at_k"])
            ndcgs.append(ndcg_at_k(q["expected"], ranked, limit))
            misses["retrieval_miss"] += len(m["retrieval_misses"])
            misses["review_loss"] += len(m["review_losses"])
            misses["unexpected_direct"] += len(m["unexpected_direct"])
        n = len(questions) or 1
        summary[method] = {
            "precision_at_k": round(sum(precisions) / n, 4),
            "recall_at_k": round(sum(recalls) / n, 4),
            "mrr_at_k": round(sum(mrrs) / n, 4),
            "ndcg_at_k": round(sum(ndcgs) / n, 4),
            "failure_counts": dict(misses),
        }
    return {"limit": limit, "questions": len(questions), "methods": summary}


def classify(issue, fact, relation, case):
    # Human annotations stand in for reading the underlying materials.
    if "未知" in (case["issue"], issue, relation, case["relation"]):
        return "待核", "争点或法律关系不明"
    if case["issue"] != issue:
        return "排除", "争点不同"
    if case["relation"] != relation:
        return "对照", "法律关系不同"
    if not case.get("point", "").strip():
        return "待核", "缺少可核对的要点"
    if "未知" in (case["fact"], fact):
        return "待核", "关键事实不明"
    if case["fact"] != fact:
        return "对照", "争点相同，关键事实不同"
    return "直接", case["point"]


def review(question, cases, limit):
    rows = []
    for score, case in retrieve(question["text"], cases, limit):
        grade, reason = classify(question["issue"], question["fact"], question["relation"], case)
        rows.append((case["id"], score, grade, reason))
    return rows


def score_ranking(expected, ranked, direct, limit):
    """Binary relevance at fixed K. Unfilled ranks count as zero precision."""
    if type(limit) is not int or limit < 1 or len(ranked) > limit:
        raise ValueError("候选数量或上限无效")
    for group in (expected, ranked, direct):
        if not isinstance(group, list) or not all(isinstance(i, str) and i for i in group):
            raise ValueError("编号必须为非空字符串组成的列表")
        if len(set(group)) != len(group):
            raise ValueError("编号重复")
    targets = set(expected)
    if not targets or not set(direct) <= set(ranked):
        raise ValueError("目标不能为空，直接对应项须来自候选")
    hits = [i for i, key in enumerate(ranked, 1) if key in targets]
    return {
        "precision_at_k": len(hits) / limit,
        "recall_at_k": len(hits) / len(targets),
        "reciprocal_rank_at_k": 1 / hits[0] if hits else 0.0,
        "retrieval_misses": sorted(targets.difference(ranked)),
        "review_losses": sorted(targets.intersection(ranked).difference(direct)),
        "unexpected_direct": sorted(set(direct).difference(targets)),
    }


def evaluate(question, cases, limit, rounds):
    if rounds < 2:
        raise ValueError("至少重复两轮")
    runs = [review(question, cases, limit) for _ in range(rounds)]
    rows = runs[0]
    sequences = [tuple(row[0] for row in run) for run in runs]
    direct = [row[0] for row in rows if row[2] == "直接"]
    expected = set(question["expected"])
    return {
        "rows": rows,
        "run": {"question": question["id"], "k": limit, "expected": question["expected"],
                "ranked": list(sequences[0]), "direct": direct},
        "metrics": score_ranking(question["expected"], list(sequences[0]), direct, limit),
        "state": state(rows),
        "stable": len(set(sequences)) == 1 if any(sequences) else None,
        "hit": bool(expected.intersection(sequences[0])),
        "direct": direct,
        "missed": sorted(expected.difference(sequences[0])),
        "exact": set(direct) == expected,
    }


def join(ids):
    return "、".join(ids) or "无"


def cell(value):
    return value.replace("|", r"\|").replace("\n", " ")


def report(data, limit=4, rounds=3):
    totals = Counter()
    lines = ["# 还完相机，为什么还在计费？", "",
             f"虚构练习，仅按人工标注筛选，不构成类案认定或法律意见。每题重复 {rounds} 轮，每轮最多取 {limit} 条候选。"
             "争点和关键事实由人工标注，分数为问题和记录共有的不同相邻字对数。", ""]
    summary = []
    for q in data["questions"]:
        result = evaluate(q, data["cases"], limit, rounds)
        totals.update(key for key in ("stable", "hit", "exact") if result[key])
        totals["eligible"] += result["stable"] is not None
        labels = [q["id"], {True:"一致", False:"变化", None:"不适用"}[result["stable"]],
                  join(q["expected"]), join(result["missed"]), join(result["direct"])]
        summary.append("| " + " | ".join(map(cell, labels)) + " |")
        lines.extend([f'## {q["id"]} {q["text"]}', "",
                      f'复核状态 `{result["state"]}` {STATES[result["state"]]}', "",
                      f'人工标注为「{q["relation"]}」，争点为「{q["issue"]}」，柜门状态为「{q["fact"]}」。', "",
                      "| 编号 | 字对数 | 复核 | 核对要点或理由 |", "|---|---:|---|---|"])
        for key, score, grade, reason in result["rows"]:
            lines.append(f"| {cell(key)} | {score} | {grade} | {cell(reason)} |")
        if not result["rows"]:
            lines.append("| 空 | 0 | 无候选 | 没有相同字对 |")
        scores = result["metrics"]
        lines.extend(["", f'前 {limit} 位查准率 {scores["precision_at_k"]:.1%}，'
                      f'目标召回率 {scores["recall_at_k"]:.1%}，'
                      f'首个目标的排名倒数 {scores["reciprocal_rank_at_k"]:.3f}。'
                      f'进入候选后未列为直接对应的目标有 {join(scores["review_losses"])}。'])
        lines.append("")
    n = len(data["questions"])
    check = f'{totals["stable"]}/{totals["eligible"]}' if totals["eligible"] else "不适用"
    lines[4:4] = [
        f'非空候选的确定性自检 {check}，至少命中一个目标 {totals["hit"]}/{n} 题，'
        f'直接对应记录与目标集合完全相同 {totals["exact"]}/{n} 题。', "",
        f"| 题号 | 顺序自检 | 预设目标 | 未进入前 {limit} 条 | 直接对应记录 |",
        "|---|---|---|---|---|", *summary, ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SAMPLE)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--question", help="只查看指定题号，例如 Q3")
    parser.add_argument("--json", action="store_true", help="输出结构化结果")
    parser.add_argument("--compare", action="store_true", help="对比 bigram / BM25 / hybrid 指标")
    parser.add_argument("--status-demo", action="store_true", help="显示检索未执行等六种状态")
    args = parser.parse_args(argv)
    if args.limit < 1 or args.rounds < 2:
        parser.error("候选数至少为 1，重复轮数至少为 2")
    data = load(args.input)
    if args.status_demo:
        print(json.dumps(STATES, ensure_ascii=False, indent=2))
        return 0
    if args.compare:
        print(json.dumps(compare_methods(data, args.limit), ensure_ascii=False, indent=2))
        return 0
    if args.question:
        data["questions"] = [q for q in data["questions"] if q["id"] == args.question]
        if not data["questions"]:
            parser.error("题号不存在")
    if args.json:
        print(json.dumps({q["id"]: evaluate(q, data["cases"], args.limit, args.rounds)
                          for q in data["questions"]}, ensure_ascii=False, indent=2))
    else:
        print(report(data, args.limit, args.rounds), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
