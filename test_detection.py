#!/usr/bin/env python3
"""Validate the fixed connection detection on a live WhatsApp Web page with
NO call in progress. The old check (mm:ss regex on the whole body) would
falsely report 'connected' here because chat timestamps like '13:36' match.
The new check must report NOT connected."""
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wa_call import call_panel_text, wait_for_true_connection

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
CHROME = "/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE), headless=True,
        proxy={"server": "http://127.0.0.1:8899"},
        ignore_https_errors=True, executable_path=CHROME,
        args=["--no-sandbox", "--disable-dev-shm-usage",
              "--use-fake-ui-for-media-stream",
              "--proxy-bypass-list=<-loopback>",
              "--autoplay-policy=no-user-gesture-required"],
        env={**os.environ,
             "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
             "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"},
        viewport={"width": 1280, "height": 800},
        locale="pt-BR", user_agent=UA)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
    page.wait_for_timeout(8000)

    # What the OLD buggy check would have said:
    body = page.locator("body").inner_text(timeout=3000)
    old_match = re.search(r"\b\d{2}:\d{2}\b", body)
    print("OLD check (body mm:ss regex):",
          f"would report CONNECTED (matched '{old_match.group(0)}')" if old_match else "no match")

    # What the NEW check says (no call in progress):
    panel = call_panel_text(page)
    print("NEW call_panel_text:", repr(panel[:120]))
    t0 = time.time()
    connected, reason = wait_for_true_connection(page, timeout=6)
    print(f"NEW wait_for_true_connection: connected={connected} reason={reason} "
          f"({time.time()-t0:.1f}s)")
    assert connected is False, "NEW check must NOT report connected with no call"
    print("VALIDATION PASSED: new detection correctly reports NOT connected")
    ctx.close()
print("done")
