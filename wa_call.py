#!/usr/bin/env python3
"""Lucas calling program — Stage 1: place a WhatsApp voice call, play the
pitch into the virtual mic, record the incoming audio.

Usage:
    wa_call.py <phone> [--duration SECONDS] [--pitch PATH]

- <phone>: digits only, e.g. 5521978603678 (country + area + number).
- The browser profile (~/workspace/ligacao-lucas/profile) must already be
  linked to WhatsApp (scan qr.png first). This script stops wa_login.py's
  browser lock by launching its own persistent context on the same profile.
- Records incoming call audio to recordings/<phone>_<ts>.wav and writes
  call_result.json + call.log.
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


BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile"
REC_DIR = BASE / "recordings"
LOG = BASE / "call.log"
RESULT = BASE / "call_result.json"
# No hardcoded Chromium path: Playwright uses its own bundled Chromium
# (chromium-1255 on the author VM, chromium-1260 in the Codespace).
# A fixed /home/hatch/... path breaks in the Codespace (HOME=/home/vscode).
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
PITCH = BASE / "lucas_pitch.wav"

LOGGED_IN_SELECTORS = [
    "[data-testid='chat-list']",
    "#pane-main",
    "input[placeholder*='Pesquisar']",
    "input[placeholder*='Search']",
]
CALL_BTN_SELECTORS = [
    "header [aria-label*='Ligação de voz']",
    "header [aria-label*='Voice call']",
    "header span[data-icon='call']",
    "header span[data-icon='phone']",
]


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def is_logged_in(page):
    for sel in LOGGED_IN_SELECTORS:
        try:
            if page.locator(sel).first.is_visible(timeout=1500):
                return True
        except Exception:
            pass
    return False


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


def find_call_button(page):
    # Scope to the conversation header: a second "Ligação de voz" element
    # (voip_icce_bubble_1on1_call) can exist on the page and breaks strict mode.
    try:
        btn = page.get_by_test_id("conversation-header").get_by_role("button", name="Ligação de voz")
        btn.wait_for(state="visible", timeout=10000)
        return btn
    except Exception:
        pass
    try:
        btn = page.get_by_role("button", name="Ligação de voz").first
        btn.wait_for(state="visible", timeout=5000)
        return btn
    except Exception:
        pass
    for sel in CALL_BTN_SELECTORS:
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=1500):
                return loc
        except Exception:
            pass
    return None


def mic_buttons(page):
    """All mic buttons on the page with label, disabled and visible state."""
    try:
        return page.evaluate("""() => {
          return [...document.querySelectorAll('button')].filter(b => /microfone|microphone/i.test(b.getAttribute('aria-label') || '')).map(b => {
            const r = b.getBoundingClientRect();
            return {label: (b.getAttribute('aria-label') || ''), disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true', visible: r.width > 0 && r.height > 0, x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2)};
          });
        }""") or []
    except Exception:
        return []


def mic_button_state(page):
    """Current mic button state in the call panel, or '' if not found.
    Returns the JSON string with label + pressed, e.g.
    {"label":"ligar microfone","pressed":null} when muted,
    {"label":"desligar microfone",...} when on."""
    try:
        return page.evaluate("""() => {
          const btns = [...document.querySelectorAll('button')];
          const mic = btns.find(b => /microfone|microphone/i.test(b.getAttribute('aria-label') || ''));
          if (!mic) return 'no-mic-button';
          const label = (mic.getAttribute('aria-label') || '').toLowerCase();
          const pressed = mic.getAttribute('aria-pressed');
          return JSON.stringify({label: label, pressed: pressed});
        }""") or ""
    except Exception:
        return ""


def _mic_is_muted(state):
    low = (state or "").lower()
    return "ligar microfone" in low or "ativar microfone" in low or "unmute" in low


def preactivate_mic(page):
    """Activate the mic stream on web.whatsapp.com BEFORE dialing.

    Root cause hypothesis for the stuck muted mic: WhatsApp Web starts the
    call with the mic muted because no mic stream is live yet, and the
    unmute button then has nothing to unmute to — so every click method
    (Playwright, JS, mouse coordinates) leaves the label on "Ligar
    microfone". If getUserMedia succeeds here and the stream stays alive,
    WhatsApp Web should start the call with the mic already ON, and no
    unmute click is needed at all. Logs the mic permission state, the
    devices found, and whether a stream was obtained. Returns True when a
    live mic stream is held on window.__lucasMicStream.
    """
    try:
        info = page.evaluate("""async () => {
          const out = {perm: 'unknown', devices: [], gum: 'not-tried', tracks: 0};
          try {
            const st = await navigator.permissions.query({name: 'microphone'});
            out.perm = st.state;
          } catch (e) { out.perm = 'query-failed: ' + (e && e.message); }
          try {
            const devs = await navigator.mediaDevices.enumerateDevices();
            out.devices = devs.filter(d => d.kind === 'audioinput').map(d => d.label || '(no label)');
          } catch (e) { out.devices = ['enum-failed: ' + (e && e.message)]; }
          try {
            const stream = await navigator.mediaDevices.getUserMedia({audio: true});
            window.__lucasMicStream = stream;
            out.gum = 'ok';
            out.tracks = stream.getAudioTracks().length;
          } catch (e) { out.gum = 'failed: ' + (e && e.name) + ' ' + (e && e.message); }
          return out;
        }""")
        log(f"mic preactivate: {json.dumps(info, ensure_ascii=False)}")
        return info.get("gum") == "ok"
    except Exception as e:
        log(f"mic preactivate failed: {e}")
        return False


def ensure_mic_unmuted(page):
    """Make sure the call's microphone is ON in the WhatsApp Web call panel.

    Heidi reported the call connects but she hears nothing: on her phone the
    other side shows as muted ("microfone silenciado"). The pitch plays into
    the virtual mic (paplay rc=0) but WhatsApp Web does not transmit it while
    its own mic button is muted. After the call connects, look for the mic
    button in the call panel: if it offers to turn the mic ON ("ligar
    microfone" / "ativar microfone" / "unmute"), click it — then VERIFY the
    state actually changed. A plain Playwright click was logged as done but
    the label never changed, so now try, in order: Playwright click, JS
    el.click(), and a real mouse click at the button's centre coordinates.
    After each attempt re-read the state; stop as soon as the mic is ON.
    If the mic cannot be confirmed ON, return False so the caller aborts
    instead of playing the pitch into a muted mic and reporting success.
    """
    state = mic_button_state(page)
    log(f"mic button state: {state}")
    log(f"mic buttons: {json.dumps(mic_buttons(page), ensure_ascii=False)}")
    if not _mic_is_muted(state):
        return True
    # Attempt 1: Playwright click on the button by role/name.
    try:
        btn = page.get_by_role("button", name=re.compile(r"Ligar microfone|Ativar microfone|Unmute", re.I)).first
        btn.click(timeout=3000)
        log("mic was muted — Playwright-clicked to unmute")
    except Exception as e:
        log(f"Playwright click failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after Playwright click: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after Playwright click")
        return True
    # Attempt 2: JS el.click() on the mic button.
    try:
        page.evaluate("""() => {
          const b = [...document.querySelectorAll('button')].find(x => /ligar microfone|ativar microfone|unmute/i.test(x.getAttribute('aria-label') || ''));
          if (b) b.click();
        }""")
        log("mic still muted — JS-clicked to unmute")
    except Exception as e:
        log(f"JS click failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after JS click: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after JS click")
        return True
    # Attempt 3: real mouse click at the button's centre coordinates.
    try:
        btns = mic_buttons(page)
        if btns:
            page.mouse.click(btns[0]["x"], btns[0]["y"])
            log(f"mic still muted — mouse-clicked at ({btns[0]['x']}, {btns[0]['y']})")
    except Exception as e:
        log(f"mouse click failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after mouse click: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after mouse click")
        return True
    # Attempt 4: keyboard — focus the mic button, press Enter, then Space.
    # A keyboard activation is a different input path from a mouse click and
    # is how a real user would toggle the button without a mouse.
    try:
        page.evaluate("""() => {
          const b = [...document.querySelectorAll('button')].find(x => /ligar microfone|ativar microfone|unmute/i.test(x.getAttribute('aria-label') || ''));
          if (b) b.focus();
        }""")
        page.keyboard.press("Enter")
        log("mic still muted — keyboard Enter on focused mic button")
    except Exception as e:
        log(f"keyboard Enter failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after keyboard Enter: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after keyboard Enter")
        return True
    try:
        page.keyboard.press("Space")
        log("mic still muted — keyboard Space on focused mic button")
    except Exception as e:
        log(f"keyboard Space failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after keyboard Space: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after keyboard Space")
        return True
    # Attempt 5: full mouse event sequence via JS — mousedown, mouseup,
    # click (bubbling) on the button AND on its first child element, in case
    # the handler lives on a child and a bare el.click() does not reach it.
    try:
        page.evaluate("""() => {
          const b = [...document.querySelectorAll('button')].find(x => /ligar microfone|ativar microfone|unmute/i.test(x.getAttribute('aria-label') || ''));
          if (!b) return;
          const targets = [b, b.firstElementChild].filter(Boolean);
          for (const t of targets) {
            for (const type of ['mousedown', 'mouseup', 'click']) {
              t.dispatchEvent(new MouseEvent(type, {bubbles: true, cancelable: true, view: window}));
            }
          }
        }""")
        log("mic still muted — dispatched mousedown/mouseup/click sequence on button + child")
    except Exception as e:
        log(f"mouse event sequence failed: {e}")
    page.wait_for_timeout(1500)
    state = mic_button_state(page)
    log(f"mic button state after mouse event sequence: {state}")
    if not _mic_is_muted(state):
        log("mic confirmed ON after mouse event sequence")
        return True
    log("WARNING: mic button STILL shows muted after all click attempts — unmute did not take")
    return False


def call_panel_text(page):
    """Text of the floating call panel only (scoped to the container of the
    End-call button). The old code read the whole body, so its mm:ss regex
    matched chat message timestamps (e.g. '13:36') and reported 'connected'
    seconds after dialing, while the call was still ringing/connecting.
    Fix (2026-12-18): the timer regex now allows a 1-digit minute
    (WhatsApp Web shows '0:05', not only '00:05') and the end-call button
    match also accepts 'Encerrar'."""
    try:
        return page.evaluate("""() => {
          const btns = [...document.querySelectorAll('button')].filter(b => /Desligar|Encerrar|End call/i.test(b.getAttribute('aria-label') || ''));
          if (!btns.length) return '';
          let el = btns[0];
          for (let i = 0; i < 10 && el; i++) {
            const t = el.innerText || '';
            if (/\\b\\d{1,2}:\\d{2}\\b/.test(t) || /conectando|ligando|chamando/i.test(t)) return t;
            el = el.parentElement;
          }
          return '';
        }""") or ""
    except Exception:
        return ""


def end_call_button_visible(page):
    """True when the End-call button is on screen (a call is up or ringing)."""
    try:
        return page.evaluate("""() => {
          return [...document.querySelectorAll('button')].some(b => /Desligar|Encerrar|End call/i.test(b.getAttribute('aria-label') || ''));
        }""")
    except Exception:
        return False


def page_has_connecting_text(page):
    """True when the page shows a ringing/connecting state anywhere."""
    try:
        txt = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        return bool(re.search(r"conectando|ligando|chamando|connecting|calling|ringing", txt, re.I))
    except Exception:
        return False


def call_timer_seconds(panel_text):
    """Call timer in the panel text as total seconds, or None."""
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", panel_text or "")
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def wait_for_true_connection(page, timeout=60):
    """Wait until the call is TRULY established: the panel shows a timer
    that ADVANCES (and no 'Ligando'/'Conectando' state). Returns
    (connected: bool, reason: str). A timer that never advances means the
    media never established — do NOT play the pitch in that case.
    Fallback (2026-12-18): if the timer cannot be read but the End-call
    button has been visible for 25s with no ringing/connecting text anywhere,
    the call is up (the other end answered) and the timer element is just
    unreadable — treat as connected so the pitch plays. Without this, a
    readable-but-unmatched timer left the pitch unplayed even though the
    other end had answered."""
    last_timer = None
    stuck_since = None
    start = time.time()
    last_log = 0
    while time.time() - start < timeout:
        txt = call_panel_text(page)
        low = txt.lower()
        if time.time() - last_log > 5:
            last_log = time.time()
            log(f"wait_conn panel={txt[:120]!r} end_btn={end_call_button_visible(page)}")
        if ("não atendeu" in low or "não foi possível" in low or "ocupado" in low
                or "indisponível" in low or "not answered" in low or "unavailable" in low):
            return False, "call_failed: " + txt[:200].replace("\n", " ")
        if ("conectando" in low or "ligando" in low or "chamando" in low
                or "connecting" in low or "calling" in low or "ringing" in low):
            page.wait_for_timeout(1000)
            continue
        t = call_timer_seconds(txt)
        if t is None:
            # Timer unreadable: if the call has been up a while (End-call
            # visible) and the PANEL itself no longer shows ringing text,
            # the other end answered and the timer element is just not in
            # the button's ancestors — treat as connected so the pitch
            # plays. (Checking the whole page body was wrong: a stale
            # "Ligando" elsewhere blocked this fallback even after the
            # panel went quiet.)
            if (time.time() - start > 25 and end_call_button_visible(page)
                    and not re.search(r"conectando|ligando|chamando|connecting|calling|ringing", txt, re.I)):
                return True, "fallback: end-call visible 25s+, panel quiet, timer unreadable"
            page.wait_for_timeout(1000)
            continue
        if last_timer is None:
            last_timer = t
            stuck_since = time.time()
            page.wait_for_timeout(2000)
            continue
        if t > last_timer:
            return True, f"timer {last_timer}s -> {t}s"
        if time.time() - stuck_since > 15:
            return False, f"media_not_established: timer stuck at {t}s"
        page.wait_for_timeout(1000)
    return False, "timeout: call never truly connected"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phone")
    ap.add_argument("--duration", type=int, default=30, help="seconds to stay on call after connect")
    ap.add_argument("--pitch", default=str(PITCH))
    args = ap.parse_args()
    phone = re.sub(r"\D", "", args.phone)
    REC_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    rec_path = REC_DIR / f"{phone}_{ts}.wav"

    result = {"phone": phone, "ts": ts, "connected": False, "played_pitch": False,
              "connect_reason": "", "recording": str(rec_path), "events": []}

    def ev(name, detail=""):
        result["events"].append({"t": time.strftime("%H:%M:%S"), "event": name, "detail": detail})
        log(f"[{name}] {detail}")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE),
            headless=True,
            **_proxy_kw(),
            ignore_https_errors=True,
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
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(8000)
        if not is_logged_in(page):
            ev("error", "not logged in — scan qr.png first")
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 1
        ev("logged_in")

        # Pre-activate the mic stream on web.whatsapp.com BEFORE dialing:
        # if no mic stream is live, WhatsApp Web starts the call muted and
        # the unmute button has nothing to unmute to (every click method
        # leaves the label on "Ligar microfone"). A live stream should make
        # the call start with the mic already ON.
        preactivate_mic(page)

        # Open the chat via send link
        page.goto(f"https://web.whatsapp.com/send?phone={phone}", wait_until="domcontentloaded", timeout=120000)
        # Wait until the chat pane header shows (call buttons appear) — the
        # send link is slow through the proxy; 6s was not enough.
        try:
            page.get_by_test_id("conversation-header").get_by_role("button", name="Ligação de voz").wait_for(state="visible", timeout=25000)
        except Exception:
            page.wait_for_timeout(5000)
        ev("chat_opened", phone)

        # Start recording incoming audio (whole call)
        rec = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "pulse", "-i", "call_out.monitor",
             str(rec_path)],
            env={**os.environ, "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
                 "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"},
        )
        ev("recording_started", str(rec_path))

        btn = find_call_button(page)
        if btn is None:
            ev("error", "voice call button not found in chat header")
            rec.terminate()
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 1
        btn.click()
        ev("call_clicked")
        page.wait_for_timeout(2000)
        # WhatsApp's own mic dialog: click "Usar o microfone" if it appears
        click_if_present(page, "Usar o microfone", timeout=4000)

        # Wait for TRUE connection: the panel timer must ADVANCE (not just
        # appear). The old check matched chat timestamps and reported
        # 'connected' while the call was still ringing/connecting.
        connected, reason = wait_for_true_connection(page, timeout=60)
        result["connected"] = connected
        result["connect_reason"] = reason
        if not connected:
            ev("no_true_connection", reason)
            rec.terminate()
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 2

        ev("connected", reason)
        # The mic must be ON in WhatsApp Web's call panel, otherwise the
        # pitch plays into the virtual mic but nothing is transmitted
        # (Heidi sees "microfone silenciado" on her phone). If the mic
        # cannot be confirmed ON, do NOT play the pitch — it would be a
        # false success. Abort so the log says plainly the mic stayed muted.
        if not ensure_mic_unmuted(page):
            ev("mic_still_muted", "could not confirm mic ON after unmute attempts")
            result["connect_reason"] = reason + " | mic_still_muted"
            rec.terminate()
            RESULT.write_text(json.dumps(result, indent=2))
            ctx.close()
            return 3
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
