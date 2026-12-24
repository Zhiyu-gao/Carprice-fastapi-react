import subprocess
import uuid

import requests

from conftest import API, PASSWORD, auth, mysql_exec


def _redis_get(key: str) -> str:
    r = subprocess.run(
        ["docker", "exec", "vehicle_redis", "redis-cli", "GET", key],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert r.returncode == 0, f"redis GET failed: {r.stderr}"
    return r.stdout.strip().strip('"')


def test_email_code_and_register_login_flow():
    suffix = uuid.uuid4().hex[:10]
    email = f"ci_{suffix}@citest.dev"
    username = f"ci_u_{suffix}"
    payload = {
        "email": email,
        "username": username,
        "role": "buyer",
        "full_name": "CI Test Buyer",
        "password": PASSWORD,
    }
    try:
        r = requests.post(f"{API}/auth/email/code", json={"email": email}, timeout=20)
        assert r.status_code == 200, f"email code failed: {r.status_code} {r.text[:300]}"
        body = r.json()
        assert body.get("message"), f"missing message: {body}"

        code = _redis_get(f"email_code:{email}")
        assert code.isdigit() and len(code) == 6, f"unexpected code in redis: {code!r}"
        if body.get("debug_code"):
            assert body["debug_code"] == code

        bad_code = "000000" if code != "000000" else "111111"
        bad = requests.post(f"{API}/auth/register", json={**payload, "code": bad_code}, timeout=15)
        assert bad.status_code == 400, f"wrong code should be rejected: {bad.status_code} {bad.text[:200]}"

        reg = requests.post(f"{API}/auth/register", json={**payload, "code": code}, timeout=20)
        assert reg.status_code == 200, f"register failed: {reg.status_code} {reg.text[:300]}"
        data = reg.json()
        assert data.get("email") == email

        login = requests.post(
            f"{API}/auth/login",
            data={"username": email, "password": PASSWORD},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15,
        )
        assert login.status_code == 200, f"new user login failed: {login.status_code} {login.text[:200]}"
        token = login.json().get("access_token") or login.json().get("token")
        assert token

        me = requests.get(f"{API}/me", headers=auth(token), timeout=10)
        assert me.status_code == 200, me.text[:200]
        assert me.json().get("email") == email and me.json().get("role") == "buyer"
    finally:
        mysql_exec(
            f"DELETE FROM users WHERE email = '{email}' OR username = '{username}';\n"
        )


def test_wechat_login_disabled_or_configured_gracefully():
    r = requests.get(f"{API}/auth/wechat/url", timeout=10)
    if r.status_code == 200:
        assert r.json().get("authorize_url", "").startswith("https://open.weixin.qq.com/")
    else:
        assert r.status_code == 503, f"unexpected wechat status: {r.status_code} {r.text[:200]}"
        assert "未配置" in r.text
