#!/usr/bin/env python3
"""Check whether the saved WhatsApp Web session in ./profile is still logged in.

Uses the EXACT same Playwright launch as wa_call.py (same persistent profile,
args, env, viewport, UA) and polls the logged-in selectors for up to 120s,
so the result is what wa_call.py itself would see — not a probe with
different flags. Prints one of: LOGGED_IN / QR_LOGIN / LOADING / OTHER,
writes session_check.json + session_check.png, exits 0 only on LOGGED_IN.

Usage: python3 check_session.py
"""
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
OUT = BASE / "session_check.json"
SHOT = BASE / "session_check.png"

LOGGED_IN_SELECTORS = [
    "[data-testid='chat-list']",
    "#pane-main",
    "input[placeholder*='Pesquisar']",
    "input[placeholder*='Search']",
]

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"


def _proxy_kw():
    p = os.environ.get("LUCAS_PROXY", "")
    return {"proxy": {"server": p}} if p else {}


def main():
    result = {"state": "OTHER", "url": "", "title": "", "body_sample": "",
              "checks": [], "elapsed_s": 0}
    start = time.time()
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            **_proxy_kw(),
            ignore_https_errors=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
            env={
                **os.environ,
                "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                "XDG_RUNTIME_DIR": "/tmp/pulse-runtime",
            },
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            user_agent=UA,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        result["url"] = page.url
        result["title"] = page.title()
        # Poll for up to 120s: WhatsApp Web can take a while to sync chats
        # after a crash, and wa_call.py only waits 8s before deciding.
        deadline = time.time() + 120
        while time.time() < deadline:
            elapsed = int(time.time() - start)
            logged = False
            for sel in LOGGED_IN_SELECTORS:
                try:
                    if page.locator(sel).first.is_visible(timeout=1000):
                        logged = True
                        break
                except Exception:
                    pass
            if logged:
                result["state"] = "LOGGED_IN"
                result["elapsed_s"] = elapsed
                break
            try:
                body = (page.locator("body").inner_text() or "")[:500]
            except Exception:
                body = ""
            result["body_sample"] = body
            result["checks"].append({"t": elapsed, "body_head": body[:120].replace("\n", " | ")})
            low = body.lower()
            if "canvas" in low or "qr" in low or "escanear" in low or "scan" in low or "log in" in low:
                # Canvas presence alone is not proof; keep polling a bit in
                # case the page is still loading, then call it QR_LOGIN.
                pass
            page.wait_for_timeout(5000)
        else:
            # Timed out without chat list: decide QR vs still-loading from body.
            try:
                body = (page.locator("body").inner_text() or "")[:500]
            except Exception:
                body = ""
            result["body_sample"] = body
            low = body.lower()
            canvas = False
            try:
                canvas = page.locator("canvas").first.is_visible(timeout=1000)
            except Exception:
                pass
            if canvas or "escanear" in low or "para usar o whatsapp" in low or "log in" in low:
                result["state"] = "QR_LOGIN"
            elif body.strip():
                result["state"] = "LOADING"
            else:
                result["state"] = "OTHER"
            result["elapsed_s"] = int(time.time() - start)
        try:
            page.screenshot(path=str(SHOT))
            result["screenshot"] = str(SHOT)
        except Exception as e:
            result["screenshot_error"] = str(e)
        ctx.close()
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["state"] == "LOGGED_IN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
