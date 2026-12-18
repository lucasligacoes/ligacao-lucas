#!/usr/bin/env python3
"""Run the WebRTC test page in the VM's Chromium (same proxy setup as wa_call.py)
and print the results."""
import os
import subprocess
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


BASE = Path(__file__).resolve().parent
CHROME = "/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"

# Serve the test page locally
srv = subprocess.Popen(
    ["python3", "-m", "http.server", "8901", "--directory", str(BASE)],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
try:
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(BASE / "profile"),
            headless=True,
            **_proxy_kw(),
            ignore_https_errors=True,
            **_chrome_kw(),
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--use-fake-ui-for-media-stream",
                  "--proxy-bypass-list=<-loopback>",
                  "--autoplay-policy=no-user-gesture-required"],
            env={**os.environ,
                 "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                 "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"},
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            user_agent=UA,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("file://" + str(BASE / "webrtc_test.html"), wait_until="domcontentloaded")
        # Wait for DONE (max ~90s). Note: "ICE ERROR" lines are normal
        # diagnostics, not the test's terminal ERROR marker.
        for _ in range(90):
            txt = page.locator("#out").inner_text(timeout=2000)
            if "DONE" in txt or "\nERROR:" in txt or txt.startswith("ERROR:"):
                break
            time.sleep(1)
        print(page.locator("#out").inner_text(timeout=2000))
        (BASE / "webrtc_result.txt").write_text(page.locator("#out").inner_text(timeout=2000))
        ctx.close()
finally:
    srv.terminate()
print("webrtc test finished")
