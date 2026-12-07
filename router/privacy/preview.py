"""마스킹 화면 — P4 가 클라우드 VLM 에 보낸 마스킹본 1장을 따로 내보내는 길 (2026-12-04, 데모용).

P4 는 인코딩한 JPEG 를 VLM 에 보내면서 같은 바이트를 여기(LAST)에도 넣는다. 원본은 이 길에 오지 않는다.
메모리에 마지막 1장만 두고 디스크에 쓰지 않는다. ttl(기본 60초)이 지나면 0 으로 덮고 버린다 — 화면에서도 사라진다.
serve(): Router 와 별도의 작은 읽기 전용 HTTP 서버(기본 0.0.0.0:8301). Router 본체(/conversation)는 그대로 127.0.0.1 에만 열린다.
  GET /          마스킹 화면 (새 요청이 오면 자동으로 바뀜)
  GET /last.jpg  마지막 마스킹본
  GET /last.json 순번·카메라·가린 영역 수·시각
  데모 장소마다 네트워크가 달라 접속 IP 는 따로 막지 않는다(Pi 방화벽 규칙만 적용). 보이는 것은 어차피 클라우드로 나간 마스킹본뿐이다.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("siot.preview")


@dataclass(frozen=True)
class Preview:
    jpeg: bytearray
    camera: str
    counts: dict
    at: float


class MaskedPreview:
    def __init__(self, ttl: float = 60.0):
        self._lock = threading.Lock()
        self._last: Preview | None = None
        self._ttl = ttl
        self.seq = 0

    def set(self, jpeg: bytes, camera: str, counts: dict) -> None:
        with self._lock:
            self._wipe()
            self._last = Preview(bytearray(jpeg), camera, dict(counts), time.time())
            self.seq += 1
            seq = self.seq
        t = threading.Timer(self._ttl, self._expire, args=(seq,))
        t.daemon = True
        t.start()

    def _expire(self, seq: int) -> None:
        with self._lock:
            if self.seq == seq:
                self._wipe()

    def _wipe(self) -> None:
        if self._last is not None:
            self._last.jpeg[:] = bytes(len(self._last.jpeg))
            self._last = None

    def get(self) -> tuple[int, Preview | None]:
        with self._lock:
            return self.seq, self._last


LAST = MaskedPreview()

VIEW_HTML = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>P4 마스킹 화면</title>
<style>body{margin:0;background:#111;color:#eee;font:20px sans-serif;display:flex;flex-direction:column;align-items:center}
#m{padding:12px 16px}img{max-width:100vw;max-height:88vh}</style></head><body>
<div id="m">아직 P4 요청이 없습니다 · “현관에 택배 왔어?”라고 물어보세요</div><img id="i" alt="">
<script>
let seq=-1;
async function tick(){try{const j=await (await fetch('last.json',{cache:'no-store'})).json();
if(j.seq!==seq&&j.camera){seq=j.seq;document.getElementById('i').src='last.jpg?'+seq;
const c=Object.entries(j.counts||{}).filter(([k,v])=>v).map(([k,v])=>k+' '+v).join(' · ');
document.getElementById('m').textContent=j.camera+' · '+new Date(j.at*1000).toLocaleTimeString()+' · 클라우드로 보낸 사진 · 가린 영역: '+(c||'없음');}}catch(e){}}
setInterval(tick,700);tick();
</script></body></html>""".encode()


def make_handler(preview: MaskedPreview):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            seq, p = preview.get()
            if path in ("/", "/index.html"):
                return self._send(200, VIEW_HTML, "text/html; charset=utf-8")
            if path == "/last.jpg":
                return self._send(200, bytes(p.jpeg), "image/jpeg") if p else self._send(404, b"none", "text/plain")
            if path == "/last.json":
                body = {"seq": seq, "camera": p.camera if p else None, "counts": p.counts if p else None, "at": p.at if p else None}
                return self._send(200, json.dumps(body, ensure_ascii=False).encode(), "application/json")
            return self._send(404, b"not found", "text/plain")

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def serve(host: str = "0.0.0.0", port: int = 8301, preview: MaskedPreview = LAST) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(preview))
    threading.Thread(target=srv.serve_forever, daemon=True, name="preview").start()
    log.info("마스킹 화면 http://%s:%d/", host, port)
    return srv
