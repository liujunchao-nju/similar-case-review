"""零第三方依赖的 Model Context Protocol (MCP) Server（JSON-RPC 2.0 over stdio）。

启动方式：
    python mcp_server.py
"""

from __future__ import annotations

import json
import sys
from typing import Any

import review

PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_VERSIONS = ("2025-03-26", "2024-11-05")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "scr_status_guide",
        "description": "返回类案复核六种状态码及其处置建议（区分未执行、零候选、全部排除、待核、对照、直接）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "scr_retrieve_bm25",
        "description": "使用倒排二元索引 + BM25（可选结构化槽位加权 hybrid）检索示例或自定义案例集。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "查询文本"},
                "cases": {"type": "array", "description": "可选自定义案例列表；省略时使用虚构示例库"},
                "limit": {"type": "integer", "default": 4},
                "issue": {"type": "string"},
                "relation": {"type": "string"},
                "fact": {"type": "string"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "scr_compare_methods",
        "description": "在示例或自定义评测集上对比 char-bigram / BM25 / hybrid 三种检索策略（Recall@K / Precision@K / MRR@K / NDCG@K）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 4},
            },
        },
    },
    {
        "name": "scr_score_ranking",
        "description": "按固定 K 计算排名指标（查准率、召回率、MRR、NDCG）与检索漏检 / 复核漏列归因。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "expected": {"type": "array", "items": {"type": "string"}},
                "ranked": {"type": "array", "items": {"type": "string"}},
                "direct": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer"},
            },
            "required": ["expected", "ranked", "direct", "limit"],
        },
    },
]


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    if name == "scr_status_guide":
        return {"states": review.STATES}
    if name == "scr_retrieve_bm25":
        cases = args.get("cases") or review.load()["cases"]
        idx = review.SearchIndex(cases)
        limit = int(args.get("limit", 4))
        if any(args.get(k) for k in ("issue", "relation", "fact")):
            rows = review.retrieve_hybrid(
                args["query"], idx, limit,
                issue=args.get("issue"), relation=args.get("relation"), fact=args.get("fact"),
            )
            mode = "hybrid"
        else:
            rows = review.retrieve_bm25(args["query"], idx, limit)
            mode = "bm25"
        return {
            "mode": mode,
            "results": [{"id": c["id"], "score": round(s, 4), "issue": c.get("issue"), "fact": c.get("fact")} for s, c in rows],
        }
    if name == "scr_compare_methods":
        return review.compare_methods(review.load(), limit=int(args.get("limit", 4)))
    if name == "scr_score_ranking":
        metrics = review.score_ranking(args["expected"], args["ranked"], args["direct"], int(args["limit"]))
        metrics["ndcg_at_k"] = review.ndcg_at_k(args["expected"], args["ranked"], int(args["limit"]))
        return metrics
    raise KeyError(f"Unknown tool: {name}")


def handle_request(req: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any] | list[dict[str, Any]] | None:
    if isinstance(req, list):
        replies = [r for item in req if (r := handle_request(item)) is not None]
        return replies or None
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        client_ver = params.get("protocolVersion")
        ver = client_ver if client_ver in SUPPORTED_VERSIONS else PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": ver,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "similar-case-review", "version": "0.2.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            payload = _call_tool(params.get("name", ""), params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": _dump(payload)}], "isError": False},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True},
            }
    if req_id is None:
        return None
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def serve_stdio() -> int:
    _ensure_utf8_stdio()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            sys.stdout.write(_dump({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(_dump(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
