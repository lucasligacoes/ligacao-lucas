#!/usr/bin/env python3
"""Network gate for the Lucas calling program.
Proves, BEFORE any call, that this machine can do WebRTC media:
  1. A UDP socket can be created and a STUN binding request to a public
     STUN server gets a reply (proves outbound UDP + STUN work, so a
     reflexive ICE candidate exists).
  2. (Second gate, run separately) webrtc_test.py gathers ICE candidates
     inside Chromium and must show srflx/relay.
Exit 0 = UDP + STUN work. Exit 1 = media will NOT establish here.
Usage: ./venv/bin/python netcheck.py
"""
import random
import socket
import struct
import sys

STUN_SERVER = ("stun.l.google.com", 19302)
MAGIC = 0x2112A442


def stun_binding_request():
    tid = random.randbytes(12)
    # type 0x0001 (Binding Request), length 0, magic cookie, transaction id
    return struct.pack("!HHI12s", 0x0001, 0, MAGIC, tid), tid


def parse_xor_mapped(data, tid):
    # response: type 0x0101, length, magic, tid, then attributes
    if len(data) < 20:
        return None
    mtype, mlen, magic, rtid = struct.unpack("!HHI12s", data[:20])
    if mtype != 0x0101 or magic != MAGIC or rtid != tid:
        return None
    off = 20
    while off + 4 <= len(data):
        atype, alen = struct.unpack("!HH", data[off:off + 4])
        val = data[off + 4:off + 4 + alen]
        if atype == 0x0020 and len(val) >= 8:  # XOR-MAPPED-ADDRESS
            family = val[1]
            if family == 0x01:  # IPv4
                port = struct.unpack("!H", val[2:4])[0] ^ (MAGIC >> 16)
                ip = bytes(b ^ ((MAGIC >> (24 - 8 * i)) & 0xFF)
                           for i, b in enumerate(val[4:8]))
                return f"{ip[0]}.{ip[1]}.{ip[2]}.{ip[3]}:{port}"
        off += 4 + ((alen + 3) // 4) * 4
    return None


def main():
    req, tid = stun_binding_request()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError as e:
        print(f"FAIL: cannot create a UDP socket: {e}")
        return 1
    s.settimeout(5)
    try:
        s.sendto(req, STUN_SERVER)
        data, _ = s.recvfrom(2048)
    except OSError as e:
        print(f"FAIL: no STUN reply from {STUN_SERVER[0]}:{STUN_SERVER[1]} ({e})")
        print("Outbound UDP (or STUN) is blocked here - WebRTC media will not establish.")
        return 1
    finally:
        s.close()
    mapped = parse_xor_mapped(data, tid)
    if mapped:
        print(f"PASS: STUN reply received; reflexive address = {mapped}")
        print("Outbound UDP + STUN work. Next: run webrtc_test.py to confirm ICE candidates in Chromium.")
        return 0
    print("FAIL: STUN reply arrived but had no usable XOR-MAPPED-ADDRESS.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
