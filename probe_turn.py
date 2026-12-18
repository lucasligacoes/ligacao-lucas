#!/usr/bin/env python3
"""Minimal TURN client: CONNECT via the local proxy, TLS-wrap (TURNS), send a
TURN Allocate request, and report the response. A 401 with NONCE/REALM proves
the TURN server is reachable and working (it just needs credentials). A
timeout proves the path is broken."""
import hashlib
import hmac
import socket
import ssl
import struct
import os

PROXY = ("127.0.0.1", 8899)
MAGIC = 0x2112A442

def stun_msg(msg_type, attrs=b"", txn=None):
    if txn is None:
        txn = os.urandom(12)
    return struct.pack("!HHI", msg_type, len(attrs), MAGIC) + txn, txn

def attr(attr_type, value):
    # pad to 4 bytes
    pad = (4 - len(value) % 4) % 4
    return struct.pack("!HH", attr_type, len(value)) + value + b"\x00" * pad

def connect_tunnel(host, port, timeout=10):
    s = socket.create_connection(PROXY, timeout=timeout)
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = s.recv(4096)
        if not chunk:
            break
        resp += chunk
    if b"200" not in resp.split(b"\r\n")[0]:
        raise RuntimeError(f"CONNECT not 200: {resp.split(chr(13).encode())[0]}")
    return s

def turn_allocate(host, port, use_tls=True, timeout=12):
    """Send TURN Allocate (no auth). Return (status, detail)."""
    s = connect_tunnel(host, port, timeout=timeout)
    s.settimeout(timeout)
    if use_tls:
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        s = ctx.wrap_socket(s, server_hostname=host)
    # Allocate request: type 0x0003, REQUESTED-TRANSPORT (0x0019) = UDP (17)
    attrs = attr(0x0019, struct.pack("!BBBB", 17, 0, 0, 0))
    msg, txn = stun_msg(0x0003, attrs)
    # TURN over TCP uses RFC 4571 framing (2-byte length prefix)
    s.sendall(struct.pack("!H", len(msg)) + msg)
    # Read response (RFC 4571 framed)
    hdr = b""
    while len(hdr) < 2:
        chunk = s.recv(2 - len(hdr))
        if not chunk:
            return ("NO_RESPONSE", "connection closed before response")
        hdr += chunk
    (rlen,) = struct.unpack("!H", hdr)
    data = b""
    while len(data) < rlen:
        chunk = s.recv(rlen - len(data))
        if not chunk:
            break
        data += chunk
    s.close()
    if len(data) < 20:
        return ("SHORT_RESPONSE", f"len={len(data)}")
    mtype, mlen, magic = struct.unpack("!HHI", data[:8])
    if magic != MAGIC:
        return ("NOT_STUN", f"magic=0x{magic:08x}")
    # Parse ERROR-CODE attribute (0x0009)
    off = 20
    err = None
    nonce = realm = None
    while off + 4 <= len(data):
        atype, alen = struct.unpack("!HH", data[off:off+4])
        val = data[off+4:off+4+alen]
        if atype == 0x0009 and len(val) >= 4:
            err = (struct.unpack("!I", val[:4])[0] & 0xFFFF, val[4:].decode("latin1", "replace"))
        if atype == 0x0015:
            nonce = val.decode("latin1", "replace")
        if atype == 0x0014:
            realm = val.decode("latin1", "replace")
        off += 4 + alen + ((4 - alen % 4) % 4)
    if mtype == 0x0103:
        return ("ALLOCATE_SUCCESS", f"nonce={nonce} realm={realm}")
    if mtype == 0x0113:
        return ("ALLOCATE_ERROR", f"err={err} nonce={nonce} realm={realm}")
    return (f"TYPE_0x{mtype:04x}", f"err={err} len={len(data)}")

for host, port, tls in [
    ("turn.cloudflare.com", 443, True),
    ("turn.cloudflare.com", 5349, True),
    ("openrelay.metered.ca", 443, True),
    ("openrelay.metered.ca", 443, False),
]:
    try:
        status, detail = turn_allocate(host, port, use_tls=tls)
        print(f"{host}:{port} tls={tls} -> {status} | {detail}", flush=True)
    except Exception as e:
        print(f"{host}:{port} tls={tls} -> EXCEPTION {type(e).__name__}: {e}", flush=True)
print("turn probe done")
