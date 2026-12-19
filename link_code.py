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
        # 1. Open the country list: click the country selector (it shows the
        # currently selected country, e.g. 'United States' / '+1'). The list
        # only opens after this click — it is NOT already open.
        try:
            page.get_by_text("United States", exact=False).first.click(timeout=5000)
            print("COUNTRY SELECTOR clicked")
            page.wait_for_timeout(2000)
        except Exception as e:
            print("COUNTRY SELECTOR CLICK FAILED:", e)
        # 2. Pick Brazil with JavaScript: the list has no search field and
        # its rows are virtualized, so Playwright locators time out. Find the
        # row whose text starts with 'Brazil' and contains '+55', and click
        # it directly in the DOM.
        brazil_ok = False
        try:
            res = page.evaluate(
                """() => {
                    const els = [...document.querySelectorAll('div, li, span')];
                    const row = els.find(el => {
                        const t = (el.textContent || '').trim();
                        return t.startsWith('Brazil') && t.includes('+55');
                    });
                    if (!row) return 'not found';
                    row.scrollIntoView({block: 'center'});
                    row.click();
                    return 'clicked: ' + row.textContent.trim().slice(0, 80);
                }"""
            )
            print("JS BRAZIL:", res)
            page.wait_for_timeout(1500)
            if res.startswith("clicked"):
                brazil_ok = True
        except Exception as e:
            print("JS BRAZIL FAILED:", e)
        # 3. Fallback: type-ahead — type 'Brazil' on the keyboard, then Enter.
        if not brazil_ok:
            try:
                page.keyboard.type("Brazil", delay=80)
                page.wait_for_timeout(1500)
                page.keyboard.press("Enter")
                page.wait_for_timeout(1500)
                print("TYPEAHEAD: typed Brazil + Enter")
            except Exception as e:
                print("TYPEAHEAD FAILED:", e)
        # 4. Verify the country code is now +55 before filling the number.
        try:
            body_now = page.inner_text("body")
            if "+55" in body_now:
                print("COUNTRY VERIFIED: +55 on screen")
            else:
                print("COUNTRY NOT +55 — aborting before filling")
                print("---- PAGE TEXT ----")
                print(body_now)
                browser.close()
                return
        except Exception as e:
            print("verify failed:", e)
        # 2. Fill the phone input (data-testid=phone-number-input).
        # Use force fill; if that fails, set the value with JS and fire events.
        filled = False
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
            try:
                page.evaluate(
                    """(phone) => {
                        const el = document.querySelector('[data-testid="phone-number-input"]');
                        if (!el) return false;
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                        setter.call(el, phone);
                        el.dispatchEvent(new Event('input', {bubbles: true}));
                        el.dispatchEvent(new Event('change', {bubbles: true}));
                        return true;
                    }""",
                    PHONE,
                )
                val = page.locator('[data-testid="phone-number-input"]').first.input_value()
                print("JS-FILLED phone input, value now:", val)
                if PHONE in val.replace(" ", "").replace("-", ""):
                    filled = True
            except Exception as e:
                print("JS fill failed:", e)
        if not filled:
            print("NO_INPUT — could not fill the phone number")
            print("---- PAGE TEXT ----")
            print(page.inner_text("body"))
            browser.close()
            return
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
        browser.close()


if __name__ == "__main__":
    main()
