"""Camera stream reader: one background thread per camera, always holds the newest frame."""

import logging
import os
import threading
import time

# Must be set before OpenCV opens an FFmpeg stream: RTSP over TCP (no smeared frames on Wi-Fi).
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2  # noqa: E402

log = logging.getLogger("safelrt.stream")

STREAM_PREFIXES = ("rtsp://", "rtsps://", "http://", "https://", "srt://", "rtmp://")


class StreamReader(threading.Thread):
    """Continuously grabs frames and keeps only the latest one.

    * Inference always works on "now"; stale frames are dropped instead of queued.
    * Reconnects automatically with exponential backoff (1 s -> 10 s).
    * Accepts an RTSP/HTTP URL, a webcam index ("0") or a video file (looped, real-time).
    """

    def __init__(self, cam_name: str, url: str, reconnect_max_s: float = 10.0):
        super().__init__(name=f"reader-{cam_name}", daemon=True)
        self.cam_name = cam_name
        self.url = str(url)
        self.reconnect_max_s = reconnect_max_s
        self.is_webcam = self.url.isdigit()
        self.is_file = not self.is_webcam and not self.url.lower().startswith(STREAM_PREFIXES)
        self._lock = threading.Lock()
        self._frame = None
        self._frame_ts = 0.0
        self._frame_id = 0
        self._stop_evt = threading.Event()
        self.connected = False

    def _open(self):
        if self.is_webcam:
            return cv2.VideoCapture(int(self.url))
        if self.is_file:
            return cv2.VideoCapture(self.url)
        params = []
        for prop, val in (("CAP_PROP_OPEN_TIMEOUT_MSEC", 5000), ("CAP_PROP_READ_TIMEOUT_MSEC", 5000)):
            if hasattr(cv2, prop):
                params += [getattr(cv2, prop), val]
        cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG, params) if params else cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def run(self):
        backoff = 1.0
        while not self._stop_evt.is_set():
            cap = self._open()
            if not cap.isOpened():
                log.warning("[%s] cannot open %s - retry in %.0fs", self.cam_name, self.url, backoff)
                self._stop_evt.wait(backoff)
                backoff = min(backoff * 2, self.reconnect_max_s)
                continue

            log.info("[%s] connected: %s", self.cam_name, self.url)
            backoff = 1.0
            self.connected = True
            period = 0.0
            if self.is_file:
                fps = cap.get(cv2.CAP_PROP_FPS)
                period = 1.0 / fps if fps and fps > 0 else 1.0 / 25
            fails = 0

            while not self._stop_evt.is_set():
                t0 = time.time()
                ok, frame = cap.read()
                if not ok:
                    fails += 1
                    if self.is_file and fails < 3:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)   # loop test videos
                        continue
                    log.warning("[%s] stream lost - reconnecting", self.cam_name)
                    break
                fails = 0
                with self._lock:
                    self._frame = frame
                    self._frame_ts = time.time()
                    self._frame_id += 1
                if period:
                    time.sleep(max(0.0, period - (time.time() - t0)))

            cap.release()
            self.connected = False

    def latest(self):
        """Returns (frame, arrival_timestamp, frame_id). frame is None until the first frame."""
        with self._lock:
            return self._frame, self._frame_ts, self._frame_id

    def stop(self):
        self._stop_evt.set()
