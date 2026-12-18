#!/usr/bin/env python3
"""Probe the egress proxy: for each host, CONNECT via the local proxy, then
try a TLS handshake and report the cert issuer. Also test whether a CONNECT
tunnel to openrelay:443 carries ANY data (raw STUN binding request over TCP)."""
import socket
import ssl
import struct
import os

PROXY = ("127.0.0.1", 8899)
HOSTS = [
    "web.whatsapp.com",
    "www.google.com",
    "openrelay.metered.ca",
    "stun.l.google.com",
    "stun.cloudflare.com",
    "graph.facebook.com",
    "static.xx.fbcdn.net",
    "turn.cloudflare.com",
]

def connect_tunnel(host, port=443, timeout=10):
    s = socket.create_connection(PROXY, timeout=timeout)
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = s.recv(4096)
        if not chunk:
            break
        resp += chunk
    return s, resp.split(b"\r\n")[0].decode("latin1", "replace")

for host in HOSTS:
    try:
        s, status = connect_tunnel(host)
        print(f"{host}: CONNECT -> {status}", flush=True)
        if "200" not in status:
            s.close()
            continue
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        s.settimeout(8)
        try:
            tls = ctx.wrap_socket(s, server_hostname=host)
            cert = tls.getpeercert()
            iss = dict(x[0] for x in cert["issuer"])
            print(f"  TLS OK, issuer={iss.get('commonName') or iss.get('organizationName')}", flush=True)
            tls.close()
        except Exception as e:
            print(f"  TLS FAILED: {type(e).__name__}: {e}", flush=True)
            try:
                s.close()
            except Exception:
                pass
    except Exception as e:
        print(f"{host}: CONNECT FAILED: {type(e).__name__}: {e}", flush=True)

# Raw data test: STUN Binding Request (RFC 4571 TCP framing) to openrelay:443
print("\n== raw STUN binding request over TCP to openrelay.metered.ca:443 ==", flush=True)
try:
    s, status = connect_tunnel("openrelay.metered.ca", 443, timeout=10)
    print("CONNECT ->", status, flush=True)
    req = struct.pack("!HHI", 0x0001, 0, 0x2112A442) + os.urandom(12)
    framed = struct.pack("!H", len(req)) + req  # RFC 4571 2-byte length prefix
    s.settimeout(10)
    s.sendall(framed)
    try:
        data = s.recv(4096)
        print("GOT RESPONSE, len", len(data), "first bytes:", data[:20].hex(), flush=True)
    except socket.timeout:
        print("NO RESPONSE in 10s — tunnel carries no data (black hole)", flush=True)
    s.close()
except Exception as e:
    print("raw test failed:", type(e).__name__, e, flush=True)
print("probe done")
