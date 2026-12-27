#!/usr/bin/env python3
"""Golden fingerprint snapshot guardian for Lensku Browser (Wave 1).

Captures Wave 1 fingerprint faces for fixed-seed profiles against a real
compiled binary and compares them against `tools/golden-fingerprint.json`:
  - Hashes match                         -> PASS (fingerprint stable)
  - Hashes changed & FP_ALGO_VERSION +1  -> WARN (expected upgrade; run --update)
  - Hashes changed & version unchanged   -> FAIL (regression or missed version bump)

Usage:
  python3 tools/golden-snapshot.py
  python3 tools/golden-snapshot.py --update
  python3 tools/golden-snapshot.py --json
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import fingerprint_version as fpv
from src.device_profiles import build_profile

DEFAULT_BIN = str(Path.home() / "chromium/src/out/Default/chrome")
GOLDEN = Path(__file__).with_name("golden-fingerprint.json")

GOLDEN_SEED = "lensku-golden-fixed-seed-wave1"

GOLDEN_PROFILES = [
    ("win-nvidia-rtx3060", "en-US,en", "UTC"),
    ("win-amd-rx6600", "ja-JP,ja", "Asia/Tokyo"),
    ("mac-apple-m1", "en-US,en", "America/New_York"),
]

# Probes Wave 1 fingerprint surfaces only (served over http://127.0.0.1 so
# navigator.userAgentData is available in a secure context).
PROBE = r"""<!doctype html><meta charset=utf-8><pre id=o>run</pre><script>
(async()=>{
 const H=s=>{let h=2166136261>>>0;const b=new TextEncoder().encode(s);
   for(let i=0;i<b.length;i++){h=Math.imul(h^b[i],16777619)>>>0;}return h.toString(16);};
 const HA=a=>{let h=2166136261>>>0;for(let i=0;i<a.length;i++){h=Math.imul(h^a[i],16777619)>>>0;}return h.toString(16);};
 const r={};
 // Canvas toDataURL (0003) + getImageData (0010)
 const c=document.createElement('canvas');c.width=300;c.height=80;const x=c.getContext('2d');
 x.textBaseline='top';x.font='16px Arial';x.fillStyle='#f60';x.fillRect(8,6,140,34);
 x.fillStyle='#069';x.fillText('lensku golden wave1',10,12);
 x.strokeStyle='rgba(0,190,110,.7)';x.beginPath();x.arc(200,42,24,0,7);x.stroke();
 r.canvas=H(c.toDataURL());
 r.imagedata=HA(x.getImageData(0,0,300,80).data);
 // Audio time-domain (0005) + AnalyserNode frequency-domain (0012)
 try{const oc=new OfflineAudioContext(1,6000,44100);
  const os=oc.createOscillator();os.type='triangle';os.frequency.value=1000;
  const an=oc.createAnalyser();an.fftSize=2048;
  const cp=oc.createDynamicsCompressor();os.connect(cp);cp.connect(an);an.connect(oc.destination);os.start(0);
  const buf=await oc.startRendering();const ch=buf.getChannelData(0);
  let s=0;for(let i=1000;i<5000;i++)s+=Math.abs(ch[i]);r.audio=s.toFixed(8);
  const fr=new Float32Array(an.frequencyBinCount);an.getFloatFrequencyData(fr);
  let fs=0;for(let i=0;i<fr.length;i++)if(isFinite(fr[i]))fs+=fr[i];r.audio_freq=fs.toFixed(4);
 }catch(e){r.audio='ERR';r.audio_freq='ERR';}
 // OS identity + UA-CH (0006) + CPU cores (0001)
 r.identity=H(navigator.platform+'|'+navigator.hardwareConcurrency+'|'+navigator.userAgent);
 try{const hv=await navigator.userAgentData.getHighEntropyValues(
   ['platform','platformVersion','architecture','bitness','fullVersionList']);
   r.uach=H(navigator.userAgentData.brands.map(b=>b.brand+b.version).join(',')+'|'
     +hv.platform+'|'+hv.platformVersion+'|'+hv.architecture+'|'+hv.bitness+'|'
     +(hv.fullVersionList||[]).map(b=>b.brand+b.version).join(','));
 }catch(e){r.uach='ERR';}
 // WebGL vendor/renderer (0004) + readPixels (0011) when WebGL is available
 try{const gl=document.createElement('canvas').getContext('webgl',{preserveDrawingBuffer:true});
  if(gl){
    const d=gl.getExtension('WEBGL_debug_renderer_info');
    r.webgl_str=H(gl.getParameter(d.UNMASKED_VENDOR_WEBGL)+'|'+gl.getParameter(d.UNMASKED_RENDERER_WEBGL));
    gl.clearColor(.2,.43,.66,1);gl.clear(gl.COLOR_BUFFER_BIT);
    const px=new Uint8Array(64*64*4);gl.readPixels(0,0,64,64,gl.RGBA,gl.UNSIGNED_BYTE,px);
    r.webgl_px=HA(px);
  }
 }catch(e){r.webgl_str='ERR';r.webgl_px='ERR';}
 document.getElementById('o').textContent=JSON.stringify(r);
})();
</script>"""


def _start_probe_server():
    body = PROBE.encode("utf-8")

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _probe(binp: str, url: str, preset: str, lang: str, tz: str) -> dict:
    p = build_profile("golden", preset, accept_lang=lang, timezone=tz)
    p.seed = GOLDEN_SEED
    udd = tempfile.mkdtemp(prefix="lensku-golden-")
    try:
        out = subprocess.run(
            [
                binp, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                *p.to_chrome_args(str(Path(udd) / "udd")),
                "--virtual-time-budget=9000", "--dump-dom", url,
            ],
            env={**os.environ, **p.launch_env()},
            capture_output=True,
            text=True,
            timeout=120,
        ).stdout
    finally:
        shutil.rmtree(udd, ignore_errors=True)
    m = re.search(r'<pre id="o">(.*?)</pre>', out, re.S)
    if not m:
        raise RuntimeError(f"{preset}/{lang} probe produced no output")
    return json.loads(m.group(1))


def collect(binp: str) -> dict:
    srv = _start_probe_server()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        snap = {}
        for preset, lang, tz in GOLDEN_PROFILES:
            snap[f"{preset}|{lang}"] = _probe(binp, url, preset, lang, tz)
        return snap
    finally:
        srv.shutdown()
        srv.server_close()


_SENTINELS = ("ERR", "NO_CONTEXT", "n/a")


def _sentinel_faces(live: dict) -> list[str]:
    bad = []
    for key, faces in live.items():
        for face, val in faces.items():
            s = str(val)
            if any(s == t or s.startswith(t + ":") for t in _SENTINELS):
                bad.append(f"{key}.{face}={val}")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser(description="Lensku Browser Wave 1 golden fingerprint guardian")
    ap.add_argument("--bin", default=os.environ.get("LENSKU_BROWSER_BIN", DEFAULT_BIN))
    ap.add_argument("--update", action="store_true", help="Refresh golden-fingerprint.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.bin):
        sys.exit(f"Binary not found: {args.bin}")

    cur_ver = fpv.current()
    live = collect(args.bin)

    bad = _sentinel_faces(live)
    if bad:
        print(">>> FAIL: sentinel values detected during capture:")
        for b in bad:
            print("   -", b)
        sys.exit(1)

    if args.update:
        GOLDEN.write_text(
            json.dumps(
                {
                    "fp_version": cur_ver,
                    "generated": date.today().isoformat(),
                    "seed": GOLDEN_SEED,
                    "note": "Run `python3 tools/golden-snapshot.py` to verify fingerprint stability across builds.",
                    "snapshots": live,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f">>> Updated v{cur_ver} golden snapshot: {GOLDEN}")
        for k, faces in live.items():
            print(f"    {k}: {', '.join(f'{n}={str(h)[:8]}' for n, h in faces.items())}")
        return

    if not GOLDEN.exists():
        sys.exit(f"Snapshot missing ({GOLDEN}); run with --update first.")
    stored = json.loads(GOLDEN.read_text(encoding="utf-8"))
    stored_ver = stored["fp_version"]
    diffs = []
    for key, faces in live.items():
        base = stored["snapshots"].get(key, {})
        for face, h in faces.items():
            if base.get(face) != h:
                diffs.append((key, face, base.get(face), h))

    result = {
        "fp_version_current": cur_ver,
        "fp_version_snapshot": stored_ver,
        "diffs": [{"profile": k, "face": f, "was": a, "now": b} for k, f, a, b in diffs],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    if not diffs:
        print(f">>> PASS: all {len(live)} golden profiles match v{stored_ver} snapshot")
        sys.exit(0)

    print(f">>> Fingerprint drift detected ({len(diffs)} diffs):")
    for k, f, a, b in diffs:
        print(f"    {k} . {f}: {a} -> {b}")
    if cur_ver > stored_ver:
        print(f">>> Version bumped v{stored_ver} -> v{cur_ver}; run --update after verifying.")
        sys.exit(0)
    print(f">>> FAIL: drift detected without FP_ALGO_VERSION bump (still v{cur_ver}).")
    sys.exit(1)


if __name__ == "__main__":
    main()
