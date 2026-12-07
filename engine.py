"""
engine.py
=========
Core video decoding and luminance-to-ASCII mapping engine for RedBytes.

Provides:
  - VideoDecoder : Reads and resizes video frames into (gray, bgr) pairs.
  - AsciiMapper  : Maps 8-bit grayscale intensities onto an optical-density
                   ordered 92-character ASCII LUT (46 even/odd parity pairs
                   for Character Camouflage).

Dependencies:
    pip install opencv-python numpy
"""

from __future__ import annotations

import cv2
import numpy as np


class VideoDecoder:
    """
    Opens a video file (or webcam index) and yields (gray, bgr) frame pairs.

    Both grayscale (for character selection) and BGR (for color/LSB sampling)
    are derived from the same resized frame so dimensions always match.
    """

    def __init__(
        self,
        path: str | int,
        cols: int,
        rows: int,
        skip_gray: bool = False,
        mirror: bool = False,
        fallback_fps: float = 0,
    ) -> None:
        self._is_webcam = isinstance(path, int)
        self._cap = cv2.VideoCapture(path)
        if not self._cap.isOpened():
            source = f"webcam {path}" if self._is_webcam else repr(path)
            raise FileNotFoundError(f"Could not open video source: {source}")

        if self._is_webcam:
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        reported_fps = self._cap.get(cv2.CAP_PROP_FPS) or 0
        self.fps: float = fallback_fps if (fallback_fps > 0) else (reported_fps or 24.0)
        self.frame_count: int = 0 if self._is_webcam else int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.vid_w: int = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.vid_h: int = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self._size: tuple[int, int] = (cols, rows)
        self._skip_gray: bool = skip_gray
        self._mirror: bool = mirror

    def __iter__(self):
        return self

    def __next__(self) -> tuple[np.ndarray | None, np.ndarray]:
        ok, frame = self._cap.read()
        if not ok:
            raise StopIteration

        if self._mirror:
            frame = cv2.flip(frame, 1)

        small = cv2.resize(frame, self._size, interpolation=cv2.INTER_LINEAR)
        if self._skip_gray:
            return None, small
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        return gray, small

    def grab(self) -> bool:
        """Advance the stream by one frame without decoding (FPS decimation)."""
        return self._cap.grab()

    def seek(self, target_sec: float) -> bool:
        """Seek the video capture to target_sec seconds."""
        if self._cap:
            return self._cap.set(cv2.CAP_PROP_POS_MSEC, target_sec * 1000.0)
        return False

    def release(self) -> None:
        if getattr(self, "_cap", None) is not None:
            self._cap.release()

    def __del__(self):
        self.release()


class AsciiMapper:
    """
    Maps 8-bit grayscale luminance values to an optical-density ordered
    92-character ASCII palette (46 adjacent parity pairs).

    NOTE: DEFAULT_PALETTE must stay synchronized with STEGO_LUT in app.js
    so Character Camouflage (CC) parity decoding matches bit-for-bit.
    """

    DEFAULT_PALETTE: list[str] = list(
        " `.-':_,^=;><+!rc*/z?sLTv)J7(|Fi{C}fI31tlu[neoZ5Yxjya]2ESwqkP6h9d4VpOGbUAKXHm8RD#$Bg0MNWQ%&@"
    )

    def __init__(self, palette: list[str] | None = None) -> None:
        p = palette or self.DEFAULT_PALETTE
        self._n: int = len(p)
        self._lut: np.ndarray = np.array(p, dtype="U1")
        self._byte_lut: np.ndarray = np.array([ord(c) for c in p], dtype=np.uint8)

    def gray_to_indices(self, gray: np.ndarray) -> np.ndarray:
        """Map uint8 grayscale frame to LUT indices in [0, self._n - 1]."""
        indices = ((gray.astype(np.uint16) * (self._n - 1)) // 255).astype(np.uint8)
        np.clip(indices, 0, self._n - 1, out=indices)
        return indices
