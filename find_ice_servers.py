#!/usr/bin/env python3
"""Load WhatsApp Web, collect its JS bundles, and grep for ICE server
hostnames (turn:/stun:) to learn exactly which media servers it uses."""
import os
import re
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
CHROME = "/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
OUT = BASE / "wa_js"
OUT.mkdir(exist_ok=True)

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE),
        headless=True,
        proxy={"server": "http://127.0.0.1:8899"},
        ignore_https_errors=True,
        executable_path=CHROME,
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
    page.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
    page.wait_for_timeout(12000)
    urls = page.evaluate(
        "() => performance.getEntriesByType('resource')"
        ".map(e => e.name).filter(u => u.includes('.js'))")
    print(f"{len(urls)} JS resources")
    (BASE / "wa_js_urls.txt").write_text("\n".join(urls))
    ctx.close()

# Download and grep
found = {}
for i, url in enumerate(urls):
    fn = OUT / f"bundle_{i}.js"
    if not fn.exists() or fn.stat().st_size == 0:
        subprocess.run(["curl", "-s", "-m", "30", "-x", "http://127.0.0.1:8899",
                        "-o", str(fn), url],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        data = fn.read_bytes()
    except Exception:
        continue
    for m in re.finditer(rb"(?:turns?|stun)s?:[A-Za-z0-9.\-:\/?=&_%]+", data):
        s = m.group(0).decode("latin1")
        found[s] = found.get(s, 0) + 1
    for m in re.finditer(rb"iceServers", data):
        pass

print("=== ICE server URLs found in WhatsApp Web JS ===")
for s, n in sorted(found.items()):
    print(f"{n}x  {s}")
if not found:
    print("(none — ICE servers may come from the server at call time)")
print("done")
