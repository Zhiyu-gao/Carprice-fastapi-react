import json

import pytest
import requests

from conftest import AI, auth


def _upload(token: str, filename: str, content: str) -> str:
    r = requests.post(
        f"{AI}/rag/upload",
        headers=auth(token),
        files={"file": (filename, content.encode("utf-8"), "text/plain")},
        timeout=30,
    )
    assert r.status_code in (200, 201), f"rag upload failed: {r.status_code} {r.text[:300]}"
    doc = r.json()
    doc_id = doc.get("id") or doc.get("doc_id")
    assert doc_id, f"no doc id: {doc}"
    return str(doc_id)


def _delete(token: str, doc_id: str) -> None:
    requests.delete(f"{AI}/rag/docs/{doc_id}", headers=auth(token), timeout=10)


def _search(token: str, query: str) -> list[dict]:
    r = requests.post(
        f"{AI}/rag/search",
        json={"query": query},
        headers=auth(token),
        timeout=30,
    )
    assert r.status_code == 200, f"rag search failed: {r.status_code} {r.text[:200]}"
    data = r.json()
    if isinstance(data, dict):
        data = data.get("results") or data.get("chunks") or []
    return data


def _chat_stream(token: str, question: str) -> tuple[str, str]:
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


def test_rag_upload_validation(buyer_token, marker):
    # 未登录不能上传
    r = requests.post(
        f"{AI}/rag/upload",
        files={"file": (f"{marker}.txt", b"hello", "text/plain")},
        timeout=10,
    )
    assert r.status_code == 401

    # 空文件
    r = requests.post(
        f"{AI}/rag/upload",
        headers=auth(buyer_token),
        files={"file": (f"{marker}_empty.txt", b"", "text/plain")},
        timeout=10,
    )
    assert r.status_code == 400

    # 不支持的文件后缀
    r = requests.post(
        f"{AI}/rag/upload",
        headers=auth(buyer_token),
        files={"file": (f"{marker}.exe", b"binary", "application/octet-stream")},
        timeout=10,
    )
    assert r.status_code == 400


def test_rag_long_document_is_chunked_and_retrievable(buyer_token, marker):
    filename = f"ci_rag_long_{marker}.txt"
    sections = []
    for idx, topic in enumerate(["过户", "电池", "质保"]):
        lines = [f"{idx + 1}. {topic}规定"]
        lines += [f"{topic}说明：" + "这是用于测试切片和检索的填充内容。" * 12 for _ in range(8)]
        lines.append(f"{marker}_{topic}：{topic}关键结论是 {idx + 1} 个工作日内完成。")
        sections.append("\n".join(lines))

    doc_id = _upload(buyer_token, filename, "\n".join(sections))
    try:
        hits = _search(buyer_token, f"{marker}_质保")
        assert hits, "长文档检索没有返回命中"
        combined = " ".join(str(h.get("content", "")) for h in hits)
        assert f"{marker}_质保" in combined
        assert any(
            filename == str(h.get("filename", "")) or filename in str(h.get("filename", ""))
            for h in hits
        )
    finally:
        _delete(buyer_token, doc_id)


def test_rag_documents_are_isolated_and_top_hit_matches(buyer_token, marker):
    filename_a = f"ci_rag_a_{marker}.txt"
    filename_b = f"ci_rag_b_{marker}.txt"
    content_a = f"{marker}_A 资料：星云 A 车型的专属保养周期是 6000 公里。"
    content_b = f"{marker}_B 资料：星云 B 车型的专属保养周期是 15000 公里。"

    doc_a = _upload(buyer_token, filename_a, content_a)
    doc_b = _upload(buyer_token, filename_b, content_b)
    try:
        hits = _search(buyer_token, f"{marker}_A 保养周期")
        assert hits, "文档 A 检索没有命中"
        top = hits[0]
        assert filename_a in str(top.get("filename", "")) or filename_a in str(top.get("doc_id", ""))
        assert f"{marker}_A" in str(top.get("content", ""))
    finally:
        _delete(buyer_token, doc_a)
        _delete(buyer_token, doc_b)


@pytest.mark.llm
def test_rag_chat_cites_uploaded_document(buyer_token, marker):
    filename = f"ci_rag_chat_{marker}.txt"
    content = (
        f"# 星云 X1 测试资料\n"
        f"{marker}：星云 X1 的整车质保期为 9 年或 18 万公里，"
        f"保养周期为每 12000 公里一次。"
    )
    doc_id = _upload(buyer_token, filename, content)
    session_id = ""
    try:
        answer, session_id = _chat_stream(
            buyer_token,
            "请根据我上传的资料回答：星云 X1 的整车质保期是多少？",
        )
        assert "9" in answer and ("18" in answer or "万公里" in answer), answer[:300]
    finally:
        _delete(buyer_token, doc_id)
        if session_id:
            requests.delete(
                f"{AI}/chat/sessions/{session_id}",
                headers=auth(buyer_token),
                timeout=10,
            )
