"""
benchmarks/run_benchmarks.py
============================
Reproducible experimental evaluation suite for RedBytes.

Measures:
  1. Capacity, effective covert throughput, and encode latency (GP, CC, ZW).
  2. Character Camouflage (CC) survival & compression under codec.py
     lossy-color tolerance tiers (0, 4, 8, 16).
  3. Steganalysis detectability (adjacent-pair chi-square parity test,
     homogeneous-background flicker rate, luminance MAE) for Clean,
     Naive CC, and Adaptive (non-background) CC.
  4. Anti-steganography (--defend) Bit Error Rate (BER) and latency overhead.

Outputs:
  benchmarks/results.json
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from codec import encode_frame
from engine import AsciiMapper, VideoDecoder


def ensure_test_video(path: Path, frames: int = 120, fps: int = 24, w: int = 640, h: int = 360) -> Path:
    """Create a deterministic, realistic synthetic test video with both textured
    foreground motion and homogeneous dark background regions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return path

    rng = np.random.default_rng(42)
    # Static textured patch to simulate natural scene detail
    noise_tex = rng.integers(30, 220, size=(h // 2, w // 2, 3), dtype=np.uint8)
    noise_tex = cv2.GaussianBlur(noise_tex, (5, 5), 1.2)

    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in range(frames):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        # Top band: pure homogeneous black background (tests background flicker)
        # Middle/bottom: moving textured region + smooth gradient + moving shapes
        y_off = h // 4
        x_shift = (f * 3) % (w // 2)
        rolled = np.roll(noise_tex, x_shift, axis=1)
        img[y_off : y_off + h // 2, w // 4 : w // 4 + w // 2] = rolled

        # Smooth gradient bar on right
        grad = np.linspace(20, 235, h - y_off, dtype=np.uint8)[:, None]
        img[y_off:, 3 * w // 4 :, 0] = grad
        img[y_off:, 3 * w // 4 :, 1] = (grad // 2)
        img[y_off:, 3 * w // 4 :, 2] = 255 - grad

        cx = int(w * 0.5 + math.sin(f * 0.12) * w * 0.28)
        cy = int(h * 0.55 + math.cos(f * 0.09) * h * 0.18)
        cv2.circle(img, (cx, cy), 42, (230, 240, 250), -1)
        cv2.putText(img, f"FRAME {f:03d}", (30, h - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (80, 220, 255), 2)
        out.write(img)
    out.release()
    return path


def chi_square_parity(indices: np.ndarray, n_levels: int = 92) -> tuple[float, int]:
    """
    Pair-of-Values (PoV) Chi-Square statistic across adjacent even/odd LUT pairs
    (2k, 2k+1). High uniformity between paired bins under random payload produces
    a LOW chi-square statistic (close to 0), whereas natural imagery exhibits
    non-uniform pair frequencies (higher chi-square).
    """
    counts = np.bincount(indices.ravel(), minlength=n_levels).astype(np.float64)
    chi2 = 0.0
    active_pairs = 0
    for k in range(0, n_levels - 1, 2):
        even_c = counts[k]
        odd_c = counts[k + 1]
        expected = 0.5 * (even_c + odd_c)
        if expected >= 5.0:
            chi2 += ((even_c - expected) ** 2 + (odd_c - expected) ** 2) / expected
            active_pairs += 1
    return float(chi2), active_pairs


def exp1_capacity_and_latency(video_path: Path, mapper: AsciiMapper) -> dict:
    """Measure per-frame capacity, theoretical 30 FPS bandwidth, and encode latency."""
    rng = np.random.default_rng(101)
    payload_bytes = rng.integers(0, 256, size=4096, dtype=np.uint8).tobytes()
    secret_bits = np.unpackbits(np.frombuffer(payload_bytes, dtype=np.uint8))

    configs = [
        ("GP_450x253", True, 450, 253, "GP"),
        ("CC_200x56", False, 200, 56, "CC"),
        ("CC_160x45", False, 160, 45, "CC"),
        ("ZW_200x56_1KB", False, 200, 56, "ZW"),
    ]
    results = {}
    for name, pixel_mode, cols, rows, tech in configs:
        dec = VideoDecoder(str(video_path), cols, rows, skip_gray=pixel_mode)
        latencies_ms = []
        frame_limit = 60
        zw_bits = secret_bits[: 1024 * 8]  # 1 KB/frame
        zw_str = "".join("\u200b" if b else "\u200c" for b in zw_bits)

        for i, (gray, bgr) in enumerate(dec):
            if i >= frame_limit:
                break
            t0 = time.perf_counter()
            if tech == "GP":
                cap = rows * cols
                n = min(cap, len(secret_bits))
                flat = bgr.reshape(-1, 3)
                flat[:n, 0] = (flat[:n, 0] & 0xFE) | secret_bits[:n]
            elif tech == "CC":
                indices = mapper.gray_to_indices(gray)
                cap = rows * cols
                n = min(cap, len(secret_bits))
                flat = indices.ravel()
                flat[:n] = (flat[:n] & 0xFE) | secret_bits[:n]
                _ = mapper._byte_lut[indices]
            elif tech == "ZW":
                indices = mapper.gray_to_indices(gray)
                chars = mapper._lut[indices]
                _ = "\n".join("".join(r) for r in chars) + zw_str
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        dec.release()

        if tech == "ZW":
            cap_bytes_per_frame = 1024.0
        else:
            cap_bytes_per_frame = (rows * cols) / 8.0

        bw_30fps_kbps = (cap_bytes_per_frame * 30.0) / 1024.0
        results[name] = {
            "technique": tech,
            "grid": f"{cols}x{rows}",
            "capacity_bytes_per_frame": round(cap_bytes_per_frame, 2),
            "throughput_30fps_KB_s": round(bw_30fps_kbps, 2),
            "throughput_30fps_Mbps": round((cap_bytes_per_frame * 8 * 30) / 1e6, 3),
            "mean_encode_ms": round(float(np.mean(latencies_ms)), 3),
            "p95_encode_ms": round(float(np.percentile(latencies_ms, 95)), 3),
        }
    return results


def exp2_codec_survival(video_path: Path, mapper: AsciiMapper) -> dict:
    """Test CC bit-exact survival, compression ratio, and codec side-channel
    impact across Clean, Sparse CC (128 B/frame), and Full CC (1400 B/frame)."""
    cols, rows = 200, 56
    tiers = {"lossless": 0, "high": 4, "balanced": 8, "low": 16}
    regimes = [
        ("clean", 0),
        ("sparse_cc_128B", 128 * 8),
        ("full_cc_1400B", rows * cols),
    ]
    lut_map = np.zeros(128, dtype=np.uint8)
    for idx, ch in enumerate(mapper.DEFAULT_PALETTE):
        lut_map[ord(ch)] = idx

    results = {}
    for regime_name, embed_bits in regimes:
        results[regime_name] = {}
        for tier_name, tol in tiers.items():
            rng = np.random.default_rng(202)
            dec = VideoDecoder(str(video_path), cols, rows, skip_gray=False)
            prev = None
            total_raw = 0
            total_wire = 0
            total_bits = 0
            bit_errors = 0
            mse_sum = 0.0
            mse_frames = 0
            tag_counts = {0: 0, 1: 0, 2: 0}

            for fi, (gray, bgr) in enumerate(dec):
                if fi >= 96:
                    break
                indices = mapper.gray_to_indices(gray)
                if embed_bits > 0:
                    payload_bits = rng.integers(0, 2, size=embed_bits, dtype=np.uint8)
                    indices.ravel()[:embed_bits] = (indices.ravel()[:embed_bits] & 0xFE) | payload_bits

                rgb = bgr[:, :, ::-1]
                frame_buf = np.empty((rows, cols, 4), dtype=np.uint8)
                frame_buf[:, :, 0] = mapper._byte_lut[indices]
                frame_buf[:, :, 1:] = rgb

                msg, shown = encode_frame(frame_buf, prev, fi, level=3, tolerance=tol)
                prev = shown

                tag = msg[4]
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
                total_raw += rows * cols * 4 + 4
                total_wire += len(msg)

                if embed_bits > 0:
                    decoded_bits = lut_map[shown[:, :, 0].ravel()[:embed_bits]] & 1
                    bit_errors += int(np.sum(decoded_bits != payload_bits))
                    total_bits += embed_bits

                diff = frame_buf[:, :, 1:].astype(np.float64) - shown[:, :, 1:].astype(np.float64)
                mse_sum += float(np.mean(diff ** 2))
                mse_frames += 1

            dec.release()
            avg_mse = mse_sum / max(mse_frames, 1)
            psnr = float("inf") if avg_mse == 0 else 10.0 * math.log10((255.0 ** 2) / avg_mse)
            results[regime_name][tier_name] = {
                "tolerance": tol,
                "raw_KB_s_at_24fps": round((total_raw / mse_frames) * 24 / 1024.0, 2),
                "wire_KB_s_at_24fps": round((total_wire / mse_frames) * 24 / 1024.0, 2),
                "compression_ratio": round(total_raw / max(total_wire, 1), 2),
                "cc_ber": 0.0 if total_bits == 0 else round(bit_errors / total_bits, 6),
                "rgb_psnr_db": "inf" if math.isinf(psnr) else round(psnr, 2),
                "frame_tags": {"RAW": tag_counts[0], "ZLIB": tag_counts[1], "DELTA": tag_counts[2]},
            }
    return results


def exp3_steganalysis_and_adaptive_cc(video_path: Path, mapper: AsciiMapper) -> dict:
    """Compare Clean, Naive CC, and Adaptive (non-background) CC on PoV Chi-Square,
    background flicker, luminance distortion, and capacity."""
    cols, rows = 200, 56
    dec = VideoDecoder(str(video_path), cols, rows, skip_gray=False)
    rng = np.random.default_rng(303)

    clean_chi2, naive_chi2, adapt_chi2 = [], [], []
    naive_bg_flips, adapt_bg_flips = [], []
    naive_mae, adapt_mae = [], []
    adapt_capacities = []
    prev_clean = None
    prev_naive = None
    prev_adapt = None
    temporal_flicker_clean, temporal_flicker_naive, temporal_flicker_adapt = [], [], []

    for fi, (gray, _bgr) in enumerate(dec):
        if fi >= 60:
            break
        clean_idx = mapper.gray_to_indices(gray)
        bg_mask = clean_idx <= 1  # Homogeneous dark background cells

        # Naive CC: embeds into every cell sequentially
        naive_bits = rng.integers(0, 2, size=clean_idx.size, dtype=np.uint8)
        naive_idx = (clean_idx.ravel() & 0xFE) | naive_bits
        naive_idx = naive_idx.reshape(clean_idx.shape)

        # Adaptive CC: skips homogeneous dark/flat cells (index <= 1)
        active_mask = clean_idx > 1
        adapt_idx = clean_idx.copy()
        n_active = int(np.sum(active_mask))
        adapt_bits = rng.integers(0, 2, size=n_active, dtype=np.uint8)
        adapt_idx[active_mask] = (adapt_idx[active_mask] & 0xFE) | adapt_bits

        c_stat, _ = chi_square_parity(clean_idx, mapper._n)
        n_stat, _ = chi_square_parity(naive_idx, mapper._n)
        a_stat, _ = chi_square_parity(adapt_idx, mapper._n)
        clean_chi2.append(c_stat)
        naive_chi2.append(n_stat)
        adapt_chi2.append(a_stat)

        bg_count = max(int(np.sum(bg_mask)), 1)
        naive_bg_flips.append(float(np.sum(naive_idx[bg_mask] != clean_idx[bg_mask])) / bg_count)
        adapt_bg_flips.append(float(np.sum(adapt_idx[bg_mask] != clean_idx[bg_mask])) / bg_count)

        # Normalized optical index MAE (out of 91 levels)
        naive_mae.append(float(np.mean(np.abs(naive_idx.astype(np.float64) - clean_idx.astype(np.float64)))) / 91.0)
        adapt_mae.append(float(np.mean(np.abs(adapt_idx.astype(np.float64) - clean_idx.astype(np.float64)))) / 91.0)
        adapt_capacities.append(n_active / 8.0)

        if prev_clean is not None:
            static_bg = bg_mask & (prev_clean <= 1)
            sb = max(int(np.sum(static_bg)), 1)
            temporal_flicker_clean.append(float(np.sum(clean_idx[static_bg] != prev_clean[static_bg])) / sb)
            temporal_flicker_naive.append(float(np.sum(naive_idx[static_bg] != prev_naive[static_bg])) / sb)
            temporal_flicker_adapt.append(float(np.sum(adapt_idx[static_bg] != prev_adapt[static_bg])) / sb)

        prev_clean, prev_naive, prev_adapt = clean_idx, naive_idx, adapt_idx

    dec.release()
    full_cap = (rows * cols) / 8.0
    return {
        "clean": {
            "mean_pov_chi2": round(float(np.mean(clean_chi2)), 2),
            "bg_temporal_flicker_pct": round(float(np.mean(temporal_flicker_clean)) * 100.0, 2),
        },
        "naive_cc": {
            "mean_pov_chi2": round(float(np.mean(naive_chi2)), 2),
            "bg_cell_corruption_pct": round(float(np.mean(naive_bg_flips)) * 100.0, 2),
            "bg_temporal_flicker_pct": round(float(np.mean(temporal_flicker_naive)) * 100.0, 2),
            "luminance_mae_pct": round(float(np.mean(naive_mae)) * 100.0, 3),
            "capacity_bytes_per_frame": round(full_cap, 2),
        },
        "adaptive_cc": {
            "mean_pov_chi2": round(float(np.mean(adapt_chi2)), 2),
            "bg_cell_corruption_pct": round(float(np.mean(adapt_bg_flips)) * 100.0, 2),
            "bg_temporal_flicker_pct": round(float(np.mean(temporal_flicker_adapt)) * 100.0, 2),
            "luminance_mae_pct": round(float(np.mean(adapt_mae)) * 100.0, 3),
            "mean_capacity_bytes_per_frame": round(float(np.mean(adapt_capacities)), 2),
            "capacity_retention_pct": round((float(np.mean(adapt_capacities)) / full_cap) * 100.0, 1),
        },
    }


def exp4_defend_countermeasures(video_path: Path, mapper: AsciiMapper) -> dict:
    """Measure BER and per-frame latency overhead of --defend countermeasures."""
    rng = np.random.default_rng(404)
    # 1. GP Defense (Blue LSB zeroing)
    dec_gp = VideoDecoder(str(video_path), 450, 253, skip_gray=True)
    gp_bers, gp_us = [], []
    for i, (_, bgr) in enumerate(dec_gp):
        if i >= 50:
            break
        cap = 450 * 253
        bits = rng.integers(0, 2, size=cap, dtype=np.uint8)
        bgr.reshape(-1, 3)[:, 0] = (bgr.reshape(-1, 3)[:, 0] & 0xFE) | bits
        t0 = time.perf_counter()
        bgr[:, :, 0] &= 0xFE
        gp_us.append((time.perf_counter() - t0) * 1e6)
        recovered = bgr.reshape(-1, 3)[:, 0] & 1
        gp_bers.append(float(np.mean(recovered != bits)))
    dec_gp.release()

    # 2. CC Defense (1-bit parity jitter)
    dec_cc = VideoDecoder(str(video_path), 200, 56, skip_gray=False)
    cc_bers, cc_us = [], []
    for i, (gray, _) in enumerate(dec_cc):
        if i >= 50:
            break
        idx = mapper.gray_to_indices(gray)
        bits = rng.integers(0, 2, size=idx.size, dtype=np.uint8)
        idx = ((idx.ravel() & 0xFE) | bits).reshape(idx.shape)
        t0 = time.perf_counter()
        jitter = rng.integers(0, 2, size=idx.shape, dtype=np.uint8)
        idx = (idx & 0xFE) | jitter
        cc_us.append((time.perf_counter() - t0) * 1e6)
        recovered = idx.ravel() & 1
        cc_bers.append(float(np.mean(recovered != bits)))
    dec_cc.release()

    # 3. ZW Defense (Regex sanitization)
    zw_pattern = re.compile(r"[\u200B\u200C\u200D\uFEFF]")
    zw_bits = rng.integers(0, 2, size=8192, dtype=np.uint8)
    sample_text = ("@" * 200 + "\n") * 56 + "".join("\u200b" if b else "\u200c" for b in zw_bits)
    zw_us = []
    surviving = 0
    for _ in range(50):
        t0 = time.perf_counter()
        cleaned = zw_pattern.sub("", sample_text)
        zw_us.append((time.perf_counter() - t0) * 1e6)
        surviving = sum(1 for c in cleaned if c in ("\u200b", "\u200c"))

    return {
        "GP_lsb_masking": {
            "mean_ber": round(float(np.mean(gp_bers)), 4),
            "mean_overhead_us": round(float(np.mean(gp_us)), 1),
            "header_destroyed": True,
        },
        "CC_parity_jitter": {
            "mean_ber": round(float(np.mean(cc_bers)), 4),
            "mean_overhead_us": round(float(np.mean(cc_us)), 1),
            "header_destroyed": True,
        },
        "ZW_unicode_strip": {
            "surviving_bits": surviving,
            "removal_rate_pct": 100.0 if surviving == 0 else 0.0,
            "mean_overhead_us": round(float(np.mean(zw_us)), 1),
        },
    }


def _generate_scene_frames(profile: str, frames: int = 48, cols: int = 200, rows: int = 56) -> list[tuple[np.ndarray, np.ndarray]]:
    """Deterministically generate (gray, bgr) frame sequences for 4 distinct scene profiles."""
    rng = np.random.default_rng({"dark_low_motion": 501, "high_texture_motion": 502,
                                 "terminal_ui_screen": 503, "geometric_high_contrast": 504}[profile])
    seq = []
    base_tex = cv2.GaussianBlur(rng.integers(25, 235, size=(rows, cols, 3), dtype=np.uint8), (3, 3), 0.9)

    for f in range(frames):
        bgr = np.zeros((rows, cols, 3), dtype=np.uint8)
        if profile == "dark_low_motion":
            # ~75% homogeneous dark background + small slow-moving orb
            cx = int(cols * 0.5 + math.sin(f * 0.08) * cols * 0.15)
            cy = int(rows * 0.5 + math.cos(f * 0.06) * rows * 0.15)
            cv2.circle(bgr, (cx, cy), 14, (190, 210, 230), -1)
            cv2.circle(bgr, (cx + 18, cy - 6), 8, (90, 140, 200), -1)
        elif profile == "high_texture_motion":
            # Full-frame multi-frequency moving texture
            bgr = np.roll(np.roll(base_tex, f * 2, axis=1), f, axis=0)
        elif profile == "terminal_ui_screen":
            # Simulated dark terminal / monitoring UI with text bands & status bar
            bgr[0:4, :] = (45, 55, 65)  # top bar
            bgr[rows - 3 :, :] = (40, 50, 60)  # bottom bar
            for r in range(6, rows - 5, 4):
                w_line = int(cols * (0.35 + 0.45 * ((r * 7 + f * 3) % 11) / 10.0))
                bgr[r : r + 2, 4 : min(cols - 4, w_line)] = (160, 220, 170)
            # Moving highlight bar
            hl = 6 + ((f // 2) % 10) * 4
            if hl + 2 < rows - 5:
                bgr[hl : hl + 2, 4 : cols - 10] = (220, 230, 250)
        elif profile == "geometric_high_contrast":
            # High-contrast gradients and sharp moving rectangles/circles
            grad = np.linspace(0, 255, cols, dtype=np.uint8)[None, :]
            bgr[rows // 3 :, :, 0] = np.roll(grad, f * 4, axis=1)
            bgr[rows // 3 :, :, 2] = 255 - np.roll(grad, f * 4, axis=1)
            rx = (f * 5) % (cols - 40)
            cv2.rectangle(bgr, (rx, 4), (rx + 36, rows - 6), (240, 240, 240), 2)
            cv2.circle(bgr, (cols - rx - 15, rows // 2), 16, (255, 180, 60), -1)

        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        seq.append((gray, bgr))
    return seq


def exp5_multi_scene_validation(mapper: AsciiMapper) -> dict:
    """Validate Clean, Naive CC, and Adaptive CC across 4 independent scene profiles."""
    cols, rows = 200, 56
    full_cap = (rows * cols) / 8.0
    lut_map = np.zeros(128, dtype=np.uint8)
    for idx, ch in enumerate(mapper.DEFAULT_PALETTE):
        lut_map[ord(ch)] = idx

    profiles = ["dark_low_motion", "high_texture_motion", "terminal_ui_screen", "geometric_high_contrast"]
    out = {}

    for prof in profiles:
        seq = _generate_scene_frames(prof, frames=48, cols=cols, rows=rows)
        rng = np.random.default_rng(600)
        c_chi2, n_chi2, a_chi2 = [], [], []
        n_flicker, a_flicker, c_flicker = [], [], []
        a_caps = []
        prev_c = prev_n = prev_a = None
        prev_shown = None
        codec_bit_errors = 0
        codec_total_bits = 0

        for fi, (gray, bgr) in enumerate(seq):
            clean_idx = mapper.gray_to_indices(gray)
            bg_mask = clean_idx <= 1

            # Naive CC
            nbits = rng.integers(0, 2, size=clean_idx.size, dtype=np.uint8)
            naive_idx = ((clean_idx.ravel() & 0xFE) | nbits).reshape(clean_idx.shape)

            # Adaptive CC (idx > 1)
            active_mask = clean_idx > 1
            n_active = int(np.sum(active_mask))
            abits = rng.integers(0, 2, size=n_active, dtype=np.uint8)
            adapt_idx = clean_idx.copy()
            adapt_idx[active_mask] = (adapt_idx[active_mask] & 0xFE) | abits

            # Verify Adaptive CC survives codec.py at tolerance=16
            fb = np.empty((rows, cols, 4), dtype=np.uint8)
            fb[:, :, 0] = mapper._byte_lut[adapt_idx]
            fb[:, :, 1:] = bgr[:, :, ::-1]
            _, shown = encode_frame(fb, prev_shown, fi, level=3, tolerance=16)
            prev_shown = shown
            dec_lut = lut_map[shown[:, :, 0].ravel()]
            dec_bits = dec_lut[dec_lut > 1] & 1
            codec_bit_errors += int(np.sum(dec_bits != abits))
            codec_total_bits += n_active

            c_chi2.append(chi_square_parity(clean_idx, mapper._n)[0])
            n_chi2.append(chi_square_parity(naive_idx, mapper._n)[0])
            a_chi2.append(chi_square_parity(adapt_idx, mapper._n)[0])
            a_caps.append(n_active / 8.0)

            if prev_c is not None:
                static_bg = bg_mask & (prev_c <= 1)
                sb = int(np.sum(static_bg))
                if sb > 0:
                    c_flicker.append(float(np.sum(clean_idx[static_bg] != prev_c[static_bg])) / sb)
                    n_flicker.append(float(np.sum(naive_idx[static_bg] != prev_n[static_bg])) / sb)
                    a_flicker.append(float(np.sum(adapt_idx[static_bg] != prev_a[static_bg])) / sb)

            prev_c, prev_n, prev_a = clean_idx, naive_idx, adapt_idx

        out[prof] = {
            "clean_pov_chi2": round(float(np.mean(c_chi2)), 2),
            "naive_cc_pov_chi2": round(float(np.mean(n_chi2)), 2),
            "adaptive_cc_pov_chi2": round(float(np.mean(a_chi2)), 2),
            "clean_bg_flicker_pct": round(float(np.mean(c_flicker)) * 100.0, 2) if c_flicker else 0.0,
            "naive_bg_flicker_pct": round(float(np.mean(n_flicker)) * 100.0, 2) if n_flicker else 0.0,
            "adaptive_bg_flicker_pct": round(float(np.mean(a_flicker)) * 100.0, 2) if a_flicker else 0.0,
            "adaptive_capacity_B_frame": round(float(np.mean(a_caps)), 2),
            "adaptive_capacity_retention_pct": round((float(np.mean(a_caps)) / full_cap) * 100.0, 1),
            "adaptive_cc_codec_tol16_ber": round(codec_bit_errors / max(codec_total_bits, 1), 6),
        }
    return out


def main() -> None:
    video_path = ensure_test_video(ROOT / "videos" / "benchmark_scene.mp4")
    mapper = AsciiMapper()

    results = {
        "exp1_capacity_and_latency": exp1_capacity_and_latency(video_path, mapper),
        "exp2_codec_survival": exp2_codec_survival(video_path, mapper),
        "exp3_steganalysis_and_adaptive_cc": exp3_steganalysis_and_adaptive_cc(video_path, mapper),
        "exp4_defend_countermeasures": exp4_defend_countermeasures(video_path, mapper),
        "exp5_multi_scene_validation": exp5_multi_scene_validation(mapper),
    }

    out_path = ROOT / "benchmarks" / "results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
