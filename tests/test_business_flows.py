import requests

from conftest import API, AI, auth


def test_predict_returns_price(buyer_token):
    payload = {
        "brand": "Toyota",
        "age_years": 3,
        "engine": 2.0,
        "gearbox": "自动",
        "transfer_cnt": 1,
        "price_new": 20.0,
    }
    r = requests.post(f"{API}/predict", json=payload, headers=auth(buyer_token), timeout=20)
    assert r.status_code == 200, f"predict failed: {r.status_code} {r.text[:300]}"
    data = r.json()
    assert isinstance(data, dict)
    price = data.get("predicted_price") or data.get("price")
    assert price is not None and float(price) > 0


def test_forum_post_comment_flow(buyer_token, seller_token, buyer_me, marker):
    r = requests.post(
        f"{API}/forum/posts",
        json={"content": f"测试帖子 {marker}"},
        headers=auth(buyer_token),
        timeout=10,
    )
    assert r.status_code in (200, 201), f"create post failed: {r.status_code} {r.text[:200]}"
    post = r.json()
    post_id = post.get("id") if isinstance(post, dict) else post
    assert post_id

    posts = requests.get(f"{API}/forum/posts", headers=auth(seller_token), timeout=10)
    assert posts.status_code == 200
    assert any(marker in str(p.get("content", "")) for p in posts.json())

    r = requests.post(
        f"{API}/forum/posts/{post_id}/comments",
        json={"content": f"测试评论 {marker}"},
        headers=auth(seller_token),
        timeout=10,
    )
    assert r.status_code in (200, 201), f"comment failed: {r.status_code} {r.text[:200]}"
    comments = requests.get(f"{API}/forum/posts/{post_id}/comments", headers=auth(buyer_token), timeout=10)
    assert comments.status_code == 200
    assert any(marker in str(c.get("content", "")) for c in comments.json())


def test_private_chat_flow(buyer_token, seller_token, buyer_me, seller_me, marker):
    seller_id = seller_me["id"]
    buyer_id = buyer_me["id"]
    r = requests.post(
        f"{API}/chat/{seller_id}",
        json={"content": f"私信测试 {marker}"},
        headers=auth(buyer_token),
        timeout=10,
    )
    assert r.status_code in (200, 201), f"send chat failed: {r.status_code} {r.text[:200]}"
    history = requests.get(f"{API}/chat/{buyer_id}", headers=auth(seller_token), timeout=10)
    assert history.status_code == 200
    assert any(marker in str(m.get("content", "")) for m in history.json())
    inbox = requests.get(f"{API}/chat/inbox", headers=auth(seller_token), timeout=10)
    assert inbox.status_code == 200


def test_admin_overview_permissions(buyer_token, seller_token, admin_token):
    assert requests.get(f"{API}/admin/overview", timeout=10).status_code == 401
    assert requests.get(f"{API}/admin/overview", headers=auth(buyer_token), timeout=10).status_code == 403
    assert requests.get(f"{API}/admin/overview", headers=auth(seller_token), timeout=10).status_code == 403
    r = requests.get(f"{API}/admin/overview", headers=auth(admin_token), timeout=10)
    assert r.status_code == 200


def test_ai_chat_session_crud_and_permissions(buyer_token, marker):
    assert requests.get(f"{AI}/chat/sessions", timeout=10).status_code == 401
    assert requests.get(f"{AI}/rag/docs", timeout=10).status_code == 401

    r = requests.post(
        f"{AI}/chat/sessions",
        json={"title": marker},
        headers=auth(buyer_token),
        timeout=10,
    )
    assert r.status_code in (200, 201), f"create session failed: {r.status_code} {r.text[:200]}"
    session = r.json()
    sid = session.get("id") or session.get("session_id")
    assert sid
    try:
        listed = requests.get(f"{AI}/chat/sessions", headers=auth(buyer_token), timeout=10)
        assert listed.status_code == 200
        assert any(str(sid) == str(s.get("id") or s.get("session_id")) for s in listed.json())
        msgs = requests.get(f"{AI}/chat/sessions/{sid}/messages", headers=auth(buyer_token), timeout=10)
        assert msgs.status_code == 200
    finally:
        requests.delete(f"{AI}/chat/sessions/{sid}", headers=auth(buyer_token), timeout=10)


def test_rag_upload_search_delete(buyer_token, marker):
    content = f"{marker} 这是一段用于自动化测试的车辆资料文本，包含关键词 {marker}。"
    r = requests.post(
        f"{AI}/rag/upload",
        headers=auth(buyer_token),
        files={"file": ("ci_test.txt", content.encode("utf-8"), "text/plain")},
        timeout=30,
    )
    assert r.status_code in (200, 201), f"rag upload failed: {r.status_code} {r.text[:300]}"
    doc = r.json()
    doc_id = doc.get("id") or doc.get("doc_id")
    assert doc_id, f"no doc id: {doc}"
    try:
        docs = requests.get(f"{AI}/rag/docs", headers=auth(buyer_token), timeout=10)
        assert docs.status_code == 200
        assert any(doc_id == (d.get("id") or d.get("doc_id")) for d in docs.json())
        search = requests.post(
            f"{AI}/rag/search",
            json={"query": marker},
            headers=auth(buyer_token),
            timeout=30,
        )
        assert search.status_code == 200, f"rag search failed: {search.status_code} {search.text[:200]}"
        hits = search.json()
        if isinstance(hits, dict):
            hits = hits.get("results") or hits.get("chunks") or []
        assert hits, f"rag search returned no hits: {search.text[:300]}"
        assert any(marker in str(h.get("content", "")) for h in hits)
        assert any(float(h.get("vector_score") or 0) > 0 for h in hits), (
            f"no vector hits (UUID normalization regression?): {search.text[:500]}"
        )
    finally:
        requests.delete(f"{AI}/rag/docs/{doc_id}", headers=auth(buyer_token), timeout=10)