"""
benchmarks/glyph_analysis.py
============================
Quantitative optical-density and 46-pair perceptual similarity analysis
for RedBytes' 92-character ASCII LUT (AsciiMapper.DEFAULT_PALETTE).

Measures (per monospace font):
  - Per-glyph ink density (normalized foreground coverage in [0, 1])
  - Spearman rank correlation between palette order and measured ink density
  - 46 adjacent parity-pair metrics: |delta_density|, pixel L1, and SSIM
  - Comparison against a font-calibrated density-sorted LUT

Outputs:
  benchmarks/glyph_metrics.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import AsciiMapper


def _find_fonts() -> dict[str, str]:
    """Locate available monospace TrueType fonts across Windows/Linux/macOS."""
    candidates = {
        "Courier New": [
            "C:/Windows/Fonts/cour.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/Courier_New.ttf",
            "/System/Library/Fonts/Supplemental/Courier New.ttf",
        ],
        "Consolas": [
            "C:/Windows/Fonts/consola.ttf",
        ],
        "DejaVu Sans Mono": [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
        ],
    }
    found = {}
    for name, paths in candidates.items():
        for p in paths:
            if os.path.exists(p):
                found[name] = p
                break
    return found


def render_glyphs_pil(palette: list[str], font_path: str, cell_w: int = 24, cell_h: int = 40, font_size: int = 32) -> np.ndarray:
    """Render each glyph onto a normalized [0, 1] float64 grayscale cell bitmap."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(font_path, font_size)
    bitmaps = np.zeros((len(palette), cell_h, cell_w), dtype=np.float64)
    for i, ch in enumerate(palette):
        img = Image.new("L", (cell_w, cell_h), 0)
        draw = ImageDraw.Draw(img)
        draw.text((2, 2), ch, fill=255, font=font)
        bitmaps[i] = np.asarray(img, dtype=np.float64) / 255.0
    return bitmaps


def compute_ssim(img1: np.ndarray, img2: np.ndarray) -> float:
    """Compute SSIM between two [0, 1] float64 glyph bitmaps."""
    c1 = 0.01 ** 2
    c2 = 0.03 ** 2
    mu1 = cv2.GaussianBlur(img1, (5, 5), 1.0)
    mu2 = cv2.GaussianBlur(img2, (5, 5), 1.0)
    mu1_sq = mu1 * mu1
    mu2_sq = mu2 * mu2
    mu1_mu2 = mu1 * mu2
    sigma1_sq = cv2.GaussianBlur(img1 * img1, (5, 5), 1.0) - mu1_sq
    sigma2_sq = cv2.GaussianBlur(img2 * img2, (5, 5), 1.0) - mu2_sq
    sigma12 = cv2.GaussianBlur(img1 * img2, (5, 5), 1.0) - mu1_mu2

    num = (2.0 * mu1_mu2 + c1) * (2.0 * sigma12 + c2)
    den = (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    return float(np.mean(num / np.maximum(den, 1e-12)))


def spearman_corr(x: np.ndarray, y: np.ndarray) -> float:
    """Compute Spearman rank correlation without scipy."""
    rx = np.argsort(np.argsort(x)).astype(np.float64)
    ry = np.argsort(np.argsort(y)).astype(np.float64)
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt(np.sum(rx ** 2) * np.sum(ry ** 2)))
    return float(np.sum(rx * ry) / denom) if denom > 0 else 0.0


def evaluate_lut(palette: list[str], bitmaps: np.ndarray) -> dict:
    """Compute per-glyph densities and 46-pair similarity metrics for a given ordering."""
    densities = bitmaps.mean(axis=(1, 2))
    rho = spearman_corr(np.arange(len(palette)), densities)

    pair_deltas = []
    pair_ssims = []
    pair_l1s = []
    pair_details = []

    for k in range(0, len(palette), 2):
        d0, d1 = float(densities[k]), float(densities[k + 1])
        delta = abs(d1 - d0)
        ssim = compute_ssim(bitmaps[k], bitmaps[k + 1])
        l1 = float(np.mean(np.abs(bitmaps[k] - bitmaps[k + 1])))
        pair_deltas.append(delta)
        pair_ssims.append(ssim)
        pair_l1s.append(l1)
        pair_details.append({
            "pair_index": k // 2,
            "even_char": palette[k],
            "odd_char": palette[k + 1],
            "even_density": round(d0, 5),
            "odd_density": round(d1, 5),
            "abs_density_delta": round(delta, 5),
            "ssim": round(ssim, 4),
            "pixel_l1": round(l1, 5),
        })

    return {
        "spearman_density_rank": round(rho, 4),
        "density_range": [round(float(densities.min()), 5), round(float(densities.max()), 5)],
        "mean_pair_density_delta": round(float(np.mean(pair_deltas)), 5),
        "median_pair_density_delta": round(float(np.median(pair_deltas)), 5),
        "max_pair_density_delta": round(float(np.max(pair_deltas)), 5),
        "mean_pair_ssim": round(float(np.mean(pair_ssims)), 4),
        "mean_pair_pixel_l1": round(float(np.mean(pair_l1s)), 5),
        "pairs": pair_details,
    }


def main() -> None:
    palette = AsciiMapper.DEFAULT_PALETTE
    fonts = _find_fonts()
    if not fonts:
        raise RuntimeError("No TrueType monospace fonts found on this system.")

    report = {"palette_length": len(palette), "num_pairs": len(palette) // 2, "fonts": {}}

    for font_name, font_path in fonts.items():
        bitmaps = render_glyphs_pil(palette, font_path)
        default_eval = evaluate_lut(palette, bitmaps)

        # Build font-calibrated LUT sorted strictly by measured ink density
        densities = bitmaps.mean(axis=(1, 2))
        order = np.argsort(densities, kind="stable")
        cal_palette = [palette[i] for i in order]
        cal_bitmaps = bitmaps[order]
        cal_eval = evaluate_lut(cal_palette, cal_bitmaps)

        # Compact summary (keep full 46-pair list for Courier New only to keep JSON crisp)
        report["fonts"][font_name] = {
            "default_lut": {k: v for k, v in default_eval.items() if k != "pairs"},
            "calibrated_lut": {k: v for k, v in cal_eval.items() if k != "pairs"},
            "calibrated_palette_str": "".join(cal_palette),
        }
        if font_name == "Courier New":
            report["fonts"][font_name]["default_lut_pairs"] = default_eval["pairs"]

    out_path = ROOT / "benchmarks" / "glyph_metrics.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    # Print concise summary
    for fname, data in report["fonts"].items():
        print(f"=== {fname} ===")
        print("  Default LUT   :", data["default_lut"])
        print("  Calibrated LUT:", data["calibrated_lut"])


if __name__ == "__main__":
    main()
