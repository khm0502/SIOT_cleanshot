"""카메라 소스 — 스냅샷 1장을 JPEG/PNG 바이트로 돌려준다.

상태: 검증됨 (FileCamera) — tests/test_p4_cloud_privacy.py. HACamera 는 실제 카메라 연결 후
FileCamera: 파일을 카메라처럼 쓴다 (실제 카메라가 없는 지금의 검증용, Agent.md 결정 15).
HACamera:   HA camera_proxy API (`/api/camera_proxy/<entity_id>`).
QmmfCamera: Rubik Pi 보드 카메라 (2026-12-04). 요청 때만 카메라를 열어 프레임 몇 장을 받고 닫는다.
  카메라를 막 열면 자동 노출이 맞을 때까지 프레임이 어둡다(실측: 밝기 0.6 → 6 → 12 → 33 → 80 → 85 → 89, 6번째부터 안정).
  그래서 min_skip 장은 무조건 버리고, 그 뒤 밝기 변화가 settle(10%) 안으로 들어온 첫 프레임을 쓴다 (열기 ~0.6초 + 안정 ~0.6초 ≈ 1.2초).
  max_frames 장 안에 안정되지 않으면 마지막 프레임을 쓴다.
  프라이버시: 밖으로 나가는 건 고른 1장뿐. 버린 프레임·밝기 계산용 배열·읽기 버퍼는 즉시 0 으로 덮는다.
  고른 1장은 bytearray 로 넘겨, RawImageHold 가 복사 없이 받아 요청 끝에 0 으로 덮는다.
LiveQmmfCamera: 같은 카메라를 계속 켜 두는 버전 (2026-12-04, 열기·노출 맞추기 ~1.2초를 없앰).
  들어오는 프레임은 받는 즉시 0 으로 덮고 버린다. 요청이 오면 '요청 뒤에 다 들어온' 다음 프레임 1장만 넘긴다(≤ 0.1초).
  그 밖의 프레임은 Router 가 보관하지 않는다. gst/카메라 서버·파이프 안의 몇 프레임 버퍼는 우리 손 밖이지만 디스크에 쓰이지 않는다.
  gst-launch(qtiqmmfsrc → jpegenc → stdout)로 받고, 프레임은 디스크에 쓰지 않는다.
어느 카메라를 쓸지는 config/cameras.yaml 에서 위치(area)별로 정한다 → router/vision/camera_select.py
"""
from __future__ import annotations

import logging
import selectors
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from router.config import ROOT
from router.core.errors import HAError

log = logging.getLogger("siot.camera")


class CameraSource(Protocol):
    name: str

    def snapshot(self) -> bytes: ...


class FileCamera:
    def __init__(self, name: str, path: str):
        self.name = name
        self._path = Path(path) if Path(path).is_absolute() else ROOT / path

    def snapshot(self) -> bytes:
        return self._path.read_bytes()


class HACamera:
    def __init__(self, name: str, entity_id: str, base_url: str, token: str | None, timeout: float = 5.0):
        self.name = name
        self._url = f"{base_url.rstrip('/')}/api/camera_proxy/{entity_id}"
        self._token = token
        self._timeout = timeout

    def snapshot(self) -> bytes:
        req = urllib.request.Request(self._url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            raise HAError(f"카메라 스냅샷 실패 {self.name}: {e}") from e


class QmmfCamera:
    def __init__(self, name: str, camera_id: int = 0, width: int = 1280, height: int = 720,
                 min_skip: int = 3, settle: float = 0.1, max_frames: int = 15, timeout: float = 5.0,
                 cmd: list[str] | None = None):
        self.name = name
        self._min_skip = min_skip
        self._settle = settle
        self._max_frames = max_frames
        self._timeout = timeout
        self._cmd = cmd or ["gst-launch-1.0", "-q", "qtiqmmfsrc", f"camera={camera_id}", "!",
                            f"video/x-raw,format=NV12,width={width},height={height},framerate=10/1", "!",
                            "videoconvert", "!", "jpegenc", "quality=92", "!", "fdsink", "fd=1"]

    def snapshot(self) -> bytearray:
        """노출이 맞은 프레임 1장을 가변 버퍼로 돌려준다 — 받는 쪽(RawImageHold)이 요청 끝에 그대로 0 으로 덮는다.
        버린 프레임과 읽기 버퍼는 여기서 0 으로 덮는다. 디스크에는 아무것도 쓰지 않는다."""
        try:
            p = subprocess.Popen(self._cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise HAError(f"카메라 실행 실패 {self.name}: {e}") from e
        buf = bytearray()
        try:
            return self._read(p, buf)
        finally:
            p.kill()
            p.wait()
            buf[:] = bytes(len(buf))

    def _read(self, p: subprocess.Popen, buf: bytearray) -> bytearray:
        sel = selectors.DefaultSelector()
        sel.register(p.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + self._timeout
        seen = 0
        prev: float | None = None
        while (left := deadline - time.monotonic()) > 0:
            if not sel.select(left):
                break
            chunk = p.stdout.read1(1 << 16)
            if not chunk:
                break
            buf += chunk
            while (end := buf.find(b"\xff\xd9")) >= 0:
                start = buf.find(b"\xff\xd8")
                if 0 <= start < end:
                    seen += 1
                    with memoryview(buf)[start:end + 2] as view:
                        level = _brightness(view)
                    done = seen >= self._max_frames or (
                        seen > self._min_skip and prev is not None and abs(level - prev) <= self._settle * max(prev, 1.0))
                    if done:
                        return buf[start:end + 2]  # 이 1장만 밖으로 (새 bytearray)
                    prev = level
                buf[:end + 2] = bytes(end + 2)  # 버린 프레임은 0 으로 덮고
                del buf[:end + 2]
        raise HAError(f"카메라 프레임 없음 {self.name} (받은 프레임 {seen}장)")


class LiveQmmfCamera(QmmfCamera):
    def __init__(self, *args, restart_delay: float = 2.0, wait: float = 3.0, **kw):
        super().__init__(*args, **kw)
        self._restart_delay = restart_delay
        self._wait = wait
        self._cond = threading.Condition()
        self._want = 0          # 기다리는 요청 수
        self._out: list[bytearray] = []
        self._ready = False
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        threading.Thread(target=self._run, daemon=True, name=f"camera-{name_of(self)}").start()

    def snapshot(self) -> bytearray:
        with self._cond:
            self._want += 1
            try:
                if not self._cond.wait_for(lambda: self._out, timeout=self._wait):
                    raise HAError(f"카메라 프레임 없음 {self.name} (켜져 있지 않음)")
                return self._out.pop()
            finally:
                self._want -= 1

    def close(self) -> None:
        self._stop.set()
        if self._proc:
            self._proc.kill()

    @property
    def ready(self) -> bool:
        return self._ready

    def _run(self) -> None:
        while not self._stop.is_set():
            buf = bytearray()
            try:
                self._proc = subprocess.Popen(self._cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self._pump(self._proc, buf)
            except Exception as e:  # 카메라가 끊겨도 Router 는 계속 — 다시 연다
                log.warning("카메라 %s 중단: %s", self.name, e)
            finally:
                self._ready = False
                if self._proc:
                    self._proc.kill()
                    self._proc.wait()
                buf[:] = bytes(len(buf))
            self._stop.wait(self._restart_delay)

    def _pump(self, p: subprocess.Popen, buf: bytearray) -> None:
        seen = 0
        prev: float | None = None
        while not self._stop.is_set():
            chunk = p.stdout.read1(1 << 16)
            if not chunk:
                return
            buf += chunk
            while (end := buf.find(b"\xff\xd9")) >= 0:
                start = buf.find(b"\xff\xd8")
                if 0 <= start < end:
                    if not self._ready:  # 켠 직후: 노출이 맞을 때까지
                        seen += 1
                        with memoryview(buf)[start:end + 2] as view:
                            level = _brightness(view)
                        self._ready = seen >= self._max_frames or (
                            seen > self._min_skip and prev is not None and abs(level - prev) <= self._settle * max(prev, 1.0))
                        prev = level
                        if self._ready:
                            log.info("카메라 %s 준비됨 (프레임 %d장)", self.name, seen)
                    else:
                        with self._cond:
                            if self._want and not self._out:
                                self._out.append(buf[start:end + 2])  # 요청 뒤에 들어온 이 1장만 넘긴다
                                self._cond.notify_all()
                buf[:end + 2] = bytes(end + 2)  # 나머지는 즉시 0 으로 덮고 버린다
                del buf[:end + 2]


def name_of(cam) -> str:
    return "".join(c for c in cam.name if c.isascii() and c.isalnum()) or "cam"


def _brightness(jpeg) -> float:
    """1/8 크기 흑백으로 풀어 평균 밝기 (프레임당 수 ms). 푼 배열도 바로 0 으로 덮는다."""
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_8)
    if img is None:
        return -1.0
    level = float(img.mean())
    img.fill(0)
    return level
