import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ai_service" / "scripts" / "rag_eval.py"
spec = importlib.util.spec_from_file_location("rag_eval", SCRIPT)
rag_eval = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(rag_eval)


def test_retrieval_metrics_hit_recall_mrr_ndcg():
    case = {
        "id": "case_1",
        "question": "测试问题",
        "relevant": [
            {"source": "用户手册", "contains": ["9年", "18万公里"]},
            {"source": "过户指南", "contains": ["身份证"]},
        ],
    }
    hits = [
        {"filename": "无关.txt", "content": "完全无关的内容"},
        {"filename": "星云X1用户手册.pdf", "content": "质保期为 9 年或 18 万公里"},
        {"filename": "过户指南.docx", "content": "需要身份证原件"},
    ]
    metrics = rag_eval.compute_retrieval_metrics(case, hits, [1, 2, 3])

    assert metrics["1"] == {"hit_rate": 0, "recall": 0.0, "mrr": 0.0, "ndcg": 0.0}
    # 第 2 名命中第一条证据：Hit=1，Recall=1/2，MRR=1/2
    assert metrics["2"]["hit_rate"] == 1
    assert metrics["2"]["recall"] == 0.5
    assert metrics["2"]["mrr"] == 0.5
    # Top-3 两条证据都覆盖，Recall=1
    assert metrics["3"]["recall"] == 1.0
    assert metrics["3"]["mrr"] == 0.5
    assert 0 < metrics["3"]["ndcg"] < 1


def test_answer_evaluation_keywords_and_refusal():
    case = {
        "id": "a1",
        "question": "质保多少",
        "must_include": ["9", "18"],
        "must_not_include": ["终身质保"],
    }
    ok = rag_eval.evaluate_answer(case, "资料显示质保为 9 年或 18 万公里。")
    assert ok["checked"] is True and ok["passed"] is True

    bad = rag_eval.evaluate_answer(case, "这台车提供终身质保，质保 9 年。")
    assert bad["passed"] is False

    unanswerable = {"id": "u1", "question": "支持飞行吗", "unanswerable": True}
    refused = rag_eval.evaluate_answer(unanswerable, "资料中未找到相关信息。")
    assert refused["passed"] is True
    hallucinated = rag_eval.evaluate_answer(unanswerable, "支持，飞行高度 1000 米。")
    assert hallucinated["passed"] is False


def test_dataset_validation_and_sample_file():
    cases = rag_eval.load_dataset(ROOT / "ai_service" / "eval" / "rag_golden.sample.jsonl")
    assert len(cases) >= 4
    assert any(c.get("unanswerable") for c in cases)

    try:
        rag_eval.validate_cases(
            [
                {"id": "dup", "question": "q1", "unanswerable": True},
                {"id": "dup", "question": "q2", "unanswerable": True},
            ]
        )
    except ValueError as exc:
        assert "id 重复" in str(exc)
    else:
        raise AssertionError("duplicate id should fail validation")


def test_parse_cutoffs_always_includes_gate_k():
    assert rag_eval._parse_cutoffs("1,3", 5) == [1, 3, 5]
