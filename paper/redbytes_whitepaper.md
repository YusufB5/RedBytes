# Printable-Glyph Parity Modulation: Real-Time Covert Channels, Steganalysis, and Defenses Over WebSocket Video Streams

**Technical Whitepaper — RedBytes Research Laboratory**  
**Author:** YusufB5 (RedBytes Research)  
**Date:** December 2026  
**DOI:** `10.5281/zenodo.24954610` ([https://doi.org/10.5281/zenodo.24954610](https://doi.org/10.5281/zenodo.24954610))  
**Repository:** `RedBytes` (`engine.py`, `codec.py`, `stream_server.py`, `app.js`, `benchmarks/run_benchmarks.py`)

---

## Abstract

Network perimeter defenses—including Web Application Firewalls (WAFs), Data Loss Prevention (DLP) appliances, and Deep Packet Inspection (DPI) engines—traditionally target either non-printable text anomalies (e.g., zero-width Unicode injection) or raw binary/multimedia payloads (e.g., pixel-domain LSB steganography). In this whitepaper, we present **RedBytes**, an open-source research laboratory investigating real-time covert channels and fileless in-memory payload delivery over high-FPS WebSocket ASCII and pixel video streams.

As our primary systems engineering contribution, we implement and empirically evaluate **Character Camouflage (CC)**—a printable-glyph parity modulation pipeline over real-time WebSocket ASCII video that builds upon prior character-feature and glyph-substitution steganography principles by mapping secret bits onto 46 adjacent printable ASCII pairs (`0x20–0x7E`) inside a 92-glyph optical-density lookup table (LUT). Rather than claiming a new theoretical steganography primitive, RedBytes focuses on the **applied security, codec interaction, quantitative perceptual calibration, and defensive engineering** of printable-glyph parity channels. Unlike pixel LSB steganography (**Ghost Pixels / GP**), CC survives lossy color quantization and conditional-replenishment video compression (`codec.py`) with **0.00% Bit Error Rate (BER)**; unlike **Zero-Width Unicode (ZW)** injection, CC uses strictly printable ASCII characters, evading Unicode sanitizers, clipboard strippers, and DLP regex filters. We quantitatively measure ink density and SSIM across all 92 glyphs and 46 pairs in `Courier New` and `Consolas` (demonstrating a **9.4× reduction** in mean pair density delta via font-calibrated LUT sorting), validate **Adaptive CC** across four independent scene profiles (including its boundary condition on 100%-textured frames), demonstrate cross-surface generalization with a working **Unicode Braille (`U+2800–U+28FF`)** terminal chart PoC (`braille_cc.py`), and benchmark sub-millisecond Blue Team countermeasures (`--defend`) that neutralize all channels at `< 84 µs/frame`.

---

## 1. Introduction & Motivation

Modern enterprise security architectures rely on layered inspection: TLS-terminating proxies, WAFs, DLP engines, and endpoint antivirus (AV/EDR) scanners. While effective against static file transfers, known C2 protocols, and suspicious Unicode control characters, these systems exhibit structural blind spots when inspecting **continuous, real-time multimedia and dynamic text streams** delivered over WebSockets.

Existing covert-channel research predominantly explores two isolated domains:
1. **Spatial/Pixel-Domain Steganography** (e.g., Blue-channel LSB modulation), which offers high bandwidth in uncompressed streams but is instantly destroyed by lossy video transcoding (H.264/VP9/AV1) and cannot survive text copy-paste.
2. **Non-Printing Text Steganography** (e.g., Zero-Width Unicode characters `U+200B`/`U+200C`), which traverses text channels easily but is trivially detected and stripped by modern WAFs, chat clients, and DOM sanitizers.

**RedBytes** bridges this gap by introducing and empirically evaluating **Character Camouflage (CC)** alongside GP and ZW baselines within a unified, reproducible WebSocket streaming engine.

### Key Contributions
- **Formalization of Character Camouflage (CC):** A printable-ASCII glyph-parity modulation scheme achieving **41.02 KB/s (0.336 Mbps)** at 30 FPS on a `200×56` grid with **0.120 ms/frame** encoding latency.
- **Codec-Resilient Architecture:** Empirical proof that CC maintains **0.0000% BER** across all lossy-color tolerance tiers (`tolerance ∈ {0, 4, 8, 16}`) of RedBytes' adaptive `RAW`/`ZLIB`/`DELTA` WebSocket codec, while exposing a previously unexamined **compression-ratio side channel** (`4.27×` clean vs. `3.11×` full-rate CC).
- **Steganalysis & Adaptive Mitigation:** Quantitative comparison showing that naive sequential CC collapses the Pair-of-Values (PoV) $\chi^2$ statistic from `6591.87` to `18.21` and induces `50.08%` static-background temporal flicker, whereas **Adaptive CC** (skipping homogeneous background cells `index <= 1`) restores PoV $\chi^2$ to `6079.25` and reduces background flicker to `0.09%` (indistinguishable from clean video) while retaining `45.1%` capacity.
- **Generalization Beyond ASCII Video:** Architectural analysis demonstrating how equivalent-weight printable glyph parity extends to TUIs, live log/telemetry dashboards, and Braille/Unicode graphics—bypassing existing DLP, WAF, and sanitizer pipelines.
- **Low-Overhead Anti-Steganography (`--defend`):** Practical, sub-millisecond server/proxy countermeasures achieving **~50% BER** (total header/payload destruction) for GP (`75.8 µs/frame`) and CC (`59.4 µs/frame`), and **100% removal** for ZW (`1.14 ms/frame`).

---

## 2. System Architecture & Threat Model

### 2.1 End-to-End Streaming Pipeline

RedBytes consists of a Python FastAPI/WebSocket server (`stream_server.py`), a modular video/ASCII engine (`engine.py`), an adaptive per-frame binary codec (`codec.py` / `codec.js`), and an HTML5 Canvas + invisible DOM selection-layer client (`app.js`).

```mermaid
flowchart LR
    V["Video Source (MP4/Live)"] --> D["VideoDecoder (OpenCV)"]
    D --> M["AsciiMapper (92-Glyph LUT) / BGR Buffer"]
    M --> S["Covert Modulator (CC / GP / ZW)"]
    S --> DEF{"--defend Active?"}
    DEF -- "Yes" --> N["Anti-Stego Neutralizer (LSB Mask / Parity Jitter / ZW Strip)"]
    DEF -- "No" --> C["Adaptive Codec (RAW / ZLIB / DELTA)"]
    N --> C
    C -- "WebSocket Binary/Text" --> B["Browser Decoder (codec.js + app.js)"]
    B --> R["Canvas Renderer + Invisible Selection Layer"]
    B --> E["In-Memory Stego Extractor (Uint8Array -> Blob)"]
```

### 2.2 Threat Scenarios

| Scenario | Covert Channel | Evasion Mechanism | Delivery / Exfiltration Vector |
| :--- | :--- | :--- | :--- |
| **Covert C2 Beacon** | CC or GP | Disguised as benign WebSocket multimedia/text stream | Server-to-client command frames decoded in browser RAM |
| **Fileless Payload Delivery** | CC or GP | No intermediate disk writes; assembled in `Uint8Array` → `Blob` | Zero-click `URL.createObjectURL(blob)` in-memory download |
| **Clipboard Exfiltration** | ZW or CC | Embedded in selectable DOM text (`<pre>` overlay) | User `Ctrl+C` / `Ctrl+V` across air-gapped or DLP-monitored apps |

### 2.3 Structured Framing Protocol

All three covert channels share a deterministic, self-delimiting framing protocol:

$$\text{Stream} = \text{UTF8}(\texttt{FILENAME}) \parallel \texttt{0x7C} \parallel \text{UTF8}(\texttt{SIZE}) \parallel \texttt{0x7C} \parallel \text{PayloadBytes}$$

For multi-frame payloads exceeding a single frame's bit capacity $C = \text{rows} \times \text{cols}$, `stream_server.py` partitions the bitstream into $K = \lceil L / C \rceil$ contiguous slices and cycles cleanly at frame index $f_i \bmod K$, ensuring every cycle restarts deterministically at bit `0`. On the browser side, `app.js` preserves bit alignment even under A/V-sync frame drops by extracting covert bits before discarding late visual frames.

---

## 3. Covert Transmission Techniques

### 3.1 Character Camouflage (CC) — Optical-Density LUT Parity Modulation *(Primary Contribution)*

Standard ASCII rendering maps each 8-bit grayscale pixel $g \in [0, 255]$ to an index $i \in \{0, 1, \dots, N-1\}$ in an optical-density ordered lookup table $\mathcal{L}$ of length $N = 92$, drawn from the 95 printable ASCII characters (`0x20–0x7E`) excluding `"`, `\`, and `~` (omitted to keep rendered frames escape-free across JSON/JS/HTML boundaries and ensure even cardinality $92 = 46 \times 2$), ordered from `' '` (lowest density) to `'@'` (highest density):

$$i(g) = \left\lfloor \frac{g \cdot (N - 1)}{255} \right\rfloor$$

Because $N = 92$ is even, $\mathcal{L}$ partitions cleanly into $46$ adjacent parity pairs $(2k, 2k+1)$ whose visual ink densities are nearly identical (e.g., `.` and `-`, `%` and `&`, `0` and `M`). To embed secret bit $b \in \{0, 1\}$ into cell $j$, CC modulates only the least significant bit of the glyph index:

$$i'_j = (i_j \mathbin{\&} \texttt{0xFE}) \mid b_j$$

Since $i'_j \in [0, 91]$ is guaranteed for all $i_j \in [0, 91]$, modulation never overflows the palette and alters perceived optical density by at most $1/91 \approx 1.1\%$ (average MAE $\le 0.55\%$).

**Why CC Evades Standard Controls:**
1. **Strict Printable ASCII (`0x20–0x7E`):** Every output character is a legitimate printable glyph. Regex filters, Unicode normalizers, and WAF XSS/encoding rules have zero signature to match.
2. **Hybrid Color-Codec Independence (Scope Note):** In RedBytes' adaptive codec (`codec.py`), each cell is a 4-byte tuple `(char, R, G, B)`. Conditional replenishment (`tolerance > 0`) drops minor RGB color drifts to save bandwidth while preserving channel `0` (`char`) **bit-exact**. Consequently, CC survives lossy color compression untouched within hybrid text+color codecs. *(Scope clarification: general-purpose raster video codecs such as H.264, VP9, or AV1 operate on pixel blocks rather than discrete character streams and are outside the scope of character-plane transport.)*
3. **Clipboard Persistence:** Unlike ZW characters—which Slack, Teams, and modern web forms frequently strip—CC payloads survive plain-text copy-paste intact.

### 3.2 Baseline 1: Ghost Pixels (GP) — Blue-Channel LSB Modulation

Exploiting the Human Visual System's (HVS) reduced spatial acuity for short-wavelength blue light, GP embeds secret bits into the LSB of channel `0` (Blue in OpenCV BGR order):

$$B'_j = (B_j \mathbin{\&} \texttt{0xFE}) \mid b_j$$

GP achieves the highest raw capacity ($C_{\text{GP}} = \frac{\text{cols} \times \text{rows}}{8}$ bytes/frame) but requires uncompressed pixel transport (`--pixel`), bypassing `codec.py`, and is destroyed by any lossy video codec.

### 3.3 Baseline 2: Zero-Width (ZW) Unicode Injection

In monochrome text mode (`--mode 1`), ZW encodes binary `0` as `U+200C` (ZWNJ) and `1` as `U+200B` (ZWSP), appended directly to the rendered frame text. While invisible to the user and extractable from copied text via `decode_zw.py`, each hidden bit costs **3 UTF-8 bytes** (24× wire expansion) and is trivially neutralized by a single regex.

---

## 4. Generalization: Equivalent-Weight Printable Glyph Parity Beyond ASCII Video

A critical security observation from this work is that **ASCII video is merely one carrier surface** for printable-glyph parity modulation. While continuous 30 FPS ASCII video over WebSockets may trigger network anomaly detection (NDR/UEBA) in strict enterprise environments due to its unusual traffic profile, the **underlying encoding primitive—selecting between optically or semantically equivalent printable glyphs based on secret bit parity—generalizes directly to ubiquitous, high-trust enterprise text surfaces**:

1. **Terminal User Interfaces (TUIs) & CLI Dashboards:** Progress bars, sparklines, box-drawing borders, and status indicators (`#`/`=`, `▓`/`▒`, `▪`/`▫`) rendered over SSH or web terminals can carry covert C2 or telemetry exfiltration bits inside legitimate operator output.
2. **Live Log & Observability Streams:** Structured logs, metric tables, and ASCII-formatted trace dumps routinely contain interchangeable punctuation, whitespace/separator styles, or rounding-equivalent formatting tokens that pass through SIEM ingestion pipelines unflagged.
3. **Braille & Unicode Block Graphics (`U+2800–U+28FF`, `U+2580–U+259F`):** High-density terminal plots (e.g., `btop`, `gnuplot`, monitoring dashboards) use 256-codepoint Braille patterns where single-dot parity flips are visually imperceptible yet encode up to 1 bit per active cell. To validate this directly, RedBytes includes **`braille_cc.py`**, which modulates dot 8 (`0x80`) on every active Braille cell where `(mask & 0x7F) != 0` (preserving an exact zero-metadata receiver invariant). In testing on a `60×12` telemetry waveform (`360` embedded bits), the covert payload survives standard Zero-Width regex sanitization (`[\u200B\u200C\u200D\uFEFF]`) with **0% loss** and is fully destroyed by the same 1-bit parity jitter countermeasure (`defend_braille_jitter`).

Across all three surfaces, conventional **DLP**, **WAF**, and **Unicode sanitizer** architectures are structurally blind: the payload contains no control characters, no binary attachments, no anomalous character sets, and no detectable signature strings.

---

## 5. Experimental Evaluation

All experiments were executed reproducibly using `benchmarks/run_benchmarks.py` on a deterministic synthetic video (`640×360`, 24 FPS, 120 frames) containing both high-texture foreground motion and homogeneous dark background bands (`benchmarks/results.json`).

### 5.1 Experiment 1: Covert Capacity, Throughput, and Encoding Latency

| Configuration | Grid | Capacity (B/frame) | 30 FPS Throughput | Mean Encode (ms) | p95 Encode (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **GP (Blue LSB)** | `450×253` | 14,231.25 | **416.93 KB/s (3.416 Mbps)** | 0.210 | 0.280 |
| **CC (Standard)** | `200×56` | 1,400.00 | **41.02 KB/s (0.336 Mbps)** | 0.120 | 0.168 |
| **CC (Compact)** | `160×45` | 900.00 | **26.37 KB/s (0.216 Mbps)** | 0.096 | 0.155 |
| **ZW (1 KB/frame)** | `200×56` | 1,024.00 | **30.00 KB/s (0.246 Mbps)** | 2.575 | 2.707 |

**Findings:** CC encoding takes just **0.120 ms/frame** (less than 0.4% of a 33.3 ms frame budget at 30 FPS)—**21× faster** than ZW text assembly (`2.575 ms/frame`)—while delivering **336 Kbps**, more than sufficient for interactive C2, credential exfiltration, or staged binary delivery.

### 5.2 Experiment 2: Survival Under Lossy-Color Adaptive Compression & Codec Side Channel

We evaluated `codec.py` across all four quality tiers (`tolerance ∈ {0, 4, 8, 16}`) under three regimes on a `200×56` color ASCII stream (96 frames, 24 FPS, `1050.09 KB/s` raw):

| Regime | Tolerance Tiers | Wire Rate (KB/s) | Compression Ratio | Wire Inflation vs. Clean | CC BER |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Clean (No Stego)** | `0, 4, 8, 16` | 246.11 | **4.27×** | — | — |
| **Sparse CC (128 B/frame)** | `0, 4, 8, 16` | 258.36 | **4.06×** | +4.98% | **0.0000%** |
| **Full CC (1,400 B/frame)** | `0, 4, 8, 16` | 337.15 | **3.11×** | **+36.99%** | **0.0000%** |

**Findings:**
1. **Perfect Resilience:** CC achieves **0.0000% BER** across every tolerance tier because `codec.py` preserves channel `0` losslessly.
2. **Compression Side-Channel Discovery:** While sparse CC (`128 B/frame`, ~3.0 KB/s @ 24 FPS) inflates wire bandwidth by only **4.98%**, full-rate CC injects high-entropy character transitions across every cell, dropping compression from `4.27×` to `3.11×` (**+36.99% wire inflation**). Defenders monitoring stream entropy or compression ratios can exploit this side channel to flag aggressive CC streams.

### 5.3 Experiment 3: Steganalysis Detectability — Naive CC vs. Adaptive CC

We evaluated **Pair-of-Values (PoV) $\chi^2$ steganalysis** across the 46 adjacent LUT parity pairs, static-background cell corruption (`' '` ↔ ``'`'``), and temporal flicker on homogeneous background regions:

| Mode | Mean PoV $\chi^2$ | BG Corruption (%) | BG Temporal Flicker (%) | Luminance MAE (%) | Capacity (B/frame) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Clean Stream** | **6,591.87** | 0.00% | **0.09%** | 0.000% | 0.00 |
| **Naive CC (All Cells)** | **18.21** | 50.05% | **50.08%** | 0.550% | 1,400.00 (100%) |
| **Adaptive CC (`idx > 1`)** | **6,079.25** | **0.00%** | **0.09%** | **0.248%** | 630.71 (45.1%) |

**Findings:**
- **Naive CC is statistically exposed:** Sequential embedding equalizes even/odd pair frequencies, collapsing PoV $\chi^2$ by **99.7%** (`6591.87 → 18.21`) and causing **50.08%** temporal flicker in static dark backgrounds.
- **Adaptive CC closes the primary detection gap:** Skipping homogeneous background cells (`index <= 1`) restores PoV $\chi^2$ to **6,079.25** (92.2% of clean baseline), eliminates background flicker completely (**0.09%**, identical to clean), halves luminance MAE to **0.248%**, and still preserves **630.71 B/frame** (~18.5 KB/s @ 30 FPS).

### 5.4 Experiment 4: Defensive Countermeasures (`--defend`)

We benchmarked RedBytes' active anti-steganography defenses (`--defend`) over 50 frames per technique:

| Countermeasure | Target | Resulting BER / Removal | Mean Overhead (µs/frame) | Header Integrity |
| :--- | :---: | :---: | :---: | :---: |
| **Blue-Channel LSB Masking (`& 0xFE`)** | GP (`450×253`) | **49.99% BER** | **75.8 µs** | Destroyed |
| **1-Bit Random Parity Jitter** | CC (`200×56`) | **50.06% BER** | **59.4 µs** | Destroyed |
| **Unicode Regex Sanitization** | ZW (1 KB/frame) | **100.0% Removed (0 bits)** | **1,143.4 µs** | Destroyed |

**Findings:** All three covert channels are completely neutralized at negligible computational cost. Notably, **CC 1-bit parity jitter** destroys the covert channel (`50.06% BER` — indistinguishable from random noise) in under **70 µs/frame** without degrading human-perceived video quality.

### 5.5 Experiment 5: Quantitative 92-Glyph Ink Density & 46-Pair Visual Similarity (`glyph_analysis.py`)

Rather than assuming perceptual equivalence across the 46 ASCII pairs, we rendered all 92 glyphs of `AsciiMapper.DEFAULT_PALETTE` into `24×40` grayscale bitmaps under `Courier New` (used by `app.js`) and `Consolas`, measuring ink density, Spearman monotonicity ($\rho$), adjacent-pair density delta $|\Delta \rho_k|$, and structural similarity (SSIM), and compared the default palette against a **font-calibrated density-sorted LUT** (`benchmarks/glyph_metrics.json`):

| Font & LUT Ordering | Spearman $\rho$ | Mean Pair $|\Delta\rho|$ | Median Pair $|\Delta\rho|$ | Max Pair $|\Delta\rho|$ | Mean Pair SSIM |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Courier New — Default LUT** | 0.8801 | 0.01095 | 0.00998 | 0.03179 | 0.6630 |
| **Courier New — Font-Calibrated LUT** | **1.0000** | **0.00116** *(9.4× lower)* | **0.00056** *(17.8× lower)* | **0.00897** | **0.6680** |
| **Consolas — Default LUT** | 0.9812 | 0.00899 | 0.00771 | 0.03219 | 0.6412 |
| **Consolas — Font-Calibrated LUT** | **1.0000** | **0.00311** *(2.9× lower)* | **0.00135** *(5.7× lower)* | 0.03219 | 0.6411 |

**Findings:** Classic ASCII density ramps exhibit measurable font-dependent rank inversions in `Courier New` ($\rho = 0.8801$). Calibrating the 92-glyph LUT to the target rendering font reduces mean adjacent-pair ink-density distortion by **9.4×** (`0.01095 → 0.00116`), directly improving visual imperceptibility.

### 5.6 Experiment 6: Multi-Scene Validation & Boundary Conditions

To verify that Adaptive CC generalizes beyond a single video sequence, we evaluated 4 independent deterministic `200×56` scene profiles (48 frames each) under `codec.py` at `tolerance = 16`:

| Scene Profile | Clean PoV $\chi^2$ | Naive CC $\chi^2$ | Adaptive CC $\chi^2$ | Naive / Adaptive BG Flicker | Adaptive Cap. (B/f) | Codec `tol=16` BER |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dark / Low Motion** | 11,200.00 | 3.78 | **10,412.93** | 49.87% → **0.00%** | 98.62 (7.0%) | **0.0000%** |
| **Terminal / UI Screen** | 11,200.00 | 4.70 | **6,997.02** | 50.18% → **0.00%** | 525.89 (37.6%) | **0.0000%** |
| **Geometric High-Contrast** | 5,017.87 | 11.77 | **3,335.58** | 50.01% → **0.00%** | 984.35 (70.3%) | **0.0000%** |
| **High-Texture Motion (100% active)** | 247.87 | 18.55 | 17.60 | 0.00% → 0.00% | 1,400.00 (100.0%) | **0.0000%** |

**Honest Boundary Condition:** Across all scenes containing dark/homogeneous regions (`dark_low_motion`, `terminal_ui_screen`, `geometric_high_contrast`), Adaptive CC eliminates static-background flicker (`0.00%`) and preserves high PoV $\chi^2$ while achieving `0.0000%` BER under lossy color compression. However, on `high_texture_motion` (where 100% of cells have `idx > 1`), Adaptive CC degrades to full-frame Naive CC (`PoV χ² = 17.60`), demonstrating that background-only masking must be paired with payload-rate throttling on dense, non-background scenes.

---

## 6. Defensive Recommendations (Blue Team Architecture)

To defend against printable-glyph parity channels and WebSocket stream steganography:
1. **Active Sanitization Over Passive Detection:** Because adaptive printable-glyph parity can closely mimic natural PoV statistics, edge proxies and rendering gateways should apply **proactive 1-bit parity jitter** to non-semantic display glyphs (e.g., ASCII/Braille visualizations) and **LSB zeroing** to uncompressed media buffers (`< 80 µs/frame`).
2. **Unicode Strip at Boundary:** Strip non-printing formatting code points (`[\u200B-\u200D\uFEFF]`) at both WAF and clipboard/DOM boundaries.
3. **Compression-Ratio & Temporal-Flicker Telemetry:** Monitor WebSocket streams for sustained compression-ratio drops and unexpected temporal parity oscillation in static UI regions.

---

## 7. Related Work & Positioning

Character-based and glyph-feature text steganography has well-established prior foundations. **Zubov (2014)** demonstrated embedding bits into static ASCII art by alternating visually similar character pairs (such as `N` and `M`); **Xiao et al. (2018, *FontCode*, ACM TOG)** encoded information via subtle glyph-shape perturbations in rendered documents; and **Naharuddin et al. (2018, IEEE ISITIA)** explored binary digit mapping over ASCII character sets. Rather than claiming a new theoretical steganography primitive, RedBytes contributes an **applied systems and empirical security evaluation** uniting: (i) a font-calibrated 92-glyph optical-density LUT (`9.4×` reduction in mean pair density delta on `Courier New`), (ii) real-time WebSocket ASCII streaming and hybrid codec side-channel analysis, (iii) multi-scene Adaptive CC validation with explicit boundary conditions, (iv) cross-surface Braille (`U+2800–U+28FF`) verification, and (v) sub-millisecond active parity jitter countermeasures in a single reproducible testbed.

---

## 8. Ethical Considerations & Responsible Disclosure

RedBytes and its accompanying benchmarks are published strictly for academic research, defensive security engineering, and threat modeling. All payload verification tests use benign synthetic data (`verify.txt`), and every offensive proof-of-concept is paired with an implemented, reproducible countermeasure (`--defend`).

---

## 9. Reproducibility

```bash
# Install dependencies
pip install fastapi uvicorn opencv-python numpy websockets

# Run the complete experimental benchmark suite
python benchmarks/run_benchmarks.py

# Launch RedBytes in Character Camouflage (CC) mode
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC --loop

# Launch with active Anti-Steganography defense enabled
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC --defend --loop
```
