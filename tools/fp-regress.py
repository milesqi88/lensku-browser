#!/usr/bin/env python3
"""Lensku Browser Wave 1 fingerprint regression test suite.

Validates all 12 Wave 1 pure-BSD patches and Profile Manager invariants against
a real compiled Chromium 149 binary across four check categories:
  - Consistency: multi-path reads agree (e.g., toDataURL == toBlob == getImageData,
    HTTP Sec-CH-UA == JS userAgentData, main thread == Worker).
  - Determinism: identical seed yields identical fingerprints; distinct seeds differ.
  - Non-strippability: position-dependent ±1 noise resists `pixel >> 1` / `& 0xFE` stripping.
  - Harmlessness: without `--fp-*` flags, behavior stays inert.

Usage:
  uv run python3 tools/fp-regress.py
  uv run python3 tools/fp-regress.py --only canvas uach identity
  LENSKU_BROWSER_BIN=/path/to/chrome uv run python3 tools/fp-regress.py

Groups:
  canvas, webgl, audio, audiobuffer, identity, uach, webrtc, version,
  self_verify, profile_integrity

Self-contained: touches only localhost (127.0.0.1); makes zero external network calls.
"""
from __future__ import annotations

import argparse
import base64
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DEFAULT_BIN = str(Path.home() / "chromium/src/out/Default/chrome")
BASE = ("--disable-field-trial-config", "--disable-accelerated-2d-canvas")
PURE_PYTHON_TESTS = frozenset({"self_verify", "profile_integrity"})

websocket = None
Image = None


def _ensure_browser_deps() -> None:
    global websocket, Image
    if websocket is None:
        try:
            import websocket as _ws
            websocket = _ws
        except ImportError:
            sys.exit("Missing dependency `websocket-client`. Run `uv sync` or `pip install -e .` first.")
    if Image is None:
        try:
            from PIL import Image as _img
            Image = _img
        except ImportError:
            sys.exit("Missing dependency `pillow`. Run `uv sync` or `pip install -e .` first.")


def evaluate(binp: str, extra: tuple[str, ...], js: str, port: int, timeout: int = 30):
    udd = f"/tmp/lensku-regress-{port}"
    shutil.rmtree(udd, ignore_errors=True)
    proc = subprocess.Popen(
        [
            binp, "--headless=new", "--no-sandbox", "--no-first-run",
            "--no-default-browser-check", f"--remote-debugging-port={port}",
            "--remote-allow-origins=*", f"--user-data-dir={udd}",
            *extra, "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        for _ in range(80):
            time.sleep(0.2)
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                for t in targets:
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
        if not ws_url:
            return None
        ws = websocket.create_connection(ws_url, timeout=timeout, max_size=64 * 1024 * 1024)
        ws.send(json.dumps({
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {"expression": js, "returnByValue": True, "awaitPromise": True},
        }))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                break
        ws.close()
        res = msg["result"]["result"]
        if "value" not in res:
            print(f"    !! JS error: {json.dumps(res)[:300]}")
            return None
        return json.loads(res["value"])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(udd, ignore_errors=True)


class _Session:
    def __init__(self, binp, extra, port, url="about:blank", timeout=30, headless=True):
        self.udd = f"/tmp/lensku-regress-{port}"
        shutil.rmtree(self.udd, ignore_errors=True)
        Path(self.udd).mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            [
                binp,
                *(["--headless=new"] if headless else []),
                "--no-sandbox", "--no-first-run", "--no-default-browser-check",
                f"--remote-debugging-port={port}", "--remote-allow-origins=*",
                f"--user-data-dir={self.udd}", *extra, url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.port, self.timeout, self.ws, self._id, self.url = port, timeout, None, 0, url

    def __enter__(self):
        ws_url = None
        for _ in range(80):
            time.sleep(0.2)
            try:
                for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json")):
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
        try:
            if ws_url:
                self.ws = websocket.create_connection(
                    ws_url, timeout=self.timeout, max_size=64 * 1024 * 1024
                )
                if self.url != "about:blank":
                    self._wait_navigated()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _wait_navigated(self):
        self.send("Page.navigate", {"url": self.url})
        for _ in range(100):
            r = self.send("Runtime.evaluate", {
                "expression": "location.href + ' ' + document.readyState",
                "returnByValue": True,
            }).get("result", {})
            if r.get("value") == f"{self.url} complete":
                return
            time.sleep(0.1)
        raise RuntimeError(f"Page {self.url} did not finish loading within 10s")

    def send(self, method, params=None):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == mid:
                return m.get("result", {})

    def evaluate(self, js):
        res = self.send("Runtime.evaluate", {
            "expression": js, "returnByValue": True, "awaitPromise": True,
        }).get("result", {})
        if "value" not in res:
            print(f"    !! JS error: {json.dumps(res)[:300]}")
            return None
        return json.loads(res["value"])

    def __exit__(self, *exc):
        if self.ws:
            self.ws.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
        shutil.rmtree(self.udd, ignore_errors=True)


class Report:
    def __init__(self):
        self.passed = 0
        self.failed: list[str] = []

    def group(self, name: str) -> None:
        print(f"\n{'-' * 74}\n{name}\n{'-' * 74}")

    def check(self, good: bool, kind: str, desc: str, detail: str = "") -> None:
        mark = "PASS" if good else "FAIL"
        print(f"  [{mark}] ({kind}) {desc}" + (f"   {detail}" if detail else ""))
        if good:
            self.passed += 1
        else:
            self.failed.append(f"({kind}) {desc} {detail}")

    def summary(self) -> bool:
        print(f"\n{'=' * 74}")
        if self.failed:
            print(f"FAILED: {len(self.failed)} failed / {self.passed} passed")
            for f in self.failed:
                print(f"    - {f}")
        else:
            print(f"ALL PASSED ({self.passed} checks)")
        print("=" * 74)
        return not self.failed


# ---------------------------------------------------------------- Canvas (0003/0010/0017)
CANVAS_JS = r"""(async function(){
  function draw(){
    var c=document.createElement('canvas'); c.width=180; c.height=50;
    var x=c.getContext('2d',{willReadFrequently:true});
    x.textBaseline='top'; x.font='16px sans-serif';
    x.fillStyle='#f60'; x.fillRect(0,0,180,50);
    x.fillStyle='#069'; x.fillText('lensku-regress 98765', 2, 12);
    return c;
  }
  var c=draw(); var g=c.getContext('2d',{willReadFrequently:true});
  var full=g.getImageData(0,0,180,50);
  var sub=g.getImageData(50,20,60,20);
  var mism=0;
  for(var y=0;y<20;y++)for(var x=0;x<60;x++){
    var si=(y*60+x)*4, fi=((y+20)*180+(x+50))*4;
    if(sub.data[si]!==full.data[fi]||sub.data[si+1]!==full.data[fi+1]||
       sub.data[si+2]!==full.data[fi+2]) mism++;
  }
  var again=g.getImageData(0,0,180,50), det=0;
  for(var i=0;i<full.data.length;i++) if(full.data[i]!==again.data[i]) det++;
  var flat=g.getImageData(0,42,180,8);
  var band=flat.data.length/4, noisy=0, nonuni=0, maxd=0;
  for(var i=0;i<flat.data.length;i+=4){
    var dr=Math.abs(flat.data[i]-255),dg=Math.abs(flat.data[i+1]-102),db=Math.abs(flat.data[i+2]-0);
    if(dr||dg||db) noisy++;
    if(flat.data[i]!==flat.data[0]||flat.data[i+1]!==flat.data[1]||
       flat.data[i+2]!==flat.data[2]) nonuni++;
    if(dr>maxd)maxd=dr; if(dg>maxd)maxd=dg; if(db>maxd)maxd=db;
  }
  var url=c.toDataURL('image/png');
  var blob=await new Promise(function(res){c.toBlob(res,'image/png');});
  var bbytes=new Uint8Array(await blob.arrayBuffer());
  var ubytes=Uint8Array.from(atob(url.split(',',2)[1]),function(ch){return ch.charCodeAt(0);});
  var blob_eq=(bbytes.length===ubytes.length)&&bbytes.every(function(v,i){return v===ubytes[i];});
  return JSON.stringify({url:url, blob_eq:blob_eq, px:Array.from(full.data),
                         subrect_mismatch:mism, determinism_diff:det,
                         flat_band:band, flat_noisy:noisy, flat_nonuniform:nonuni,
                         flat_maxdelta:maxd});
})()"""


def cross_check_png(r) -> int:
    png = base64.b64decode(r["url"].split(",", 1)[1])
    enc = list(Image.open(io.BytesIO(png)).convert("RGBA").tobytes())
    got = r["px"]
    if len(enc) != len(got):
        return -1
    return sum(
        1 for i in range(0, len(enc), 4)
        if enc[i] != got[i] or enc[i + 1] != got[i + 1] or enc[i + 2] != got[i + 2]
    )


def _strip_diff(pa, pb, mode: str) -> int:
    n = 0
    for i in range(0, len(pa), 4):
        for ch in range(3):
            va, vb = pa[i + ch], pb[i + ch]
            if mode == "shr" and (va >> 1) != (vb >> 1):
                n += 1
            elif mode == "and" and (va & 0xFE) != (vb & 0xFE):
                n += 1
    return n


def test_canvas(binp, rep, port):
    rep.group("Canvas — toDataURL (0003) / getImageData (0010) / toBlob (0017)")
    a = evaluate(binp, BASE + ("--fp-seed=alpha",), CANVAS_JS, port)
    b = evaluate(binp, BASE + ("--fp-seed=beta",), CANVAS_JS, port + 1)
    off = evaluate(binp, BASE, CANVAS_JS, port + 2)
    if not (a and b and off):
        rep.check(False, "consistency", "Canvas probe failed")
        return
    rep.check(cross_check_png(a) == 0, "consistency",
              "getImageData matches toDataURL pixel-by-pixel", f"mismatches={cross_check_png(a)}")
    rep.check(bool(a["blob_eq"]), "consistency",
              "toBlob PNG matches toDataURL PNG byte-for-byte (patch 0017)")
    rep.check(a["subrect_mismatch"] == 0, "consistency",
              "sub-rect getImageData matches full canvas at identical coordinates",
              f"mismatches={a['subrect_mismatch']}")
    rep.check(a["determinism_diff"] == 0, "determinism", "repeated reads identical")
    rep.check(a["flat_noisy"] > 0, "determinism", "noise alters pixels",
              f"{a['flat_noisy']}/{a['flat_band']} pixels ±1")
    rep.check(a["flat_maxdelta"] == 1, "harmlessness", "perturbation amplitude strictly ±1",
              f"maxdelta={a['flat_maxdelta']}")
    rep.check(0 < a["flat_noisy"] < a["flat_band"] * 0.30, "harmlessness",
              "noise remains sparse (<30%)",
              f"{100 * a['flat_noisy'] / a['flat_band']:.1f}%")
    rep.check(a["flat_nonuniform"] > 0, "non-strippable",
              "solid band is position-dependent (non-uniform)", f"nonuniform={a['flat_nonuniform']}")
    d_shr = _strip_diff(a["px"], b["px"], "shr")
    d_and = _strip_diff(a["px"], b["px"], "and")
    rep.check(d_shr > 0, "non-strippable", "pixel>>1 differs across seeds", f"diff_bytes={d_shr}")
    rep.check(d_and > 0, "non-strippable", "pixel&0xFE differs across seeds", f"diff_bytes={d_and}")
    rep.check(a["url"] != b["url"], "determinism", "different seeds produce different outputs")
    rep.check(off["flat_noisy"] == 0 and cross_check_png(off) == 0, "harmlessness",
              "inert when --fp-seed is absent", f"noisy={off['flat_noisy']}")


# ---------------------------------------------------------------- WebGL (0011)
WEBGL_JS = r"""(function(){
  var c=document.createElement('canvas'); c.width=64; c.height=64;
  var gl=c.getContext('webgl',{preserveDrawingBuffer:true});
  if(!gl) return JSON.stringify({no_webgl:true});
  gl.clearColor(0.2,0.4,0.6,1.0); gl.clear(gl.COLOR_BUFFER_BIT);
  var a=new Uint8Array(64*64*4); gl.readPixels(0,0,64,64,gl.RGBA,gl.UNSIGNED_BYTE,a);
  var b=new Uint8Array(64*64*4); gl.readPixels(0,0,64,64,gl.RGBA,gl.UNSIGNED_BYTE,b);
  var s=new Uint8Array(20*16*4); gl.readPixels(10,8,20,16,gl.RGBA,gl.UNSIGNED_BYTE,s);
  var submis=0;
  for(var y=0;y<16;y++)for(var x=0;x<20;x++){
    var si=(y*20+x)*4, fi=((y+8)*64+(x+10))*4;
    if(s[si]!==a[fi]||s[si+1]!==a[fi+1]||s[si+2]!==a[fi+2]) submis++;
  }
  var varied=0, nonuni=0, maxd=0;
  for(var i=0;i<a.length;i+=4){
    var dr=Math.abs(a[i]-51),dg=Math.abs(a[i+1]-102),db=Math.abs(a[i+2]-153);
    if(dr||dg||db) varied++;
    if(a[i]!==a[0]||a[i+1]!==a[1]||a[i+2]!==a[2]) nonuni++;
    if(dr>maxd)maxd=dr; if(dg>maxd)maxd=dg; if(db>maxd)maxd=db;
  }
  var det=0; for(var i=0;i<a.length;i++) if(a[i]!==b[i]) det++;
  return JSON.stringify({px:Array.from(a), varied:varied, nonuniform:nonuni,
                         determinism_diff:det, subrect_mismatch:submis, maxdelta:maxd,
                         total:64*64});
})()"""


def test_webgl(binp, rep, port):
    rep.group("WebGL — readPixels position-dependent noise (0011, requires DISPLAY)")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("  [SKIP] No DISPLAY available; WebGL readPixels test requires headed GPU.")
        return
    try:
        with _Session(binp, BASE + ("--fp-seed=alpha",), port, headless=False) as sa:
            a = sa.evaluate(WEBGL_JS)
        with _Session(binp, BASE + ("--fp-seed=beta",), port + 1, headless=False) as sb:
            b = sb.evaluate(WEBGL_JS)
        with _Session(binp, BASE, port + 2, headless=False) as so:
            off = so.evaluate(WEBGL_JS)
    except Exception as e:
        rep.check(False, "determinism", "WebGL headed launch failed", repr(e))
        return
    if not a or a.get("no_webgl"):
        print("  [SKIP] WebGL context unavailable on this display.")
        return
    rep.check(a["subrect_mismatch"] == 0, "consistency",
              "readPixels sub-rect matches full framebuffer", f"mismatches={a['subrect_mismatch']}")
    rep.check(a["determinism_diff"] == 0, "determinism", "repeated readPixels identical")
    rep.check(a["varied"] > 0, "determinism", "readPixels perturbed", f"{a['varied']}/{a['total']}")
    rep.check(a["maxdelta"] == 1, "harmlessness", "perturbation strictly ±1", f"maxdelta={a['maxdelta']}")
    rep.check(a["nonuniform"] > 0, "non-strippable", "framebuffer noise is position-dependent",
              f"nonuniform={a['nonuniform']}")
    if b and not b.get("no_webgl"):
        d_shr = _strip_diff(a["px"], b["px"], "shr")
        rep.check(d_shr > 0, "non-strippable", "readPixels pixel>>1 differs across seeds",
                  f"diff_bytes={d_shr}")
    if off is not None:
        rep.check(off.get("varied", 0) == 0, "harmlessness", "inert without --fp-seed")


# ---------------------------------------------------------------- Audio (0012 / 0005)
AUDIO_JS = r"""(async function(){
  var oc=new OfflineAudioContext(1,4096,44100);
  var osc=oc.createOscillator(); osc.type='triangle'; osc.frequency.value=440;
  var an=oc.createAnalyser(); an.fftSize=2048;
  osc.connect(an); an.connect(oc.destination); osc.start(0);
  await oc.startRendering();
  var f1=new Float32Array(an.frequencyBinCount); an.getFloatFrequencyData(f1);
  var f2=new Float32Array(an.frequencyBinCount); an.getFloatFrequencyData(f2);
  var det=0; for(var i=0;i<f1.length;i++) if(f1[i]!==f2[i]) det++;
  var sum=0; for(var i=0;i<f1.length;i++) if(isFinite(f1[i])) sum+=f1[i];
  var bt=new Uint8Array(an.frequencyBinCount); an.getByteFrequencyData(bt);
  var bsum=0; for(var i=0;i<bt.length;i++) bsum+=bt[i];
  return JSON.stringify({bins:f1.length, determinism_diff:det, sum:sum, bsum:bsum});
})()"""


def test_audio(binp, rep, port):
    rep.group("Audio — AnalyserNode frequency noise (0012)")
    a = evaluate(binp, BASE + ("--fp-seed=alpha",), AUDIO_JS, port)
    b = evaluate(binp, BASE + ("--fp-seed=beta",), AUDIO_JS, port + 1)
    off = evaluate(binp, BASE, AUDIO_JS, port + 2)
    if not (a and b and off):
        rep.check(False, "determinism", "AnalyserNode probe failed")
        return
    rep.check(a["determinism_diff"] == 0, "determinism", "repeated frequency reads stable")
    rep.check(abs(a["sum"] - b["sum"]) > 1e-9, "determinism", "different seeds yield different spectra",
              f"{a['sum']:.4f} vs {b['sum']:.4f}")
    rep.check(abs(a["sum"] - off["sum"]) > 1e-9, "determinism", "seeded spectrum differs from baseline")


AUDIOBUF_JS = r"""(async function(){
  var oc=new OfflineAudioContext(2,8192,44100);
  var osc=oc.createOscillator(); osc.type='sawtooth'; osc.frequency.value=1000;
  osc.connect(oc.destination); osc.start(0);
  var buf=await oc.startRendering();
  function fnv(f32){ var u=new Uint8Array(f32.buffer), h=0x811c9dc5;
    for(var i=0;i<u.length;i++){ h^=u[i]; h=Math.imul(h,0x01000193)>>>0; }
    return h.toString(16); }
  var g1=fnv(buf.getChannelData(0)), g2=fnv(buf.getChannelData(0));
  var cp=new Float32Array(buf.length); buf.copyFromChannel(cp,0);
  var c1=fnv(cp); buf.copyFromChannel(cp,0); var c2=fnv(cp);
  return JSON.stringify({g1:g1,g2:g2,c1:c1,c2:c2});
})()"""


def test_audiobuffer(binp, rep, port):
    rep.group("AudioBuffer — getChannelData / copyFromChannel parity (0005)")
    a = evaluate(binp, BASE + ("--fp-seed=alpha",), AUDIOBUF_JS, port)
    off = evaluate(binp, BASE, AUDIOBUF_JS, port + 1)
    off2 = evaluate(binp, BASE, AUDIOBUF_JS, port + 2)
    if not (a and off and off2):
        rep.check(False, "determinism", "AudioBuffer probe failed")
        return
    rep.check(a["g1"] == a["g2"], "consistency", "getChannelData idempotent", f"{a['g1']}")
    rep.check(a["c1"] == a["c2"], "consistency", "copyFromChannel idempotent", f"{a['c1']}")
    rep.check(a["g1"] == a["c1"], "consistency", "getChannelData == copyFromChannel")
    rep.check(a["g1"] != off["g1"], "determinism", "seeded hash differs from baseline")
    rep.check(off["g1"] == off2["g1"] and off["c1"] == off2["c1"], "harmlessness",
              "inert and deterministic without --fp-seed")


# ---------------------------------------------------------------- Identity (0001/0004/0006/0008)
def _profile_args():
    from src.device_profiles import build_profile
    prof = build_profile("regress", "win-nvidia-rtx3060")
    return prof, tuple(a for a in prof.to_chrome_args("/nonexistent")
                       if not a.startswith("--user-data-dir="))


IDENTITY_JS = r"""(async function(){
  var out={hc_main:navigator.hardwareConcurrency, platform:navigator.platform,
           ua:navigator.userAgent, ow:window.outerWidth, oh:window.outerHeight};
  try{
    var src='postMessage({hc:navigator.hardwareConcurrency, platform:navigator.platform})';
    var w=new Worker(URL.createObjectURL(new Blob([src],{type:'text/javascript'})));
    var m=await new Promise(function(res,rej){
      w.onmessage=function(e){res(e.data);}; w.onerror=function(e){rej(e.message);};
      setTimeout(function(){rej('worker timeout');},5000);});
    out.hc_worker=m.hc; out.platform_worker=m.platform;
  }catch(e){ out.worker_error=String(e); }
  var c=document.createElement('canvas');
  var gl=c.getContext('webgl')||c.getContext('experimental-webgl');
  if(gl){
    var d=gl.getExtension('WEBGL_debug_renderer_info');
    out.vendor=d?gl.getParameter(d.UNMASKED_VENDOR_WEBGL):null;
    out.renderer=d?gl.getParameter(d.UNMASKED_RENDERER_WEBGL):null;
  }else{ out.no_webgl=true; }
  return JSON.stringify(out);
})()"""


def test_identity(binp, rep, port):
    rep.group("Identity — hardwareConcurrency (0001) / WebGL (0004) / OS (0006) / outerSize (0008)")
    prof, pargs = _profile_args()
    r = evaluate(binp, pargs, IDENTITY_JS, port)
    if not r:
        rep.check(False, "consistency", "identity probe failed")
        return
    hc = prof.hardware_concurrency
    rep.check(r["hc_main"] == hc, "consistency", "main thread hardwareConcurrency == profile",
              f"{r['hc_main']} vs {hc}")
    rep.check(r.get("hc_worker") == hc, "consistency", "Worker hardwareConcurrency == main thread",
              f"worker={r.get('hc_worker', r.get('worker_error'))}")
    rep.check("Windows NT" in r["ua"] and r["platform"] == "Win32", "consistency",
              "navigator.platform matches UA (Windows -> Win32)", f"platform={r['platform']!r}")
    rep.check(r.get("platform_worker") == r["platform"], "consistency",
              "Worker navigator.platform matches main thread", f"worker={r.get('platform_worker')!r}")
    rep.check(r["ow"] > 0 and r["oh"] > 0, "consistency",
              "headless outerWidth/outerHeight non-zero (patch 0008)", f"{r['ow']}x{r['oh']}")
    if r.get("no_webgl"):
        print("  [SKIP] WebGL unavailable in headless mode; skipping UNMASKED_* check.")
    else:
        rep.check(r.get("vendor") == prof.webgl_vendor, "consistency",
                  "WebGL UNMASKED_VENDOR matches profile", f"{r.get('vendor')!r}")
        rep.check(r.get("renderer") == prof.webgl_renderer, "consistency",
                  "WebGL UNMASKED_RENDERER matches profile", f"{r.get('renderer')!r}")


# ---------------------------------------------------------------- UA-CH (0006 HTTP + JS)
UACH_HTML = b"""<!doctype html><title>uach</title><script>
(async function(){
  var out={};
  try{ await fetch('/second'); }catch(e){ out.fetch_error=String(e); }
  try{
    out.he=await navigator.userAgentData.getHighEntropyValues(
      ['platform','platformVersion','architecture','bitness','model',
       'uaFullVersion','fullVersionList']);
    out.brands=navigator.userAgentData.brands;
  }catch(e){ out.js_error=String(e); }
  await fetch('/report',{method:'POST',body:JSON.stringify(out)});
})();
</script>"""

UACH_HINTS = ("Sec-CH-UA-Platform, Sec-CH-UA-Platform-Version, Sec-CH-UA-Arch, "
              "Sec-CH-UA-Bitness, Sec-CH-UA-Model, Sec-CH-UA-Full-Version-List")


def test_uach(binp, rep, port):
    rep.group("UA-CH — HTTP headers & navigator.userAgentData single source (0006)")
    _, pargs = _profile_args()
    state = {"requests": [], "report": None}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _rec(self):
            state["requests"].append((self.path, {k.lower(): v for k, v in self.headers.items()}))

        def do_GET(self):
            self._rec()
            body = UACH_HTML if self.path == "/" else b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if self.path == "/" else "text/plain")
            self.send_header("Accept-CH", UACH_HINTS)
            self.send_header("Critical-CH", UACH_HINTS)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self._rec()
            n = int(self.headers.get("Content-Length", "0"))
            state["report"] = json.loads(self.rfile.read(n) or b"{}")
            self.send_response(204)
            self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        with _Session(binp, pargs, port, url=url) as s:
            if not s.ws:
                rep.check(False, "consistency", "UA-CH browser launch failed")
                return
            for _ in range(100):
                if state["report"] is not None:
                    break
                time.sleep(0.1)
    finally:
        srv.shutdown()
        srv.server_close()

    rpt = state["report"]
    if rpt is None or "he" not in rpt:
        rep.check(False, "consistency", "UA-CH page failed to report")
        return
    second = next((h for p, h in state["requests"] if p == "/second"), None)
    if second is None:
        rep.check(False, "consistency", "second request (/second) did not arrive")
        return
    he = rpt["he"]

    def hdr(name):
        return second.get(name, "").strip().strip('"')

    for key, jsk in (("sec-ch-ua-platform-version", "platformVersion"),
                     ("sec-ch-ua-arch", "architecture"),
                     ("sec-ch-ua-bitness", "bitness")):
        rep.check(hdr(key) != "" and hdr(key) == he.get(jsk), "consistency",
                  f"HTTP {key} non-empty and equals JS {jsk}",
                  f"http={hdr(key)!r} js={he.get(jsk)!r}")
    rep.check(hdr("sec-ch-ua-platform") == he.get("platform") == "Windows", "consistency",
              "sec-ch-ua-platform == JS platform == Windows")
    fvl_hdr = second.get("sec-ch-ua-full-version-list", "")
    fvl_js = he.get("fullVersionList") or []
    missing = [f'{b["brand"]}/{b["version"]}' for b in fvl_js
               if f'"{b["brand"]}";v="{b["version"]}"' not in fvl_hdr]
    rep.check(bool(fvl_hdr) and bool(fvl_js) and not missing, "consistency",
              "sec-ch-ua-full-version-list matches JS fullVersionList",
              f"{len(fvl_js)} entries matched" if not missing else f"missing={missing}")


# ---------------------------------------------------------------- WebRTC (0007)
WEBRTC_JS = r"""(async function(){
  var pc=new RTCPeerConnection();
  pc.createDataChannel('x');
  var cands=[];
  pc.onicecandidate=function(e){ if(e.candidate) cands.push(e.candidate.candidate); };
  var offer=await pc.createOffer(); await pc.setLocalDescription(offer);
  await new Promise(function(s){setTimeout(s,3000);});
  var sdp=(pc.localDescription&&pc.localDescription.sdp)||'';
  var sdp_c=sdp.split(/\r?\n/).filter(function(l){return l.indexOf('a=candidate:')===0;});
  pc.close();
  return JSON.stringify({cands:cands, sdp_cands:sdp_c, state:pc.iceGatheringState});
})()"""


def _leaky(cands):
    bad = []
    for c in cands:
        parts = c.split()
        if len(parts) >= 8 and parts[7] in ("host", "srflx") and not parts[4].endswith(".local"):
            bad.append(c)
    return bad


def test_webrtc(binp, rep, port):
    rep.group("WebRTC — --fp-webrtc-policy=disable_non_proxied_udp (0007)")
    on = evaluate(binp, BASE + ("--fp-webrtc-policy=disable_non_proxied_udp",), WEBRTC_JS, port, timeout=40)
    off = evaluate(binp, BASE, WEBRTC_JS, port + 1, timeout=40)
    if not (on and off):
        rep.check(False, "consistency", "WebRTC probe failed")
        return
    bad = _leaky(on["cands"]) + _leaky(on["sdp_cands"])
    rep.check(not bad, "consistency", "no non-.local host/srflx ICE candidates leaked",
              f"leaked={bad}" if bad else f"{len(on['cands'])} candidates, 0 leaks")
    rep.check(len(off["cands"]) > 0, "harmlessness", "control without flag gathers ICE candidates",
              f"{len(off['cands'])} candidates")


# ---------------------------------------------------------------- Version
def test_version(binp, rep, port):
    rep.group("Version — binary major == device_profiles.CHROME_VERSION major")
    from src.device_profiles import CHROME_VERSION
    out = subprocess.run([binp, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
    try:
        bin_major = int(out.split()[-1].split(".")[0])
    except (IndexError, ValueError):
        rep.check(False, "consistency", "failed to parse --version", repr(out))
        return
    want = int(CHROME_VERSION.split(".")[0])
    rep.check(bin_major == want, "consistency", "Chromium major matches CHROME_VERSION",
              f"binary={out!r} vs CHROME_VERSION={CHROME_VERSION}")


# ---------------------------------------------------------------- Self-verify & Profile integrity
def test_self_verify(binp, rep, port):
    rep.group("Self-Verify — src/self_verify.verify unit assertions (pure Python)")
    from src import self_verify
    from src.device_profiles import build_profile

    prof = build_profile("sv", "win-nvidia-rtx3060", accept_lang="en-US,en")
    good = {
        "nav_platform": "Win32",
        "ua": prof.user_agent,
        "uad_platform": "Windows",
        "webdriver": False,
        "hardware_concurrency": prof.hardware_concurrency,
        "uach": {
            "platformVersion": prof.ua_platform_version,
            "architecture": prof.architecture,
            "bitness": prof.bitness,
            "brands": ["Google Chrome", "Chromium"],
            "fullVersionList": ["Google Chrome", "Chromium"],
        },
        "webgl_vendor": prof.webgl_vendor,
        "webgl_renderer": prof.webgl_renderer,
        "canvas_stable": True,
        "outer_w": 1920,
        "outer_h": 1040,
        "secure": True,
    }

    def mock_send(result):
        return lambda method, params=None: {"result": {"value": result}}

    rg = self_verify.verify(mock_send(good), prof)
    rep.check(rg["ok"] and rg["fails"] == 0, "consistency", "healthy profile passes self_verify",
              f"{rg['fails']} fails / {len(rg['checks'])} checks")

    cases = {
        "empty UA-CH high entropy": {**good, "uach": {**good["uach"], "platformVersion": ""}},
        "unstable canvas": {**good, "canvas_stable": False},
        "webdriver leaked": {**good, "webdriver": True},
        "wrong WebGL renderer": {**good, "webgl_renderer": "ANGLE (Other)"},
        "zero outerWidth": {**good, "outer_w": 0},
        "OS platform mismatch": {**good, "nav_platform": "Linux x86_64"},
    }
    missed = [k for k, js in cases.items() if self_verify.verify(mock_send(js), prof)["ok"]]
    rep.check(not missed, "discriminative", "all injected contradictions caught as fail",
              f"missed={missed}" if missed else f"{len(cases)}/{len(cases)} caught")


def test_profile_integrity(binp, rep, port):
    rep.group("Profile-Integrity — immutable identity / validation / WebRTC fail-closed")
    from src import profile_store as store
    from src.device_profiles import DeviceProfile

    orig_base, orig_p, orig_u, orig_r = store.BASE, store.PROFILES_DIR, store.UDD_DIR, store.RUN_DIR
    tmp = Path(tempfile.mkdtemp(prefix="lensku-integ-"))
    store.BASE, store.PROFILES_DIR, store.UDD_DIR, store.RUN_DIR = tmp, tmp / "profiles", tmp / "udd", tmp / "run"
    try:
        base = store.build_profile("integ", "win-nvidia-rtx3060").to_dict()
        p = DeviceProfile.from_dict({**base, "webrtc_policy": "off"})
        rep.check(p.webrtc_policy == "disable_non_proxied_udp", "consistency",
                  "invalid webrtc_policy normalized fail-closed")

        bad_numeric = {"hardware_concurrency": 0, "device_pixel_ratio": "2",
                       "screen_size": "1920", "fp_version": "x"}
        missed = []
        for k, v in bad_numeric.items():
            try:
                DeviceProfile.from_dict({**base, k: v})
                missed.append(k)
            except ValueError:
                pass
        rep.check(not missed, "discriminative", "from_dict rejects malformed numeric/type fields",
                  f"missed={missed}" if missed else "4/4 rejected")

        if sys.platform != "linux":
            print("  [SKIP] store.save/update persistence checks require Linux POSIX permissions.")
            return

        store.save(store.build_profile("integ_tmp", "win-nvidia-rtx3060"))
        leaked = []
        for f in ({"os": "macos"}, {"webgl_renderer": "x"}, {"fp_version": 9},
                  {"hardware_concurrency": 8}, {"user_agent": "x"}, {"architecture": "arm"}):
            try:
                store.update("integ_tmp", f)
                leaked.append(next(iter(f)))
            except store.ProfileError:
                pass
        rep.check(not leaked, "discriminative", "update() blocks all immutable identity fields",
                  f"leaked={leaked}" if leaked else "6/6 blocked")

        ok_cfg = True
        try:
            store.update("integ_tmp", {"timezone": "Asia/Tokyo"})
        except store.ProfileError:
            ok_cfg = False
        rep.check(ok_cfg, "harmlessness", "update() allows mutable runtime config fields")
    finally:
        store.BASE, store.PROFILES_DIR, store.UDD_DIR, store.RUN_DIR = orig_base, orig_p, orig_u, orig_r
        shutil.rmtree(tmp, ignore_errors=True)


TESTS = {
    "canvas": (test_canvas, 9810),
    "webgl": (test_webgl, 9820),
    "audio": (test_audio, 9830),
    "audiobuffer": (test_audiobuffer, 9840),
    "identity": (test_identity, 9850),
    "uach": (test_uach, 9860),
    "webrtc": (test_webrtc, 9870),
    "version": (test_version, 9880),
    "self_verify": (test_self_verify, 9890),
    "profile_integrity": (test_profile_integrity, 9895),
}


def main():
    ap = argparse.ArgumentParser(description="Lensku Browser Wave 1 regression suite")
    ap.add_argument("--bin", default=os.environ.get("LENSKU_BROWSER_BIN", DEFAULT_BIN))
    ap.add_argument("--only", nargs="+", choices=list(TESTS), metavar="GROUP",
                    help=f"Run specific groups: {' '.join(TESTS)}")
    args = ap.parse_args()
    selected = set(args.only) if args.only else set(TESTS)
    needs_binary = bool(selected - PURE_PYTHON_TESTS)
    if needs_binary:
        _ensure_browser_deps()
        if not os.path.exists(args.bin):
            sys.exit(
                f"Binary not found: {args.bin}\n"
                "Build Chromium first or run pure-Python checks only: "
                "python3 tools/fp-regress.py --only self_verify profile_integrity"
            )
        print(f">>> Binary: {args.bin}")
    else:
        print(">>> Running pure-Python verification groups (no Chromium binary required)")
    rep = Report()
    for name, (fn, port) in TESTS.items():
        if name not in selected:
            continue
        try:
            fn(args.bin, rep, port)
        except Exception as e:
            rep.check(False, "harmlessness", f"group {name} crashed", repr(e))
    sys.exit(0 if rep.summary() else 1)


if __name__ == "__main__":
    main()
