"""
braille_cc.py
=============
Generalization Proof-of-Concept: Printable-Glyph Parity Modulation over
Unicode Braille Terminal Charts (U+2800-U+28FF).

Demonstrates that RedBytes' Character Camouflage primitive is not limited to
ASCII video streams: live observability sparklines, CPU/memory plots (e.g.,
btop/gnuplot), and TUI dashboards rendered with Braille characters can carry
covert payloads with zero control/zero-width characters.

Encoding Invariant (Zero Side Metadata):
  Each Braille code point is 0x2800 + mask (8-bit dot pattern).
  For every active plot cell with (mask & 0x7F) != 0, we modulate dot 8
  (bit 7, 0x80) to carry one secret bit:
      mask' = (mask & 0x7F) | (bit << 7)
  Because (mask' & 0x7F) == (mask & 0x7F) != 0, sender and receiver agree
  deterministically on all active cells with zero extra metadata, while
  changing at most 1 of 8 micro-dots per cell.

Usage:
    python braille_cc.py
"""

from __future__ import annotations

import math
import re
import numpy as np

BRAILLE_BASE = 0x2800
ZW_SANITIZER = re.compile(r"[\u200B\u200C\u200D\uFEFF]")


def render_braille_chart(width_chars: int = 60, height_chars: int = 12, phase: float = 0.0) -> str:
    """Render a synthetic live CPU/telemetry waveform chart using Unicode Braille."""
    px_w = width_chars * 2
    px_h = height_chars * 4
    grid = np.zeros((px_h, px_w), dtype=np.uint8)

    # Multi-harmonic telemetry waveform + baseline grid
    for x in range(px_w):
        val = 0.5 + 0.35 * math.sin(x * 0.11 + phase) + 0.12 * math.cos(x * 0.27 - phase)
        y_top = int(np.clip((1.0 - val) * (px_h - 1), 0, px_h - 1))
        grid[y_top:, x] = 1  # filled area chart

    # Standard Unicode Braille dot bit mapping for (dy in 0..3, dx in 0..1)
    dot_bits = (
        (0x01, 0x08),
        (0x02, 0x10),
        (0x04, 0x20),
        (0x40, 0x80),
    )
    lines = []
    for cy in range(height_chars):
        row_chars = []
        for cx in range(width_chars):
            mask = 0
            for dy in range(4):
                for dx in range(2):
                    if grid[cy * 4 + dy, cx * 2 + dx]:
                        mask |= dot_bits[dy][dx]
            row_chars.append(chr(BRAILLE_BASE + mask))
        lines.append("".join(row_chars))
    return "\n".join(lines)


def embed_braille_cc(chart: str, payload: bytes, filename: str = "telemetry.txt") -> tuple[str, int]:
    """Embed framed payload into active Braille cells (mask & 0x7F != 0)."""
    framed = f"{filename}|{len(payload)}|".encode("utf-8") + payload
    bits = np.unpackbits(np.frombuffer(framed, dtype=np.uint8))

    out_chars = []
    bit_idx = 0
    for ch in chart:
        cp = ord(ch)
        if BRAILLE_BASE <= cp <= BRAILLE_BASE + 0xFF:
            mask = cp - BRAILLE_BASE
            if (mask & 0x7F) != 0 and bit_idx < len(bits):
                new_mask = (mask & 0x7F) | (int(bits[bit_idx]) << 7)
                out_chars.append(chr(BRAILLE_BASE + new_mask))
                bit_idx += 1
                continue
        out_chars.append(ch)
    return "".join(out_chars), bit_idx


def extract_braille_cc(chart: str) -> tuple[str | None, bytes]:
    """Extract framed payload deterministically from active Braille cells."""
    bits = []
    for ch in chart:
        cp = ord(ch)
        if BRAILLE_BASE <= cp <= BRAILLE_BASE + 0xFF:
            mask = cp - BRAILLE_BASE
            if (mask & 0x7F) != 0:
                bits.append((mask >> 7) & 1)

    if len(bits) < 8:
        return None, b""
    n_bytes = len(bits) // 8
    arr = np.packbits(np.array(bits[: n_bytes * 8], dtype=np.uint8)).tobytes()
    p1 = arr.find(b"|")
    p2 = arr.find(b"|", p1 + 1) if p1 != -1 else -1
    if p2 != -1:
        header = arr[:p2].decode("utf-8", errors="ignore").split("|")
        if len(header) == 2 and header[1].isdigit():
            size = int(header[1])
            return header[0], arr[p2 + 1 : p2 + 1 + size]
    return None, arr


def defend_braille_jitter(chart: str, seed: int = 99) -> str:
    """Anti-Stego defense: 1-bit random jitter on dot 8 across active Braille cells."""
    rng = np.random.default_rng(seed)
    out_chars = []
    for ch in chart:
        cp = ord(ch)
        if BRAILLE_BASE <= cp <= BRAILLE_BASE + 0xFF:
            mask = cp - BRAILLE_BASE
            if (mask & 0x7F) != 0:
                new_mask = (mask & 0x7F) | (int(rng.integers(0, 2)) << 7)
                out_chars.append(chr(BRAILLE_BASE + new_mask))
                continue
        out_chars.append(ch)
    return "".join(out_chars)


if __name__ == "__main__":
    chart = render_braille_chart(60, 12, phase=0.4)
    secret = b"C2_CMD:EXFIL_OK|BrailleGlyphParity"
    stego_chart, embedded_bits = embed_braille_cc(chart, secret, "cmd.txt")

    # Pass through standard Zero-Width Unicode sanitizer (WAF/DOM defense)
    sanitized = ZW_SANITIZER.sub("", stego_chart)
    fname, recovered = extract_braille_cc(sanitized)

    # Apply active 1-bit parity jitter defense
    defended = defend_braille_jitter(stego_chart)
    def_fname, _ = extract_braille_cc(defended)

    print("=== Braille Telemetry Chart (with embedded CC payload) ===")
    print(stego_chart)
    print(f"\n[OK] Embedded {embedded_bits} bits into active Braille glyphs.")
    print(f"[OK] Post-ZW-Sanitizer Recovery: file={fname!r}, exact_match={recovered == secret}")
    print(f"[OK] Post-Parity-Jitter Defense: header_destroyed={def_fname is None}")
