#!/usr/bin/env python3
"""Patch the Lucas calling program so it runs outside this VM (e.g. a GitHub
Codespace): make the Chromium proxy optional (LUCAS_PROXY env var; unset =
direct internet) and the Chromium path dynamic (LUCAS_CHROME env var, else
Playwright's own Chromium).

Run once in the repo root:
    python3 patch_codespaces.py
Edits wa_call.py, wa_login.py, wa_answer.py and webrtc_test.py in place.
Idempotent: running it twice changes nothing the second time.
On this VM, set LUCAS_PROXY=http://127.0.0.1:8899 and
LUCAS_CHROME=/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome
to keep the old behaviour.
"""
import os
import re
import sys
from pathlib import Path

HELPER = '''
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

'''

PROXY_LINE = '            proxy={"server": "http://127.0.0.1:8899"},'
CHROME_LINE = '            executable_path=CHROME,'
CHROME_LITERAL = '            executable_path="/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome",'
GET_PROXY_OLD = '''def get_proxy():
    """Local forward proxy (no auth) that adds egress auth itself."""
    return {"server": "http://127.0.0.1:8899"}'''
GET_PROXY_NEW = '''def get_proxy():
    """Proxy for Chromium: LUCAS_PROXY env var, or None (direct internet)."""
    p = os.environ.get("LUCAS_PROXY", "")
    return {"server": p} if p else None'''

FILES = ["wa_call.py", "wa_login.py", "wa_answer.py", "webrtc_test.py"]


def patch(path):
    text = path.read_text()
    orig = text
    changed = []
    if "import os" not in text:
        text = "import os\n" + text
        changed.append("import os")
    if "_proxy_kw" not in text:
        m = re.search(r"from playwright\.sync_api import sync_playwright\n", text)
        if m:
            text = text[:m.end()] + HELPER + text[m.end():]
            changed.append("helper")
    if PROXY_LINE in text:
        text = text.replace(PROXY_LINE, "            **_proxy_kw(),")
        changed.append("proxy")
    if CHROME_LINE in text:
        text = text.replace(CHROME_LINE, "            **_chrome_kw(),")
        changed.append("chrome_kw")
    if CHROME_LITERAL in text:
        text = text.replace(CHROME_LITERAL, "            **_chrome_kw(),")
        changed.append("chrome_literal")
    if GET_PROXY_OLD in text:
        text = text.replace(GET_PROXY_OLD, GET_PROXY_NEW)
        changed.append("get_proxy")
    if text != orig:
        path.write_text(text)
    return changed


def main():
    for name in FILES:
        p = Path(name)
        if not p.exists():
            print(f"SKIP {name}: not found")
            continue
        ch = patch(p)
        print(f"{name}: {'patched (' + ', '.join(ch) + ')' if ch else 'already patched / no changes'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
