#!/usr/bin/env python3
"""Diagnose + fix: Chromium in this Codespace sees no audio input device.

What we know (2026-12-18, mic_test.py in this Codespace):
  - PulseAudio is running, lucas_mic exists and is the default source.
  - Chromium's enumerateDevices() returns [] and getUserMedia fails with
    NotFoundError; `pactl list clients` never shows Chromium.
  - So the pitch played with paplay into mic_in never reaches WhatsApp Web:
    Heidi hears silence and sees "microfone silenciado".

Leading hypothesis: Chromium enumerates audio via ALSA, and this machine
has no ALSA -> PulseAudio bridge. Fix: install libasound2-plugins and
point ALSA's default device at PulseAudio (~/.asoundrc).

This script does NOT make any call and does NOT open any chat. It only
opens a local test page (file://) and measures the mic level.

Phases:
  0 - facts: PulseAudio socket, sources, ALSA devices, asoundrc, packages
  1 - BASELINE: Chromium exactly like wa_call.py (no fake flags):
      enumerateDevices, getUserMedia, RMS; check `pactl list clients`
      while Chromium is alive.
  2 - FIX: sudo apt install libasound2-plugins alsa-utils; write
      ~/.asoundrc with pulse as default; re-check `arecord -L`.
  3 - RETEST: same as phase 1, plus play a tone into mic_in with paplay
      and watch the RMS jump (that proves the virtual mic flows into
      Chromium, which is exactly what the Lucas pitch needs).

Run: ./venv/bin/python alsa_test.py
Result: alsa_test_result.json (and a short verdict printed at the end).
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
PAGE_HTML = """<!DOCTYPE html><html><body><script>
window.result = {devices: [], gum: null, rms: []};
(async () => {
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

ASOUNDRC = """# Route ALSA's default device through PulseAudio, so programs that
# enumerate audio via ALSA (like Chromium) see the PulseAudio devices.
pcm.!default { type pulse }
ctl.!default { type pulse }
pcm.pulse { type pulse }
ctl.pulse { type pulse }
"""


def run(cmd, env=None, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           env=env or ENV, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return -1, f"EXC {e}"


def phase0():
    facts = {}
    facts["PULSE_SERVER"] = ENV.get("PULSE_SERVER")
    rc, out = run("ls -la /tmp/pulse-runtime/pulse/native 2>&1")
    facts["pulse_socket"] = out.splitlines()[-1] if out else ""
    _, out = run("pactl info 2>&1 | head -5")
    facts["pactl_info"] = out
    _, out = run("pactl list short sources 2>&1")
    facts["sources"] = out
    _, out = run("aplay -l 2>&1; echo ---; arecord -L 2>&1")
    facts["alsa_devices"] = out
    facts["asoundrc_exists"] = os.path.exists(os.path.expanduser("~/.asoundrc"))
    if facts["asoundrc_exists"]:
        with open(os.path.expanduser("~/.asoundrc")) as f:
            facts["asoundrc"] = f.read()
    _, out = run("dpkg -l 2>/dev/null | grep -E 'libasound|alsa-utils' | awk '{print $2, $3}'")
    facts["alsa_packages"] = out
    return facts


def mic_probe(play_tone=False, profile="/tmp/alsa-test-profile", seconds=6):
    """Launch Chromium like wa_call.py and measure the mic. Returns dict."""
    from playwright.sync_api import sync_playwright

    with open("/tmp/empty.html", "w") as f:
        f.write(PAGE_HTML)
    tone = "/tmp/tone.wav"
    if play_tone and not os.path.exists(tone):
        run(f"ffmpeg -y -v error -f lavfi -i sine=frequency=880:duration=3 "
            f"-ac 2 -ar 44100 {tone}", timeout=30)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile,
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
        page.goto("file:///tmp/empty.html")
        page.wait_for_timeout(1500)
        _, clients = run("pactl list clients 2>&1")
        chromium_in_pulse = "chromium" in clients.lower() or "chrome" in clients.lower()
        tone_proc = None
        for i in range(seconds):
            if play_tone and i == 2:
                tone_proc = subprocess.Popen(
                    ["paplay", "--device=mic_in", tone], env=ENV,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            page.evaluate("window.__tick && window.__tick()")
            page.wait_for_timeout(1000)
        if tone_proc is not None:
            try:
                tone_proc.wait(timeout=5)
            except Exception:
                tone_proc.kill()
        res = page.evaluate("window.result")
        ctx.close()
    res["chromium_in_pulse_clients"] = chromium_in_pulse
    res["pulse_clients"] = clients
    return res


def phase2_fix():
    steps = {}
    rc, out = run("sudo apt-get update -qq && sudo apt-get install -y -qq "
                  "libasound2-plugins alsa-utils 2>&1 | tail -3", timeout=300)
    steps["apt_rc"] = rc
    steps["apt_out"] = out
    with open(os.path.expanduser("~/.asoundrc"), "w") as f:
        f.write(ASOUNDRC)
    steps["asoundrc_written"] = True
    _, out = run("arecord -L 2>&1")
    steps["arecord_L_after"] = out
    return steps


def main():
    result = {"ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    print("== phase 0: facts ==")
    result["facts"] = phase0()
    print(json.dumps(result["facts"], indent=2, ensure_ascii=False))

    print("== phase 1: BASELINE (before fix) ==")
    result["baseline"] = mic_probe(play_tone=False, seconds=5)
    print(json.dumps(result["baseline"], indent=2, ensure_ascii=False))

    print("== phase 2: FIX (libasound2-plugins + ~/.asoundrc) ==")
    result["fix"] = phase2_fix()
    print(json.dumps(result["fix"], indent=2, ensure_ascii=False))

    print("== phase 3: RETEST (after fix, tone into mic_in) ==")
    result["retest"] = mic_probe(play_tone=True, profile="/tmp/alsa-test-profile2",
                                 seconds=8)
    print(json.dumps(result["retest"], indent=2, ensure_ascii=False))

    rms = result["retest"].get("rms", [])
    baseline_rms = result["baseline"].get("rms", [])
    hears_tone = len(rms) >= 6 and max(rms[2:6]) > 0.005
    has_device = any(d.get("kind") == "audioinput"
                     for d in result["retest"].get("devices", [])
                     if isinstance(d, dict))
    verdict = ("FIXED: Chromium sees a mic and hears the tone through mic_in"
               if (has_device and hears_tone) else
               "NOT FIXED: " + ("no audioinput device" if not has_device
                                 else "device present but tone not heard"))
    result["verdict"] = verdict
    print("== VERDICT:", verdict, "==")
    with open(os.path.join(BASE, "alsa_test_result.json"), "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return 0 if (has_device and hears_tone) else 1


if __name__ == "__main__":
    sys.exit(main())
