# RedBytes

**Printable-Glyph Parity Modulation, Real-Time WebSocket Video Stream Steganography, Steganalysis, and Anti-Steganography Research Laboratory**

[English](#english) | [Türkçe](#türkçe) | [Technical Whitepaper](paper/redbytes_whitepaper.md) | [LaTeX / arXiv Paper](paper/redbytes_paper.tex)

---

<a name="english"></a>
## English

### 1. Overview
**RedBytes** is an applied cybersecurity research project and reproducible proof-of-concept (PoC) laboratory investigating real-time covert channels, fileless in-memory payload delivery, steganalysis, and active anti-steganography defenses over high-FPS WebSocket ASCII and pixel video streams.

Its primary research contribution is **Character Camouflage (CC)**—a printable-glyph parity modulation scheme that embeds binary payloads into the least significant bit of optical-density lookup table (LUT) indices across 46 perceptually equivalent printable ASCII pairs (`0x20–0x7E`), alongside comparative baselines **Ghost Pixels (GP)** and **Zero-Width Unicode (ZW)**. Because CC emits strictly printable ASCII glyphs and survives RedBytes' lossy-color / lossless-glyph adaptive WebSocket codec (`codec.py`) with **0.0000% BER**, it bypasses conventional Unicode sanitizers, clipboard strippers, and DLP regex filters.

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

### 2. Covert Channels & Research Artifacts

| Technique | CLI Flag | Carrier Surface | 30 FPS Throughput | Mean Encode | Survives Lossy Color Codec? |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **Character Camouflage (CC)** *(Novel)* | `--CC` | 92-glyph optical-density LUT parity (`200×56`) | **41.02 KB/s** (`0.336 Mbps`) | **0.120 ms** | **Yes (0.0000% BER)** |
| **Adaptive CC** *(Novel)* | `--CC-adaptive` | Non-background cells (`idx > 1`), zero flicker | **~18.5 KB/s** (`45.1%` cap.) | **0.120 ms** | **Yes (0.0000% BER)** |
| **Ghost Pixels (GP)** *(Baseline)* | `--pixel --GP` | Blue-channel LSB (`450×253` raw BGR) | **416.93 KB/s** (`3.416 Mbps`) | 0.210 ms | No (raw pixel only) |
| **Zero-Width (ZW)** *(Baseline)* | `--mode 1 --ZW` | `U+200C`/`U+200B` appended to DOM text (`1 KB/f`) | **30.00 KB/s** (`0.246 Mbps`) | 2.575 ms | Text-only (stripped by WAFs) |

#### Empirical Steganalysis & Defense Summary (`benchmarks/results.json`)
- **Steganalysis (PoV $\chi^2$ & Background Flicker):** Naive CC collapses Pair-of-Values $\chi^2$ from `6591.87` (clean) to `18.21` and causes `50.08%` static-background flicker (`' '` ↔ ``'`'``). **Adaptive CC** (`--CC-adaptive`) restores PoV $\chi^2$ to `6079.25` and eliminates background flicker (`0.09%`, identical to clean).
- **Codec Side Channel:** Full-rate CC reduces `codec.py` compression from `4.27×` (clean) to `3.11×` (`+36.99%` wire inflation), whereas sparse CC (`128 B/frame`) adds only `+4.98%`.
- **Active Defenses (`--defend`):**
  - GP Blue-channel LSB masking (`& 0xFE`): **49.99% BER** at **75.8 µs/frame**.
  - CC 1-bit random parity jitter: **50.06% BER** at **59.4 µs/frame**.
  - ZW Unicode regex sanitization: **100.0% removal** at **1.14 ms/frame**.

---

### 3. Repository Structure
- `engine.py` — OpenCV `VideoDecoder` and 92-glyph `AsciiMapper`.
- `stream_server.py` — FastAPI/WebSocket server with `--CC`, `--CC-adaptive`, `--GP`, `--ZW`, `--payload`, and `--defend`.
- `codec.py` / `codec.js` — Lossy-color, lossless-glyph adaptive WebSocket codec (`RAW` / `ZLIB` / `DELTA`).
- `app.js` / `index.html` / `style.css` — Browser renderer, invisible DOM selection layer, and in-memory `Blob` extractor.
- `decode_zw.py` — Deterministic CLI extractor for clipboard Zero-Width payloads (`samples/demo_zw_sample.txt`).
- `benchmarks/run_benchmarks.py` — Reproducible experimental benchmark suite (`benchmarks/results.json`).
- `paper/redbytes_whitepaper.md` — Full technical whitepaper (Markdown).
- `paper/redbytes_paper.tex` — arXiv-compatible two-column academic paper (LaTeX).
- `docs/THREAT_MODEL_TR.md` — Threat model and defensive analysis (Turkish).

---

### 4. Installation & Usage

```bash
git clone https://github.com/YusufB5/RedBytes.git
cd RedBytes
pip install -r requirements.txt
```

#### Reproduce Paper Benchmarks
Generates `videos/benchmark_scene.mp4` automatically and writes all experimental metrics to `benchmarks/results.json`:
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

# Zero-Width Unicode Mode + offline decoder test
python stream_server.py videos/benchmark_scene.mp4 --mode 1 --cols 200 --ZW --loop
python decode_zw.py samples/demo_zw_sample.txt

# Enable active Anti-Steganography countermeasures on any mode
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC-adaptive --defend --loop
```

Open `http://127.0.0.1:8000` in your browser and click **Initialize Uplink**.

---

### 5. Ethical Guidelines & License
This repository and its papers are published strictly for academic research, education, and defensive security engineering. Deploying covert channels against systems without explicit written authorization is illegal. Distributed under the [MIT License](LICENSE).

---

<a name="türkçe"></a>
## Türkçe

### 1. Genel Bakış
**RedBytes**, yüksek FPS WebSocket ASCII ve piksel video akışları üzerinden örtülü veri iletimi (covert channel), dosyasız bellek içi (fileless) yük aktarımı, steganaliz ve aktif anti-steganografi savunmalarını inceleyen tekrarlanabilir bir siber güvenlik araştırma laboratuvarıdır.

Çalışmanın ana özgün katkısı olan **Character Camouflage (CC)**, 92 karakterlik optik yoğunluk tablosundaki (LUT) 46 ardışık yazdırılabilir ASCII çifti (`0x20–0x7E`) arasında indeks paritesi modülasyonu yaparak veriyi gömer. Kayıplı renk / kayıpsız glif kodeği (`codec.py`) altında **%0.0000 BER** ile hayatta kalır ve klasik Unicode filtrelerini / DLP kurallarını aşar.

- **Teknik Whitepaper (İngilizce):** [paper/redbytes_whitepaper.md](paper/redbytes_whitepaper.md)
- **Akademik Makale (LaTeX / arXiv):** [paper/redbytes_paper.tex](paper/redbytes_paper.tex)
- **Tehdit Modeli (Türkçe):** [docs/THREAT_MODEL_TR.md](docs/THREAT_MODEL_TR.md)

### 2. Kurulum ve Çalıştırma
```bash
git clone https://github.com/YusufB5/RedBytes.git
cd RedBytes
pip install -r requirements.txt

# Makaledeki tüm deneysel ölçümleri yeniden üret
python benchmarks/run_benchmarks.py

# Adaptif Character Camouflage (sıfır arka plan titreşimi)
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC-adaptive --loop

# Aktif Anti-Steganografi savunmasıyla çalıştırma
python stream_server.py videos/benchmark_scene.mp4 --mode 3 --cols 200 --CC-adaptive --defend --loop
```

Tarayıcıda `http://127.0.0.1:8000` adresini açıp **Initialize Uplink** butonuna tıklayın.

### 3. Yasal ve Etik Sorumluluk Reddi
Bu projedeki tüm kod ve makaleler yalnızca akademik araştırma, eğitim ve savunma odaklı güvenlik mühendisliği amacıyla yayımlanmıştır. Yetkisiz sistemlerde kullanımı yasalara aykırıdır. [MIT Lisansı](LICENSE) altında dağıtılır.
