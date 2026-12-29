#!/usr/bin/env python3
"""Lensku Browser local full-stack detection lab (JS surface + TLS JA3/JA4).

Endpoints:
  - `/`           Serves tools/detection-lab.html
  - `/tls`        Returns TLS ClientHello fingerprint JSON (JA3/JA4 via MSG_PEEK)
  - `/stats`      Aggregated request & report metrics
  - `/dashboard`  Live local metrics dashboard

Usage:
  python3 tools/lab-server.py
  python3 tools/lab-server.py --host 127.0.0.1 --port 8443
  Open https://127.0.0.1:8443 in Lensku Browser (self-signed local cert).
  Custom cert/key: pass --cert / --key or set LENSKU_LAB_CERT / LENSKU_LAB_KEY.
"""
import argparse
import collections
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8443"))
BASE = os.path.dirname(os.path.abspath(__file__))
LAB_HTML = os.path.join(BASE, "detection-lab.html")
CERT = os.environ.get("LENSKU_LAB_CERT", os.path.join(BASE, "_lab_cert.crt"))
KEY = os.environ.get("LENSKU_LAB_KEY", os.path.join(BASE, "_lab_key.key"))

GREASE = {
    0x0A0A, 0x1A1A, 0x2A2A, 0x3A3A, 0x4A4A, 0x5A5A, 0x6A6A, 0x7A7A,
    0x8A8A, 0x9A9A, 0xAAAA, 0xBABA, 0xCACA, 0xDADA, 0xEAEA, 0xFAFA,
}


def u16(b, i):
    return (b[i] << 8) | b[i + 1]


def parse_client_hello(data):
    if len(data) < 6 or data[0] != 0x16:
        raise ValueError("Not a TLS handshake record")
    p = 5
    if data[p] != 0x01:
        raise ValueError("Not a TLS ClientHello")
    p = 9
    version = u16(data, p)
    p += 2
    p += 32  # random
    p += 1 + data[p]  # session_id
    cs_len = u16(data, p)
    p += 2
    ciphers = [c for c in (u16(data, p + i) for i in range(0, cs_len, 2)) if c not in GREASE]
    p += cs_len
    p += 1 + data[p]  # compression
    exts, curves, points, alpn, sni, has_grease = [], [], [], [], None, False
    sig_algs, sup_versions = [], []
    if p + 2 <= len(data):
        ext_end = p + 2 + u16(data, p)
        p += 2
        while p + 4 <= min(ext_end, len(data)):
            etype = u16(data, p)
            elen = u16(data, p + 2)
            p += 4
            ed = data[p:p + elen]
            p += elen
            if etype in GREASE:
                has_grease = True
                continue
            exts.append(etype)
            if etype == 10 and len(ed) >= 2:
                glen = u16(ed, 0)
                for i in range(2, min(2 + glen, len(ed)) - 1, 2):
                    g = u16(ed, i)
                    if g not in GREASE:
                        curves.append(g)
            elif etype == 11 and len(ed) >= 1:
                points = list(ed[1:1 + ed[0]])
            elif etype == 0 and len(ed) >= 5:
                try:
                    sni = ed[5:5 + u16(ed, 3)].decode("ascii", "ignore")
                except Exception:
                    pass
            elif etype == 16 and len(ed) >= 2:
                i = 2
                while i < len(ed):
                    ln = ed[i]
                    alpn.append(ed[i + 1:i + 1 + ln].decode("ascii", "ignore"))
                    i += 1 + ln
            elif etype == 13 and len(ed) >= 2:
                slen = u16(ed, 0)
                for i in range(2, min(2 + slen, len(ed)) - 1, 2):
                    sig_algs.append(u16(ed, i))
            elif etype == 43 and len(ed) >= 1:
                vlen = ed[0]
                for i in range(1, min(1 + vlen, len(ed)) - 1, 2):
                    v = u16(ed, i)
                    if v not in GREASE:
                        sup_versions.append(v)
    ja3 = "%d,%s,%s,%s,%s" % (
        version,
        "-".join(map(str, ciphers)),
        "-".join(map(str, exts)),
        "-".join(map(str, curves)),
        "-".join(map(str, points)),
    )
    ver_map = {0x0304: "13", 0x0303: "12", 0x0302: "11", 0x0301: "10"}
    j_ver = ver_map.get(max(sup_versions) if sup_versions else version, "00")
    j_alpn = (alpn[0][0] + alpn[0][-1]) if (alpn and alpn[0]) else "00"
    ja4_a = "t%s%s%02d%02d%s" % (j_ver, "d" if sni else "i", min(len(ciphers), 99), min(len(exts), 99), j_alpn)
    ja4_b = hashlib.sha256(",".join(sorted("%04x" % c for c in ciphers)).encode()).hexdigest()[:12]
    _ex = sorted("%04x" % e for e in exts if e not in (0, 16))
    _sa = ",".join("%04x" % s for s in sig_algs)
    ja4_c = hashlib.sha256((",".join(_ex) + "_" + _sa).encode()).hexdigest()[:12]
    _cs_sorted = ",".join(sorted("%04x" % c for c in ciphers))
    _ex_sorted = ",".join(sorted("%04x" % e for e in exts if e not in (0, 16)))
    ja4_r = "%s_%s_%s_%s" % (ja4_a, _cs_sorted, _ex_sorted, _sa)
    ja4_ro = "%s_%s_%s_%s" % (ja4_a, ",".join("%04x" % c for c in ciphers), ",".join("%04x" % e for e in exts), _sa)
    like = has_grease and "h2" in alpn and len(ciphers) >= 13 and len(exts) >= 10
    return {
        "ja3": ja3,
        "ja3_hash": hashlib.md5(ja3.encode()).hexdigest(),
        "ja4": "%s_%s_%s" % (ja4_a, ja4_b, ja4_c),
        "ja4_r": ja4_r,
        "ja4_ro": ja4_ro,
        "ciphers": ["%04x" % c for c in ciphers],
        "exts": ["%04x" % e for e in exts],
        "curves": ["%04x" % g for g in curves],
        "sig_algs": ["%04x" % s for s in sig_algs],
        "sup_versions": ["%04x" % v for v in sup_versions],
        "n_ciphers": len(ciphers),
        "n_exts": len(exts),
        "alpn": alpn,
        "sni": sni,
        "has_grease": has_grease,
        "like": bool(like),
        "verdict": (
            "Matches mainstream Chromium/Chrome TLS shape (GREASE + ALPN h2)"
            if like
            else "Non-browser TLS shape (missing GREASE/ALPN h2 or too few ciphers)"
        ),
    }


def _find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    if sys.platform == "win32":
        for p in (
            r"C:\Program Files\Git\usr\bin\openssl.exe",
            r"C:\Program Files\Git\mingw64\bin\openssl.exe",
            r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe",
            r"C:\Program Files (x86)\OpenSSL-Win32\bin\openssl.exe",
        ):
            if os.path.isfile(p):
                return p
    return None


def ensure_cert():
    if os.path.exists(CERT) and os.path.exists(KEY):
        return
    openssl = _find_openssl()
    if not openssl:
        sys.exit(
            "Cannot auto-generate local TLS certificate: `openssl` was not found in PATH.\n"
            "Options:\n"
            "  1. Run JS fingerprint lab without TLS JA3/JA4: python3 tools/lab-server.py --http\n"
            "  2. Install OpenSSL (or Git for Windows) and ensure `openssl` is in PATH\n"
            "  3. Provide an existing cert/key via --cert and --key"
        )
    print(f">>> Generating local self-signed TLS certificate via {openssl} ...")
    subprocess.run(
        [
            openssl, "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", KEY, "-out", CERT,
            "-days", "3650", "-nodes", "-subj", "/CN=lensku-lab.local",
        ],
        check=True,
        capture_output=True,
    )


def http_reply(sock, status, body, ctype, cors=False):
    hdr = "HTTP/1.1 %s\r\nContent-Type: %s\r\nConnection: close\r\n" % (status, ctype)
    if cors:
        hdr += "Access-Control-Allow-Origin: *\r\n"
    hdr += "Content-Length: %d\r\n\r\n" % len(body)
    sock.sendall(hdr.encode() + body)


LOCK = threading.Lock()
STATS = {
    "reqs": collections.deque(maxlen=20000),
    "reports": collections.deque(maxlen=20000),
    "total_reqs": 0,
    "total_reports": 0,
    "started": time.time(),
}


def record_req(ip, ua, tls):
    with LOCK:
        STATS["total_reqs"] += 1
        STATS["reqs"].append({
            "t": time.time(), "ip": ip, "ua": ua or "",
            "ja4": tls.get("ja4", ""), "ja3": tls.get("ja3_hash", ""), "like": tls.get("like"),
        })


def record_report(rep):
    with LOCK:
        STATS["total_reports"] += 1
        STATS["reports"].append({
            "t": time.time(), "fails": rep.get("fails"), "warns": rep.get("warns"),
            "checks": rep.get("checks"), "ja4": rep.get("ja4", ""),
        })


def parse_req(raw):
    head, _, body = raw.partition("\r\n\r\n")
    lines = head.split("\r\n")
    method, path = (lines[0].split(" ") + ["", ""])[:2]
    headers = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return method, path, headers, body


def compute_stats():
    now = time.time()
    with LOCK:
        reqs = list(STATS["reqs"])
        reports = list(STATS["reports"])
        tot_r, tot_rep, started = STATS["total_reqs"], STATS["total_reports"], STATS["started"]
    r60 = [r for r in reqs if now - r["t"] < 60]
    r10 = [r for r in reqs if now - r["t"] < 10]
    ja4s = collections.Counter(r["ja4"] for r in reqs if r["ja4"])
    uas = collections.Counter((r["ua"][:70] or "(empty)") for r in reqs)
    ips = collections.Counter(r["ip"] for r in reqs)
    passed = sum(1 for r in reports if r["fails"] == 0)
    return {
        "uptime_s": round(now - started, 1),
        "total_reqs": tot_r,
        "total_reports": tot_rep,
        "rps_1min": round(len(r60) / 60, 2),
        "rps_10s": round(len(r10) / 10, 2),
        "unique_ja4": len(ja4s),
        "unique_ua": len(uas),
        "unique_ip": len(ips),
        "top_ja4": ja4s.most_common(5),
        "top_ua": uas.most_common(4),
        "top_ip": ips.most_common(5),
        "reports_passed": passed,
        "reports_failed": len(reports) - passed,
        "pass_rate": round(passed / len(reports) * 100, 1) if reports else None,
    }


DASHBOARD = """<!DOCTYPE html><html><head><meta charset=utf-8><title>Lensku Browser Lab Dashboard</title>
<style>body{font-family:monospace;background:#0d0d0d;color:#ddd;padding:24px}
h1{color:#6cf}.grid{display:flex;flex-wrap:wrap;gap:14px;margin:14px 0}
.card{background:#1a1a1a;padding:14px 18px;border-radius:6px;min-width:150px}
.big{font-size:30px;color:#6f6}.lbl{color:#999;font-size:12px}
table{border-collapse:collapse;margin:6px 0}td{padding:2px 14px 2px 0;border-bottom:1px solid #222}
.mut{color:#777}</style></head><body>
<h1>Lensku Browser Lab — Live Traffic &amp; Fingerprint Metrics</h1>
<div id=app class=mut>Loading...</div>
<script>
async function tick(){
  const s=await (await fetch('/stats')).json();
  const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const c=(v,l)=>`<div class=card><div class=big>${esc(v)}</div><div class=lbl>${esc(l)}</div></div>`;
  const tbl=(rows)=>'<table>'+rows.map(([k,v])=>`<tr><td>${esc(v)}</td><td class=mut>${esc(k)}</td></tr>`).join('')+'</table>';
  document.getElementById('app').className='';
  document.getElementById('app').innerHTML=
    '<div class=grid>'+
      c(s.total_reqs,'Total Requests')+c(s.rps_10s,'req/s (10s)')+c(s.rps_1min,'req/s (1min)')+
      c(s.unique_ja4,'Unique JA4')+c(s.unique_ip,'Unique IPs')+
      c((s.pass_rate==null?'—':s.pass_rate+'%'),'Pass Rate')+
    '</div>'+
    '<h3>Top JA4</h3>'+tbl(s.top_ja4)+
    '<h3>Top User-Agent</h3>'+tbl(s.top_ua)+
    '<h3>Top Source IP</h3>'+tbl(s.top_ip)+
    `<p class=mut>Reports: pass ${s.reports_passed} / fail ${s.reports_failed} · uptime ${s.uptime_s}s</p>`;
}
tick(); setInterval(tick, 1500);
</script></body></html>"""


def _peek_client_hello(conn, want_max=17000):
    buf = b""
    for _ in range(80):
        buf = conn.recv(want_max, socket.MSG_PEEK)
        if len(buf) < 5:
            time.sleep(0.01)
            continue
        need = 5 + ((buf[3] << 8) | buf[4])
        if len(buf) >= need or len(buf) >= want_max:
            break
        time.sleep(0.01)
    return buf


def handle(conn, addr, ctx):
    conn.settimeout(15)
    try:
        if ctx is not None:
            raw = _peek_client_hello(conn)
            try:
                tls = parse_client_hello(raw)
            except Exception as e:
                tls = {"error": str(e)}
            s = ctx.wrap_socket(conn, server_side=True)
        else:
            tls = {"error": "HTTP mode (--http): TLS ClientHello JA3/JA4 inspection requires HTTPS"}
            s = conn
        req = s.recv(16384).decode("latin1", "ignore")
        method, path, headers, body = parse_req(req)
        if path.startswith("/tls"):
            http_reply(s, "200 OK", json.dumps(tls, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8", cors=True)
        elif path.startswith("/report") and method == "POST":
            try:
                record_report(json.loads(body or "{}"))
            except Exception:
                pass
            http_reply(s, "200 OK", b"ok", "text/plain")
        elif path.startswith("/stats"):
            http_reply(s, "200 OK", json.dumps(compute_stats(), ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
        elif path.startswith("/dashboard"):
            http_reply(s, "200 OK", DASHBOARD.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/" or path.startswith("/index") or path.startswith("/detection"):
            if "error" not in tls:
                record_req(addr[0], headers.get("user-agent"), tls)
                print(f"  {addr[0]} -> JA4 {tls['ja4']} | JA3 {tls['ja3_hash']}")
            else:
                record_req(addr[0], headers.get("user-agent"), {})
            with open(LAB_HTML, "rb") as f:
                html = f.read()
            http_reply(s, "200 OK", html, "text/html; charset=utf-8")
        else:
            http_reply(s, "404 Not Found", b"not found", "text/plain")
        s.close()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


def main():
    global HOST, PORT, CERT, KEY
    ap = argparse.ArgumentParser(description="Lensku Browser local HTTPS + TLS JA3/JA4 detection lab")
    ap.add_argument("--host", default=HOST, help=f"Bind address (default: {HOST}, env HOST)")
    ap.add_argument("--port", type=int, default=PORT, help=f"Bind port (default: {PORT}, env PORT)")
    ap.add_argument("--cert", default=CERT, help="TLS certificate path (env LENSKU_LAB_CERT)")
    ap.add_argument("--key", default=KEY, help="TLS private key path (env LENSKU_LAB_KEY)")
    ap.add_argument("--http", action="store_true",
                    help="Run plain HTTP mode without OpenSSL (JS checks work; TLS JA3/JA4 disabled)")
    args = ap.parse_args()
    HOST, PORT, CERT, KEY = args.host, args.port, args.cert, args.key

    if args.http:
        ctx = None
        scheme = "http"
    else:
        ensure_cert()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(CERT, KEY)
        scheme = "https"
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(32)
    shown = "127.0.0.1" if HOST in ("0.0.0.0", "") else HOST
    print(f">>> Lensku Browser Lab: {scheme}://{shown}:{PORT}/")
    print(f">>> Live Dashboard:     {scheme}://{shown}:{PORT}/dashboard")
    if args.http:
        print(">>> Note: running in --http mode (JS fingerprint checks active; TLS JA3/JA4 requires HTTPS)")
    print(">>> Press Ctrl+C to stop")
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle, args=(conn, addr, ctx), daemon=True).start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
