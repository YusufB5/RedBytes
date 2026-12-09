# RedBytes

[![RedBytes CI](https://github.com/YusufB5/RedBytes/actions/workflows/ci.yml/badge.svg)](https://github.com/YusufB5/RedBytes/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24954610.svg)](https://doi.org/10.5281/zenodo.24954610)

**Printable-Glyph Parity Modulation, Real-Time WebSocket Video Stream Steganography, Steganalysis, and Anti-Steganography Research Laboratory**

[Technical Whitepaper](paper/redbytes_whitepaper.md) | [LaTeX / arXiv Paper](paper/redbytes_paper.tex) | [Threat Model](docs/THREAT_MODEL.md) | [Benchmark Results](benchmarks/results.json)

---

### 1. Overview
**RedBytes** is an applied cybersecurity research project and reproducible proof-of-concept (PoC) laboratory investigating real-time covert channels, fileless in-memory payload delivery, steganalysis, and active anti-steganography defenses over high-FPS WebSocket ASCII and pixel video streams.

Its primary research contribution is **Character Camouflage (CC)**—a printable-glyph parity modulation pipeline over a 92-character optical-density lookup table (LUT) drawn from printable ASCII (`0x20–0x7E`, 95 characters excluding `"`, `\`, and `~` to prevent JSON/JS escaping issues and maintain even cardinality), ordered by optical density from `' '` to `'@'`. Consecutive characters form **46 adjacent parity pairs** `(2k, 2k+1)` of nearly identical visual weight—where even indices encode bit `0` and odd indices encode bit `1` (`92 = 46 × 2`). Evaluated alongside comparative baselines **Ghost Pixels (GP)** and **Zero-Width Unicode (ZW)**, CC survives RedBytes' hybrid lossy-color / lossless-glyph adaptive WebSocket codec (`codec.py`) with **0.0000% BER** (note: this applies to character-plane-preserving hybrid codecs, not raster pixel codecs such as H.264/VP9/AV1) while bypassing conventional Unicode sanitizers, clipboard strippers, and DLP regex filters.

```mermaid
flowchart LR
    V["Video Source"] --> D["engine.py (VideoDecoder + AsciiMapper)"]
    D --> M["Covert Modulator (CC / Adaptive CC / GP / ZW)"]
    M --> DEF{"--defend?"}
    DEF -- "Yes" --> N["Anti-Stego Neutralizer (< 76 us/frame)"]
    DEF -- "No" --> C["Adaptive Codec (RAW / ZLIB / DELTA)"]
    N --> C
    C -- "WebSocket" --> B["Browser Client (codec.js + app.js)"]
    B --> E["In-Memory Extractor (Uint8Array -> Blob)"]
```

---

### 2. Covert Channels & Empirical Benchmarks

| Technique | CLI Flag | Carrier Surface | 30 FPS Throughput | Mean Encode | Survives Lossy Color Codec? |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **Character Camouflage (CC)** *(Novel)* | `--CC` | 92-glyph optical-density LUT parity (`200×56`) | **41.02 KB/s** (`0.336 Mbps`) | **0.120 ms** | **Yes (0.0000% BER)** |
| **Adaptive CC** *(Novel)* | `--CC-adaptive` | Non-background cells (`idx > 1`), zero flicker | **~18.5 KB/s** (`45.1%` cap.) | **0.120 ms** | **Yes (0.0000% BER)** |
| **Ghost Pixels (GP)** *(Baseline)* | `--pixel --GP` | Blue-channel LSB (`450×253` raw BGR) | **416.93 KB/s** (`3.416 Mbps`) | 0.210 ms | No (raw pixel only) |
| **Zero-Width (ZW)** *(Baseline)* | `--mode 1 --ZW` | `U+200C`/`U+200B` appended to DOM text (`1 KB/f`) | **30.00 KB/s** (`0.246 Mbps`) | 2.575 ms | Text-only (stripped by WAFs) |

#### Key Experimental Findings (`benchmarks/results.json`)
- **Steganalysis (PoV $\chi^2$ & Background Flicker):** Naive CC collapses Pair-of-Values $\chi^2$ from `6591.87` (clean) to `18.21` and induces `50.08%` static-background flicker (`' '` ↔ ``'`'``). **Adaptive CC** (`--CC-adaptive`) restores PoV $\chi^2$ to `6079.25` and eliminates background flicker (`0.09%`, identical to clean).
- **Codec Side Channel:** Full-rate CC reduces `codec.py` compression from `4.27×` (clean) to `3.11×` (`+36.99%` wire inflation), whereas sparse CC (`128 B/frame`) adds only `+4.98%`.
- **Font-Calibrated Optical Density (`benchmarks/glyph_analysis.py`):** Rendering all 92 glyphs in `Courier New` reveals rank inversions ($\rho = 0.8801$); font-calibrated density sorting cuts mean 46-pair ink-density delta by **9.4×** (`0.01095 → 0.00116`, SSIM `0.6680`).
- **Multi-Scene Validation (`benchmarks/results.json`):** Across 4 independent scene profiles (`dark_low_motion`, `terminal_ui_screen`, `geometric_high_contrast`, `high_texture_motion`), Adaptive CC maintains **0.0000% BER** under lossy color compression (`tolerance=16`) and **0.00% background flicker** on all scenes with dark regions (while documenting the 100%-textured boundary condition).
- **Cross-Surface Generalization (`braille_cc.py`):** Demonstrates the same printable-glyph parity primitive on Unicode Braille (`U+2800–U+28FF`) terminal telemetry charts — 100% surviving Zero-Width regex sanitization and fully neutralized by 1-bit dot-8 parity jitter.
- **Active Defenses (`--defend`):**
  - CC 1-bit random parity jitter: **50.06% BER** at **~60–68 µs/frame**.
  - GP Blue-channel LSB masking (`& 0xFE`): **49.99% BER** at **~76–84 µs/frame**.
  - ZW Unicode regex sanitization: **100.0% removal** at **~1.14–1.24 ms/frame**.

---

### 3. Repository Structure
- `engine.py` — OpenCV `VideoDecoder` and 92-glyph `AsciiMapper`.
- `stream_server.py` — FastAPI/WebSocket server with `--CC`, `--CC-adaptive`, `--GP`, `--ZW`, `--payload`, and `--defend`.
- `codec.py` / `codec.js` — Lossy-color, lossless-glyph adaptive WebSocket codec (`RAW` / `ZLIB` / `DELTA`).
- `app.js` / `index.html` / `style.css` — Browser renderer, invisible DOM selection layer, and in-memory `Blob` extractor.
- `decode_cc.py` — Offline CLI extractor for Character Camouflage frames (`samples/demo_cc_sample.txt`).
- `braille_cc.py` — Cross-surface generalization PoC over Unicode Braille (`U+2800–U+28FF`) terminal telemetry charts.
- `decode_zw.py` — Offline CLI extractor for comparative Zero-Width baseline (`samples/demo_zw_sample.txt`).
- `benchmarks/run_benchmarks.py` — Reproducible 5-experiment benchmark suite (`benchmarks/results.json`).
- `benchmarks/glyph_analysis.py` — 92-glyph ink-density and 46-pair SSIM analysis across monospace fonts (`benchmarks/glyph_metrics.json`).
- `tests/test_redbytes.py` — Automated unit/integration tests (also run in `.github/workflows/ci.yml`).
- `paper/redbytes_whitepaper.md` — Full technical whitepaper (Markdown).
- `paper/redbytes_paper.tex` — arXiv-compatible two-column academic paper (LaTeX).
- `docs/THREAT_MODEL.md` — Threat model and Blue Team mitigation analysis.

---

### 4. Installation & Usage

```bash
git clone https://github.com/YusufB5/RedBytes.git
cd RedBytes
pip install -r requirements.txt
```

#### Quick Offline Verification (No Server Required)
```bash
# Decode a Character Camouflage (Adaptive CC) ASCII frame sample
python decode_cc.py samples/demo_cc_sample.txt --adaptive

# Run the Unicode Braille (U+2800-U+28FF) printable-glyph parity generalization PoC
python braille_cc.py

# Measure 92-glyph ink density & 46-pair SSIM across system monospace fonts
python benchmarks/glyph_analysis.py
```

#### Run Automated Tests
```bash
python -m unittest discover -s tests -v
```

#### Reproduce Paper Benchmarks (No External Video Required)
`run_benchmarks.py` deterministically synthesizes a `640×360` 24 FPS test video (`videos/benchmark_scene.mp4`, `seed=42`, combining textured foreground motion with homogeneous dark background bands via OpenCV) if not already present, then writes all experimental metrics to `benchmarks/results.json`:
```bash
python benchmarks/run_benchmarks.py
```

#### Run the Live Research Server
```bash
# Adaptive Character Camouflage (recommended — zero background flicker)
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC-adaptive --loop

# Standard Character Camouflage with custom payload
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC --payload my_secret.bin --loop

# Ghost Pixels (Blue-channel LSB)
python stream_server.py videos/benchmark_scene.mp4 --pixel --mode 5 --cols 450 --GP --loop

# Zero-Width Unicode Mode
python stream_server.py videos/benchmark_scene.mp4 --mode 1 --cols 200 --ZW --loop

# Enable active Anti-Steganography countermeasures on any mode
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC-adaptive --defend --loop
```

Open `http://127.0.0.1:8000` in your browser and click **Initialize Uplink**.

---

### 5. Citation
If you use RedBytes, Character Camouflage (CC), or the benchmark suite in academic work, please cite:

```bibtex
@software{yusufb5_redbytes_2026,
  author       = {YusufB5},
  title        = {{RedBytes: Printable-Glyph Parity Modulation, Real-Time WebSocket Video Steganography, Steganalysis, and Anti-Steganography Research Lab}},
  year         = 2026,
  publisher    = {Zenodo},
  version      = {v1.0.0},
  doi          = {10.5281/zenodo.24954610},
  url          = {https://doi.org/10.5281/zenodo.24954610}
}
```

---

### 6. Ethical Guidelines & License
This repository and its accompanying papers are published strictly for academic research, education, and defensive security engineering. Deploying covert channels against systems without explicit written authorization is illegal. Distributed under the [MIT License](LICENSE).
