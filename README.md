# RedBytes

High-FPS Video Stream Steganography, Fileless Exfiltration, and Anti-Steganography Research Laboratory

[English](#english) | [Türkçe](#türkçe)

---

<a name="english"></a>
## English

### 1. Architectural Overview
RedBytes is an applied cybersecurity research project and proof-of-concept (PoC) laboratory investigating covert data transmission, command-and-control (C2) communication, and fileless data exfiltration over high-speed WebSocket ASCII and pixel video streams.

Standard network security appliances, including Web Application Firewalls (WAF), Intrusion Detection Systems (IDS/IPS), and Deep Packet Inspection (DPI) engines, generally classify continuous video streams as benign multimedia traffic. RedBytes explores how arbitrary binary payloads can be modulated directly into the rendering layers of video frames, evading static detection while maintaining visual stream fidelity.

The laboratory investigates three distinct covert transmission techniques, analyzes client-side in-memory execution paths, and documents concrete defensive countermeasures (Anti-Steganography) to detect and neutralize each covert channel.

---

### 2. Core Covert Transmission Techniques

#### Technique 1: Ghost Pixels (GP) — Blue Channel Least Significant Bit (LSB) Modulation
* **Underlying Principle:** The Human Visual System (HVS) possesses significantly lower spatial acuity and color sensitivity to short-wavelength blue light compared to green and red spectral bands. Consequently, flipping the least significant bit (LSB) of a pixel's blue component induces an imperceptible color shift (a luminance variance of 1/255, or approximately 0.39%).
* **Encoding Mechanism:** During frame processing in OpenCV (where color channels are ordered as Blue-Green-Red / BGR), the frame is flattened, and the blue channel (index 0) of consecutive pixels is modulated:
  ```python
  # Encode secret bit into Blue channel LSB
  flat_pixels[:n_bits, 0] = (flat_pixels[:n_bits, 0] & 0xFE) | chunk_bits
  ```
* **Bandwidth and Capacity:** The data capacity per frame is directly proportional to grid dimensions:
  $$\text{Capacity per frame (bytes)} = \frac{\text{Columns} \times \text{Rows}}{8}$$
  For a standard high-resolution grid of 500 columns by 200 rows operating at 30 frames per second (FPS), the theoretical covert bandwidth reaches:
  $$\frac{500 \times 200 \times 30}{8} = 375{,}000 \text{ bytes/sec} \approx 3 Mbps$$
* **Client-Side In-Memory Reassembly (Zero-Click Fileless Delivery):**
  The browser runtime (`app.js`) intercepts the incoming video frame in `ImageData` format, iterates through the canvas pixel buffer, and extracts the blue component LSB:
  ```javascript
  const frameBits = [];
  for (let i = 0; i < data.length / 4; i++) {
      frameBits.push(data[i * 4 + 2] & 1); // Blue channel LSB
  }
  ```
  Extracted bits are assembled into a linear byte stream. When the parser detects the structured header protocol (`FILENAME|SIZE|PAYLOAD`), the client reconstructs the binary object directly within RAM as a `Blob` and initiates an immediate in-memory download (`URL.createObjectURL(blob)`), bypassing local disk scanning utilities.

---

#### Technique 2: Zero-Width (ZW) Unicode Injection
* **Underlying Principle:** Unicode standards define non-printing glyphs that occupy zero physical display width on graphical user interfaces and terminal emulators. RedBytes utilizes two distinct zero-width code points as binary representations:
  * `U+200C` (Zero-Width Non-Joiner) $\rightarrow$ Binary `0`
  * `U+200B` (Zero-Width Space) $\rightarrow$ Binary `1`
* **Transmission Vector:** In text rendering mode (Mode 1), the server converts each video frame into ASCII characters and appends the zero-width character sequence to the frame payload. The user visualizes normal monochrome typography on their screen.
* **Clipboard Exfiltration Attack Path:** When an end user selects and copies terminal or browser text (`Ctrl+C`), the invisible zero-width glyphs are copied alongside the visible text into the operating system clipboard buffer. When the text is pasted into an external communication platform (e.g., chat application, web form, email, or collaborative documentation), the embedded binary payload crosses the network perimeter undetected.
* **Extraction Utility:** Payloads embedded in text are extracted and verified deterministically using `decode_zw.py`:
  ```bash
  python decode_zw.py samples/demo_zw_sample.txt
  ```

---

#### Technique 3: Character Camouflage (CC) — Glyph Parity Modulation
* **Underlying Principle:** In ASCII art rendering, characters are mapped according to perceived visual density (e.g., `@` and `%` represent dense regions, while `.` and `:` represent sparse regions). Character Camouflage organizes glyphs with equivalent or near-identical optical weights into parity pairs.
* **Encoding Mechanism:**
  Instead of altering colors, the server substitutes the selected character glyph based on the parity of the secret data bit without altering perceived grayscale luminance:
  ```python
  # Modulate glyph index parity in ASCII mode
  flat_indices[:n_bits] = (flat_indices[:n_bits] & 0xFE) | chunk_bits
  ```
* **Extraction Mechanism:**
  The receiving client uses a synchronized look-up table (`STEGO_LUT_MAP`) to extract the lowest bit of each character's ASCII code index, reconstructing the payload while displaying a visually coherent video.

---

### 3. Defensive Countermeasures (Anti-Steganography)

RedBytes demonstrates that every covert channel in this architecture can be effectively neutralized with high computational efficiency at the edge proxy, firewall, or client application layers:

1. **Zero-Width Unicode Sanitization (Client / WAF Layer):**
   Strip non-printable Unicode formatting glyphs before DOM rendering or clipboard serialization:
   ```javascript
   sanitizedText = rawText.replace(/[\u200B\u200C\u200D\uFEFF]/g, '');
   ```

2. **Ghost Pixel LSB Neutralization (Server / Edge Proxy Layer):**
   Enforce strict bitmasking on video frames prior to transmission, zeroing the least significant bit of color channels:
   ```python
   # Neutralize embedded LSB data across all pixels
   frame[:, :, 0] = frame[:, :, 0] & 0xFE
   ```

3. **Character Camouflage Jitter (Server Layer):**
   Introduce pseudorandom 1-bit perturbations across equal-density character sets during the tone-mapping phase, corrupting covert bit alignment into unrecoverable noise.

---

### 4. Installation and Usage

#### Prerequisites
* Python 3.9 or higher
* Modern web browser supporting HTML5 Canvas and WebSockets
* Optional: FFmpeg (required for audio decoding and volume scaling)

#### Setup
```bash
git clone https://github.com/YusufB5/RedBytes.git
cd RedBytes
pip install fastapi uvicorn opencv-python numpy websockets
```

#### Launching the Streaming Server
Run the streaming server with the desired steganographic modules enabled:

* **Ghost Pixels Mode (Pixel Stream):**
  ```bash
  python stream_server.py --pixel --mode 5 --cols 450 --GP
  ```

* **Character Camouflage Mode (ASCII Stream):**
  ```bash
  python stream_server.py --mode 2 --cols 220 --CC
  ```

* **Zero-Width Unicode Mode (DOM Text Stream):**
  ```bash
  python stream_server.py --mode 1 --cols 200 --ZW
  ```

Access the client interface at `http://localhost:8000`.

---

### 5. Ethical Guidelines and Disclaimer
This repository and its research materials are published strictly for educational, academic, and defensive security engineering purposes. Implementing or deploying unauthorized covert channels against systems without explicit written consent is illegal. The maintainers assume no liability for misuse of the methodologies or code provided herein.

---

<a name="türkçe"></a>
## Türkçe

### 1. Mimari Genel Bakış
RedBytes; yüksek hızlı WebSocket tabanlı ASCII ve piksel video akışları üzerinden örtülü veri iletimi (covert channel), komuta kontrol (C2) iletişimi ve dosyasız (fileless) veri sızdırma mekanizmalarını araştıran bir siber güvenlik araştırma laboratuvarı ve kavram kanıtlama (PoC) çalışmasıdır.

Geleneksel ağ güvenlik bileşenleri (WAF, IDS/IPS ve DPI motorları), sürekli video akışlarını çoğunlukla zararsız multimedya trafiği olarak sınıflandırır. RedBytes, ikili (binary) verilerin video karelerinin görsel işleme katmanlarına nasıl modüle edilebileceğini, statik güvenlik filtrelerinin nasıl aşılabileceğini ve bu tekniklerin savunma tarafında (Blue Team) nasıl bertaraf edilebileceğini teknik olarak inceler.

---

### 2. Temel Örtülü İletim Teknikleri

#### Teknik 1: Hayalet Pikseller (Ghost Pixels / GP) — Mavi Kanal LSB Modülasyonu
* **Çalışma Prensibi:** İnsan Görsel Sistemi (HVS), kısa dalga boylu mavi ışığa karşı kırmızı ve yeşil dalga boylarına kıyasla çok daha düşük uzamsal hassasiyete sahiptir. Bir pikselin mavi renk bileşeninin en anlamsız bitinin (LSB - Least Significant Bit) değiştirilmesi, insan gözünün ayırt edemeyeceği kadar küçük bir renk sapmasına yol açar (1/255 parlaklık farkı, yaklaşık %0.39).
* **Kodlama Yöntemi:** OpenCV çerçevesinde BGR (Mavi-Yeşil-Kırmızı) kanal sıralaması kullanılarak, her karenin mavi bileşeninin son biti gizli verinin bitleriyle değiştirilir:
  ```python
  flat_pixels[:n_bits, 0] = (flat_pixels[:n_bits, 0] & 0xFE) | chunk_bits
  ```
* **Kapasite ve Bant Genişliği:** Kare başına veri kapasitesi ızgara çözünürlüğüyle doğru orantılıdır:
  $$\text{Kare Başına Kapasite (bayt)} = \frac{\text{Sütun} \times \text{Satır}}{8}$$
  30 FPS hızında çalışan 500x200 çözünürlüğündeki bir akışta teorik veri aktarım hızı saniyede yaklaşık 375 KB (~3 Mbps) seviyesine ulaşır.
* **Bellek İçi Birleştirme ve Tıklamasız İndirme:**
  İstemci tarafındaki `app.js`, gelen `ImageData` piksel tamponunu işler ve mavi kanalın son bitlerini toplar. Başlık protokolü (`DOSYA_ADI|BOYUT|VERİ`) tamamlandığı anda diske ara dosya yazmadan, doğrudan tarayıcı RAM'inde `Blob` nesnesi oluşturarak otomatik indirme tetikler.

---

#### Teknik 2: Zero-Width (ZW) Görünmez Unicode Enjeksiyonu
* **Çalışma Prensibi:** Unicode standardında metin düzeninde yer kaplamayan (0 piksel genişliğinde) görünmez karakterler tanımlıdır. RedBytes, ikili veri iletimi için iki temel karakter kullanır:
  * `U+200C` (Zero-Width Non-Joiner) $\rightarrow$ İkili `0`
  * `U+200B` (Zero-Width Space) $\rightarrow$ İkili `1`
* **İletim Vektörü:** Metin modunda (Mode 1), sunucu her karenin arkasına gizli verinin sıfır genişlikli karakter dizilimini ekler. Ekranda kullanıcı yalnızca standart siyah-beyaz metin animasyonu görür.
* **Pano (Clipboard) Sızdırma Senaryosu:** Kullanıcı ekrandaki bir metni kopyaladığında (`Ctrl+C`), görünmeyen binlerce karakter panoya aktarılır. Bu metin şirket içi yazışma programlarına, e-postalara veya harici platformlara yapıştırıldığında gizli veri ağ sınırlarının dışına taşınmış olur.
* **Çözümleme:** `decode_zw.py` aracı ile kopyalanan metindeki veriler deterministik olarak çözülür.

---

#### Teknik 3: Karakter Kamuflajı (Character Camouflage / CC) — Glif Parite Modülasyonu
* **Çalışma Prensibi:** ASCII video üretiminde karakterler optik yoğunluklarına göre seçilir. Karakter Kamuflajı, eşit veya birbirine çok yakın optik yoğunluğa sahip karakter çiftlerini (örneğin `@` ve `&`) gizli bitin paritesine göre dinamik olarak değiştirir.
* **Kodlama Yöntemi:** Görüntü parlaklığını bozmadan karakter tablosu indeksinin son biti gizli bit değeriyle eşlenir:
  ```python
  flat_indices[:n_bits] = (flat_indices[:n_bits] & 0xFE) | chunk_bits
  ```
* **Çözümleme:** İstemci tarafındaki `STEGO_LUT_MAP` tablosu üzerinden karakter kodlarının parite biti okunarak veri yeniden oluşturulur.

---

### 3. Savunma Mekanizmaları (Anti-Steganography)

RedBytes'ta incelenen her covert kanal, ağ geçitlerinde veya istemci katmanında düşük işlem yüküyle etkisiz hale getirilebilir:

1. **Görünmez Karakter Filtreleme (İstemci / WAF):**
   ```javascript
   sanitizedText = rawText.replace(/[\u200B\u200C\u200D\uFEFF]/g, '');
   ```

2. **Piksel LSB Maskeleme (Sunucu / Ağ Geçidi):**
   ```python
   frame[:, :, 0] = frame[:, :, 0] & 0xFE
   ```

3. **Karakter Glif Gürültüsü (Sunucu):**
   Benzer yoğunluktaki karakterler arasına rastgele %50 oranında parite gürültüsü eklenerek gizli bit diziliminin tutarlılığı bozulur.

---

### 4. Kurulum ve Çalıştırma

```bash
# Depoyu klonlayın ve gereksinimleri kurun
git clone https://github.com/YusufB5/RedBytes.git
cd RedBytes
pip install fastapi uvicorn opencv-python numpy websockets

# Ghost Pixels modunda çalıştırma
python stream_server.py --pixel --mode 5 --cols 450 --GP

# Zero-Width Unicode çözücüsünü test etme
python decode_zw.py samples/demo_zw_sample.txt
```

---

### 5. Yasal ve Etik Sorumluluk Reddi
Bu projedeki tüm materyaller yalnızca eğitim, akademik araştırma ve savunma odaklı güvenlik testleri amacıyla hazırlanmıştır. Yetkisiz sistemlerde örtülü veri aktarımı kanalları oluşturulması yasalara aykırıdır. Doğabilecek zararlardan ve kötüye kullanımlardan uygulayıcı sorumludur.

---

### 6. Lisans
Bu proje MIT Lisansı altında dağıtılmaktadır. Ayrıntılar için [LICENSE](LICENSE) dosyasını inceleyebilirsiniz.
