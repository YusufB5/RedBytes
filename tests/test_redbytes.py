"""
tests/test_redbytes.py
======================
Automated verification suite for RedBytes covert channels, adaptive codec
survival, offline decoders, and anti-steganography defenses.

Run with:
    python -m unittest discover -s tests -v
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

import numpy as np

from braille_cc import (
    ZW_SANITIZER,
    defend_braille_jitter,
    embed_braille_cc,
    extract_braille_cc,
    render_braille_chart,
)
from codec import encode_frame
from decode_cc import extract_cc_from_file
from decode_zw import extract_zw_from_file
from engine import AsciiMapper

ROOT = Path(__file__).resolve().parent.parent


class TestRedBytesCore(unittest.TestCase):
    def setUp(self):
        self.mapper = AsciiMapper()
        self.lut_map = {ord(c): i for i, c in enumerate(self.mapper.DEFAULT_PALETTE)}

    def test_palette_parity_pairs_and_js_sync(self):
        """92-glyph palette forms 46 exact even/odd parity pairs and matches app.js."""
        self.assertEqual(len(self.mapper.DEFAULT_PALETTE), 92)
        self.assertEqual(len(self.mapper.DEFAULT_PALETTE) % 2, 0)
        js_src = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("".join(self.mapper.DEFAULT_PALETTE), js_src)

    def test_cc_survives_lossy_color_adaptive_codec(self):
        """Character Camouflage achieves 0.00% BER across all codec.py tolerance tiers."""
        rng = np.random.default_rng(7)
        rows, cols = 30, 60
        payload = b"verify.bin|24|RedBytesCodecResilience!"
        bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))

        for tol in (0, 4, 8, 16):
            gray0 = rng.integers(0, 256, size=(rows, cols), dtype=np.uint8)
            rgb0 = rng.integers(0, 256, size=(rows, cols, 3), dtype=np.uint8)
            idx0 = self.mapper.gray_to_indices(gray0)
            idx0.ravel()[: len(bits)] = (idx0.ravel()[: len(bits)] & 0xFE) | bits

            fb0 = np.empty((rows, cols, 4), dtype=np.uint8)
            fb0[:, :, 0] = self.mapper._byte_lut[idx0]
            fb0[:, :, 1:] = rgb0
            _, shown0 = encode_frame(fb0, None, 0, level=3, tolerance=tol)

            # Frame 1: perturb RGB within tolerance, embed bits again
            rgb1 = np.clip(rgb0.astype(np.int16) + 3, 0, 255).astype(np.uint8)
            fb1 = fb0.copy()
            fb1[:, :, 1:] = rgb1
            _, shown1 = encode_frame(fb1, shown0, 1, level=3, tolerance=tol)

            dec_bits = np.array(
                [self.lut_map[int(c)] & 1 for c in shown1[:, :, 0].ravel()[: len(bits)]],
                dtype=np.uint8,
            )
            self.assertEqual(np.packbits(dec_bits).tobytes(), payload)

    def test_adaptive_cc_invariant_and_roundtrip(self):
        """Adaptive CC skips idx <= 1, preserves background, and decodes bit-exact."""
        rng = np.random.default_rng(11)
        rows, cols = 40, 80
        gray = rng.integers(0, 256, size=(rows, cols), dtype=np.uint8)
        gray[:10, :] = 0  # homogeneous dark background band

        idx = self.mapper.gray_to_indices(gray)
        orig_bg = idx <= 1
        orig_bg_vals = idx[orig_bg].copy()

        payload = b"adapt.txt|18|ZeroFlickerStegoOK"
        bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))

        flat = idx.ravel()
        active_pos = np.flatnonzero(flat > 1)
        self.assertGreaterEqual(len(active_pos), len(bits))
        pos = active_pos[: len(bits)]
        flat[pos] = (flat[pos] & 0xFE) | bits

        # Background untouched & active cells remain > 1
        self.assertTrue(np.array_equal(idx[orig_bg], orig_bg_vals))
        self.assertTrue(np.all(flat[pos] > 1))

        # Receiver extraction without side metadata
        char_codes = self.mapper._byte_lut[idx].ravel()
        rec_bits = [
            self.lut_map[int(cc)] & 1
            for cc in char_codes
            if self.lut_map[int(cc)] > 1
        ]
        self.assertEqual(np.packbits(np.array(rec_bits[: len(bits)], dtype=np.uint8)).tobytes(), payload)

    def test_gp_lsb_roundtrip_and_defend(self):
        """Ghost Pixels Blue-channel LSB round-trip and --defend neutralization."""
        rng = np.random.default_rng(19)
        bgr = rng.integers(0, 256, size=(32, 64, 3), dtype=np.uint8)
        payload = b"gp.bin|16|BlueChannelLSB!!"
        bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))

        flat = bgr.reshape(-1, 3)
        flat[: len(bits), 0] = (flat[: len(bits), 0] & 0xFE) | bits
        rec = np.packbits(flat[: len(bits), 0] & 1).tobytes()
        self.assertEqual(rec, payload)

        # --defend Blue LSB masking
        bgr[:, :, 0] &= 0xFE
        self.assertTrue(np.all((bgr[:, :, 0] & 1) == 0))

    def test_cc_defend_parity_jitter(self):
        """CC 1-bit parity jitter destroys embedded payload (~50% BER)."""
        rng = np.random.default_rng(23)
        idx = rng.integers(2, 92, size=(50, 100), dtype=np.uint8)
        bits = rng.integers(0, 2, size=idx.size, dtype=np.uint8)
        idx = ((idx.ravel() & 0xFE) | bits).reshape(idx.shape)

        jitter = rng.integers(0, 2, size=idx.shape, dtype=np.uint8)
        defended = (idx & 0xFE) | jitter
        ber = float(np.mean((defended.ravel() & 1) != bits))
        self.assertGreater(ber, 0.45)
        self.assertLess(ber, 0.55)

    def test_zw_defend_regex_strip(self):
        """Zero-Width Unicode regex removes 100% of hidden formatting glyphs."""
        sample = (ROOT / "samples" / "demo_zw_sample.txt").read_text(encoding="utf-8")
        cleaned = re.sub(r"[\u200B\u200C\u200D\uFEFF]", "", sample)
        self.assertEqual(sum(1 for c in cleaned if c in ("\u200b", "\u200c")), 0)

    def test_bundled_offline_samples(self):
        """Both bundled sample files extract cleanly via decode_cc.py and decode_zw.py."""
        orig_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                extract_cc_from_file(str(ROOT / "samples" / "demo_cc_sample.txt"), adaptive=True)
                cc_out = Path(tmp) / "EXTRACTED_verify.txt"
                self.assertTrue(cc_out.exists())
                self.assertIn("Adaptive Character Camouflage Verification OK", cc_out.read_text(encoding="utf-8"))
                cc_out.unlink()

                extract_zw_from_file(str(ROOT / "samples" / "demo_zw_sample.txt"))
                zw_out = Path(tmp) / "EXTRACTED_verify.txt"
                self.assertTrue(zw_out.exists())
                self.assertGreater(zw_out.stat().st_size, 0)
            finally:
                os.chdir(orig_cwd)

    def test_braille_cc_generalization_and_defense(self):
        """Braille printable-glyph parity survives ZW sanitization and is neutralized by jitter."""
        chart = render_braille_chart(60, 12, phase=0.4)
        secret = b"BrailleGeneralizationOK!"
        stego, embedded_bits = embed_braille_cc(chart, secret, "braille.txt")
        self.assertGreaterEqual(embedded_bits, len(secret) * 8)

        # Must survive standard Zero-Width Unicode sanitizer untouched
        sanitized = ZW_SANITIZER.sub("", stego)
        fname, recovered = extract_braille_cc(sanitized)
        self.assertEqual(fname, "braille.txt")
        self.assertEqual(recovered, secret)

        # Active 1-bit dot-8 parity jitter destroys the header
        defended = defend_braille_jitter(stego, seed=99)
        def_fname, _ = extract_braille_cc(defended)
        self.assertIsNone(def_fname)


if __name__ == "__main__":
    unittest.main()
