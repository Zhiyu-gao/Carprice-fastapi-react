#!/usr/bin/env python3
"""RAG 固定评测集脚本。

用法（在 ai_service 目录或 ai_service 容器内）：
    uv run python scripts/rag_eval.py --dataset eval/rag_golden.sample.jsonl
    uv run python scripts/rag_eval.py --dataset eval/rag_golden.jsonl --with-answer \
        --http-base http://127.0.0.1 --username admin@nrydawang.shop --password '...'

默认直接调用本地 rag_store.retrieve；传 --http-base 时改走线上 HTTP 接口。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

AI_ROOT = Path(__file__).resolve().parents[1]
if str(AI_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_ROOT))

REFUSAL_CUES = (
    "未找到",
    "没有找到",
    "没有提到",
    "没有提到相关",
    "没有相关资料",
    "资料中没有",
    "资料里没有",
    "无法确定",
    "无法回答",
    "查不到",
    "未提及",
)


def _norm(value: Any) -> str:
    """去掉空白并转小写，避免 '9 年' 和 '9年' 因为空格判定不一致。"""
    return re.sub(r"\s+", "", str(value or "")).lower()


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def load_dataset(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        raise ValueError(f"评测集不存在: {p}")

    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        payload = json.loads(text)
        cases = payload.get("cases", []) if isinstance(payload, dict) else payload
    else:
        cases = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"第 {lineno} 行不是合法 JSON: {exc}") from exc

    if not isinstance(cases, list) or not cases:
        raise ValueError("评测集为空，至少需要 1 条用例")
    validate_cases(cases)
    return cases


def validate_cases(cases: list[dict[str, Any]]) -> None:
    errors: list[str] = []
    seen: set[str] = set()
    for idx, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            errors.append(f"第 {idx} 条不是对象")
            continue
        cid = str(case.get("id") or "").strip()
        if not cid:
            errors.append(f"第 {idx} 条缺少 id")
        elif cid in seen:
            errors.append(f"id 重复: {cid}")
        seen.add(cid)

        if not str(case.get("question") or "").strip():
            errors.append(f"{cid or idx}: question 不能为空")

        relevant = case.get("relevant") or []
        if not isinstance(relevant, list):
            errors.append(f"{cid or idx}: relevant 必须是数组")
            relevant = []
        if not relevant and not case.get("unanswerable"):
            errors.append(f"{cid or idx}: 需要有 relevant，或显式设置 unanswerable=true")
        for ridx, rule in enumerate(relevant, start=1):
            if not isinstance(rule, dict) or not (rule.get("source") or rule.get("contains")):
                errors.append(f"{cid or idx}: relevant[{ridx}] 至少要有 source 或 contains")

        for field in ("must_include", "must_not_include"):
            if field in case and not isinstance(case[field], list):
                errors.append(f"{cid or idx}: {field} 必须是数组")

    if errors:
        raise ValueError("评测集校验失败:\n- " + "\n- ".join(errors))


def chunk_matches_rule(chunk: dict[str, Any], rule: dict[str, Any]) -> bool:
    """判断一条召回片段是否满足某个标注规则。

    规则支持：
      source: 文件名包含的字符串（可以是字符串或字符串数组）
      contains: 片段正文中必须全部出现的关键词列表
    """
    filename = _norm(chunk.get("filename") or chunk.get("source") or "")
    content = _norm(chunk.get("content") or "")
    sources = [_norm(s) for s in _as_list(rule.get("source")) if str(s).strip()]
    if sources and not any(s in filename for s in sources):
        return False
    contains = [_norm(term) for term in _as_list(rule.get("contains")) if str(term).strip()]
    return all(term in content for term in contains)


def matched_rule_indexes(chunk: dict[str, Any], relevant: list[dict[str, Any]]) -> list[int]:
    return [idx for idx, rule in enumerate(relevant) if chunk_matches_rule(chunk, rule)]


def compute_retrieval_metrics(
    case: dict[str, Any], hits: list[dict[str, Any]], cutoffs: list[int]
) -> dict[str, dict[str, float | int | None]]:
    """计算单个用例在各 cutoff 上的 Hit / Recall / MRR / nDCG。"""
    relevant = case.get("relevant") or []
    if not relevant:
        return {}
    result: dict[str, dict[str, float | int | None]] = {}
    for k in cutoffs:
        top = hits[:k]
        matched_rules: set[int] = set()
        first_rank: int | None = None
        matched_flags: list[bool] = []
        for rank, hit in enumerate(top, start=1):
            rule_idxs = matched_rule_indexes(hit, relevant)
            matched_flags.append(bool(rule_idxs))
            if rule_idxs and first_rank is None:
                first_rank = rank
            matched_rules.update(rule_idxs)

        hit_rate = 1 if first_rank is not None else 0
        recall = len(matched_rules) / len(relevant)
        mrr = 1.0 / first_rank if first_rank else 0.0

        # 标准二值 nDCG：一条召回片段只要命中任一标注规则就视为相关。
        dcg = sum(
            (1.0 if flag else 0.0) / math.log2(rank + 1)
            for rank, flag in enumerate(matched_flags, start=1)
        )
        ideal_count = min(k, len(relevant))
        idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_count + 1))
        ndcg = min(1.0, dcg / idcg) if idcg else 0.0

        result[str(k)] = {
            "hit_rate": round(hit_rate, 4),
            "recall": round(recall, 4),
            "mrr": round(mrr, 4),
            "ndcg": round(ndcg, 4),
        }
    return result


def evaluate_answer(case: dict[str, Any], answer: str) -> dict[str, Any]:
    """确定性的答案校验：关键词覆盖、禁止词、无答案题是否拒答。"""
    normalized_answer = _norm(answer)
    checks: list[dict[str, Any]] = []

    if case.get("unanswerable"):
        refused = any(_norm(cue) in normalized_answer for cue in REFUSAL_CUES)
        checks.append({"name": "refusal", "passed": refused, "expected": "明确说明资料中未找到"})
    else:
        for term in case.get("must_include") or []:
            checks.append(
                {"name": f"include:{term}", "passed": _norm(term) in normalized_answer}
            )

    for term in case.get("must_not_include") or []:
        checks.append(
            {"name": f"exclude:{term}", "passed": _norm(term) not in normalized_answer}
        )

    passed = all(item["passed"] for item in checks) if checks else None
    return {"checked": bool(checks), "passed": passed, "checks": checks}


def _http_client():
    try:
        import httpx
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("HTTP 模式需要安装 httpx（ai_service 依赖中已包含）") from exc
    return httpx


def _login_http(base: str, username: str, password: str, timeout: float = 20.0) -> str:
    if not username or not password:
        raise ValueError("HTTP 模式需要提供 --username/--password，或环境变量 RAG_EVAL_USER/RAG_EVAL_PASSWORD")
    httpx = _http_client()
    resp = httpx.post(
        f"{base}/api/auth/login",
        data={"username": username, "password": password},
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"登录失败: HTTP {resp.status_code} {resp.text[:200]}")
    data = resp.json()
    token = data.get("access_token") or data.get("token")
    if not token:
        raise RuntimeError(f"登录响应没有 token: {data}")
    return str(token)


def _http_search(base: str, token: str, query: str, top_k: int) -> list[dict[str, Any]]:
    httpx = _http_client()
    resp = httpx.post(
        f"{base}/ai/rag/search",
        json={"query": query, "top_k": top_k},
        headers={"Authorization": f"Bearer {token}"},
        timeout=60,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP 检索失败: {resp.status_code} {resp.text[:200]}")
    data = resp.json()
    if isinstance(data, dict):
        data = data.get("results") or data.get("chunks") or []
    return data if isinstance(data, list) else []


def _http_chat(
    base: str,
    token: str,
    question: str,
    provider: str | None = None,
    timeout: float = 180.0,
) -> tuple[str, str]:
    httpx = _http_client()
    payload: dict[str, Any] = {
        "question": question,
        "rag_enabled": True,
        "mcp_enabled": False,
    }
    if provider:
        payload["provider"] = provider
    answer = ""
    session_id = ""
    with httpx.stream(
        "POST",
        f"{base}/ai/chat/stream",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=timeout,
    ) as resp:
        if resp.status_code != 200:
            body = resp.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"HTTP 问答失败: {resp.status_code} {body[:200]}")
        for line in resp.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            raw = line[6:]
            if raw == "[DONE]":
                break
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            answer += str(obj.get("delta") or "")
            session_id = str(obj.get("session_id") or session_id)
    if session_id:
        try:
            httpx.delete(
                f"{base}/ai/chat/sessions/{session_id}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
        except Exception:  # noqa: BLE001
            pass
    return answer, session_id


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _fmt_percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def summarize(
    cases: list[dict[str, Any]],
    case_results: list[dict[str, Any]],
    cutoffs: list[int],
    with_answer: bool,
) -> dict[str, Any]:
    retrieval_cases = [r for r in case_results if r.get("retrieval")]
    retrieval_summary: dict[str, dict[str, float]] = {}
    for k in cutoffs:
        key = str(k)
        retrieval_summary[key] = {
            "hit_rate": round(_mean([float(r["retrieval"][key]["hit_rate"]) for r in retrieval_cases]), 4),
            "recall": round(_mean([float(r["retrieval"][key]["recall"]) for r in retrieval_cases]), 4),
            "mrr": round(_mean([float(r["retrieval"][key]["mrr"]) for r in retrieval_cases]), 4),
            "ndcg": round(_mean([float(r["retrieval"][key]["ndcg"]) for r in retrieval_cases]), 4),
        }

    summary: dict[str, Any] = {
        "total_cases": len(cases),
        "answerable_cases": len(retrieval_cases),
        "unanswerable_cases": sum(1 for c in cases if c.get("unanswerable")),
        "retrieval": retrieval_summary,
    }

    if with_answer:
        answer_results = [r for r in case_results if r.get("answer", {}).get("checked")]
        unanswerable_results = [
            r for r in answer_results if r.get("unanswerable")
        ]
        checked_answerable = [r for r in answer_results if not r.get("unanswerable")]
        summary["answer"] = {
            "checked_cases": len(answer_results),
            "pass_rate": round(
                _mean([1.0 if r["answer"]["passed"] else 0.0 for r in answer_results]), 4
            )
            if answer_results
            else None,
            "answerable_checked": len(checked_answerable),
            "answerable_pass_rate": round(
                _mean([1.0 if r["answer"]["passed"] else 0.0 for r in checked_answerable]), 4
            )
            if checked_answerable
            else None,
            "unanswerable_checked": len(unanswerable_results),
            "unanswerable_refusal_rate": round(
                _mean([1.0 if r["answer"]["passed"] else 0.0 for r in unanswerable_results]), 4
            )
            if unanswerable_results
            else None,
        }
    return summary


def render_markdown(report: dict[str, Any]) -> str:
    meta = report["meta"]
    summary = report["summary"]
    lines = [
        "# RAG 评测报告",
        "",
        f"- 生成时间：{meta['generated_at']}",
        f"- 评测集：`{meta['dataset']}`（{summary['total_cases']} 条用例，"
        f"可检索 {summary['answerable_cases']} 条，无答案 {summary['unanswerable_cases']} 条）",
        f"- 检索方式：{meta['retrieval_backend']}",
        f"- 检索耗时：平均 {meta['latency_ms']['retrieval_avg']} ms",
        "",
        "## 检索指标",
        "",
        "| K | Hit@K | Recall@K | MRR@K | nDCG@K |",
        "|---:|---:|---:|---:|---:|",
    ]
    for k, metrics in summary["retrieval"].items():
        lines.append(
            f"| {k} | {metrics['hit_rate']:.1%} | {metrics['recall']:.1%} | "
            f"{metrics['mrr']:.4f} | {metrics['ndcg']:.4f} |"
        )

    if "answer" in summary:
        answer = summary["answer"]
        lines.extend(
            [
                "",
                "## 答案指标",
                "",
                f"- 参与校验用例：{answer['checked_cases']} 条",
                f"- 答案通过率：{_fmt_percent(answer['pass_rate'])}",
                f"- 可回答题通过率：{_fmt_percent(answer['answerable_pass_rate'])}"
                f"（{answer['answerable_checked']} 条）",
                f"- 无答案题正确拒答率：{_fmt_percent(answer['unanswerable_refusal_rate'])}"
                f"（{answer['unanswerable_checked']} 条）",
                f"- 回答平均耗时：{meta['latency_ms']['answer_avg']} ms",
            ]
        )

    lines.extend(["", "## 逐题结果", "", "| ID | 问题 | 检索命中 | 答案校验 |", "|---|---|---|---|"])
    for item in report["cases"]:
        retrieval = item.get("retrieval") or {}
        gate = retrieval.get(str(meta["gate_k"])) or {}
        hit_text = "—" if not gate else ("命中" if gate.get("hit_rate") else "未命中")
        answer = item.get("answer")
        if not answer or not answer.get("checked"):
            answer_text = "—"
        else:
            answer_text = "通过" if answer.get("passed") else "未通过"
        question = str(item.get("question") or "").replace("|", "\\|")[:60]
        lines.append(f"| {item.get('id')} | {question} | {hit_text} | {answer_text} |")

    failed = [
        item
        for item in report["cases"]
        if (
            (item.get("retrieval") or {}).get(str(meta["gate_k"]), {}).get("hit_rate") == 0
            or (item.get("answer") or {}).get("passed") is False
        )
    ]
    lines.extend(["", "## 失败用例", ""])
    if not failed:
        lines.append("无。")
    else:
        for item in failed:
            reasons: list[str] = []
            gate = (item.get("retrieval") or {}).get(str(meta["gate_k"]))
            if gate and gate.get("hit_rate") == 0:
                reasons.append(f"Top-{meta['gate_k']} 未命中")
            answer = item.get("answer") or {}
            if answer.get("passed") is False:
                failed_checks = [
                    check["name"] for check in answer.get("checks", []) if not check.get("passed")
                ]
                reasons.append("答案校验未通过: " + ", ".join(failed_checks))
            lines.append(f"- **{item.get('id')}** {item.get('question')}：{'；'.join(reasons)}")
    lines.append("")
    return "\n".join(lines)


def _parse_cutoffs(raw: str, gate_k: int) -> list[int]:
    cutoffs: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        value = int(part)
        if value <= 0:
            raise ValueError("cutoffs 必须是正整数")
        cutoffs.add(value)
    if gate_k <= 0:
        raise ValueError("gate-k 必须是正整数")
    cutoffs.add(gate_k)
    return sorted(cutoffs)


def run_eval(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    cases = load_dataset(args.dataset)
    cutoffs = _parse_cutoffs(args.cutoffs, args.gate_k)
    max_k = max(cutoffs)

    http_base = (args.http_base or "").rstrip("/")
    if args.with_answer and not http_base:
        raise ValueError("--with-answer 需要同时提供 --http-base（通过线上 /ai/chat/stream 评估）")
    if http_base and not args.token:
        args.token = _login_http(http_base, args.username, args.password)

    if not http_base:
        # 本地模式：确保与 ai_service 容器/目录使用同一套数据目录和环境变量
        os.environ.setdefault("AI_DATA_DIR", str(AI_ROOT / "data"))
        try:
            from dotenv import load_dotenv

            load_dotenv(AI_ROOT / ".env")
        except Exception:  # noqa: BLE001
            pass
        from app.storage.rag_store import retrieve

        search_fn = lambda query, top_k: retrieve(query, top_k=top_k)  # noqa: E731
        retrieval_backend = "local:rag_store.retrieve"
    else:
        token = args.token
        search_fn = lambda query, top_k: _http_search(http_base, token, query, top_k)  # noqa: E731
        retrieval_backend = f"http:{http_base}/ai/rag/search"

    case_results: list[dict[str, Any]] = []
    retrieval_latencies: list[float] = []
    answer_latencies: list[float] = []

    for case in cases:
        started = time.perf_counter()
        hits: list[dict[str, Any]] = []
        error: str | None = None
        try:
            hits = search_fn(str(case["question"]), max_k)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        retrieval_latencies.append((time.perf_counter() - started) * 1000)

        item: dict[str, Any] = {
            "id": case["id"],
            "question": case["question"],
            "category": case.get("category"),
            "unanswerable": bool(case.get("unanswerable")),
            "retrieval": compute_retrieval_metrics(case, hits, cutoffs),
            "top_hits": [
                {
                    "rank": rank,
                    "filename": hit.get("filename"),
                    "score": hit.get("score"),
                    "vector_score": hit.get("vector_score"),
                    "bm25_score": hit.get("bm25_score"),
                    "matched_rules": matched_rule_indexes(hit, case.get("relevant") or []),
                    "preview": str(hit.get("content") or "")[:160],
                }
                for rank, hit in enumerate(hits, start=1)
            ],
        }
        if error:
            item["retrieval_error"] = error

        if args.with_answer:
            answer_started = time.perf_counter()
            try:
                answer, _session_id = _http_chat(
                    http_base,
                    str(args.token),
                    str(case["question"]),
                    provider=args.provider or None,
                )
                item["answer_text"] = answer
                item["answer"] = evaluate_answer(case, answer)
            except Exception as exc:  # noqa: BLE001
                item["answer_text"] = ""
                item["answer_error"] = str(exc)
                item["answer"] = {"checked": True, "passed": False, "checks": []}
            answer_latencies.append((time.perf_counter() - answer_started) * 1000)

        case_results.append(item)

    summary = summarize(cases, case_results, cutoffs, args.with_answer)
    report: dict[str, Any] = {
        "meta": {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "dataset": str(args.dataset),
            "retrieval_backend": retrieval_backend,
            "with_answer": bool(args.with_answer),
            "cutoffs": cutoffs,
            "gate_k": args.gate_k,
            "latency_ms": {
                "retrieval_avg": round(_mean(retrieval_latencies), 2),
                "answer_avg": round(_mean(answer_latencies), 2) if answer_latencies else 0,
            },
        },
        "summary": summary,
        "cases": case_results,
    }

    exit_code = 0
    gate_metrics = summary["retrieval"].get(str(args.gate_k), {})
    if args.min_hit is not None and gate_metrics.get("hit_rate", 0.0) < args.min_hit:
        exit_code = 1
    if args.min_recall is not None and gate_metrics.get("recall", 0.0) < args.min_recall:
        exit_code = 1
    if args.min_mrr is not None and gate_metrics.get("mrr", 0.0) < args.min_mrr:
        exit_code = 1
    if args.min_answer_pass is not None:
        answer_metrics = summary.get("answer") or {}
        pass_rate = answer_metrics.get("pass_rate")
        if pass_rate is None or pass_rate < args.min_answer_pass:
            exit_code = 1
    report["meta"]["gate_passed"] = exit_code == 0
    return report, exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description="RAG 固定评测集：检索指标 + 可选答案校验")
    parser.add_argument(
        "--dataset",
        default=str(AI_ROOT / "eval" / "rag_golden.sample.jsonl"),
        help="评测集路径（JSONL 或 JSON，默认 eval/rag_golden.sample.jsonl）",
    )
    parser.add_argument("--cutoffs", default="1,3,5", help="评估的 Top-K 列表，逗号分隔，默认 1,3,5")
    parser.add_argument("--gate-k", type=int, default=5, help="门禁使用的 K，默认 5")
    parser.add_argument("--http-base", default="", help="HTTP 入口地址，例如 http://127.0.0.1；不传则直接本地检索")
    parser.add_argument("--token", default=os.getenv("RAG_EVAL_TOKEN", ""), help="Bearer token（不传则用账号密码登录）")
    parser.add_argument("--username", default=os.getenv("RAG_EVAL_USER", "admin@nrydawang.shop"))
    parser.add_argument("--password", default=os.getenv("RAG_EVAL_PASSWORD", ""))
    parser.add_argument("--with-answer", action="store_true", help="额外调用 /ai/chat/stream 做答案关键词/拒答校验")
    parser.add_argument("--provider", default="", help="答案评估时指定模型提供方（可选）")
    parser.add_argument("--output-dir", default=str(AI_ROOT / "eval" / "reports"), help="报告输出目录")
    parser.add_argument("--min-hit", type=float, default=None, help="门禁：Hit@gate-k 下限，例如 0.8")
    parser.add_argument("--min-recall", type=float, default=None, help="门禁：Recall@gate-k 下限")
    parser.add_argument("--min-mrr", type=float, default=None, help="门禁：MRR@gate-k 下限")
    parser.add_argument("--min-answer-pass", type=float, default=None, help="门禁：答案校验通过率下限")
    args = parser.parse_args()

    try:
        report, exit_code = run_eval(args)
    except Exception as exc:  # noqa: BLE001
        print(f"RAG 评测失败: {exc}", file=sys.stderr)
        return 2

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    json_path = out_dir / f"rag_eval_{stamp}.json"
    md_path = out_dir / f"rag_eval_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")

    summary = report["summary"]
    print(f"评测集: {args.dataset}（{summary['total_cases']} 条）")
    for k, metrics in summary["retrieval"].items():
        print(
            f"Top-{k}: Hit={metrics['hit_rate']:.1%} Recall={metrics['recall']:.1%} "
            f"MRR={metrics['mrr']:.4f} nDCG={metrics['ndcg']:.4f}"
        )
    if "answer" in summary:
        answer = summary["answer"]
        print(
            f"答案校验: {answer['checked_cases']} 条，通过率={answer['pass_rate']}, "
            f"无答案拒答率={answer['unanswerable_refusal_rate']}"
        )
    print(f"报告已保存: {json_path}")
    print(f"          {md_path}")
    print(f"门禁结果: {'PASS' if exit_code == 0 else 'FAIL'}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
