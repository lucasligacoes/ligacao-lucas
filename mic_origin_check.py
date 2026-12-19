#!/usr/bin/env python3
"""No-call check: can Chromium see + hear the mic ON web.whatsapp.com
itself, with wa_call.py's exact launch and the REAL persistent profile?

Background (2026-12-19 ~00:30 -03): the ALSA->PulseAudio bridge test
(alsa_test.py) proved Chromium hears a tone on a local file:// page with a
FRESH profile. But every real test call since then still starts muted and
the unmute click never takes (button stays "ligar microfone"). The open
question is whether the WhatsApp origin, in the real ./profile, can use
the mic at all — e.g. a stored per-origin microphone BLOCK for
web.whatsapp.com would explain everything: the toggle cannot turn on
because the site has no mic permission, no matter how the button is
clicked.

This script makes NO call and opens NO chat. It only loads
https://web.whatsapp.com and measures the mic there, plus it reads the
profile's stored permission exceptions for the WhatsApp origin.

Run in the Codespace: ./venv/bin/python mic_origin_check.py
Result: mic_origin_check_result.json + a VERDICT line.
"""
import json
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
ENV = {**os.environ,
       "PULSE_SERVER": "unix:/tmp/pulse-runtime/pulse/native",
       "XDG_RUNTIME_DIR": "/tmp/pulse-runtime"}
PROFILE = os.path.join(BASE, "profile")

PAGE_HTML = """<!DOCTYPE html><html><body><script>
window.result = {perm: null, devices: [], gum: null, rms: []};
(async () => {
  try {
    const p = await navigator.permissions.query({name: 'microphone'});
    window.result.perm = p.state;
  } catch (e) { window.result.perm = 'ERR ' + e; }
  try {
    const devs = await navigator.mediaDevices.enumerateDevices();
    window.result.devices = devs.map(d => ({kind: d.kind, label: d.label}));
  } catch (e) { window.result.devices = ['ERR ' + e]; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: true});
    window.result.gum = 'OK tracks=' + stream.getAudioTracks().length;
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const an = ctx.createAnalyser();
    an.fftSize = 2048;
    src.connect(an);
    const buf = new Float32Array(an.fftSize);
    window.__tick = () => {
      an.getFloatTimeDomainData(buf);
      let s = 0;
      for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i];
      window.result.rms.push(Math.sqrt(s / buf.length));
    };
  } catch (e) { window.result.gum = 'ERR ' + e.name + ' ' + e.message; }
})();
</script></body></html>"""


def run(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           env=ENV, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return -1, f"EXC {e}"


def profile_mic_exceptions():
    """Stored per-origin mic permissions in the real Chromium profile."""
    out = {}
    prefs_path = os.path.join(PROFILE, "Default", "Preferences")
    # launch_persistent_context stores the default profile under ./profile/Default
    if not os.path.exists(prefs_path):
        prefs_path = os.path.join(PROFILE, "Preferences")
    out["prefs_path"] = prefs_path
    out["prefs_exists"] = os.path.exists(prefs_path)
    if not out["prefs_exists"]:
        return out
    try:
        with open(prefs_path) as f:
            prefs = json.load(f)
        cs = prefs.get("profile", {}).get("content_settings", {})
        exc = cs.get("exceptions", {})
        out["media_stream_mic"] = exc.get("media_stream_mic", {})
        out["media_stream_camera"] = exc.get("media_stream_camera", {})
        # Any exception mentioning whatsapp
        whats = {}
        for section, entries in exc.items():
            for origin, val in (entries or {}).items():
                if "whatsapp" in origin:
                    whats.setdefault(section, {})[origin] = val
        out["whatsapp_exceptions"] = whats
        out["default_content_setting_mic"] = (
            cs.get("default_content_setting_values", {}).get("media_stream_mic"))
    except Exception as e:
        out["error"] = str(e)
    return out


def main():
    result = {"ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    print("== profile mic exceptions ==")
    result["profile_exceptions"] = profile_mic_exceptions()
    print(json.dumps(result["profile_exceptions"], indent=2, ensure_ascii=False))

    print("== audio facts ==")
    _, out = run("bash start_audio.sh 2>&1")
    result["audio_ready"] = out
    _, out = run("pactl list short sources 2>&1")
    result["sources"] = out
    print(result["audio_ready"])
    print(result["sources"])

    from playwright.sync_api import sync_playwright

    with open("/tmp/empty.html", "w") as f:
        f.write(PAGE_HTML)
    tone = "/tmp/tone.wav"
    if not os.path.exists(tone):
        run("ffmpeg -y -v error -f lavfi -i sine=frequency=880:duration=3 "
            "-ac 2 -ar 44100 " + tone, timeout=30)

    print("== WhatsApp origin mic probe (same launch + profile as wa_call.py) ==")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE,
            headless=True,
            ignore_https_errors=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--use-fake-ui-for-media-stream",
                  "--autoplay-policy=no-user-gesture-required"],
            env=ENV,
            viewport={"width": 1280, "height": 800},
            locale="pt-BR",
            user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"),
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com")
        page.wait_for_timeout(8000)
        # Probe inside the WhatsApp origin itself.
        page.goto("https://web.whatsapp.com")
        page.wait_for_timeout(3000)
        # Inject the probe by navigating a blank tab is not same-origin;
        # instead evaluate the same JS directly on the WhatsApp page.
        probe = page.evaluate("""async () => {
          const r = {perm: null, devices: [], gum: null};
          try { r.perm = (await navigator.permissions.query({name:'microphone'})).state; }
          catch (e) { r.perm = 'ERR ' + e; }
          try {
            const devs = await navigator.mediaDevices.enumerateDevices();
            r.devices = devs.map(d => ({kind: d.kind, label: d.label}));
          } catch (e) { r.devices = ['ERR ' + e]; }
          try {
            const stream = await navigator.mediaDevices.getUserMedia({audio: true});
            r.gum = 'OK tracks=' + stream.getAudioTracks().length;
            const ctx2 = new (window.AudioContext || window.webkitAudioContext)();
            const src = ctx2.createMediaStreamSource(stream);
            const an = ctx2.createAnalyser();
            an.fftSize = 2048;
            src.connect(an);
            const buf = new Float32Array(an.fftSize);
            window.__tick = () => {
              an.getFloatTimeDomainData(buf);
              let s = 0;
              for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i];
              window.__rms = Math.sqrt(s / buf.length);
            };
            window.__tick();
            r.rms0 = window.__rms;
          } catch (e) { r.gum = 'ERR ' + e.name + ' ' + e.message; }
          return r;
        }""")
        result["whatsapp_origin"] = probe
        print(json.dumps(probe, indent=2, ensure_ascii=False))
        # Play a tone into mic_in and measure again on the same page.
        tone_proc = subprocess.Popen(
            ["paplay", "--device=mic_in", tone], env=ENV,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page.wait_for_timeout(1200)
        rms_tone = page.evaluate("() => { window.__tick && window.__tick(); return window.__rms; }")
        try:
            tone_proc.wait(timeout=5)
        except Exception:
            tone_proc.kill()
        page.wait_for_timeout(800)
        rms_after = page.evaluate("() => { window.__tick && window.__tick(); return window.__rms; }")
        result["rms_during_tone"] = rms_tone
        result["rms_after_tone"] = rms_after
        print("rms during tone:", rms_tone, "| rms after:", rms_after)
        _, clients = run("pactl list clients 2>&1")
        result["chromium_in_pulse"] = ("chromium" in clients.lower()
                                       or "chrome" in clients.lower())
        result["pulse_clients"] = clients
        print("chromium in pulse clients:", result["chromium_in_pulse"])
        ctx.close()

    perm = (result.get("whatsapp_origin") or {}).get("perm")
    devs = (result.get("whatsapp_origin") or {}).get("devices") or []
    gum = (result.get("whatsapp_origin") or {}).get("gum")
    has_input = any(isinstance(d, dict) and d.get("kind") == "audioinput"
                    for d in devs)
    rms_tone = result.get("rms_during_tone") or 0
    hears = isinstance(rms_tone, (int, float)) and rms_tone > 0.005
    if perm == "denied":
        verdict = ("BLOCKED: microphone permission is DENIED for web.whatsapp.com "
                   "in this profile — the call can never unmute. Clear the stored "
                   "permission (or grant microphone in wa_call.py) and retest.")
    elif not has_input:
        verdict = ("NOT FIXED on WhatsApp origin: no audioinput device on "
                   "web.whatsapp.com (perm=%s, gum=%s) — the ALSA bridge works on "
                   "a test page but not here." % (perm, gum))
    elif not hears:
        verdict = ("DEVICE SEEN BUT SILENT on WhatsApp origin: mic listed, "
                   "perm=%s, gum=%s, but tone not heard (rms=%s) — audio does "
                   "not flow into the WhatsApp page." % (perm, gum, rms_tone))
    else:
        verdict = ("OK on WhatsApp origin: perm=%s, mic listed, gum=%s, tone "
                   "heard (rms=%s) — the mic works here, so the unmute click "
                   "itself is the remaining problem." % (perm, gum, rms_tone))
    result["verdict"] = verdict
    print("== VERDICT:", verdict, "==")
    with open(os.path.join(BASE, "mic_origin_check_result.json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
