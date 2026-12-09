"""
stream_server.py
================
RedBytes real-time ASCII & pixel video streaming server with covert channel
steganography (GP, CC, ZW) and anti-steganography countermeasures.
Dependencies: pip install fastapi uvicorn opencv-python numpy websockets

Priority Order:
  1. --playlist playlist.json  -> JSON file (per-video vol, mode, path)
  2. --folder ./videos         -> folder scan (filesystem order, not alphabetical)
  3. positional video arg      -> single video (legacy behavior)
"""

import asyncio
import math
import subprocess
import json
import numpy as np
import cv2
from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
import uvicorn
import os
from urllib.parse import urlparse
from websockets.exceptions import ConnectionClosed

from engine import VideoDecoder, AsciiMapper
from codec import encode_frame

app = FastAPI()


def get_video_dimensions(path: str) -> tuple[int, int]:
    """Quickly probe a video file to get (width, height) without decoding frames."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise FileNotFoundError(f"Could not open video file: {path!r}")
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return w, h


def calc_auto_rows(cols: int, vid_w: int, vid_h: int, pixel_mode: bool) -> int:
    """
    Calculate rows from video aspect ratio.
    ASCII mode: characters are ~2x taller than wide, so divide by 2.
    Pixel mode: cells are square (CSS stretches), no correction needed.
    """
    ratio = vid_w / max(vid_h, 1)
    if pixel_mode:
        return max(1, round(cols / ratio))
    else:
        return max(1, round(cols / ratio / 2))

# Serve only safe static files (security: prevents directory traversal)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_STATIC_FILES = {"app.js", "style.css", "codec.js"}

@app.get("/static/{file_path:path}")
async def serve_static(file_path: str):
    # Prevent directory traversal
    if ".." in file_path or file_path.startswith("/") or file_path not in ALLOWED_STATIC_FILES:
        raise HTTPException(status_code=403, detail="Forbidden")
    filepath = os.path.join(BASE_DIR, file_path)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(filepath)


def get_html_content():
    html_path = os.path.join(os.path.dirname(__file__), "index.html")
    with open(html_path, "r", encoding="utf-8") as f:
        return f.read()

def resolve_video_path(video: str) -> str:
    """
    Resolves a video path by checking multiple locations in order:
      1. As-is (absolute or relative to CWD)
      2. Inside the project root (BASE_DIR)
      3. Inside BASE_DIR/videos/ subfolder
    Returns the first path that exists, or the original string if none found.
    """
    candidates = [
        video,
        os.path.join(BASE_DIR, video),
        os.path.join(BASE_DIR, "videos", os.path.basename(video)),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return video  # Return original; error will be caught during playback

def load_playlist(playlist_path: str) -> list[dict]:
    """Loads playlist from a JSON file and resolves all video paths."""
    with open(playlist_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    for item in items:
        item["video"] = resolve_video_path(item["video"])
    return items

def load_folder(folder_path: str, default_mode: int, default_vol: int) -> list[dict]:
    """
    Scans a folder for video files in filesystem order (top to bottom,
    as they appear in the directory — not alphabetically sorted).
    """
    supported = (".mp4", ".mkv", ".avi", ".mov", ".webm")
    entries = []
    with os.scandir(folder_path) as it:
        for entry in it:
            if entry.is_file() and entry.name.lower().endswith(supported):
                entries.append({
                    "video": entry.path,
                    "mode":  default_mode,
                    "vol":   default_vol
                })
    # Filesystem order (no sort applied)
    return entries

def build_queue(args) -> list[dict]:
    """
    Builds the video queue based on argument priority:
      1. --playlist JSON file
      2. --folder directory
      3. Single positional video argument
    """
    if args.playlist:
        print(f"[PLAYLIST] Loading: {args.playlist}")
        items = load_playlist(args.playlist)
        # Fill missing fields with global defaults
        for item in items:
            item.setdefault("mode", args.mode)
            item.setdefault("vol",  args.vol)
            item.setdefault("pixel", args.pixel)
            item.setdefault("puzzles", args.puzzles)
            item.setdefault("GP", args.GP)
            item.setdefault("CC", args.CC or args.CC_adaptive)
            item.setdefault("CC_adaptive", args.CC_adaptive)
            item.setdefault("ZW", args.ZW)
            item.setdefault("defend", args.defend)
            item.setdefault("payload", args.payload)
            
            is_pixel = item.get("pixel", False)
            default_cols = args.cols if args.cols is not None else (450 if is_pixel else 200)
            item.setdefault("cols", default_cols)
            item.setdefault("rows", args.rows)
        return items

    if args.folder:
        print(f"[FOLDER] Scanning: {args.folder}")
        items = load_folder(args.folder, args.mode, args.vol)
        default_cols = args.cols if args.cols is not None else (450 if args.pixel else 200)
        for item in items:
            item["pixel"] = args.pixel
            item["cols"] = default_cols
            item["rows"] = args.rows
            item["puzzles"] = args.puzzles
            item["GP"] = args.GP
            item["CC"] = args.CC or args.CC_adaptive
            item["CC_adaptive"] = args.CC_adaptive
            item["ZW"] = args.ZW
            item["defend"] = args.defend
            item["payload"] = args.payload
        return items

    # Legacy: single video argument
    default_cols = args.cols if args.cols is not None else (450 if args.pixel else 200)
    return [{
        "video": resolve_video_path(args.video),
        "mode": args.mode,
        "vol": args.vol,
        "pixel": args.pixel,
        "cols": default_cols,
        "rows": args.rows,
        "puzzles": args.puzzles,
        "GP": args.GP,
        "CC": args.CC or args.CC_adaptive,
        "CC_adaptive": args.CC_adaptive,
        "ZW": args.ZW,
        "defend": args.defend,
        "payload": args.payload,
    }]


# ── APP STATE ──────────────────────────────────────────────
# Queue is stored in app.state so the WebSocket endpoint can read it.
# current_index tracks which video is playing.
# loop flag controls infinite playback.
# ──────────────────────────────────────────────────────────

@app.get("/")
async def root():
    """Serves the Frontend (HTML/JS/CSS) file to the client."""
    return HTMLResponse(get_html_content())


@app.get("/audio")
async def audio_stream(v: int | None = None, start: float = 0.0):
    """
    Extracts and streams audio from the currently active video entry.
    Server-side volume control via the entry's 'vol' field (0-5 scale).
      0 = Muted (FFmpeg never runs)
      1 = Normal (1.0x)
      5 = Double  (2.0x)
    Per-session: ?v=<index> selects which queue entry to serve audio for.
    """
    queue = getattr(app.state, "queue", [])
    idx   = getattr(app.state, "current_index", 0)
    if v is not None and 0 <= v < len(queue):
        idx = v
    entry = queue[idx] if queue and 0 <= idx < len(queue) else {}

    vol_level  = entry.get("vol", 1)
    video_path = entry.get("video", "video.mp4")

    # vol 0 → skip audio entirely, no FFmpeg process
    if vol_level <= 0:
        from fastapi import Response
        return Response(status_code=204)

    if not os.path.exists(video_path):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Video file not found")

    # Map 1-5 → 1.0x-2.0x FFmpeg volume
    ffmpeg_vol = 1.0 + (vol_level - 1) * 0.25

    async def audio_generator():
        ffmpeg_cmd = [
            "ffmpeg",
            "-nostdin"
        ]
        if start > 0:
            ffmpeg_cmd.extend(["-ss", str(start)])
        
        ffmpeg_cmd.extend([
            "-i", video_path,
            "-vn",
            "-filter:a", f"volume={ffmpeg_vol}",
            "-acodec", "libmp3lame",
            "-ab", "128k",
            "-ar", "44100",
            "-f", "mp3",
            "-loglevel", "quiet",
            "pipe:1"
        ])
        
        process = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL
        )
        try:
            while True:
                chunk = await process.stdout.read(4096)
                if not chunk:
                    break
                yield chunk
        except asyncio.CancelledError:
            pass
        finally:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), timeout=1.0)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

    return StreamingResponse(
        audio_generator(),
        media_type="audio/mpeg",
        headers={"Accept-Ranges": "bytes"}
    )


# ── Scrub-preview sprite (powers the hover thumbnails on the seek bar) ──
# A grid of small frames sampled across the video, like a YouTube preview strip.
# Built once per video on first request and kept in memory only (no disk cache).
# If you'd rather serve a sprite from the static compiler, just point /scrub at it.
_scrub_cache: dict = {}  # video_path -> {"meta": {...}, "jpeg": bytes} or None


def _build_scrub_sprite(video_path: str, max_count: int = 64, cell_w: int = 160):
    import math
    # Probe size + duration quickly (metadata only, no frame decoding).
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    fps      = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total    = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w0       = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h0       = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    duration = (total / fps) if fps else 0
    if duration <= 0 or w0 <= 0 or h0 <= 0:
        return None

    cell_h = max(1, round(cell_w * h0 / w0))
    n      = max(1, min(max_count, int(duration)))   # roughly one frame per second
    cols   = max(1, math.ceil(math.sqrt(n)))
    rows   = max(1, math.ceil(n / cols))
    interval = duration / n

    # One ffmpeg pass: sample frames, scale them, tile into a single grid image.
    # Sequential decode (no per-frame seeking), so this is fast even on long clips.
    vf = f"fps={n}/{duration:.3f},scale={cell_w}:{cell_h},tile={cols}x{rows}"
    try:
        proc = subprocess.run(
            ["ffmpeg", "-nostdin", "-i", video_path, "-vf", vf,
             "-frames:v", "1", "-q:v", "4", "-f", "image2", "-c:v", "mjpeg",
             "-loglevel", "error", "pipe:1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=120,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None

    return {
        "meta": {"available": True, "count": n, "gridCols": cols, "gridRows": rows,
                 "cellW": cell_w, "cellH": cell_h, "interval": interval, "duration": duration},
        "jpeg": proc.stdout,
    }


def _scrub_video_path(v: int | None) -> str:
    queue = getattr(app.state, "queue", [])
    idx   = getattr(app.state, "current_index", 0)
    if v is not None and 0 <= v < len(queue):
        idx = v
    entry = queue[idx] if queue and 0 <= idx < len(queue) else {}
    return entry.get("video", "")


@app.get("/scrub")
async def scrub_meta(v: int | None = None):
    """Layout for the hover thumbnails. Builds the sprite lazily (off the event
    loop) the first time it's asked for, then reuses it from memory."""
    from fastapi import Response
    import json as _json
    # Thumbnails are on by default; --no-thumbnails turns the whole thing off.
    if not getattr(app.state, "thumbnails", True):
        return Response(content='{"available": false}', media_type="application/json")
    video_path = _scrub_video_path(v)
    if not video_path or not os.path.exists(video_path):
        return Response(content='{"available": false}', media_type="application/json")
    if video_path not in _scrub_cache:
        loop = asyncio.get_event_loop()
        _scrub_cache[video_path] = await loop.run_in_executor(None, _build_scrub_sprite, video_path)
    built = _scrub_cache.get(video_path)
    if not built:
        return Response(content='{"available": false}', media_type="application/json")
    meta = dict(built["meta"])
    meta["sprite"] = f"/scrub_sprite?v={v if v is not None else 0}"
    return Response(content=_json.dumps(meta), media_type="application/json")


@app.get("/scrub_sprite")
async def scrub_sprite(v: int | None = None):
    from fastapi import Response, HTTPException
    built = _scrub_cache.get(_scrub_video_path(v))
    if not built:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=built["jpeg"], media_type="image/jpeg")


def _origin_allowed(origin: str | None, host_header: str | None = None) -> bool:
    """Reject cross-site WebSocket hijacking while allowing localhost and LAN same-origin."""
    if not origin:
        return True  # non-browser clients / test harness send no Origin
    try:
        origin_host = urlparse(origin).hostname
    except ValueError:
        return False
    if origin_host in {"localhost", "127.0.0.1"}:
        return True
    # Same-origin: the page was served by THIS server. Covers LAN mode
    # (--host 0.0.0.0), where the Origin host is the server's own LAN IP.
    if host_header and origin_host == host_header.split(":")[0]:
        return True
    return False

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    Streams ASCII frames for every video in the queue.
    Advances to the next entry automatically when a video ends.
    Loops back to the start if --loop is set.
    """
    # ── Origin Check (prevents cross-site WebSocket hijacking) ──
    origin = websocket.headers.get("origin")
    if not _origin_allowed(origin, websocket.headers.get("host")):
        await websocket.close(code=1008)
        return

    await websocket.accept()

    # Opt-in adaptive codec (raw/zlib/delta). Legacy clients omit it and get
    # the original uncompressed binary protocol, byte-for-byte unchanged.
    adaptive = websocket.query_params.get("codec") == "adaptive"
    tolerance = getattr(app.state, "tolerance", 0)  # lossy colour drift budget

    queue = getattr(app.state, "queue", [])
    loop  = getattr(app.state, "loop", False)

    if not queue:
        await websocket.send_text("Error: No video in queue!")
        await websocket.close()
        return

    queue_index = 0  # local index; advances through the queue

    try:
        while True:
            entry       = queue[queue_index]
            video_path  = entry["video"]
            render_mode = entry.get("mode", 1)
            pixel_mode  = entry.get("pixel", False)
            gp_mode     = entry.get("GP", False)
            cc_adaptive = entry.get("CC_adaptive", False)
            cc_mode     = entry.get("CC", False) or cc_adaptive
            zw_mode     = entry.get("ZW", False)
            defend_mode = entry.get("defend", False)
            payload_arg = entry.get("payload", "payload.txt")
            cols        = entry.get("cols", 200)
            rows_cfg    = entry.get("rows", 0)

            # IMPORTANT: Update current_index BEFORE sending INIT so that
            # when the client reloads /audio in response to INIT, the endpoint
            # already serves the correct video's audio.
            app.state.current_index = queue_index

            print(f"[PLAYING] ({queue_index + 1}/{len(queue)}) {video_path}  "
                  f"mode={render_mode}  pixel={pixel_mode}  vol={entry['vol']}")

            # ── Auto-calculate rows if not specified ──
            try:
                vid_w, vid_h = get_video_dimensions(video_path)
            except FileNotFoundError:
                await websocket.send_text(f"Error: '{video_path}' not found!")
                queue_index += 1
                if queue_index >= len(queue):
                    if loop:
                        queue_index = 0
                    else:
                        break
                continue

            if rows_cfg == 0:
                rows = calc_auto_rows(cols, vid_w, vid_h, pixel_mode)
                print(f"[AUTO] {vid_w}x{vid_h} -> grid {cols}x{rows}")
            else:
                rows = rows_cfg

            try:
                decoder = VideoDecoder(video_path, cols, rows, skip_gray=pixel_mode)
            except FileNotFoundError:
                await websocket.send_text(f"Error: '{video_path}' not found!")
                queue_index += 1
                if queue_index >= len(queue):
                    if loop:
                        queue_index = 0
                    else:
                        break
                continue

            mapper       = AsciiMapper()
            source_fps   = decoder.fps
            MAX_FPS      = 30
            char_byte_lut= np.array([ord(c) for c in mapper._lut], dtype=np.uint8)
            qb           = {5: 0, 4: 2, 3: 3, 2: 5}.get(render_mode, 0)

            # ── FPS DECIMATION ──
            # If source > 30 FPS, skip every Nth frame using grab() (no decode).
            # This halves CPU load for 60 FPS sources.
            if source_fps > MAX_FPS:
                skip_n = round(source_fps / MAX_FPS)  # e.g. 60/30 = 2
                effective_fps = source_fps / skip_n
            else:
                skip_n = 1
                effective_fps = source_fps
            frame_t = 1.0 / effective_fps

            duration = decoder.frame_count / decoder.fps if decoder.fps > 0 else 0
            puzzles = entry.get("puzzles", 4)
            await websocket.send_text(f"INIT:{effective_fps}:{render_mode}:{cols}:{rows}:{int(pixel_mode)}:{queue_index}:{duration:.3f}:{puzzles}:{int(gp_mode)}:{int(cc_mode)}:{int(zw_mode)}:{int(cc_adaptive)}")
            if skip_n > 1:
                print(f"[FPS CAP] {source_fps} FPS -> {effective_fps} FPS (skip every {skip_n} frames)")

            frame_buf = np.empty((rows, cols, 4), dtype=np.uint8) if render_mode > 1 else None

            import struct
            import time
            start_time = asyncio.get_event_loop().time()
            bw_start_time = time.time()
            bw_bytes_sent = 0
            bw_raw_bytes = 0
            debug_mode = getattr(app.state, "debug", False)
            frame_index = 0
            prev_frame = None  # previous framebuffer snapshot for delta coding

            # Pre-allocate send buffer WITH header space to avoid per-frame concat
            # Read steganography payload
            # ── Stego Setup ──
            secret_msg = b""
            if gp_mode or cc_mode or zw_mode:
                try:
                    payload_candidate = resolve_video_path(payload_arg or "payload.txt")
                    if os.path.exists(payload_candidate):
                        with open(payload_candidate, "rb") as f:
                            raw_payload = f.read()
                        payload_name = os.path.basename(payload_candidate)
                        header = f"{payload_name}|{len(raw_payload)}|".encode('utf-8')
                    else:
                        raw_payload = b"RedBytes Steganography Verification OK\n"
                        header = f"verify.txt|{len(raw_payload)}|".encode('utf-8')
                    secret_msg = header + raw_payload
                except Exception as e:
                    print(f"[STEGO] Payload init fallback: {e}")
                    raw_payload = b"RedBytes Stego Verification OK\n"
                    secret_msg = f"verify.txt|{len(raw_payload)}|".encode('utf-8') + raw_payload
            
            secret_bits = np.unpackbits(np.frombuffer(secret_msg, dtype=np.uint8)) if len(secret_msg) > 0 else np.array([], dtype=np.uint8)
            total_secret_bits = len(secret_bits)
            rng = np.random.default_rng() if defend_mode else None
            adaptive_cursor = [0]  # mutable cursor for variable-capacity --CC-adaptive frames

            def _slice_secret_bits(fi: int, capacity: int) -> np.ndarray:
                """Return the contiguous bit slice for frame `fi`, restarting cleanly on bit 0."""
                if total_secret_bits <= 0 or capacity <= 0:
                    return np.empty(0, dtype=np.uint8)
                frames_needed = math.ceil(total_secret_bits / capacity)
                cycle_frame = fi % frames_needed
                start_bit = cycle_frame * capacity
                end_bit = min(start_bit + capacity, total_secret_bits)
                return secret_bits[start_bit:end_bit]

            def _slice_adaptive_bits(n_active: int) -> np.ndarray:
                """Consume up to n_active bits sequentially across variable-capacity frames."""
                if total_secret_bits <= 0 or n_active <= 0:
                    return np.empty(0, dtype=np.uint8)
                start = adaptive_cursor[0]
                end = min(start + n_active, total_secret_bits)
                chunk = secret_bits[start:end]
                adaptive_cursor[0] = 0 if end >= total_secret_bits else end
                return chunk

            # Pre-build ZW invisible string once (avoid rebuilding every frame)
            zw_cached_payload = ""
            if zw_mode and total_secret_bits > 0 and not defend_mode:
                zw_cached_payload = "".join('\u200B' if b else '\u200C' for b in secret_bits)
                print(f"[ZW] Cached {total_secret_bits} bits as {len(zw_cached_payload)} zero-width chars ({len(zw_cached_payload) * 3} bytes/frame extra)")
            elif zw_mode and defend_mode:
                print("[DEFEND] Zero-Width Unicode injection neutralized.")

            if pixel_mode:
                # Zero-Copy Pixel: 4-byte header + raw BGR (3 bytes per pixel)
                pixel_send_buf = bytearray(4 + rows * cols * 3)
            elif render_mode > 1:
                # ASCII Color: 4-byte header + [char,R,G,B] per pixel
                ascii_send_buf = bytearray(4 + rows * cols * 4)

            cmd_queue = asyncio.Queue()
            is_paused = False

            async def receive_commands():
                try:
                    while True:
                        msg = await websocket.receive_json()
                        await cmd_queue.put(msg)
                except Exception:
                    pass
            
            receive_task = asyncio.create_task(receive_commands())

            raw_frame_num = 0

            # ── THREAD-OFFLOADED FRAME PRODUCER ──
            # Bundles ALL CPU work (decode + process + encode) into one
            # closure that runs in a thread pool, keeping the asyncio
            # event loop 100% free for I/O (WebSocket send) and timing.
            def produce(pf, fi):
                """Decode, process, encode one frame. Returns None on EOF.
                pf = prev_frame, fi = frame_index."""
                for _ in range(skip_n - 1):
                    if not decoder.grab():
                        return None
                try:
                    gray_frame, bgr_frame = next(decoder)
                except StopIteration:
                    return None

                if pixel_mode:
                    if gp_mode and total_secret_bits > 0:
                        # Capacity is rows * cols pixels. Blue channel LSB.
                        chunk_bits = _slice_secret_bits(fi, rows * cols)
                        n_bits = len(chunk_bits)
                        flat_pixels = bgr_frame.reshape(-1, 3)
                        if len(flat_pixels) >= n_bits and n_bits > 0:
                            flat_pixels[:n_bits, 0] = (flat_pixels[:n_bits, 0] & 0xFE) | chunk_bits

                    if defend_mode:
                        # Anti-Stego: Neutralize Blue channel LSB across all pixels
                        bgr_frame[:, :, 0] &= 0xFE

                    raw_sz = 4 + rows * cols * 3
                    struct.pack_into(">I", pixel_send_buf, 0, fi)
                    pixel_send_buf[4:] = bgr_frame.tobytes()
                    buf = bytes(pixel_send_buf)
                    return ('bytes', buf, pf, raw_sz, len(buf))
                else:
                    indices = mapper.gray_to_indices(gray_frame)

                    if cc_mode and total_secret_bits > 0:
                        flat_indices = indices.ravel()
                        if cc_adaptive:
                            # Adaptive CC: skip homogeneous dark background cells (index <= 1).
                            # Invariant: (idx & 0xFE) | bit >= 2 whenever idx >= 2.
                            active_pos = np.flatnonzero(flat_indices > 1)
                            chunk_bits = _slice_adaptive_bits(len(active_pos))
                            n_bits = len(chunk_bits)
                            if n_bits > 0:
                                pos = active_pos[:n_bits]
                                flat_indices[pos] = (flat_indices[pos] & 0xFE) | chunk_bits
                        else:
                            chunk_bits = _slice_secret_bits(fi, rows * cols)
                            n_bits = len(chunk_bits)
                            if len(flat_indices) >= n_bits and n_bits > 0:
                                flat_indices[:n_bits] = (flat_indices[:n_bits] & 0xFE) | chunk_bits

                    if defend_mode:
                        # Anti-Stego: Random 1-bit parity jitter across equal-density pairs
                        jitter = rng.integers(0, 2, size=indices.shape, dtype=np.uint8)
                        indices = (indices & 0xFE) | jitter

                    if render_mode == 1:
                        char_matrix = mapper._lut[indices]
                        lines = [''.join(row) for row in char_matrix]
                        
                        zw_payload = ""
                        if zw_mode and zw_cached_payload:
                            zw_payload = zw_cached_payload

                        payload = f"{fi}\n" + '\n'.join(lines) + zw_payload
                        sz = len(payload.encode('utf-8'))
                        return ('text', payload, pf, sz, sz)
                    else:
                        char_codes = char_byte_lut[indices]
                        rgb = bgr_frame[:, :, ::-1]
                        if qb > 0:
                            rgb = (rgb >> qb) << qb
                        frame_buf[:, :, 0] = char_codes
                        frame_buf[:, :, 1:] = rgb
                        raw_sz = 4 + rows * cols * 4
                        if adaptive:
                            msg, npf = encode_frame(
                                frame_buf.copy(), pf, fi, 3, tolerance)
                            return ('bytes', msg, npf, raw_sz, len(msg))
                        else:
                            struct.pack_into(">I", ascii_send_buf, 0, fi)
                            ascii_send_buf[4:] = frame_buf.tobytes()
                            buf = bytes(ascii_send_buf)
                            return ('bytes', buf, pf, raw_sz, len(buf))

            _loop = asyncio.get_event_loop()

            try:
                while True:
                    while not cmd_queue.empty():
                        msg = cmd_queue.get_nowait()
                        if msg.get("type") == "pause":
                            is_paused = msg.get("paused", False)
                            if not is_paused:
                                start_time = _loop.time() - (frame_index * frame_t)
                                bw_start_time = time.time()
                        elif msg.get("type") == "seek":
                            target_sec = float(msg.get("time", 0))
                            decoder.seek(target_sec)
                            prev_frame = None
                            frame_index = int(target_sec * effective_fps)
                            start_time = _loop.time() - (frame_index * frame_t)
                            bw_start_time = time.time()

                    if is_paused:
                        await asyncio.sleep(0.1)
                        continue

                    # ALL CPU work in thread pool — event loop stays 100% free
                    result = await _loop.run_in_executor(
                        None, produce, prev_frame, frame_index)

                    if result is None:
                        break

                    send_type, data, prev_frame, raw_size, wire_size = result

                    if send_type == 'text':
                        await websocket.send_text(data)
                    else:
                        await websocket.send_bytes(data)

                    bw_bytes_sent += wire_size
                    bw_raw_bytes += raw_size

                    current_time = time.time()
                    if debug_mode and current_time - bw_start_time >= 1.0:
                        raw_kbps = bw_raw_bytes / 1024
                        wire_kbps = bw_bytes_sent / 1024
                        ratio = raw_kbps / wire_kbps if wire_kbps > 0 else 0
                        print(f"[BW] RAW: {raw_kbps:.1f} KB/s | WIRE: {wire_kbps:.1f} KB/s | {ratio:.1f}x compression")
                        bw_start_time = current_time
                        bw_bytes_sent = 0
                        bw_raw_bytes = 0

                    elapsed = _loop.time() - start_time
                    wait = (frame_index * frame_t) - elapsed
                    if wait > 0:
                        await asyncio.sleep(wait)

                    frame_index += 1

            finally:
                receive_task.cancel()
                decoder.release()

            # Video finished → advance queue
            queue_index += 1
            if queue_index >= len(queue):
                if loop:
                    print("[LOOP] Restarting queue from the beginning.")
                    queue_index = 0
                else:
                    print("[DONE] All videos finished.")
                    break

    except (WebSocketDisconnect, ConnectionClosed, RuntimeError):
        print("Client disconnected from the stream.")


ASCII_LOGO = "\033[31m" + r"""
  ____          _ ____        _            
 |  _ \ ___  __| | __ ) _   _| |_ ___  ___ 
 | |_) / _ \/ _` |  _ \| | | | __/ _ \/ __|
 |  _ <  __/ (_| | |_) | |_| | ||  __/\__ \
 |_| \_\___|\__,_|____/ \__, |\__\___||___/
                        |___/              
""" + "\033[0m"

HELP_TEXT = "\033[1;37m" + """
╔═══════════════════════════════════════════════════╗
║               REDBYTES  —  COMMANDS               ║
╠═══════════════════════════════════════════════════╣
║                                                   ║
║  \033[36m/help\033[1;37m      Show this help message               ║
║  \033[36m/status\033[1;37m    Show current server & playback info  ║
║  \033[36m/quit\033[1;37m      Stop the server and exit             ║
║                                                   ║
╠═══════════════════════════════════════════════════╣
║             CLI LAUNCH OPTIONS                    ║
╠═══════════════════════════════════════════════════╣
║                                                   ║
║  \033[33m─── Source ───\033[1;37m                                  ║
║  \033[32mvideo\033[1;37m          Path to a single video file      ║
║  \033[32m--playlist\033[1;37m     JSON playlist file               ║
║  \033[32m--folder\033[1;37m       Play all videos in a folder      ║
║                                                   ║
║  \033[33m─── Render ───\033[1;37m                                  ║
║  \033[32m--mode\033[1;37m  \033[35m1-5\033[1;37m    Color quality                    ║
║     1=B&W  2=512c  3=32Kc  4=262Kc  5=16M        ║
║  \033[32m--pixel\033[1;37m        Pixel block mode (with mode 2-5) ║
║  \033[32m--cols\033[1;37m  \033[35mN\033[1;37m      Grid columns  (default: 200)     ║
║  \033[32m--rows\033[1;37m  \033[35mN\033[1;37m      Grid rows     (default: auto)    ║
║                                                   ║
║  \033[33m─── Steganography & Defense ───\033[1;37m                 ║
║  \033[32m--GP\033[1;37m           Ghost Pixels (Blue LSB)          ║
║  \033[32m--CC\033[1;37m           Character Camouflage (Parity)    ║
║  \033[32m--ZW\033[1;37m           Zero-Width Unicode Injection     ║
║  \033[32m--payload\033[1;37m \033[35mFILE\033[1;37m Custom payload file              ║
║  \033[32m--defend\033[1;37m       Enable anti-stego neutralization ║
║                                                   ║
║  \033[33m─── Playback ───\033[1;37m                                ║
║  \033[32m--vol\033[1;37m   \033[35m0-5\033[1;37m    Volume (0=mute, 1=normal, 5=2x)  ║
║  \033[32m--loop\033[1;37m         Loop the playlist infinitely     ║
║  \033[32m--quality\033[1;37m \033[35mlvl\033[1;37m  Codec quality (lossless,low,etc) ║
║                                                   ║
║  \033[33m─── Server ───\033[1;37m                                  ║
║  \033[32m--port\033[1;37m  \033[35mN\033[1;37m      Server port    (default: 8000)    ║
║  \033[32m--debug\033[1;37m        Show bandwidth stats (RAW/WIRE)  ║
║                                                   ║
╚═══════════════════════════════════════════════════╝
""" + "\033[0m"


def print_status():
    """Prints current server status."""
    queue = getattr(app.state, "queue", [])
    idx   = getattr(app.state, "current_index", 0)
    loop  = getattr(app.state, "loop", False)
    cols  = getattr(app.state, "cols", 0)
    rows  = getattr(app.state, "rows", 0)

    print(f"\n\033[1;37m{'═'*55}\033[0m")
    print(f" \033[32m▶\033[0m \033[1mQueue\033[0m      : {len(queue)} video(s)")
    print(f" \033[32m▶\033[0m \033[1mNow Playing\033[0m: {idx + 1}/{len(queue)}")
    if queue and idx < len(queue):
        entry = queue[idx]
        px = ' \033[35m[PIXEL]\033[0m' if entry.get('pixel') else ''
        cols = entry.get('cols', cols)
        rows = entry.get('rows', rows)
        print(f" \033[32m▶\033[0m \033[1mVideo\033[0m      : \033[36m{entry['video']}\033[0m")
        print(f" \033[32m▶\033[0m \033[1mSettings\033[0m   : mode={entry['mode']}{px} vol={entry['vol']}")
    res_str = f"{cols}x{rows}" if rows > 0 else f"{cols}x(auto)"
    print(f" \033[32m▶\033[0m \033[1mResolution\033[0m : {res_str}")
    print(f" \033[32m▶\033[0m \033[1mLoop\033[0m       : {'ON' if loop else 'OFF'}")
    print(f"\033[1;37m{'═'*55}\033[0m\n")


def command_loop(server_thread=None):
    """Interactive command listener — runs in main thread alongside uvicorn.
    Falls back to waiting on server_thread when stdin is non-interactive (daemon/service mode)."""
    import sys
    if not sys.stdin or not sys.stdin.isatty():
        if server_thread is not None:
            server_thread.join()
        return
    print(f" \033[90mType \033[36m/help\033[90m for available commands.\033[0m\n")
    while True:
        try:
            cmd = input().strip().lower()
            if cmd in ('/help', 'help'):
                print(HELP_TEXT)
            elif cmd in ('/status', 'status'):
                print_status()
            elif cmd in ('/quit', 'quit', 'exit'):
                print("\n \033[33m⏹  Shutting down RedBytes...\033[0m\n")
                os._exit(0)
            elif cmd:
                print(f" \033[90mUnknown command: '{cmd}'. Type \033[36m/help\033[90m for options.\033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\n \033[33m⏹  Shutting down RedBytes...\033[0m\n")
            os._exit(0)


if __name__ == "__main__":
    import argparse
    import os
    import threading
    
    # Enable ANSI escape sequences on Windows
    os.system("")

    parser = argparse.ArgumentParser(
        description=f"{ASCII_LOGO}\nRedBytes — Video Stream Steganography & Anti-Steganography Lab\n"
                    "Stream local videos over WebSocket with ASCII/Pixel rendering and covert channel analysis.",
        formatter_class=argparse.RawTextHelpFormatter
    )

    # ── Source ──
    src = parser.add_argument_group('\033[33mSource\033[0m')
    src.add_argument(
        "video",
        nargs="?",
        default="video.mp4",
        help="Single video file to stream"
    )
    src.add_argument(
        "--playlist",
        metavar="FILE",
        default=None,
        help="Path to a playlist JSON file\n"
             "  Format: [{\"video\": \"a.mp4\", \"mode\": 5, \"vol\": 3}, ...]"
    )
    src.add_argument(
        "--folder",
        metavar="DIR",
        default=None,
        help="Path to a folder; plays all videos in filesystem order"
    )

    # ── Render ──
    render = parser.add_argument_group('\033[33mRender\033[0m')
    render.add_argument(
        "--mode",
        type=int, choices=[1, 2, 3, 4, 5], default=1,
        help="Color quality: 1=B&W  2=512c  3=32Kc  4=262Kc  5=16M Ultra"
    )
    render.add_argument(
        "--pixel",
        action="store_true", default=False,
        help="Pixel mode: replaces ASCII characters with colored blocks (combine with --mode 2-5)"
    )
    render.add_argument("--cols", type=int, default=None, help="Grid columns (default: 200 for text, 450 for pixel)")
    render.add_argument("--rows", type=int, default=0, help="Grid rows (default: auto based on aspect ratio)")
    render.add_argument("--puzzles", type=int, default=4, help="Group ASCII characters into NxN blocks for particle effects")

    # ── Steganography & Defense ──
    stego = parser.add_argument_group('\033[35mCharacter Camouflage, Baselines & Defense\033[0m')
    stego.add_argument("--CC-adaptive", action="store_true", default=False, dest="CC_adaptive", help="[Primary] Adaptive CC: Skip homogeneous background cells (index <= 1) to eliminate flicker")
    stego.add_argument("--CC", action="store_true", default=False, help="[Primary] Character Camouflage: 92-glyph LUT parity modulation in ASCII mode")
    stego.add_argument("--GP", action="store_true", default=False, help="[Baseline] Ghost Pixels: Blue-channel LSB steganography in raw pixel mode")
    stego.add_argument("--ZW", action="store_true", default=False, help="[Baseline] Zero-Width Stego: Invisible Unicode chars in Mode 1")
    stego.add_argument("--payload", metavar="FILE", default="payload.txt", help="Custom payload file to embed (default: payload.txt, fallback: built-in verify.txt)")
    stego.add_argument("--defend", action="store_true", default=False, help="Anti-Stego: Neutralize CC (parity jitter), GP (LSB mask), and ZW (strip)")

    # ── Playback ──
    playback = parser.add_argument_group('\033[33mPlayback\033[0m')
    playback.add_argument(
        "--vol",
        type=int, default=1,
        help="Volume 0-5  (0=muted, 1=normal, 5=double)"
    )
    playback.add_argument("--loop", action="store_true", default=False, help="Loop the queue infinitely")
    playback.add_argument(
        "--quality",
        choices=["lossless", "high", "balanced", "low"], default="lossless",
        help="Adaptive-codec colour fidelity (lossless = bit-exact; lower = "
             "smaller stream via lossy temporal delta). Chars always exact."
    )
    playback.add_argument(
        "--no-thumbnails",
        action="store_true", default=False,
        help="Turn off the hover thumbnails on the seek bar (skips building the "
             "preview sprite). The rest of the player still works."
    )

    # ── Server ──
    srv = parser.add_argument_group('\033[33mServer\033[0m')
    srv.add_argument("--host", default="127.0.0.1", help="Bind address (default 127.0.0.1; use 0.0.0.0 to expose on LAN)")
    srv.add_argument("--port", type=int, default=8000, help="Server port (default: 8000)")
    srv.add_argument("--debug", action="store_true", default=False, help="Enable bandwidth debug logging (RAW vs WIRE)")

    args = parser.parse_args()

    # Validate: --pixel requires color mode (2-5)
    if args.pixel and args.mode == 1:
        print("[ERROR] --pixel requires a color mode (--mode 2-5). B&W mode is text-only.")
        exit(1)

    # Validate: --pixel does not support adaptive codec quality flags
    if args.pixel and args.quality != "lossless":
        print("[ERROR] --pixel mode sends raw data and does not support the adaptive codec. Remove the --quality flag.")
        exit(1)

    # Build the queue
    queue = build_queue(args)

    if not queue:
        print("[ERROR] No videos found. Check your --playlist / --folder / video argument.")
        exit(1)

    # Save state
    app.state.queue         = queue
    app.state.current_index = 0
    app.state.loop          = args.loop
    app.state.tolerance     = {"lossless": 0, "high": 4, "balanced": 8, "low": 16}[args.quality]
    app.state.debug         = args.debug
    app.state.thumbnails    = not args.no_thumbnails
    global_default_cols     = args.cols if args.cols is not None else (450 if args.pixel else 200)
    app.state.cols          = global_default_cols
    app.state.rows          = args.rows

    # ── High FPS Warning ──
    high_fps_videos = []
    for entry in queue:
        cap = cv2.VideoCapture(entry['video'])
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            if fps > 35:  # Consider > 35 as high FPS
                high_fps_videos.append((entry['video'], fps))
        cap.release()

    if high_fps_videos:
        print("\n\033[1;33m[WARNING] High FPS Source(s) Detected:\033[0m")
        for vid, fps in high_fps_videos:
            print(f"  - \033[36m{vid}\033[0m is \033[1;31m{fps:.1f} FPS\033[0m")
        print("\033[33mRedBytes is optimized for 24-30 FPS playback.")
        print("High FPS videos will automatically be decimated to ~30 FPS,")
        print("but performance may still drop depending on the system's CPU.")
        print("For optimal performance, we recommend using 30 FPS source videos.\033[0m\n")
        
        while True:
            choice = input("\033[1mDo you want to continue anyway? (y/n): \033[0m").strip().lower()
            if choice == 'y':
                break
            elif choice == 'n':
                print("Exiting...")
                exit(0)

    # ── Startup Banner ──
    print(ASCII_LOGO)
    print(f"\033[1;37m{'='*55}\033[0m")
    print(f" \033[32m>\033[0m \033[1mQueue\033[0m     : {len(queue)} video(s)")
    print(f" \033[32m>\033[0m \033[1mLoop\033[0m      : {'ON' if args.loop else 'OFF'}")
    res_str = f"{global_default_cols}x{args.rows}" if args.rows > 0 else f"{global_default_cols}x(auto)"
    print(f" \033[32m>\033[0m \033[1mResolution\033[0m: {res_str}")
    print(f" \033[32m>\033[0m \033[1mDefault\033[0m   : mode={args.mode} | pixel={'ON' if args.pixel else 'OFF'} | vol={args.vol}")
    print(f"\033[1;37m{'-'*55}\033[0m")
    for i, entry in enumerate(queue, 1):
        px = ' \033[35m[PIXEL]\033[0m' if entry.get('pixel') else ''
        print(f"  {i:2}. \033[36m{entry['video']}\033[0m  (mode={entry['mode']}{px} vol={entry['vol']})")
    print(f"\033[1;37m{'='*55}\033[0m\n")
    print(f" \033[1;32m* Server live ->\033[0m \033[4;36mhttp://localhost:{args.port}\033[0m\n")


    # ── Run server in background thread, command loop in main thread ──
    server_thread = threading.Thread(
        target=uvicorn.run,
        args=(app,),
        kwargs={
            "host": args.host,
            "port": args.port,
            "log_level": "warning",
        },
        daemon=True
    )
    server_thread.start()
    command_loop(server_thread)
