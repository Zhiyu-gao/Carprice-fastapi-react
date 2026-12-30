"""懂车帝 Cookie 池健康检测。

- 使用普通 requests 带 Cookie 请求懂车帝首页和二手车列表页，判断登录态是否有效；
- 明确的失效信号（跳转 login-required、空响应、401/403）会把 Cookie 移到 _expired；
- 读取 Cookie 自身的 expires 字段，提前 N 天标记 expiring_soon；
- 后台线程按固定间隔自动巡检，结果落盘，供网页端展示。
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests
from app.services.cookie_pool_service import (
    DEFAULT_COOKIE_POOL_DIR,
    get_cookie_pool_stats,
    list_active_cookie_files,
    mark_cookie_expired,
    resolve_cookie_pool_dir,
)

logger = logging.getLogger(__name__)
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

HOME_URL = "https://www.dongchedi.com/"
USEDCAR_PROBE_URL = (
    "https://www.dongchedi.com/usedcar/"
    "x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x-x"
)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}
LOGIN_COOKIE_NAMES = {
    "sessionid",
    "sessionid_ss",
    "sid_tt",
    "uid_tt",
    "uid_tt_ss",
    "passport_auth_status",
    "passport_auth_status_ss",
}
HEALTH_FILE = DEFAULT_COOKIE_POOL_DIR.parent / "cookie_health.json"
COOKIE_HEALTH_LOG = DEFAULT_COOKIE_POOL_DIR.parent.parent / "logs" / "cookie_health.log"

_health_lock = threading.Lock()
_last_health: dict[str, Any] | None = None
_last_health_epoch: float = 0.0
_scheduler_lock = threading.Lock()
_scheduler_thread: threading.Thread | None = None
_scheduler_stop = threading.Event()


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _now_str() -> str:
    return datetime.now(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _expiring_days() -> float:
    return max(0.0, _env_float("COOKIE_EXPIRING_SOON_DAYS", 2.0))


def _check_interval_hours() -> float:
    return max(0.1, _env_float("COOKIE_CHECK_INTERVAL_HOURS", 6.0))


def _load_cookie_entries(path: Path) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        cookies = raw.get("cookies")
    else:
        cookies = raw
    if not isinstance(cookies, list):
        raise ValueError("Cookie 文件格式不正确")
    return [item for item in cookies if isinstance(item, dict)]


def _build_session(cookies: list[dict[str, Any]]) -> requests.Session:
    session = requests.Session()
    for cookie in cookies:
        name = str(cookie.get("name") or "").strip()
        value = cookie.get("value")
        if not name or value is None:
            continue
        domain = str(cookie.get("domain") or ".dongchedi.com").strip() or ".dongchedi.com"
        path = str(cookie.get("path") or "/")
        try:
            session.cookies.set(name, str(value), domain=domain, path=path)
        except Exception:
            try:
                session.cookies.set(name, str(value))
            except Exception:
                continue
    return session


def _expiry_info(cookies: list[dict[str, Any]]) -> tuple[str | None, float | None, bool]:
    now = time.time()
    auth_expiries: list[float] = []
    all_expiries: list[float] = []
    for cookie in cookies:
        expires = cookie.get("expires")
        if not isinstance(expires, (int, float)) or expires <= 0:
            continue
        all_expiries.append(float(expires))
        if cookie.get("name") in LOGIN_COOKIE_NAMES:
            auth_expiries.append(float(expires))

    targets = auth_expiries or all_expiries
    if not targets:
        return None, None, False

    earliest = min(targets)
    expires_at = datetime.fromtimestamp(earliest, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    days_remaining = round((earliest - now) / 86400, 2)
    expiring_soon = days_remaining <= _expiring_days()
    return expires_at, days_remaining, expiring_soon


def _probe_cookie_file(path: Path) -> dict[str, Any]:
    try:
        cookies = _load_cookie_entries(path)
    except Exception as exc:
        return {
            "status": "invalid_format",
            "message": f"Cookie 文件无法解析: {type(exc).__name__}",
            "should_move": False,
        }

    expires_at, days_remaining, expiring_soon = _expiry_info(cookies)
    session = _build_session(cookies)
    try:
        home = session.get(HOME_URL, headers=REQUEST_HEADERS, timeout=15, allow_redirects=True)
        response = session.get(
            USEDCAR_PROBE_URL,
            headers={**REQUEST_HEADERS, "Referer": HOME_URL},
            timeout=15,
            allow_redirects=True,
        )
    except requests.RequestException as exc:
        return {
            "status": "error",
            "message": f"检测请求失败: {type(exc).__name__}",
            "http_status": None,
            "final_url": None,
            "body_bytes": None,
            "expires_at": expires_at,
            "days_remaining": days_remaining,
            "expiring_soon": expiring_soon,
            "should_move": False,
        }
    finally:
        session.close()

    body = response.content or b""
    text = response.text or ""
    text_lower = text.lower()
    final_url = str(response.url or "")
    final_lower = final_url.lower()
    history_locations = [str(h.headers.get("location") or "").lower() for h in response.history]
    redirected_to_login = (
        "login-required" in final_lower
        or any("login-required" in loc for loc in history_locations)
    )

    base = {
        "http_status": response.status_code,
        "final_url": final_url,
        "body_bytes": len(body),
        "expires_at": expires_at,
        "days_remaining": days_remaining,
        "expiring_soon": expiring_soon,
    }

    if redirected_to_login:
        return {
            **base,
            "status": "expired",
            "message": "请求被跳转到登录页，Cookie 已失效",
            "should_move": True,
            "reason": "requests 探测被重定向到 login-required",
        }

    if response.status_code in (401, 403):
        return {
            **base,
            "status": "expired",
            "message": f"请求返回 HTTP {response.status_code}，Cookie 已失效",
            "should_move": True,
            "reason": f"requests 探测返回 HTTP {response.status_code}",
        }

    if len(body) == 0:
        if len(home.content or b"") == 0:
            return {
                **base,
                "status": "error",
                "message": "懂车帝首页也返回空内容，暂时无法判断 Cookie 状态",
                "should_move": False,
            }
        return {
            **base,
            "status": "expired",
            "message": "二手车列表页返回空内容，Cookie 可能已失效",
            "should_move": True,
            "reason": "requests 探测二手车列表页返回 0 字节",
        }

    if (
        "captcha" in final_lower
        or "verify" in final_lower
        or ("安全验证" in text and len(body) < 10000)
    ):
        return {
            **base,
            "status": "blocked",
            "message": "请求被安全验证拦截，暂时无法判断 Cookie 状态",
            "should_move": False,
        }

    if len(body) >= 1000 and ("二手车" in text or "usedcar" in text_lower):
        message = "可以正常访问懂车帝二手车列表页"
        if expiring_soon:
            message += "，但 Cookie 即将过期，请提前重新登录"
        return {
            **base,
            "status": "valid",
            "message": message,
            "should_move": False,
        }

    return {
        **base,
        "status": "unverified",
        "message": f"列表页返回 {len(body)} 字节，但未识别到二手车内容，暂未判定失效",
        "should_move": False,
    }


def _check_single_cookie(path: Path, move_expired: bool) -> dict[str, Any]:
    stat = path.stat()
    updated_at = datetime.fromtimestamp(stat.st_mtime, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    age_hours = round((time.time() - stat.st_mtime) / 3600, 1)
    try:
        cookie_count = len(_load_cookie_entries(path))
    except Exception:
        cookie_count = 0

    probe = _probe_cookie_file(path)
    moved_to = None
    if probe.get("should_move") and move_expired:
        try:
            moved = mark_cookie_expired(path, str(probe.get("reason") or probe.get("message") or ""))
            if moved is not None:
                moved_to = str(moved.relative_to(path.parent))
        except Exception:
            moved_to = None

    return {
        "file": path.name,
        "updated_at": updated_at,
        "age_hours": age_hours,
        "cookie_count": cookie_count,
        "checked_at": _now_str(),
        "status": probe.get("status", "error"),
        "message": probe.get("message", ""),
        "http_status": probe.get("http_status"),
        "final_url": probe.get("final_url"),
        "body_bytes": probe.get("body_bytes"),
        "expires_at": probe.get("expires_at"),
        "days_remaining": probe.get("days_remaining"),
        "expiring_soon": bool(probe.get("expiring_soon")),
        "moved_to": moved_to,
    }


def _persist_health(result: dict[str, Any]) -> None:
    try:
        HEALTH_FILE.parent.mkdir(parents=True, exist_ok=True)
        HEALTH_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("保存 Cookie 健康报告失败: %s", exc)

    try:
        COOKIE_HEALTH_LOG.parent.mkdir(parents=True, exist_ok=True)
        with COOKIE_HEALTH_LOG.open("a", encoding="utf-8") as f:
            f.write(
                f"[{result['checked_at']}] status={result['status']} "
                f"active={result['active_count']} valid={result['valid_count']} "
                f"failed={result['failed_count']} expiring_soon={result['expiring_soon_count']} "
                f"message={result['message']}\n"
            )
            for item in result.get("cookies", []):
                f.write(
                    f"  - {item['file']}: status={item['status']} "
                    f"http={item.get('http_status')} bytes={item.get('body_bytes')} "
                    f"expires_at={item.get('expires_at')} days_left={item.get('days_remaining')} "
                    f"detail={item.get('message')}\n"
                )
    except Exception as exc:
        logger.warning("写入 Cookie 健康日志失败: %s", exc)


def check_cookie_pool(
    pool_dir: str | Path | None = None,
    move_expired: bool = True,
) -> dict[str, Any]:
    resolved = resolve_cookie_pool_dir(str(pool_dir) if pool_dir else None)
    active_files = list_active_cookie_files(resolved)
    results: list[dict[str, Any]] = []
    for path in active_files:
        results.append(_check_single_cookie(path, move_expired))

    stats = get_cookie_pool_stats(str(resolved))
    valid_count = sum(1 for item in results if item["status"] == "valid")
    failed_count = sum(
        1 for item in results if item["status"] in {"expired", "invalid_format", "error"}
    )
    expiring_soon_count = sum(
        1 for item in results if item["status"] == "valid" and item.get("expiring_soon")
    )
    checked_total = len(active_files)

    if checked_total == 0 and stats["active_count"] == 0:
        status = "empty"
        message = "当前还没有可用的懂车帝登录 Cookie，请先在页面登录懂车帝"
    elif valid_count == 0:
        status = "invalid"
        message = f"检测了 {checked_total} 个 Cookie，均不可用，请重新登录懂车帝"
    elif expiring_soon_count > 0:
        status = "expiring_soon"
        message = (
            f"有 {expiring_soon_count} 个 Cookie 将在 {_expiring_days():g} 天内过期，"
            "请提前重新登录懂车帝"
        )
    else:
        status = "healthy"
        message = f"{valid_count} 个 Cookie 状态正常，可以正常访问二手车列表页"

    result: dict[str, Any] = {
        "checked_at": _now_str(),
        "pool_dir": str(resolved),
        **stats,
        "status": status,
        "message": message,
        "valid_count": valid_count,
        "failed_count": failed_count,
        "expiring_soon_count": expiring_soon_count,
        "expiring_days": _expiring_days(),
        "check_interval_hours": _check_interval_hours(),
        "next_check_at": datetime.fromtimestamp(
            time.time() + _check_interval_hours() * 3600, SHANGHAI_TZ
        ).strftime("%Y-%m-%d %H:%M:%S"),
        "cookies": results,
    }

    global _last_health, _last_health_epoch
    with _health_lock:
        _last_health = result
        _last_health_epoch = time.time()
    _persist_health(result)
    logger.info("Cookie 健康检测完成: %s (%s)", result["status"], result["message"])
    return result


def _load_saved_health() -> dict[str, Any] | None:
    try:
        if HEALTH_FILE.exists():
            data = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        return None
    return None


def get_cookie_health(probe: bool = True, pool_dir: str | None = None) -> dict[str, Any]:
    if probe:
        return check_cookie_pool(pool_dir)

    with _health_lock:
        if _last_health is not None:
            return _last_health
    saved = _load_saved_health()
    if saved is not None:
        return saved
    return check_cookie_pool(pool_dir)



def get_recent_cookie_health(
    pool_dir: str | Path | None = None,
    max_age_seconds: float = 60.0,
) -> dict[str, Any]:
    """启动任务前复用最近的检测结果，避免连续提交多城市时反复探测懂车帝。"""
    global _last_health, _last_health_epoch
    resolved = str(resolve_cookie_pool_dir(str(pool_dir) if pool_dir else None))
    now = time.time()
    with _health_lock:
        cached = _last_health
        epoch = _last_health_epoch
    if cached and cached.get("pool_dir") == resolved and now - epoch <= max_age_seconds:
        return cached

    saved = _load_saved_health()
    if saved and saved.get("pool_dir") == resolved:
        try:
            checked_epoch = datetime.strptime(
                str(saved.get("checked_at") or ""), "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=SHANGHAI_TZ).timestamp()
        except Exception:
            checked_epoch = 0.0
        if now - checked_epoch <= max_age_seconds:
            with _health_lock:
                _last_health = saved
                _last_health_epoch = checked_epoch
            return saved

    return check_cookie_pool(pool_dir, move_expired=True)

def _scheduler_loop() -> None:
    while not _scheduler_stop.is_set():
        try:
            check_cookie_pool()
        except Exception as exc:
            logger.warning("后台 Cookie 巡检异常: %s", exc)
        if _scheduler_stop.wait(_check_interval_hours() * 3600):
            break


def start_cookie_health_scheduler() -> None:
    if os.getenv("COOKIE_CHECK_ENABLED", "1").strip().lower() in {"0", "false", "no", "off"}:
        return
    global _scheduler_thread
    with _scheduler_lock:
        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            return
        _scheduler_stop.clear()
        _scheduler_thread = threading.Thread(
            target=_scheduler_loop,
            name="cookie-health-scheduler",
            daemon=True,
        )
        _scheduler_thread.start()


def stop_cookie_health_scheduler() -> None:
    _scheduler_stop.set()
