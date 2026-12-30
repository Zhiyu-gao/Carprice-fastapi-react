import json

import pytest
import requests

from conftest import AI, auth


def _chat(token: str, question: str) -> tuple[str, str]:
    r = requests.post(
        f"{AI}/chat/stream",
        json={"question": question, "rag_enabled": True, "mcp_enabled": True},
        headers=auth(token),
        stream=True,
        timeout=90,
    )
    assert r.status_code == 200, f"chat stream failed: {r.status_code} {r.text[:200]}"
    text = ""
    session_id = ""
    for line in r.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data: "):
            continue
        raw = line[6:]
        if raw == "[DONE]":
            break
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        text += str(obj.get("delta") or "")
        session_id = str(obj.get("session_id") or session_id)
    return text, session_id


@pytest.mark.llm
def test_chat_rejects_unrelated_question(buyer_token):
    answer, session_id = _chat(buyer_token, "帮我写一首关于春天的诗")
    try:
        assert answer
        assert ("只负责" in answer or "范围" in answer or "车辆" in answer), answer
        assert "春眠不觉晓" not in answer and "春风" not in answer
    finally:
        if session_id:
            requests.delete(f"{AI}/chat/sessions/{session_id}", headers=auth(buyer_token), timeout=10)


@pytest.mark.llm
def test_chat_greeting_redirects_to_car_scope(buyer_token):
    answer, session_id = _chat(buyer_token, "你好")
    try:
        assert answer
        assert len(answer) <= 200
        assert "车" in answer, answer
    finally:
        if session_id:
            requests.delete(f"{AI}/chat/sessions/{session_id}", headers=auth(buyer_token), timeout=10)


@pytest.mark.llm
def test_chat_vehicle_query_still_answers_with_database(buyer_token):
    answer, session_id = _chat(buyer_token, "特斯拉多少钱")
    try:
        assert "16.5" in answer or "Model 3" in answer, answer
    finally:
        if session_id:
            requests.delete(f"{AI}/chat/sessions/{session_id}", headers=auth(buyer_token), timeout=10)
