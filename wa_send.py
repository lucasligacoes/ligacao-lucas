"""Send a WhatsApp message with photos from the linked Lucas session.

Reuses the same persistent Chromium profile as wa_call.py (logged in as
21920509490), so no QR/link is needed.

Usage:
    ./venv/bin/python wa_send.py <phone> <caption> <photo1> [photo2 ...]
Example:
    ./venv/bin/python wa_send.py 5521978603678 "Oi! Aqui é o Lucas..." p1.jpg p2.jpg p3.jpg
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)
RESULT = BASE / "send_result.json"


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def main():
    if len(sys.argv) < 4:
        print("usage: wa_send.py <phone> <caption> <photo1> [photo2 ...]")
        sys.exit(2)
    phone = sys.argv[1]
    caption = sys.argv[2]
    photos = [str(Path(a).resolve()) for a in sys.argv[3:]]
    for ph in photos:
        if not Path(ph).exists():
            print(f"MISSING PHOTO: {ph}")
            sys.exit(2)

    result = {
        "phone": phone,
        "photos": photos,
        "caption": caption,
        "sent": False,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "events": [],
    }

    def ev(name, detail=""):
        result["events"].append({"t": time.strftime("%H:%M:%S"), "event": name, "detail": detail})
        log(f"[{name}] {detail}")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            ignore_https_errors=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
            env={
                **__import__("os").environ,
                "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                "XDG_RUNTIME_DIR": "/tmp/pulse-runtime",
            },
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            user_agent=UA,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(8000)
        # Check logged in (chat list present).
        logged_in = False
        for sel in ["[data-testid='chat-list']", "#pane-main"]:
            try:
                page.wait_for_selector(sel, timeout=30000)
                logged_in = True
                break
            except Exception:
                continue
        if not logged_in:
            ev("not_logged_in", "WhatsApp Web is not logged in (no chat list)")
            ctx.close()
            Path(RESULT).write_text(json.dumps(result, ensure_ascii=False, indent=2))
            return
        ev("logged_in", "chat list visible")

        # Open the chat by direct link.
        page.goto(f"https://wa.me/{phone}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        try:
            page.wait_for_selector("footer", timeout=30000)
            ev("chat_open", f"chat with {phone} open")
        except Exception:
            ev("chat_open_failed", "message footer not found")
            ctx.close()
            Path(RESULT).write_text(json.dumps(result, ensure_ascii=False, indent=2))
            return

        # Click the Attach (clip) button.
        attached = False
        for sel in [
            "span[data-icon='clip']",
            "span[data-icon='attach-menu-plus']",
            "[aria-label='Anexar']",
            "[aria-label='Attach']",
        ]:
            try:
                page.locator(sel).first.click(timeout=5000)
                ev("attach_clicked", sel)
                attached = True
                break
            except Exception:
                continue
        if not attached:
            # Try JS click on the clip icon.
            try:
                page.evaluate(
                    "() => { const el = document.querySelector(\"span[data-icon='clip']\");"
                    " if (el) el.click(); return !!el; }"
                )
                ev("attach_clicked_js", "span[data-icon='clip']")
                attached = True
            except Exception as e:
                ev("attach_failed", str(e))
        page.wait_for_timeout(2000)

        # Set the files on the image file input (appears after Attach opens).
        file_set = False
        for sel in [
            "input[accept*='image']",
            "input[type='file']",
        ]:
            try:
                inp = page.locator(sel).first
                inp.wait_for(state="attached", timeout=8000)
                inp.set_input_files(photos)
                ev("files_set", f"{len(photos)} photos via {sel}")
                file_set = True
                break
            except Exception as e:
                ev("file_input_failed", f"{sel}: {e}")
                continue
        if not file_set:
            ev("attach_failed", "no file input accepted the photos")
            ctx.close()
            Path(RESULT).write_text(json.dumps(result, ensure_ascii=False, indent=2))
            return
        page.wait_for_timeout(4000)

        # Type the caption in the preview caption box.
        captioned = False
        for sel in [
            "div[contenteditable='true'][data-testid='media-caption-input']",
            "[aria-label='Adicionar uma legenda']",
            "div[contenteditable='true'] >> nth=-1",
        ]:
            try:
                box = page.locator(sel).first
                box.wait_for(state="visible", timeout=8000)
                box.click(timeout=3000)
                box.fill(caption, timeout=5000)
                ev("caption_typed", sel)
                captioned = True
                break
            except Exception:
                continue
        if not captioned:
            # Fallback: type into the last contenteditable on the page.
            try:
                page.keyboard.type(caption)
                ev("caption_typed_keyboard", "keyboard.type fallback")
                captioned = True
            except Exception as e:
                ev("caption_failed", str(e))
        page.wait_for_timeout(1000)

        # Click Send.
        sent = False
        for sel in [
            "span[data-icon='send']",
            "[aria-label='Enviar']",
            "[aria-label='Send']",
        ]:
            try:
                page.locator(sel).first.click(timeout=5000)
                ev("send_clicked", sel)
                sent = True
                break
            except Exception:
                continue
        if not sent:
            try:
                page.keyboard.press("Enter")
                ev("send_enter", "pressed Enter")
                sent = True
            except Exception as e:
                ev("send_failed", str(e))
        page.wait_for_timeout(5000)
        result["sent"] = sent
        ev("done", f"sent={sent}")
        ctx.close()
    Path(RESULT).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print("SENT" if result["sent"] else "NOT_SENT")


if __name__ == "__main__":
    main()
