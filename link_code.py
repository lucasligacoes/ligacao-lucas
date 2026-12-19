"""Get a WhatsApp Web 'Link with phone number' code for a given number.

Opens web.whatsapp.com in a FRESH Chromium context (no cookies, no session),
clicks 'Link with phone number', enters the number, and prints the 8-char code
Heidi must type on her phone: WhatsApp > Settings > Linked Devices >
Link a Device > Link with phone number instead.

Usage: python3 link_code.py 5521978603678
"""
import sys
import time

from playwright.sync_api import sync_playwright

PHONE = sys.argv[1] if len(sys.argv) > 1 else "5521978603678"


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
        # Wait for the QR / link screen (logged out). If already logged in,
        # there is no link option — bail out.
        try:
            page.wait_for_selector("canvas", timeout=60000)
        except Exception:
            print("NO_QR_SCREEN — page did not show the link screen")
            browser.close()
            return
        # Click 'Link with phone number' (text varies by locale).
        clicked = False
        for label in [
            "Link with phone number",
            "Log in with phone number",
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
        # Fill the phone number field.
        page.wait_for_selector("input", timeout=30000)
        # The number field is usually the one with a country-code selector.
        inputs = page.query_selector_all("input")
        filled = False
        for inp in inputs:
            try:
                inp.fill(PHONE, timeout=3000)
                filled = True
                break
            except Exception:
                continue
        if not filled:
            print("NO_INPUT — could not fill the phone number")
            browser.close()
            return
        # Submit (button 'Next' / 'Avançar').
        for label in ["Next", "Avançar", "Próximo"]:
            try:
                page.get_by_text(label, exact=True).first.click(timeout=5000)
                break
            except Exception:
                continue
        # The 8-char code appears as big text, e.g. 'ABCD-EFGH'.
        time.sleep(5)
        body = page.inner_text("body")
        print("---- PAGE TEXT ----")
        print(body)
        print("-------------------")
        browser.close()


if __name__ == "__main__":
    main()
