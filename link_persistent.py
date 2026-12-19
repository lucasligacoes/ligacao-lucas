"""Link 21978603678 into a PERSISTENT profile so it stays on this computer.

Unlike link_code.py (fresh context, session dies when the browser closes),
this uses a persistent Chromium profile (profile_7860). Once Heidi links it
a single time, the session is saved on disk and survives forever — the
receiver can then auto-answer Lucas's calls by itself (wa_answer.py with
--profile profile_7860), no phone needed.

Usage: ./venv/bin/python link_persistent.py 21978603678
Output: prints the LINK_CODE (or that the profile is already LOGGED_IN),
keeps the browser open 10 minutes for Heidi to type the code.
"""
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PHONE = sys.argv[1] if len(sys.argv) > 1 else "21978603678"
BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile_7860"


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
            ],
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
            ),
        )
        page = ctx.new_page()
        page.goto(
            "https://web.whatsapp.com/",
            timeout=120000,
            wait_until="domcontentloaded",
        )
        page.wait_for_timeout(8000)
        body = page.inner_text("body")
        # Already linked? The chats list shows up (search box / "Conversas").
        if "Conversas" in body or "Search" in body or "Pesquisar" in body:
            print("ALREADY_LOGGED_IN — profile_7860 has a live 21978603678 session")
            print("KEEPING BROWSER OPEN 10 MINUTES", flush=True)
            time.sleep(600)
            ctx.close()
            return
        try:
            page.wait_for_selector("canvas", timeout=30000)
        except Exception:
            print("NO_QR_SCREEN — page did not show the link screen")
            ctx.close()
            return
        clicked = False
        for label in [
            "Log in with phone number",
            "Link with phone number",
            "Conectar com número de telefone",
            "Entrar com número de telefone",
        ]:
            try:
                page.get_by_text(label, exact=False).first.click(timeout=5000)
                clicked = True
                print("CLICKED:", label)
                break
            except Exception:
                continue
        if not clicked:
            print("NO_LINK_OPTION — could not find the phone-number link option")
            ctx.close()
            return
        page.wait_for_timeout(3000)
        filled = False
        try:
            page.evaluate(
                """(full) => {
                    const el = document.querySelector('[data-testid="phone-number-input"]');
                    if (!el) return false;
                    el.focus();
                    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                    setter.call(el, '');
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    setter.call(el, full);
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true}));
                    return true;
                }""",
                "+55" + PHONE,
            )
            val = page.locator('[data-testid="phone-number-input"]').first.input_value()
            print("JS-FILLED full number, value now:", val)
            if "+55" in val.replace(" ", ""):
                filled = True
        except Exception as e:
            print("JS full fill failed:", e)
        if not filled:
            print("NO_INPUT — could not fill the phone number")
            ctx.close()
            return
        for label in ["Next", "Avançar", "Próximo"]:
            try:
                page.get_by_text(label, exact=True).first.click(timeout=5000, force=True)
                print("CLICKED:", label)
                break
            except Exception:
                continue
        page.wait_for_timeout(6000)
        body = page.inner_text("body")
        print("---- PAGE TEXT ----")
        print(body)
        print("-------------------")
        m = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", body)
        if m:
            print("LINK_CODE:", m.group(1))
        # Keep the browser open 10 minutes — the code is tied to this live
        # session, and once Heidi types it the session is saved into
        # profile_7860 permanently.
        print("KEEPING BROWSER OPEN 10 MINUTES — code stays valid, type it now", flush=True)
        time.sleep(600)
        ctx.close()
        print("DONE — profile_7860 saved (if linked, it stays logged in)")


if __name__ == "__main__":
    main()
