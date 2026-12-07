# RedBytes Threat Model and Security Analysis

This document details adversarial abuse scenarios, covert-channel attack vectors, and Blue Team anti-steganography mitigations over high-FPS WebSocket ASCII and pixel video streams.

---

## 1. Attack Scenarios

### 1.1. Covert Command-and-Control (C2) Over Multimedia Streams
Traditional C2 infrastructures rely on periodic HTTP/DNS beacons or custom TCP protocols that perimeter firewalls, IDS/IPS, and NDR appliances can fingerprint via domain reputation, JA3/TLS metadata, or traffic periodicity.

* **Vector:** An adversary modulates commands directly into the rendering layer of a continuous WebSocket video stream—either into printable ASCII glyph parity (**Character Camouflage / CC**) or uncompressed Blue-channel LSBs (**Ghost Pixels / GP**).
* **Impact:** To passive network monitors, the endpoint appears to consume benign real-time media or dynamic text. Commands are decoded dynamically in browser RAM without touching disk.

### 1.2. Enterprise Data Exfiltration & DLP Bypass
In hardened enterprise environments, USB media, personal cloud storage, and outbound attachments are blocked or inspected by Data Loss Prevention (DLP) gateways.

* **Vector:** Sensitive documents or credentials are encoded into selectable ASCII frames via **Character Camouflage** (strictly printable ASCII `0x20–0x7E`) or **Zero-Width Unicode (ZW)** (`U+200B`/`U+200C`).
* **Impact:** Standard DLP regex rules, file-type inspectors, and Unicode sanitizers cannot flag printable-glyph parity shifts (`@` ↔ `&`, `.` ↔ `-`), allowing data to cross network or clipboard boundaries undetected.

### 1.3. Fileless In-Memory Payload Assembly
Endpoint security tools (AV/EDR) heavily instrument disk I/O and static file writes.

* **Vector:** The browser-side extractor (`app.js`) buffers covert bits incrementally in memory (`Uint8Array`). Once the structured `FILENAME|SIZE|PAYLOAD` header and payload bytes complete, the client constructs an in-memory `Blob` and triggers `URL.createObjectURL(blob)` directly from RAM.
* **Impact:** Arbitrary binary payloads are delivered across the network without writing intermediate staging artifacts to disk.

### 1.4. Generalization Beyond ASCII Video
The core primitive behind Character Camouflage—**equivalent optical/semantic-weight printable glyph parity**—is carrier-agnostic. Beyond ASCII video, the same encoding transfers directly to Terminal UIs (TUIs), live observability/log streams, and Braille/Unicode block charts (`U+2800–U+28FF`), where conventional WAF, DLP, and sanitizer pipelines are structurally blind.

---

## 2. Defensive Countermeasures (Anti-Steganography)

RedBytes demonstrates that all three covert channels can be deterministically neutralized at the server, edge proxy, or client layer with sub-millisecond overhead (`--defend`):

### 2.1. Character Camouflage — 1-Bit Random Parity Jitter (`59.4 µs/frame`)
Applying pseudorandom 1-bit parity perturbation across adjacent equal-density glyph pairs destroys covert bit alignment (**50.06% BER**, complete header destruction) while preserving human-perceived visual fidelity:

```python
jitter = rng.integers(0, 2, size=indices.shape, dtype=np.uint8)
indices = (indices & 0xFE) | jitter
```

### 2.2. Ghost Pixels — Blue-Channel LSB Masking (`75.8 µs/frame`)
Zeroing the least significant bit of the Blue channel across all pixels prior to transmission induces an imperceptible luminance shift (`1/255`, ~0.39%) while driving receiver BER to **49.99%**:

```python
bgr_frame[:, :, 0] &= 0xFE
```

### 2.3. Zero-Width Unicode Sanitization (`1.14 ms/frame`)
Stripping non-printing Unicode formatting code points at the WAF, proxy, or DOM/clipboard boundary removes **100%** of zero-width covert payloads:

```javascript
sanitizedText = rawText.replace(/[\u200B\u200C\u200D\uFEFF]/g, '');
```

### 2.4. Behavioral & Side-Channel Telemetry
For passive monitoring, defenders can combine:
* **Pair-of-Values (PoV) $\chi^2$ Steganalysis** and **static-background temporal flicker** detection (highly effective against naive CC).
* **Compression-Ratio Telemetry:** Full-rate CC reduces adaptive codec compression from `4.27×` to `3.11×` (`+36.99%` wire inflation), providing a measurable network side channel.
