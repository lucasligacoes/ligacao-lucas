"""Get a WhatsApp Web 'Log in with phone number' code for a given number.

Opens web.whatsapp.com in a FRESH Chromium context (no cookies, no session),
clicks 'Log in with phone number', selects Brazil (+55) from the country
list, enters the number, and prints the 8-char code Heidi must type on her
phone: WhatsApp > Settings > Linked Devices > Link a Device >
Link with phone number instead.

Usage: python3 link_code.py 21978603678
"""
import re
import sys
import time

from playwright.sync_api import sync_playwright

PHONE = sys.argv[1] if len(sys.argv) > 1 else "21978603678"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
            ],
        )
        ctx = browser.new_context(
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
        page.wait_for_timeout(3000)
        # Country selection: the list is virtualized and the type-ahead does
        # not actually change the selected country (the phone field kept
        # +1). Skip the list entirely: fill the phone input with the FULL
        # international number (+55 ...) via JS — WhatsApp parses the +55
        # prefix and switches the country itself.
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
            # Fallback: normal fill of the local number.
            try:
                inp = page.locator('[data-testid="phone-number-input"]').first
                inp.wait_for(state="visible", timeout=10000)
                inp.fill(PHONE, timeout=5000, force=True)
                val = inp.input_value()
                print("FILLED phone input, value now:", val)
                if PHONE in val.replace(" ", "").replace("-", ""):
                    filled = True
            except Exception as e:
                print("fill with force failed:", e)
        if not filled:
            print("NO_INPUT — could not fill the phone number")
            print("---- PAGE TEXT ----")
            print(page.inner_text("body"))
            browser.close()
            return
        # Verify the SELECTED country is Brazil by reading the phone input
        # prefix (not just '+55' anywhere on the page — the country list
        # always contains it).
        try:
            val = page.locator('[data-testid="phone-number-input"]').first.input_value()
            if val.replace(" ", "").startswith("+55"):
                print("COUNTRY VERIFIED: input starts with +55")
            else:
                print("COUNTRY NOT +55 (input value:", val, ") — aborting")
                print("---- PAGE TEXT ----")
                print(page.inner_text("body"))
                browser.close()
                return
        except Exception as e:
            print("verify failed:", e)
        # 3. Submit.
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
        # Keep the browser open for 10 minutes — the code is tied to this
        # live session and dies if the browser closes before Heidi types it.
        print("KEEPING BROWSER OPEN 10 MINUTES — code stays valid, type it now", flush=True)
        time.sleep(600)
        browser.close()


if __name__ == "__main__":
    main()
