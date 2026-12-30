#!/usr/bin/env python3
"""本机真实浏览器登录懂车帝并自动保存 Cookie 到 Carprice 服务器。

工作方式：
1. 在本机 127.0.0.1:18765 启动一个只监听本机的助手服务；
2. 网页点击“在本机打开懂车帝登录”后，本脚本在本机弹出真实 Chrome 窗口；
3. 用户在真实懂车帝页面完成登录；
4. 检测到懂车帝域名登录 Cookie 后自动上传到服务器；也可点页面右下角注入的
   “保存 Cookie 并关闭”按钮，或直接关闭浏览器窗口触发保存。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from playwright.sync_api import sync_playwright

HOST = "127.0.0.1"
PORT = 18765
DEFAULT_SERVER = os.getenv("CARPRICE_SERVER", "https://car.nrydawang.shop")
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
LOGIN_COOKIE_NAMES = {
    "sessionid",
    "sessionid_ss",
    "sid_tt",
    "uid_tt",
    "uid_tt_ss",
    "passport_auth_status",
    "passport_auth_status_ss",
}

_state_lock = threading.Lock()
_state: dict[str, Any] = {
    "state": "idle",
    "message": "本地助手已启动，等待网页点击“在本机打开懂车帝登录”",
    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "cookie_file": None,
}
_worker_lock = threading.Lock()
_worker: threading.Thread | None = None
_auth_token: str = ""
_server_url: str = DEFAULT_SERVER

INJECT_BUTTON_JS = r"""
(() => {
  if (!location.hostname.includes('dongchedi.com')) return;
  const add = () => {
    if (document.getElementById('carprice-save-cookie-btn')) return;
    if (!document.body) return;
    const btn = document.createElement('button');
    btn.id = 'carprice-save-cookie-btn';
    btn.type = 'button';
    btn.textContent = '保存 Cookie 并关闭';
    Object.assign(btn.style, {
      position: 'fixed', right: '20px', bottom: '96px', zIndex: '2147483647',
      padding: '12px 18px', borderRadius: '10px', border: 'none',
      background: '#f59e0b', color: '#111827', fontWeight: '700',
      fontSize: '15px', cursor: 'pointer',
      boxShadow: '0 6px 18px rgba(0,0,0,.25)'
    });
    btn.addEventListener('click', (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      window.__carprice_save_requested = Date.now();
      btn.textContent = '正在保存 Cookie...';
    });
    document.body.appendChild(btn);
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', add);
  } else {
    add();
  }
  setInterval(add, 1200);
})();
"""


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def set_state(state: str, message: str, cookie_file: str | None = None) -> None:
    with _state_lock:
        _state.update(
            {
                "state": state,
                "message": message,
                "updated_at": _now(),
                "cookie_file": cookie_file,
            }
        )
    print(f"[{_now()}] {state}: {message}", flush=True)


def get_state() -> dict[str, Any]:
    with _state_lock:
        return dict(_state)


def has_login_cookie(cookies: list[dict[str, Any]]) -> bool:
    for cookie in cookies:
        name = str(cookie.get("name") or "")
        domain = str(cookie.get("domain") or "").lower()
        if name in LOGIN_COOKIE_NAMES and "dongchedi.com" in domain and cookie.get("value"):
            return True
    return False


def build_storage_state(cookies: list[dict[str, Any]]) -> dict[str, Any]:
    return {"cookies": cookies, "origins": []}


def upload_cookie_state(cookies: list[dict[str, Any]], token: str, server_url: str) -> dict[str, Any]:
    if not token:
        raise RuntimeError("缺少登录令牌：请在 Carprice 网页里点击“在本机打开懂车帝登录”")
    url = server_url.rstrip("/") + "/api/crawl-tasks/cookie-pool/import"
    response = requests.post(
        url,
        json={"content": build_storage_state(cookies)},
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if response.status_code == 401:
        raise RuntimeError("网页登录令牌已过期，请刷新 Carprice 页面后重试")
    if not response.ok:
        try:
            detail = response.json().get("detail") or response.text[:200]
        except Exception:
            detail = response.text[:200]
        raise RuntimeError(f"服务器保存失败 HTTP {response.status_code}: {detail}")
    return response.json()


def update_save_button(page, text: str) -> None:
    try:
        if page and not page.is_closed():
            page.evaluate(
                """(text) => {
                    const btn = document.getElementById('carprice-save-cookie-btn');
                    if (btn) btn.textContent = text;
                }""",
                text,
            )
    except Exception:
        pass


def run_login_browser(token: str, server_url: str) -> None:
    last_cookies: list[dict[str, Any]] = []
    attempted = False
    uploaded = False
    last_click = 0
    browser = None
    try:
        set_state("opening", "正在本机打开真实 Chrome 窗口，请稍候...")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=False,
                channel="chrome",
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--start-maximized",
                ],
            )
            context = browser.new_context(
                locale="zh-CN",
                viewport={"width": 1280, "height": 900},
                user_agent=USER_AGENT,
            )
            context.add_init_script(INJECT_BUTTON_JS)
            page = context.new_page()
            try:
                page.goto(HOME_URL, timeout=60000, wait_until="domcontentloaded")
            except Exception:
                pass
            try:
                page.bring_to_front()
            except Exception:
                pass

            set_state(
                "waiting_login",
                "已在本机打开懂车帝：请完成登录。登录成功后会自动保存，也可以点右下角“保存 Cookie 并关闭”或直接关闭窗口。",
            )

            while True:
                try:
                    if not browser.is_connected():
                        break
                except Exception:
                    break

                try:
                    cookies = context.cookies()
                except Exception:
                    break
                if cookies:
                    last_cookies = cookies

                logged_in = has_login_cookie(last_cookies)
                clicked = 0
                try:
                    if page and not page.is_closed():
                        clicked = int(page.evaluate("window.__carprice_save_requested || 0") or 0)
                except Exception:
                    clicked = 0

                if clicked and clicked != last_click:
                    last_click = clicked
                    if not logged_in:
                        update_save_button(page, "还没有登录成功")
                        try:
                            page.evaluate(
                                "alert('还没有检测到懂车帝登录态，请先完成手机号/验证码登录，再点保存。')"
                            )
                            update_save_button(page, "保存 Cookie 并关闭")
                        except Exception:
                            pass
                        time.sleep(0.3)
                        continue
                    attempted = False

                should_auto_save = logged_in and not attempted and not uploaded
                if should_auto_save:
                    time.sleep(1.5)
                    try:
                        refreshed = context.cookies()
                        if refreshed:
                            last_cookies = refreshed
                    except Exception:
                        break

                if (should_auto_save or clicked) and logged_in:
                    attempted = True
                    update_save_button(page, "正在保存 Cookie...")
                    set_state("saving", "检测到懂车帝登录态，正在保存 Cookie 到服务器...")
                    try:
                        result = upload_cookie_state(last_cookies, token, server_url)
                        uploaded = True
                        filename = result.get("cookie_file") or ""
                        set_state(
                            "success",
                            "Cookie 已保存到服务器，可以关闭本机窗口了",
                            cookie_file=filename or None,
                        )
                        update_save_button(page, "已保存，窗口即将关闭")
                        time.sleep(1.0)
                        break
                    except Exception as exc:
                        set_state("failed", f"保存失败：{exc}")
                        update_save_button(page, "保存失败，点此重试")
                        attempted = True
                        # 保留窗口，让用户点击重试或修正网络/刷新网页令牌
                        time.sleep(0.5)
                        continue

                time.sleep(0.4)
    except Exception as exc:
        set_state("failed", f"本机登录窗口启动失败：{type(exc).__name__}: {exc}")
    finally:
        try:
            if browser is not None:
                browser.close()
        except Exception:
            pass
        if not uploaded and has_login_cookie(last_cookies):
            set_state("saving", "窗口已关闭，检测到登录态，正在保存 Cookie...")
            try:
                result = upload_cookie_state(last_cookies, token, server_url)
                set_state(
                    "success",
                    "Cookie 已保存到服务器",
                    cookie_file=result.get("cookie_file") or None,
                )
                uploaded = True
            except Exception as exc:
                set_state("failed", f"保存失败：{exc}")
        elif not uploaded and get_state().get("state") not in {"failed"}:
            set_state("failed", "窗口已关闭，但没有检测到懂车帝登录 Cookie，请重新打开登录")


def start_worker(token: str, server_url: str) -> dict[str, Any]:
    global _worker, _auth_token, _server_url
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return {"ok": True, "already_running": True, "status": get_state()}
        _auth_token = token.strip()
        _server_url = server_url.strip() or DEFAULT_SERVER
        _worker = threading.Thread(
            target=run_login_browser,
            args=(_auth_token, _server_url),
            daemon=True,
            name="local-dongchedi-login",
        )
        _worker.start()
    return {"ok": True, "already_running": False, "status": get_state()}


class Handler(BaseHTTPRequestHandler):
    server_version = "CarpriceLocalCookieHelper/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep terminal clean
        return

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin") or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send_json(self, data: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/status":
            self._send_json({"ok": True, **get_state()})
            return
        if parsed.path == "/start":
            query = parse_qs(parsed.query)
            token = (query.get("token") or [""])[0]
            server = (query.get("server") or [DEFAULT_SERVER])[0]
            result = start_worker(token, server)
            html = (
                "<!doctype html><html><head><meta charset='utf-8'><title>Carprice 本地登录</title>"
                "<style>body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;padding:40px;background:#0f172a;color:#e2e8f0}"
                "h1{color:#fbbf24}code{background:#1e293b;padding:2px 6px;border-radius:4px}</style></head><body>"
                "<h1>已在本机打开懂车帝登录窗口</h1>"
                "<p>请到弹出的 Chrome 窗口完成登录。登录成功后会自动保存 Cookie；"
                "也可以点页面右下角的“保存 Cookie 并关闭”，或者直接关闭窗口。</p>"
                "<p>保存完成后回到 <code>car.nrydawang.shop</code> 页面即可，这个标签页可以关闭。</p>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        self._send_json({"ok": True, "message": "Carprice 本地 Cookie 登录助手运行中", "status": get_state()})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path not in {"/start", "/stop"}:
            self._send_json({"ok": False, "error": "not found"}, status=404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        if parsed.path == "/start":
            token = str(payload.get("token") or "")
            server = str(payload.get("server") or os.getenv("CARPRICE_SERVER") or DEFAULT_SERVER)
            result = start_worker(token, server)
            self._send_json(result)
            return
        self._send_json({"ok": True, "status": get_state()})


def main() -> int:
    parser = argparse.ArgumentParser(description="Carprice 本地懂车帝 Cookie 登录助手")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--server", default=DEFAULT_SERVER)
    parser.add_argument("--token", default="", help="直接启动登录窗口时传入网页令牌")
    args = parser.parse_args()

    global _server_url
    _server_url = args.server

    if args.token:
        start_worker(args.token, args.server)

    try:
        httpd = ThreadingHTTPServer((HOST, args.port), Handler)
        httpd.daemon_threads = True
    except OSError as exc:
        print(f"本地助手启动失败：{exc}", file=sys.stderr)
        print(f"如果你已经启动过本地助手，直接回到网页点击登录按钮即可；端口 {args.port} 已被占用。", file=sys.stderr)
        return 1

    print("=" * 64)
    print("Carprice 本地懂车帝登录助手已启动")
    print(f"监听地址: http://{HOST}:{args.port}")
    print("请保持这个窗口开着，然后回到 car.nrydawang.shop 点击“在本机打开懂车帝登录”。")
    print("按 Ctrl+C 可以停止本地助手。")
    print("=" * 64, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n本地助手已停止")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
