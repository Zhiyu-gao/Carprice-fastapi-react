import requests

from conftest import API, auth


def test_dongchedi_login_endpoints_require_auth():
    r = requests.post(
        f"{API}/crawl-tasks/dongchedi-login/start",
        json={"phone": "13800000000"},
        timeout=10,
    )
    assert r.status_code == 401
    r = requests.post(
        f"{API}/crawl-tasks/cookie-pool/import",
        json={"content": "{}"},
        timeout=10,
    )
    assert r.status_code == 401


def test_dongchedi_login_rejects_invalid_phone(admin_token):
    headers = auth(admin_token)
    for phone in ["123", "1380013800a", "12800138000"]:
        r = requests.post(
            f"{API}/crawl-tasks/dongchedi-login/start",
            json={"phone": phone},
            headers=headers,
            timeout=10,
        )
        assert r.status_code in (400, 422), f"{phone}: {r.status_code} {r.text[:200]}"


def test_dongchedi_verify_rejects_unknown_session(admin_token):
    r = requests.post(
        f"{API}/crawl-tasks/dongchedi-login/verify",
        json={"session_id": "not-exist", "code": "123456"},
        headers=auth(admin_token),
        timeout=10,
    )
    assert r.status_code == 400
    assert "不存在或已过期" in r.json().get("detail", "")


def test_cookie_import_rejects_invalid_payload(admin_token):
    headers = auth(admin_token)
    invalid_payloads = [
        {"content": ""},
        {"content": "not-json"},
        {"content": '{"cookies": []}'},
        {
            "content": '[{"name":"a","value":"b","domain":".example.com"}]',
        },
    ]
    for payload in invalid_payloads:
        r = requests.post(
            f"{API}/crawl-tasks/cookie-pool/import",
            json=payload,
            headers=headers,
            timeout=10,
        )
        assert r.status_code == 400, f"{payload}: {r.status_code} {r.text[:200]}"


def test_cookie_pool_status_shape(admin_token):
    r = requests.get(
        f"{API}/crawl-tasks/cookie-pool/status",
        headers=auth(admin_token),
        timeout=10,
    )
    assert r.status_code == 200
    data = r.json()
    assert "active_count" in data
    assert "expired_count" in data
    assert "pool_dir" in data


def test_cookie_pool_health_shape(admin_token):
    r = requests.get(
        f"{API}/crawl-tasks/cookie-pool/health",
        params={"probe": "false"},
        headers=auth(admin_token),
        timeout=15,
    )
    assert r.status_code == 200, r.text[:200]
    data = r.json()
    assert data.get("status") in {"empty", "healthy", "expiring_soon", "invalid"}
    assert "checked_at" in data
    assert "valid_count" in data
    assert "failed_count" in data
    assert "expiring_soon_count" in data
    assert "check_interval_hours" in data
    assert isinstance(data.get("cookies"), list)


def test_dongchedi_captcha_rejects_unknown_session(admin_token):
    headers = auth(admin_token)
    r = requests.post(
        f"{API}/crawl-tasks/dongchedi-login/captcha",
        json={"session_id": "not-exist", "action": "drag", "distance": 100},
        headers=headers,
        timeout=10,
    )
    assert r.status_code == 400
    assert "不存在或已过期" in r.json().get("detail", "")
    r = requests.post(
        f"{API}/crawl-tasks/dongchedi-login/captcha",
        json={"session_id": "not-exist", "action": "drag", "distance": 999},
        headers=headers,
        timeout=10,
    )
    assert r.status_code in (400, 422)
