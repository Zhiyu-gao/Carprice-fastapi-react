import os
import subprocess
import time
import uuid

import pytest
import requests

BASE_URL = os.environ.get("CARPRICE_BASE_URL", "http://127.0.0.1").rstrip("/")
API = BASE_URL + "/api"
AI = BASE_URL + "/ai"
AI_ROOT = BASE_URL
DB_CONTAINER = os.environ.get("CARPRICE_DB_CONTAINER", "vehicle_mysql")
DB_NAME = os.environ.get("CARPRICE_DB_NAME", "vehicle_price_db")

BUYER_USER = os.environ.get("CARPRICE_BUYER_USER", "buyer@nrydawang.shop")
SELLER_USER = os.environ.get("CARPRICE_SELLER_USER", "seller@nrydawang.shop")
ADMIN_USER = os.environ.get("CARPRICE_ADMIN_USER", "admin@nrydawang.shop")
PASSWORD = os.environ.get("CARPRICE_DEMO_PASSWORD", "Aa451145473")


def wait_http(url: str, timeout: int = 30) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=3)
            if r.status_code < 500:
                return
            last = f"HTTP {r.status_code}"
        except Exception as exc:  # pragma: no cover - diagnostics
            last = repr(exc)
        time.sleep(1)
    raise RuntimeError(f"service not ready: {url} ({last})")


def login(username: str, password: str = PASSWORD) -> str:
    r = requests.post(
        f"{API}/auth/login",
        data={"username": username, "password": password},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=10,
    )
    assert r.status_code == 200, f"login failed for {username}: {r.status_code} {r.text[:200]}"
    data = r.json()
    token = data.get("access_token") or data.get("token")
    assert token, f"no token in login response: {data}"
    return token


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def mysql_exec(sql: str) -> None:
    """Execute cleanup SQL inside the MySQL container (best effort)."""
    if os.environ.get("CI_SKIP_DB_CLEANUP") == "1":
        return
    try:
        subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                DB_CONTAINER,
                "mysql",
                "-uroot",
                "-p123456",
                "-N",
                DB_NAME,
            ],
            input=sql,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
    except Exception:
        pass


@pytest.fixture(scope="session", autouse=True)
def _wait_services():
    wait_http(f"{API}/docs", timeout=40)
    wait_http(f"{AI}/debug/config", timeout=20)


@pytest.fixture(scope="session")
def buyer_token():
    return login(BUYER_USER)


@pytest.fixture(scope="session")
def seller_token():
    return login(SELLER_USER)


@pytest.fixture(scope="session")
def admin_token():
    return login(ADMIN_USER)


@pytest.fixture(scope="session")
def buyer_me(buyer_token):
    r = requests.get(f"{API}/me", headers=auth(buyer_token), timeout=10)
    assert r.status_code == 200, r.text[:200]
    return r.json()


@pytest.fixture(scope="session")
def seller_me(seller_token):
    r = requests.get(f"{API}/me", headers=auth(seller_token), timeout=10)
    assert r.status_code == 200, r.text[:200]
    return r.json()


def pytest_collection_modifyitems(config, items):
    """真实调用大模型的用例默认跳过，只有 RUN_LLM_TESTS=1 时才运行。"""
    if os.environ.get("RUN_LLM_TESTS") == "1":
        return
    skip_llm = pytest.mark.skip(reason="set RUN_LLM_TESTS=1 to run real LLM tests")
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip_llm)


@pytest.fixture()
def marker():
    m = f"CI_TEST_{uuid.uuid4().hex[:12]}"
    yield m
    # remove data created by the test only
    mysql_exec(
        f"DELETE FROM forum_comments WHERE content LIKE '%{m}%';\n"
        f"DELETE FROM forum_posts WHERE content LIKE '%{m}%';\n"
        f"DELETE FROM direct_messages WHERE content LIKE '%{m}%';\n"
    )