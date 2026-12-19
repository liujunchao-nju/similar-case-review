"""Recompute scores for one exported fictional run without trusting its labels."""
import argparse
import json
from pathlib import Path

import review


def replay(run):
    data = review.load()
    if not isinstance(run, dict):
        raise ValueError("需要单轮记录对象")
    question = next((q for q in data["questions"] if q["id"] == run.get("question")), None)
    if question is None or question["expected"] != run.get("expected"):
        raise ValueError("题号或预设目标与本地虚构题库不一致")
    ranked = run.get("ranked")
    if not isinstance(ranked, list) or not all(i in [c["id"] for c in data["cases"]] for i in ranked):
        raise ValueError("候选编号不在虚构题库")
    return review.score_ranking(question["expected"], ranked, run.get("direct"), run.get("k"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(replay(json.loads(args.file.read_text(encoding="utf-8-sig"))),
                         ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
