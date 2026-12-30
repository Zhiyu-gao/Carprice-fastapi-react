"""网站内完成懂车帝手机号验证码登录，并把登录态保存到服务器 Cookie 池。

实现方式：
- 后端启动一个无头 Chromium，打开懂车帝首页并弹出登录框；
- 替用户填入手机号并点击“获取验证码”；
- 前端把用户收到的验证码传回来，后端在同一个浏览器会话里填入并点击登录；
- 登录成功后导出 Playwright storage_state 到 Cookie 池目录。

浏览器对象只能在创建它的线程里使用，因此每个登录会话由独立线程持有，
接口通过队列向该线程发送 verify / cancel 指令。
"""

from __future__ import annotations

import base64
import json
import math
import os
import queue
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.services.cookie_pool_service import (
    get_cookie_pool_stats,
    import_cookie_state,
    resolve_cookie_pool_dir,
)
from playwright.sync_api import sync_playwright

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
BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-setuid-sandbox",
]
LOGIN_COOKIE_NAMES = {
    "sessionid",
    "sessionid_ss",
    "sid_tt",
    "uid_tt",
    "uid_tt_ss",
    "passport_auth_status",
    "passport_auth_status_ss",
}
SESSION_TTL_SECONDS = 600
MAX_ACTIVE_SESSIONS = 3
PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")
CODE_PATTERN = re.compile(r"^\d{4,6}$")
CAPTCHA_BOX_SELECTOR = "#vc_captcha_box"


class LoginFlowError(Exception):
    """登录流程中可直接展示给用户的错误。"""


class _LoginSession:
    def __init__(self, phone: str, phone_masked: str):
        self.session_id = uuid4().hex
        self.phone = phone
        self.phone_masked = phone_masked
        self.created_at = time.time()
        self.expires_at = self.created_at + SESSION_TTL_SECONDS
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        self.inbox: queue.Queue[tuple[str, Any, queue.Queue[dict[str, Any]]]] = queue.Queue()
        self.thread = threading.Thread(target=_login_worker, args=(self,), daemon=True)

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at


_sessions: dict[str, _LoginSession] = {}
_sessions_lock = threading.Lock()


def mask_phone(phone: str) -> str:
    return f"{phone[:3]}****{phone[-4:]}"


def _cleanup_expired_sessions_locked() -> None:
    expired_ids = [sid for sid, session in _sessions.items() if session.expired]
    for sid in expired_ids:
        session = _sessions.pop(sid)
        try:
            session.inbox.put_nowait(("cancel", None, queue.Queue()))
        except Exception:
            pass


def _read_login_error(page) -> str:
    try:
        tips = page.locator(".login-error-tips").first.inner_text(timeout=800).strip()
        if tips:
            return tips
    except Exception:
        pass

    for selector in ("[class*='toast']", "[class*='Toast']", "[class*='message']"):
        try:
            locator = page.locator(selector)
            for index in range(min(locator.count(), 5)):
                item = locator.nth(index)
                if not item.is_visible():
                    continue
                text = item.inner_text(timeout=500).strip()
                if text and len(text) <= 80:
                    return text
        except Exception:
            continue
    return ""


def _captcha_visible(page) -> bool:
    try:
        box = page.locator(CAPTCHA_BOX_SELECTOR).first
        return box.is_visible(timeout=300)
    except Exception:
        return False


def _fetch_captcha_asset(page, src: str | None, fallback_mime: str = "image/png") -> str:
    if not src:
        return ""
    if src.startswith("data:"):
        return src
    try:
        response = page.context.request.get(src, timeout=10000)
        if response.ok:
            encoded = base64.b64encode(response.body()).decode("ascii")
            content_type = response.headers.get("content-type", fallback_mime).split(";")[0]
            return f"data:{content_type};base64,{encoded}"
    except Exception:
        pass
    return src


def _capture_captcha(page) -> dict[str, Any]:
    box = page.locator(CAPTCHA_BOX_SELECTOR).first
    box.wait_for(state="visible", timeout=3000)
    box_box = box.bounding_box() or {"width": 380, "height": 384}
    image_bytes = box.screenshot(type="png")

    main_img = page.locator("#captcha_verify_image").first
    piece_img = page.locator("#captcha-verify_img_slide").first
    wrapper = page.locator(".captcha-verify-image-slide-wrapper").first

    main_box = main_img.bounding_box() or {"x": 470, "y": 325, "width": 340, "height": 212}
    piece_box = piece_img.bounding_box() or {"x": 470, "y": 407.5, "width": 67.75, "height": 67.75}
    wrapper_box = wrapper.bounding_box() or piece_box

    main_width = float(main_box.get("width") or 340)
    main_height = float(main_box.get("height") or 212)
    piece_width = float(piece_box.get("width") or 67.75)
    piece_height = float(piece_box.get("height") or 67.75)
    piece_left = max(0.0, float(wrapper_box.get("x", main_box.get("x", 0))) - float(main_box.get("x", 0)))
    piece_top = max(0.0, float(wrapper_box.get("y", main_box.get("y", 0))) - float(main_box.get("y", 0)))

    max_drag = 276.0
    try:
        track_box = page.locator(".dragger-box").first.bounding_box()
        item_box = page.locator(".dragger-item").first.bounding_box()
        if track_box and item_box:
            max_drag = max(0.0, float(track_box["width"]) - float(item_box["width"]))
    except Exception:
        pass

    main_src = main_img.get_attribute("src")
    piece_src = piece_img.get_attribute("src")
    background = _fetch_captcha_asset(page, main_src, "image/jpeg")
    piece = _fetch_captcha_asset(page, piece_src, "image/png")

    return {
        "image": "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii"),
        "background": background,
        "piece": piece,
        "width": int(round(float(box_box.get("width", 380)))),
        "height": int(round(float(box_box.get("height", 384)))),
        "main_width": round(main_width, 2),
        "main_height": round(main_height, 2),
        "piece_left": round(piece_left, 2),
        "piece_top": round(piece_top, 2),
        "piece_width": round(piece_width, 2),
        "piece_height": round(piece_height, 2),
        "max_drag": round(max_drag, 1),
    }


def _drag_captcha(page, distance: float) -> None:
    track = page.locator(".dragger-box").first.bounding_box()
    handle = page.locator(".dragger-item").first.bounding_box()
    if not track or not handle:
        raise LoginFlowError("验证码滑块未加载，请刷新验证码后重试")
    max_drag = max(0.0, float(track["width"]) - float(handle["width"]))
    distance = max(0.0, min(float(distance), max_drag))
    start_x = float(handle["x"]) + float(handle["width"]) / 2.0
    start_y = float(handle["y"]) + float(handle["height"]) / 2.0

    page.mouse.move(start_x, start_y)
    page.wait_for_timeout(120)
    page.mouse.down()
    steps = max(14, int(distance / 5))
    for index in range(1, steps + 1):
        progress = index / steps
        eased = 1.0 - (1.0 - progress) ** 2
        x = start_x + distance * eased
        jitter = math.sin(progress * math.pi) * 1.2 + (0.4 if index % 2 else -0.4)
        page.mouse.move(x, start_y + jitter, steps=2)
        page.wait_for_timeout(9)
    page.wait_for_timeout(160)
    page.mouse.move(start_x + distance, start_y, steps=4)
    page.wait_for_timeout(120)
    page.mouse.up()


def _wait_for_code_sent(page, send_button, timeout: float = 12.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _captcha_visible(page):
            return "captcha"
        error = _read_login_error(page)
        if error:
            return "error:" + error
        try:
            button_text = send_button.inner_text(timeout=500)
        except Exception:
            button_text = ""
        if _looks_code_sent(button_text):
            return "sent"
        page.wait_for_timeout(400)
    return "timeout"


def _wait_for_code_after_captcha(page, send_button) -> str:
    page.wait_for_timeout(900)
    if _captcha_visible(page):
        return "captcha"
    try:
        button_text = send_button.inner_text(timeout=500)
        if not _looks_code_sent(button_text):
            send_button.click(timeout=3000)
    except Exception:
        pass
    return _wait_for_code_sent(page, send_button, timeout=12.0)


def _run_captcha_stage(session: "_LoginSession", page) -> str | None:
    """等待前端提交拖动距离或刷新指令，返回 code_sent 或 None。"""
    while not session.expired:
        timeout = max(1.0, session.expires_at - time.time())
        try:
            command, payload, reply_queue = session.inbox.get(timeout=timeout)
        except queue.Empty:
            break

        if command == "cancel":
            return None

        if command == "refresh":
            try:
                page.locator(".vc-captcha-refresh").first.click(timeout=3000)
                page.wait_for_timeout(1200)
                captcha = _capture_captcha(page)
                reply_queue.put(
                    {
                        "status": "captcha_required",
                        "message": "已换一张验证图片，请重新拖动对齐",
                        "captcha": captcha,
                    }
                )
            except Exception:
                reply_queue.put({"status": "failed", "message": "验证码刷新失败，请重新发送验证码"})
                return None
            continue

        if command != "captcha":
            continue

        try:
            _drag_captcha(page, float(payload))
        except LoginFlowError as exc:
            reply_queue.put({"status": "failed", "message": str(exc)})
            return None
        except Exception:
            reply_queue.put({"status": "failed", "message": "拖动验证失败，请重新发送验证码"})
            return None

        page.wait_for_timeout(1200)
        if _captcha_visible(page):
            page.wait_for_timeout(1200)
        if _captcha_visible(page):
            message = _read_login_error(page) or "还没有对齐，请根据新截图再试一次"
            try:
                captcha = _capture_captcha(page)
            except Exception:
                reply_queue.put({"status": "failed", "message": "验证码状态异常，请重新发送验证码"})
                return None
            reply_queue.put({"status": "captcha_required", "message": message, "captcha": captcha})
            continue

        send_button = page.locator("button.login-suffix").first
        outcome = _wait_for_code_after_captcha(page, send_button)
        if outcome == "sent":
            reply_queue.put(
                {
                    "status": "code_sent",
                    "session_id": session.session_id,
                    "phone_masked": session.phone_masked,
                    "message": "验证通过，验证码已发送，请查看手机短信",
                }
            )
            return "code_sent"
        if outcome == "captcha":
            try:
                captcha = _capture_captcha(page)
            except Exception:
                reply_queue.put({"status": "failed", "message": "验证码状态异常，请重新发送验证码"})
                return None
            reply_queue.put(
                {
                    "status": "captcha_required",
                    "message": "还需要再完成一次拼图验证",
                    "captcha": captcha,
                }
            )
            continue
        if outcome.startswith("error:"):
            reply_queue.put({"status": "failed", "message": outcome[len("error:"):]})
        else:
            reply_queue.put({"status": "failed", "message": "验证通过，但验证码发送未确认成功，请重新发送验证码"})
        return None
    return None


def _looks_code_sent(button_text: str) -> bool:
    text = (button_text or "").strip()
    return "重新获取" in text or "秒" in text or bool(re.search(r"\d+\s*s", text, re.I))


def _open_login_modal(page) -> None:
    account = page.locator('input[name="account"]').first
    try:
        if account.is_visible(timeout=800):
            return
    except Exception:
        pass

    for selector in (
        "button.new-user_login-btn__UneJM",
        "button:has-text('登录')",
        "[class*='login-btn']",
    ):
        try:
            button = page.locator(selector).first
            if button.is_visible(timeout=1000):
                button.click(timeout=3000)
                break
        except Exception:
            continue
    account.wait_for(state="visible", timeout=10000)


def _has_login_cookie(context) -> bool:
    """必须等到懂车帝域名的登录态，不能只看 .toutiao.com 的中间 SSO Cookie。"""
    try:
        for cookie in context.cookies():
            name = str(cookie.get("name") or "")
            domain = str(cookie.get("domain") or "").lower()
            if (
                name in LOGIN_COOKIE_NAMES
                and "dongchedi.com" in domain
                and str(cookie.get("value") or "")
            ):
                return True
    except Exception:
        return False
    return False


def _probe_usedcar_access(context) -> tuple[bool, str]:
    probe = context.new_page()
    try:
        probe.goto(USEDCAR_PROBE_URL, timeout=30000, wait_until="domcontentloaded")
        probe.wait_for_timeout(2000)
        if "login-required" in probe.url.lower():
            return False, "登录成功，但访问二手车列表仍被要求登录"
        body_text = ""
        try:
            body_text = probe.locator("body").inner_text(timeout=3000).strip()
        except Exception:
            body_text = ""
        if not body_text:
            return False, "登录成功，但二手车列表页返回空内容"
        return True, "登录成功，并已确认可以访问二手车列表页"
    except Exception:
        return False, "登录成功，Cookie 已保存，但列表页验证超时"
    finally:
        try:
            probe.close()
        except Exception:
            pass


def _save_cookie_state(context) -> Path:
    pool_dir = resolve_cookie_pool_dir()
    filename = (
        f"dongchedi_login_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        f"_{uuid4().hex[:6]}.json"
    )
    target = pool_dir / filename
    context.storage_state(path=str(target))
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


def _verify_code(session: _LoginSession, context, page, code: str) -> dict[str, Any]:
    code_input = page.locator('input[name="code"]').first
    code_input.wait_for(state="visible", timeout=5000)
    code_input.fill(code)
    page.wait_for_timeout(300)
    page.locator("button.login-confirm-button").first.click(timeout=5000)

    deadline = time.time() + 25
    while time.time() < deadline:
        if _has_login_cookie(context):
            page.wait_for_timeout(1800)
            break
        error = _read_login_error(page)
        if error:
            raise LoginFlowError(error)
        page.wait_for_timeout(500)

    if not _has_login_cookie(context):
        raise LoginFlowError("登录未完成，请确认验证码是否正确或是否已过期")

    verified, verify_message = _probe_usedcar_access(context)
    if not verified:
        raise LoginFlowError(verify_message or "登录后仍无法访问二手车列表，请重新登录")

    target = _save_cookie_state(context)
    stats = get_cookie_pool_stats()
    return {
        "status": "success",
        "message": verify_message,
        "cookie_file": target.name,
        "verified": True,
        "cookie_stats": stats,
    }


def _login_worker(session: _LoginSession) -> None:
    browser = None
    context = None
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=BROWSER_ARGS)
            context = browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1280, "height": 900},
                locale="zh-CN",
            )
            page = context.new_page()
            page.goto(HOME_URL, timeout=45000, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)

            _open_login_modal(page)
            account = page.locator('input[name="account"]').first
            account.fill(session.phone)
            page.wait_for_timeout(500)

            send_button = page.locator("button.login-suffix").first
            if not send_button.is_enabled():
                raise LoginFlowError("手机号未通过懂车帝校验，请检查后重试")
            send_button.click(timeout=5000)

            outcome = _wait_for_code_sent(page, send_button, timeout=12.0)
            if outcome == "sent":
                session.events.put(
                    {
                        "type": "ready",
                        "message": "验证码已发送，请查看手机短信",
                    }
                )
            elif outcome == "captcha":
                try:
                    captcha = _capture_captcha(page)
                except Exception:
                    raise LoginFlowError("验证码已弹出但截图失败，请稍后重试") from None
                session.events.put(
                    {
                        "type": "captcha_required",
                        "message": "懂车帝要求先完成拼图安全验证，请拖动下方滑块对齐后提交",
                        "captcha": captcha,
                    }
                )
                stage = _run_captcha_stage(session, page)
                if stage != "code_sent":
                    return
            elif outcome.startswith("error:"):
                raise LoginFlowError(outcome[len("error:"):])
            else:
                raise LoginFlowError("验证码发送未确认成功，请稍后重试")

            while not session.expired:
                timeout = max(1.0, session.expires_at - time.time())
                try:
                    command, payload, reply_queue = session.inbox.get(timeout=timeout)
                except queue.Empty:
                    break

                if command == "cancel":
                    break

                if command == "verify":
                    try:
                        result = _verify_code(session, context, page, str(payload))
                        reply_queue.put(result)
                    except LoginFlowError as exc:
                        reply_queue.put({"status": "failed", "message": str(exc)})
                    except Exception:
                        reply_queue.put(
                            {
                                "status": "failed",
                                "message": "登录过程超时或页面异常，请重新尝试",
                            }
                        )
                    break
    except LoginFlowError as exc:
        session.events.put({"type": "failed", "message": str(exc)})
    except Exception:
        session.events.put(
            {
                "type": "failed",
                "message": "打开懂车帝登录页失败，请稍后重试或改用 Cookie 文件导入",
            }
        )
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass
        try:
            if browser is not None:
                browser.close()
        except Exception:
            pass


def start_dongchedi_login(phone: str) -> dict[str, Any]:
    phone = (phone or "").strip()
    if not PHONE_PATTERN.match(phone):
        raise LoginFlowError("请输入正确的 11 位手机号")

    with _sessions_lock:
        _cleanup_expired_sessions_locked()
        if len(_sessions) >= MAX_ACTIVE_SESSIONS:
            raise LoginFlowError("登录会话过多，请稍后再试")
        session = _LoginSession(phone, mask_phone(phone))
        _sessions[session.session_id] = session
        session.thread.start()

    try:
        event = session.events.get(timeout=55)
    except queue.Empty:
        _close_session(session.session_id)
        raise LoginFlowError("发送验证码超时，请稍后重试或改用 Cookie 文件导入") from None

    event_type = event.get("type")
    if event_type not in {"ready", "captcha_required"}:
        _close_session(session.session_id)
        raise LoginFlowError(str(event.get("message") or "发送验证码失败"))

    if event_type == "captcha_required":
        return {
            "session_id": session.session_id,
            "status": "captcha_required",
            "phone_masked": session.phone_masked,
            "message": str(event.get("message") or "请完成拼图安全验证"),
            "captcha": event.get("captcha"),
            "expires_in": SESSION_TTL_SECONDS,
        }

    return {
        "session_id": session.session_id,
        "status": "code_sent",
        "phone_masked": session.phone_masked,
        "message": str(event.get("message") or "验证码已发送"),
        "expires_in": SESSION_TTL_SECONDS,
    }


def submit_dongchedi_captcha(
    session_id: str,
    distance: float = 0.0,
    action: str = "drag",
) -> dict[str, Any]:
    session_id = (session_id or "").strip()
    action = (action or "drag").strip()
    if action not in {"drag", "refresh"}:
        raise LoginFlowError("不支持的验证码操作")
    if action == "drag":
        try:
            distance_value = float(distance)
        except (TypeError, ValueError):
            raise LoginFlowError("滑块拖动距离不合法") from None
        if distance_value < 0 or distance_value > 400:
            raise LoginFlowError("滑块拖动距离不合法")
    else:
        distance_value = 0.0

    with _sessions_lock:
        _cleanup_expired_sessions_locked()
        session = _sessions.get(session_id)
    if not session:
        raise LoginFlowError("登录会话不存在或已过期，请重新发送验证码")

    reply_queue: queue.Queue[dict[str, Any]] = queue.Queue()
    session.inbox.put(("captcha" if action == "drag" else "refresh", distance_value, reply_queue))
    try:
        result = reply_queue.get(timeout=35)
    except queue.Empty:
        result = {"status": "failed", "message": "验证码验证超时，请重新发送验证码"}
    if result.get("status") == "failed":
        _close_session(session_id)
    return result


def verify_dongchedi_login(session_id: str, code: str) -> dict[str, Any]:
    session_id = (session_id or "").strip()
    code = (code or "").strip()
    if not CODE_PATTERN.match(code):
        raise LoginFlowError("请输入 4-6 位数字验证码")

    with _sessions_lock:
        _cleanup_expired_sessions_locked()
        session = _sessions.get(session_id)
    if not session:
        raise LoginFlowError("登录会话不存在或已过期，请重新发送验证码")

    reply_queue: queue.Queue[dict[str, Any]] = queue.Queue()
    session.inbox.put(("verify", code, reply_queue))
    try:
        result = reply_queue.get(timeout=40)
    except queue.Empty:
        result = {"status": "failed", "message": "验证超时，请重新发送验证码"}
    finally:
        _close_session(session_id)
    return result


def cancel_dongchedi_login(session_id: str) -> None:
    _close_session((session_id or "").strip())


def _close_session(session_id: str) -> None:
    with _sessions_lock:
        session = _sessions.pop(session_id, None)
    if not session:
        return
    try:
        session.inbox.put_nowait(("cancel", None, queue.Queue()))
    except Exception:
        pass


def get_login_snapshot() -> dict[str, Any]:
    with _sessions_lock:
        _cleanup_expired_sessions_locked()
        return {
            "active_sessions": len(_sessions),
            "cookie_stats": get_cookie_pool_stats(),
        }


def import_cookie_file(content: str | list[Any] | dict[str, Any]) -> dict[str, Any]:
    raw = content
    if isinstance(content, str):
        text = content.strip()
        if not text:
            raise LoginFlowError("Cookie 文件内容为空")
        if len(text) > 2_000_000:
            raise LoginFlowError("Cookie 文件过大")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LoginFlowError("Cookie 不是合法的 JSON 文件") from exc
    try:
        return import_cookie_state(raw)
    except ValueError as exc:
        raise LoginFlowError(str(exc)) from exc
