import requests

from conftest import API, AI, BASE_URL


def test_frontend_served():
    r = requests.get(BASE_URL + "/", timeout=10)
    assert r.status_code == 200
    assert "<div id=\"root\"" in r.text or "<html" in r.text.lower()


def test_backend_openapi():
    r = requests.get(f"{API}/openapi.json", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert "paths" in data
    for path in ["/auth/login", "/predict", "/forum/posts", "/admin/users", "/buyer/purchase-intents"]:
        assert path in data["paths"], f"missing route {path}"


def test_ai_debug_config():
    r = requests.get(f"{AI}/debug/config", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert "deepseek" in data
    assert data["deepseek"].get("base_url")

def test_china_map_is_self_hosted():
    r = requests.get(BASE_URL + "/data/china.json", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) >= 30


def test_health_endpoints():
    r = requests.get(f"{API}/health", timeout=10)
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "backend"}

    r = requests.get(f"{AI}/health", timeout=10)
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "ai_service"}


def test_ai_routes_are_proxied_without_double_prefix():
    # 真实 AI 接口必须存在（未登录返回 401，而不是 nginx 404）
    for path in ["/chat/sessions", "/rag/docs", "/debug/config"]:
        r = requests.get(AI + path, timeout=10)
        assert r.status_code in (200, 401), f"{path}: {r.status_code}"

    # 防止前端 base URL 配置错误再次产生 /ai/ai 双前缀
    r = requests.get(BASE_URL + "/ai/ai/debug/config", timeout=10)
    assert r.status_code == 404
