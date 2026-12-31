import requests

from conftest import API, auth


def test_unauthorized_rejected(buyer_token=None):
    for path in ["/me", "/admin/users", "/buyer/purchase-intents", "/crawl-tasks"]:
        r = requests.get(f"{API}{path}", timeout=10)
        assert r.status_code == 401, f"{path} expected 401, got {r.status_code}"


def test_wrong_password_rejected():
    r = requests.post(
        f"{API}/auth/login",
        data={"username": "buyer@nrydawang.shop", "password": "wrong-password"},
        timeout=10,
    )
    assert r.status_code in (400, 401, 403)


def test_roles_returned_by_me(buyer_token, seller_token, admin_token):
    roles = {}
    for name, token in [("buyer", buyer_token), ("seller", seller_token), ("admin", admin_token)]:
        r = requests.get(f"{API}/me", headers=auth(token), timeout=10)
        assert r.status_code == 200, r.text[:200]
        data = r.json()
        roles[name] = data.get("role")
        assert data.get("email")
    assert roles["buyer"] == "buyer"
    assert roles["seller"] == "seller"
    assert roles["admin"] == "admin"


def test_admin_users_permission_matrix(buyer_token, seller_token, admin_token):
    assert requests.get(f"{API}/admin/users", timeout=10).status_code == 401
    assert requests.get(f"{API}/admin/users", headers=auth(buyer_token), timeout=10).status_code == 403
    assert requests.get(f"{API}/admin/users", headers=auth(seller_token), timeout=10).status_code == 403
    r = requests.get(f"{API}/admin/users", headers=auth(admin_token), timeout=10)
    assert r.status_code == 200
    assert isinstance(r.json(), (list, dict))


def test_buyer_intents_permission_matrix(buyer_token, seller_token, admin_token):
    assert requests.get(f"{API}/buyer/purchase-intents", timeout=10).status_code == 401
    assert requests.get(f"{API}/buyer/purchase-intents", headers=auth(buyer_token), timeout=10).status_code == 200
    assert requests.get(f"{API}/buyer/purchase-intents", headers=auth(seller_token), timeout=10).status_code == 403
    assert requests.get(f"{API}/buyer/purchase-intents", headers=auth(admin_token), timeout=10).status_code == 403


def test_internal_operation_routes_require_login(buyer_token):
    routes = [
        "/crawl-tasks",
        "/crawl-cars",
        "/train-cars",
        "/model-training/status",
        "/annotations/ids",
    ]
    for path in routes:
        r = requests.get(f"{API}{path}", timeout=10)
        assert r.status_code == 401, f"{path} unauth expected 401, got {r.status_code}"
        r2 = requests.get(f"{API}{path}", headers=auth(buyer_token), timeout=10)
        assert r2.status_code not in (401, 403), f"{path} logged in unexpected {r2.status_code}"

    r = requests.get(f"{API}/files/oss-url", params={"path": "data/not-exist.txt"}, timeout=10)
    assert r.status_code in (401, 403), f"oss-url unauth expected 401/403, got {r.status_code}"

def test_admin_users_include_ip_and_last_used_fields(buyer_token, admin_token):
    # 先触发一次已登录访问，再检查管理员列表是否返回活动字段
    me = requests.get(f"{API}/me", headers=auth(buyer_token), timeout=10)
    assert me.status_code == 200, me.text[:200]

    r = requests.get(f"{API}/admin/users", headers=auth(admin_token), timeout=10)
    assert r.status_code == 200
    data = r.json()
    items = data["items"] if isinstance(data, dict) else data
    buyer = next((u for u in items if u.get("email") == "buyer@nrydawang.shop"), None)
    assert buyer is not None, "buyer should exist in admin users"
    for field in ("last_login_at", "last_login_ip", "last_used_at", "last_used_ip"):
        assert field in buyer, f"missing field {field}"
    assert buyer["last_login_at"]
    assert buyer["last_login_ip"]
    assert buyer["last_used_at"]
    assert buyer["last_used_ip"]
