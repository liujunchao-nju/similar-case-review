"""Replay a small fictional retrieval exercise. Only the evaluator reads labels."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

SAMPLE = Path(__file__).parent / "examples" / "locker.json"


def load(path=SAMPLE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for group in ("cases", "questions"):
        ids = [item["id"] for item in data[group]]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError(f"{group} 为空或标识重复")
        for item in data[group]:
            for field in ("id", "text", "issue", "fact"):
                if not item[field].strip():
                    raise ValueError(f"缺少 {field}")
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


def classify(issue, fact, case):
    # Human annotations stand in for reading the underlying materials.
    if case["issue"] != issue:
        return "排除", "争点不同"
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
        grade, reason = classify(question["issue"], question["fact"], case)
        rows.append((case["id"], score, grade, reason))
    return rows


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
        "stable": len(set(sequences)) == 1,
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
             f"虚构练习。每题重复 {rounds} 轮，每轮最多取 {limit} 条候选。"
             "争点和关键事实由人工标注，分数为问题和记录共有的不同相邻字对数。", ""]
    summary = []
    for q in data["questions"]:
        result = evaluate(q, data["cases"], limit, rounds)
        totals.update(key for key in ("stable", "hit", "exact") if result[key])
        labels = [q["id"], "一致" if result["stable"] else "变化",
                  join(q["expected"]), join(result["missed"]), join(result["direct"])]
        summary.append("| " + " | ".join(map(cell, labels)) + " |")
        lines.extend([f'## {q["id"]} {q["text"]}', "",
                      f'人工标注的争点为「{q["issue"]}」，柜门状态为「{q["fact"]}」。', "",
                      "| 编号 | 字对数 | 复核 | 核对要点或理由 |", "|---|---:|---|---|"])
        for key, score, grade, reason in result["rows"]:
            lines.append(f"| {cell(key)} | {score} | {grade} | {cell(reason)} |")
        if not result["rows"]:
            lines.append("| 空 | 0 | 无候选 | 没有相同字对 |")
        lines.append("")
    n = len(data["questions"])
    lines[4:4] = [
        f'候选顺序一致 {totals["stable"]}/{n} 题，至少命中一个目标 {totals["hit"]}/{n} 题，'
        f'直接类案与目标集合完全相同 {totals["exact"]}/{n} 题。', "",
        "| 题号 | 重跑顺序 | 预设目标 | 未召回 | 复核后直接类案 |",
        "|---|---|---|---|---|", *summary, ""]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SAMPLE)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if args.limit < 1 or args.rounds < 2:
        parser.error("候选数至少为 1，重复轮数至少为 2")
    print(report(load(args.input), args.limit, args.rounds), end="")
