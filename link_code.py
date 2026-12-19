"""Get a WhatsApp Web 'Log in with phone number' code for a given number.

Opens web.whatsapp.com in a FRESH Chromium context (no cookies, no session),
clicks 'Log in with phone number', selects Brazil (+55), enters the number,
and prints the 8-char code Heidi must type on her phone: WhatsApp >
Settings > Linked Devices > Link a Device > Link with phone number instead.

Usage: python3 link_code.py 21978603678
"""
import re
import sys
import time

from playwright.sync_api import sync_playwright

PHONE = sys.argv[1] if len(sys.argv) > 1 else "21978603678"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
            ),
        )
        page = ctx.new_page()
        page.goto("https://web.whatsapp.com/", timeout=120000)
        try:
            page.wait_for_selector("canvas", timeout=60000)
        except Exception:
            print("NO_QR_SCREEN — page did not show the link screen")
            browser.close()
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
            browser.close()
            return
        page.wait_for_timeout(2000)
        # 1. Select the country: click the country selector (shows e.g.
        # 'United States' / '+1') and pick Brazil.
        try:
            page.get_by_text("United States", exact=False).first.click(timeout=5000)
            page.wait_for_timeout(1000)
            # A country list appears; type Brazil to filter, then click it.
            search = page.locator("input[placeholder*='earch'], input[placeholder*='esquisar']").first
            if search.is_visible():
                search.fill("Brazil")
                page.wait_for_timeout(1000)
            page.get_by_text("Brazil", exact=False).first.click(timeout=5000)
            print("COUNTRY: Brazil selected")
            page.wait_for_timeout(1000)
        except Exception as e:
            print("COUNTRY_SELECT_FAILED:", e)
        # 2. Fill the phone number field: the visible input AFTER the country
        # selector (the one whose placeholder is a phone number, not the
        # search box). Pick the last visible text input on the page.
        filled = False
        for inp in page.locator("input").all():
            try:
                if not inp.is_visible():
                    continue
                ph = (inp.get_attribute("placeholder") or "").lower()
                typ = (inp.get_attribute("type") or "").lower()
                if "search" in ph or "pesquis" in ph:
                    continue
                if typ in ("tel", "text", ""):
                    inp.click(timeout=3000)
                    inp.fill(PHONE, timeout=5000)
                    val = inp.input_value()
                    print("FILLED input, value now:", val)
                    if PHONE in val.replace(" ", "").replace("-", ""):
                        filled = True
                        break
            except Exception as e:
                print("fill attempt failed:", e)
                continue
        if not filled:
            print("NO_INPUT — could not fill the phone number")
            print("---- PAGE TEXT ----")
            print(page.inner_text("body"))
            browser.close()
            return
        # 3. Submit.
        for label in ["Next", "Avançar", "Próximo"]:
            try:
                page.get_by_text(label, exact=True).first.click(timeout=5000)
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
        browser.close()


if __name__ == "__main__":
    main()
