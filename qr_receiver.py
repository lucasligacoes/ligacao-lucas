#!/usr/bin/env python3
"""Generate a WhatsApp Web QR code for a RECEIVER session.

Heidi's other number (21978603678, the one that got blocked earlier for
sending) is the test recipient. She will scan this QR with that number's
WhatsApp so the receiver session links in the Codespace. Then Lucas
(21920509490, already linked in ./profile) can call it and the receiver
can auto-answer (wa_answer.py) without Heidi picking up the phone.

Uses a SEPARATE profile (./profile_receiver) so it never disturbs the
Lucas caller session in ./profile.

Usage: ./venv/bin/python qr_receiver.py   (or python3 qr_receiver.py)
Writes: qr_receiver.png (screenshot of the QR code) and qr_receiver.json
  {"status": "qr_ready"|"already_logged_in"|"error", "qr_png": "..."}.
"""
import json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILE = HERE / "profile_receiver"
QR_PNG = HERE / "qr_receiver.png"
QR_JSON = HERE / "qr_receiver.json"

def write_status(status, detail=""):
    QR_JSON.write_text(json.dumps({"status": status, "detail": detail, "qr_png": str(QR_PNG)}, ensure_ascii=False, indent=2))
    print(f"STATUS: {status} {detail}")

def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE), headless=True,
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
        )
        page = ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        # Already logged in? The chat list / search box appears.
        try:
            page.wait_for_selector("div[contenteditable='true'][data-tab='3'], div#pane-main", timeout=30000)
            write_status("already_logged_in", "receiver session already linked; no QR needed")
            ctx.close()
            return 0
        except Exception:
            pass
        # Wait for the QR code canvas/img and screenshot it.
        try:
            page.wait_for_selector("canvas[aria-label*='Scan'], canvas, div[data-ref] canvas", timeout=60000)
        except Exception:
            pass
        page.wait_for_timeout(3000)
        page.screenshot(path=str(QR_PNG), full_page=False)
        write_status("qr_ready", "screenshot saved; send qr_receiver.png to Heidi to scan with 21978603678")
        ctx.close()
        return 0

if __name__ == "__main__":
    sys.exit(main())
