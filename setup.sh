#!/usr/bin/env bash
# One-time setup for the Lucas calling program in a GitHub Codespace.
# Run once in the repo root:  bash setup.sh
# Installs Python, PulseAudio + virtual audio, ffmpeg, libzbar0,
# Playwright + Chromium and the Python deps; patches the code for direct
# internet (no proxy); then runs the network check (UDP/STUN).
set -euo pipefail
cd "$(dirname "$0")"

echo "== apt packages =="
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv python3-pip pulseaudio pulseaudio-utils ffmpeg libzbar0 libasound2-plugins alsa-utils > /tmp/apt.log 2>&1 || { echo "apt failed - see /tmp/apt.log"; exit 1; }

# ALSA -> PulseAudio bridge: Chromium enumerates audio via ALSA, and without
# this it sees NO input device at all (enumerateDevices [] -> WhatsApp Web
# shows "microfone silenciado" and the pitch never transmits). See
# MIC-DIAGNOSIS.md. The bridge makes ALSA's default device the PulseAudio
# default source (lucas_mic), so Chromium hears the virtual mic.
cat > ~/.asoundrc <<'EOF'
pcm.!default { type pulse }
ctl.!default { type pulse }
pcm.pulse { type pulse }
ctl.pulse { type pulse }
EOF
echo "== ALSA bridge written to ~/.asoundrc =="

echo "== Python venv + deps =="
python3 -m venv venv
./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q playwright pyzbar pillow

echo "== Playwright Chromium (browser + system deps) =="
./venv/bin/python -m playwright install chromium
sudo "$(pwd)/venv/bin/python" -m playwright install-deps chromium

echo "== patch for direct internet (no proxy) =="
python3 patch_codespaces.py

echo "== audio (PulseAudio + virtual devices) =="
bash start_audio.sh

echo "== audio.env =="
cat > audio.env <<'EOF'
export XDG_RUNTIME_DIR=/tmp/pulse-runtime
export PULSE_SERVER=unix:/tmp/pulse-runtime/pulse/native
EOF

echo "== network check (UDP/STUN) =="
set +e
./venv/bin/python netcheck.py
NET_RC=$?
set -e
if [ "$NET_RC" -eq 0 ]; then
  echo "NETCHECK: PASS - UDP + STUN work. Next: run webrtc_test.py (ICE candidates in Chromium), then wa_login.py for the QR."
else
  echo "NETCHECK: FAIL - UDP/STUN did NOT work here. Do NOT call anyone yet; the media will not establish on this network."
fi
echo "Setup finished."
