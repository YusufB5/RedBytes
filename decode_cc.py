"""
decode_cc.py
============
Offline deterministic extractor for Character Camouflage (CC) and
Adaptive CC ASCII frames.

Usage:
    python decode_cc.py samples/demo_cc_sample.txt --adaptive
    python decode_cc.py <ascii_frame.txt>
"""

import argparse
import os
import sys

from engine import AsciiMapper


def extract_cc_from_file(filename: str, adaptive: bool = False) -> None:
    print(f"Reading {filename} (mode={'Adaptive CC' if adaptive else 'Standard CC'})...")
    try:
        with open(filename, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"Error reading file: {e}")
        return

    lut_map = {ord(ch): idx for idx, ch in enumerate(AsciiMapper.DEFAULT_PALETTE)}
    bits = []

    for ch in content:
        code = ord(ch)
        if code in (10, 13) or code >= 128:
            continue
        idx = lut_map.get(code)
        if idx is None:
            continue
        if adaptive and idx <= 1:
            continue
        bits.append(idx & 1)

    if not bits:
        print("No valid Character Camouflage glyphs found.")
        return

    print(f"Extracted {len(bits)} parity bits from printable ASCII glyphs.")

    bytes_arr = bytearray()
    for i in range(0, len(bits) - 7, 8):
        byte = 0
        for bit in range(8):
            byte |= bits[i + bit] << (7 - bit)
        bytes_arr.append(byte)

    first_pipe = bytes_arr.find(b"|")
    header_end = bytes_arr.find(b"|", first_pipe + 1) if first_pipe != -1 else -1

    if header_end != -1:
        header = bytes_arr[:header_end].decode("utf-8", errors="ignore")
        parts = header.split("|")
        if len(parts) == 2:
            out_file, size_str = parts
            try:
                expected_size = int(size_str)
                print(f"Header verified. Target: {out_file} ({expected_size} bytes).")
                payload = bytes_arr[header_end + 1 : header_end + 1 + expected_size]
                out_name = "EXTRACTED_" + os.path.basename(out_file)
                with open(out_name, "wb") as f:
                    f.write(payload)
                print(f"Successfully extracted to {out_name}!")
                return
            except ValueError:
                pass

    print("Header not found or incomplete. Writing raw dump to raw_cc_dump.bin...")
    with open("raw_cc_dump.bin", "wb") as f:
        f.write(bytes_arr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract Character Camouflage (CC) payloads from ASCII text.")
    parser.add_argument("file", nargs="?", default=os.path.join("samples", "demo_cc_sample.txt"),
                        help="Path to ASCII frame file (default: samples/demo_cc_sample.txt)")
    parser.add_argument("--adaptive", action="store_true", default=False,
                        help="Skip homogeneous background cells (LUT index <= 1)")
    args = parser.parse_args()

    if not os.path.exists(args.file):
        print(f"File not found: {args.file}")
        sys.exit(1)

    # Auto-enable adaptive mode when running with the bundled default sample
    use_adaptive = args.adaptive or (os.path.normpath(args.file) == os.path.normpath(os.path.join("samples", "demo_cc_sample.txt")))
    extract_cc_from_file(args.file, adaptive=use_adaptive)
