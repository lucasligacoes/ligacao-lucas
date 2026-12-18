#!/usr/bin/env python3
"""Lucas answering program — answer an INCOMING WhatsApp voice call, play the
pitch into the virtual mic, record the incoming audio.

Usage:
    wa_answer.py [--wait SECONDS] [--duration SECONDS] [--pitch PATH]

- Watches WhatsApp Web for an incoming call (e.g. Heidi calls 21920509490),
  clicks Accept ("Atender"), waits for a TRUE connection (timer advancing),
  plays the pitch, records, ends after --duration.
- Only useful once WebRTC media works (see README). If the call stays
  "conectando" (media never establishes), it ends the call WITHOUT playing
  the pitch, so nobody hears half a message.
- Records incoming call audio to recordings/incoming_<ts>.wav and writes
  answer_result.json + answer.log.
"""
import argparse
import json
import os
import re
import subprocess
import sys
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


# Reuse the true-connection detection from wa_call.py (pure helpers, no I/O).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wa_call import is_logged_in, wait_for_true_connection

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
REC_DIR = BASE / "recordings"
LOG = BASE / "answer.log"
RESULT = BASE / "answer_result.json"
CHROME = "/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
PITCH = BASE / "lucas_pitch.wav"

ACCEPT_NAMES = ["Atender", "Aceitar", "Accept", "Answer"]


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def find_accept_button(page):
    """Accept button of the incoming-call modal/banner, or None."""
    for name in ACCEPT_NAMES:
        try:
            btn = page.get_by_role("button", name=name, exact=True)
            if btn.is_visible(timeout=1000):
                return btn
        except Exception:
            pass
    try:
        btn = page.locator("button[aria-label*='Atender']").first
        if btn.is_visible(timeout=1000):
            return btn
    except Exception:
        pass
    return None


def incoming_call_text(page):
    """Text near the Accept button (caller name/number), for the log."""
    try:
        btn = find_accept_button(page)
        if btn is None:
            return ""
        txt = btn.evaluate(
            "el => { let p = el; for (let i=0;i<6 && p;i++){"
            " const t = p.innerText||''; if (t.length > 5) return t; p = p.parentElement; } return ''; }")
        return (txt or "").replace("\n", " ")[:200]
    except Exception:
        return ""


def click_if_present(page, text, timeout=3000):
    try:
        btn = page.get_by_text(text, exact=False).first
        if btn.is_visible(timeout=timeout):
            btn.click(timeout=timeout)
            log(f"clicked '{text}'")
            return True
    except Exception:
        pass
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=300,
                    help="seconds to watch for an incoming call")
    ap.add_argument("--duration", type=int, default=30,
                    help="seconds to stay on call after connect")
    ap.add_argument("--pitch", default=str(PITCH))
    args = ap.parse_args()
    REC_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    rec_path = REC_DIR / f"incoming_{ts}.wav"

    result = {"mode": "answer", "ts": ts, "answered": False, "connected": False,
              "played_pitch": False, "connect_reason": "", "caller": "",
              "recording": str(rec_path), "events": []}

    def ev(name, detail=""):
        result["events"].append({"t": time.strftime("%H:%M:%S"), "event": name, "detail": detail})
        log(f"[{name}] {detail}")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            **_proxy_kw(),
            ignore_https_errors=True,
            **_chrome_kw(),
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
            env={
                **os.environ,
                "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                "XDG_RUNTIME_DIR": "/tmp/pulse-runtime",
            },
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            user_agent=UA,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        if not is_logged_in(page):
            ev("error", "not logged in — scan qr.png first")
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 1
        ev("logged_in")
        ev("watching", f"waiting up to {args.wait}s for an incoming call")

        # Watch for the incoming-call Accept button
        accept = None
        start = time.time()
        while time.time() - start < args.wait:
            accept = find_accept_button(page)
            if accept is not None:
                break
            page.wait_for_timeout(1000)
        if accept is None:
            ev("no_incoming_call", f"none in {args.wait}s")
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 3

        caller = incoming_call_text(page)
        result["caller"] = caller
        ev("incoming_call", caller)
        accept.click()
        result["answered"] = True
        ev("answered")
        page.wait_for_timeout(2000)
        # WhatsApp's own mic dialog: click "Usar o microfone" if it appears
        click_if_present(page, "Usar o microfone", timeout=4000)

        # Start recording incoming audio
        rec = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "pulse", "-i", "call_out.monitor",
             str(rec_path)],
            env={**os.environ, "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                 "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"},
        )
        ev("recording_started", str(rec_path))

        # Wait for TRUE connection (timer advancing). If media never
        # establishes, end the call without playing the pitch.
        connected, reason = wait_for_true_connection(page, timeout=60)
        result["connected"] = connected
        result["connect_reason"] = reason
        if not connected:
            ev("no_true_connection", reason)
            click_if_present(page, "Desligar", timeout=3000)
            rec.terminate()
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 2
        ev("connected", reason)

        # Play the pitch into the virtual mic
        play = subprocess.run(
            ["paplay", "--device=mic_in", args.pitch],
            env={**os.environ, "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                 "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"},
            capture_output=True, text=True, timeout=60,
        )
        result["played_pitch"] = play.returncode == 0
        ev("pitch_played", f"rc={play.returncode}")
        # Stay on the call for the remaining duration so the other end can reply
        page.wait_for_timeout(args.duration * 1000)
        ev("duration_elapsed", f"{args.duration}s")

        # End the call
        if not click_if_present(page, "Desligar", timeout=3000):
            click_if_present(page, "End call", timeout=2000)
        ev("call_ended")
        page.wait_for_timeout(1000)
        rec.terminate()
        try:
            rec.wait(timeout=5)
        except Exception:
            rec.kill()
        ev("recording_stopped")
        RESULT.write_text(json.dumps(result, indent=2))
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
