"""Screenshot the WhatsApp Web QR code for linking a new account.

Opens web.whatsapp.com in a FRESH Chromium (no session), waits for the QR
canvas, screenshots just the QR code, saves it as qr.png, pushes it to the
repo ITSELF right away (no second terminal needed), and KEEPS the browser
open for 10 minutes so the QR stays valid while Heidi scans it.

Usage: ./venv/bin/python qr_shot.py
Output: qr.png in the repo folder (pushed to origin/main).
"""
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent


def git_push_qr():
    try:
        subprocess.run(["git", "add", "qr.png"], cwd=BASE, check=True, capture_output=True)
        subprocess.run(
            [
                "git", "-c", "user.name=lucasligacoes",
                "-c", "user.email=meteplano777@gmail.com",
                "commit", "-qm", "qr.png — QR do WhatsApp Web",
            ],
            cwd=BASE, check=True, capture_output=True,
        )
        subprocess.run(["git", "push"], cwd=BASE, check=True, capture_output=True)
        print("QR_PUSHED to origin/main", flush=True)
        return True
    except Exception as e:
        print(f"QR_PUSH_FAILED: {e}", flush=True)
        return False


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
        page.wait_for_timeout(3000)
        # Screenshot the QR canvas element.
        canvas = page.locator("canvas").first
        out = BASE / "qr.png"
        canvas.screenshot(path=str(out))
        print(f"QR_SAVED: {out} ({out.stat().st_size} bytes)", flush=True)
        git_push_qr()
        # Keep the browser alive so the QR stays valid while Heidi scans.
        print("KEEPING BROWSER OPEN 10 MINUTES — QR stays valid, scan now", flush=True)
        time.sleep(600)
        browser.close()
        print("DONE")


if __name__ == "__main__":
    main()
