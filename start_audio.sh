#!/usr/bin/env bash
# Start PulseAudio + the Lucas virtual audio devices.
# Run at the start of each Codespace session (also run by setup.sh and by
# the devcontainer postStartCommand). Idempotent: stops any existing
# PulseAudio first, then recreates the devices.
set -euo pipefail
export XDG_RUNTIME_DIR=/tmp/pulse-runtime
export PULSE_SERVER=unix:/tmp/pulse-runtime/pulse/native
mkdir -p /tmp/pulse-runtime
pulseaudio -k 2>/dev/null || true
sleep 1
pulseaudio -D --exit-idle-time=-1
sleep 1
pactl load-module module-null-sink sink_name=mic_in sink_properties=device.description=MicIn 2>/dev/null || true
pactl load-module module-null-sink sink_name=call_out sink_properties=device.description=CallOut 2>/dev/null || true
pactl load-module module-remap-source master=mic_in.monitor source_name=lucas_mic 2>/dev/null || true
pactl set-default-source lucas_mic
pactl set-default-sink call_out
echo "Audio ready: lucas_mic (virtual mic) + call_out (call output)."
pactl list short sources | grep -E "lucas_mic|monitor" || true
