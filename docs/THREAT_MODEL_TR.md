# ASCILINE / RedBytes Tehdit Modeli ve Güvenlik Analizi

Bu doküman, yüksek kare hızlı video akışlarında steganografik kanalların (covert channels) kötüye kullanım senaryolarını, saldırı vektörlerini ve savunma (Blue Team) önlemlerini detaylandırır.

---

## 1. Saldırı Senaryoları

### 1.1. Görünmez Komuta Kontrol Merkezi (C2 / Botnet Yönetimi)
Geleneksel botnet yönetiminde zararlı yazılımlar merkezi bir sunucuya (C2) bağlanarak talimat alır. Ağ güvenlik duvarları (Firewall) ve IDS/IPS sistemleri bu bağlantıları IP, alan adı veya trafik anomalisi üzerinden tespit edebilir.

* **Vektör:** Bir saldırgan meşru bir video akışı (örneğin Twitch veya YouTube canlı yayını) üzerinden ASCII veya piksel katmanına komutları steganografik olarak yerleştirir.
* **Sonuç:** İstemci tarafında çalışan zararlı yazılım yalnızca normal bir video yayını izler gibi görünür; ağ izleme sistemleri trafiği zararsız multimedya olarak sınıflandırır. Komutlar ekrandaki karelerden dinamik olarak çözülür.

### 1.2. Kurumsal Veri Sızdırma (Data Exfiltration)
Sıkı güvenlik politikalarına sahip kurumlarda USB bellek, e-posta veya bulut dosya paylaşım kanalları engellenir veya Veri Sızıntısı Önleme (DLP) sistemleri tarafından denetlenir.

* **Vektör:** Kötü niyetli bir içeriden sızmacı (insider threat), hassas kurumsal belgeleri veya kimlik bilgilerini steganografi ile video karelerinin renk kanallarına (örneğin Blue LSB) kodlar.
* **Sonuç:** Standart DLP tarayıcıları video dosyasında veya akışında gizli metin bulamaz (veriler renk varyasyonlarına dönüşmüştür). Veriler zararsız bir video akışı üzerinden kurum dışına taşınır.

### 1.3. Dosyasız Bellek İçi İndirme (Fileless In-Memory Assembly)
Tarayıcı ortamında çalışan steganografi çözücü, gelen piksel veya karakter akışını bellekte toplar.

* **Vektör:** Geleneksel antivirüs yazılımları genellikle sabit diske (I/O) yazılan dosyaları tarar. Steganografik akış doğrudan tarayıcı RAM'inde tamponlanır (`Uint8Array`) ve dosya başlığı tamamlandığında `Blob` nesnesi üzerinden bellekte birleştirilir.
* **Sonuç:** İstemci makinenin diskine şüpheli bir dosya düşmeden veri veya ikili nesneler tarayıcı oturumuna taşınır.

---

## 2. Savunma Katmanları (Anti-Steganography Mitigations)

RedBytes'ın sunduğu en önemli araştırma katkısı, bu tehditlerin minimal işlem maliyetiyle tamamen etkisiz hale getirilebileceğini kanıtlamasıdır:

### 2.1. Sıfır Genişlikli (Zero-Width) Unicode Koruması
DOM ağacına veya kopyalama panosuna aktarılmadan önce tüm görünmez Unicode kontrol karakterleri temizlenir:

```javascript
sanitizedText = rawText.replace(/[\u200B\u200C\u200D\uFEFF]/g, '');
```

### 2.2. Piksel LSB (En Anlamsız Bit) Maskelemesi
Video sunucusu veya ağ geçidi (Edge Proxy), kareleri istemciye göndermeden önce renk kanallarının son bitini maskeleyerek sıfırlar:

```python
# Mavi kanalın LSB bitini sıfırlama (0xFE = 254)
frame[:, :, 0] = frame[:, :, 0] & 0xFE
```

Bu işlem insan gözü tarafından algılanamaz, ancak gömülü gizli bit dizilimini tamamen yok eder.

### 2.3. Karakter Glif Parite Gürültüsü
ASCII dönüşüm aşamasında eşit parlaklık yoğunluğuna sahip karakterler arasında rastgele parite gürültüsü uygulanarak ikili bit hizalaması bozulur.
