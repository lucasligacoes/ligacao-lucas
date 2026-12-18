#!/usr/bin/env python3
"""WhatsApp Web login for Lucas calling program.

Keeps a persistent Chromium (Playwright) open on web.whatsapp.com, refreshes
the login QR code screenshot (qr.png) until the account is linked, then
reports linked status. Run in background; check status.json / login.log.

Fixes (2026-12-18): the old loop screenshotted whatever element matched
first (canvas OR the qrcode container div). During loading gaps the canvas
is absent and the container shows the "recarregar o QR code" placeholder,
so qr.png ended up being the placeholder. Now:
  - screenshot ONLY the <canvas> element, never the container div;
  - every screenshot is decoded with pyzbar before it is saved — an
    undecodable image never overwrites the last good qr.png;
  - if the canvas is absent and the page shows the reload placeholder,
    click it to request a fresh QR;
  - the QR is upscaled 3x (nearest-neighbour, keeps edges crisp) so it
    is large and easy to scan on a phone.
"""
import io
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

def _proxy_kw():
    """Proxy for Chromium: LUCAS_PROXY env var, or none (direct internet)."""
    p = os.environ.get("LUCAS_PROXY", "")
    return {"proxy": {"server": p}} if p else {}


def _chrome_kw():
    """Chromium executable: LUCAS_CHROME env var, else Playwright default."""
    c = os.environ.get("LUCAS_CHROME", "")
    if c and os.path.exists(c):
        return {"executable_path": c}
    return {}

from pyzbar.pyzbar import decode as zbar_decode
from PIL import Image

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
QR = BASE / "qr.png"
STATUS = BASE / "status.json"
LOG = BASE / "login.log"

LOGGED_IN_SELECTORS = [
    "[data-testid='chat-list']",
    "#pane-main",
    "div[aria-label='Lista de conversas']",
    "div[aria-label='Chat list']",
    "input[placeholder*='Pesquisar']",
    "input[placeholder*='Search']",
]


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def set_status(state, detail=""):
    STATUS.write_text(json.dumps({"state": state, "detail": detail, "ts": time.time()}))


def is_logged_in(page):
    for sel in LOGGED_IN_SELECTORS:
        try:
            if page.locator(sel).first.is_visible(timeout=1000):
                return True
        except Exception:
            pass
    return False


def qr_payload(png_bytes):
    """Return the decoded QR payload, or None if not a decodable QR."""
    try:
        res = zbar_decode(Image.open(io.BytesIO(png_bytes)))
        for r in res:
            if r.type == "QRCODE":
                return r.data.decode(errors="replace")
    except Exception:
        pass
    return None


def save_qr(png_bytes):
    """Upscale the canvas shot 3x (nearest) and save as qr.png."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = img.size
    img = img.resize((w * 3, h * 3), Image.NEAREST)
    img.save(str(QR), format="PNG")


def canvas_visible(page):
    try:
        return page.locator("canvas").first.is_visible(timeout=1000)
    except Exception:
        return False


def click_reload(page):
    """Expired-QR placeholder: click the qrcode container / reload control."""
    for sel in ["[data-testid='qrcode']"]:
        try:
            page.locator(sel).first.click(timeout=3000)
            log("clicked reload control (qrcode container)")
            return True
        except Exception as e:
            log(f"reload click {sel} failed: {e}")
    try:
        el = page.locator("text=recarregar").first
        if el.count():
            el.click(timeout=3000)
            log("clicked 'recarregar' text element")
            return True
    except Exception as e:
        log(f"reload click text failed: {e}")
    return False


def get_proxy():
    """Proxy for Chromium: LUCAS_PROXY env var, or None (direct internet)."""
    p = os.environ.get("LUCAS_PROXY", "")
    return {"server": p} if p else None


def main():
    PROFILE.mkdir(parents=True, exist_ok=True)
    set_status("starting")
    proxy = get_proxy()
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            proxy=proxy,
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
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log("opening web.whatsapp.com")
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        set_status("waiting_qr")
        last_good = 0
        while True:
            try:
                page.wait_for_timeout(5000)
                if is_logged_in(page):
                    log("LINKED — account is logged in")
                    set_status("linked")
                    # keep browser alive for calls
                    while True:
                        page.wait_for_timeout(30000)
                        if not is_logged_in(page):
                            log("logged out? re-checking")
                            set_status("waiting_qr")
                            break
                    continue
                if not canvas_visible(page):
                    # Expired / loading: placeholder may be showing.
                    try:
                        body = page.locator("body").inner_text().lower()
                    except Exception:
                        body = ""
                    if "recarregar" in body or "expir" in body:
                        log("QR expired/placeholder visible — requesting fresh QR")
                        click_reload(page)
                        page.wait_for_timeout(4000)
                    else:
                        log("no QR canvas yet (page loading?)")
                    continue
                now = time.time()
                if now - last_good < 10:
                    continue
                shot = page.locator("canvas").first.screenshot()
                payload = qr_payload(shot)
                if payload and payload.startswith("https://wa.me/settings/linked_devices"):
                    save_qr(shot)
                    last_good = now
                    log(f"QR refreshed -> qr.png (verified, payload {payload[:40]}...)")
                    set_status("waiting_qr", "qr_ready")
                else:
                    log(f"canvas shot did NOT decode as a login QR (payload={payload!r}) — keeping last good qr.png")
            except Exception as e:
                log(f"loop error: {e}")
                time.sleep(5)


if __name__ == "__main__":
    main()
