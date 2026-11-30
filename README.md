# Logic Lab Studio PRO v3.0 ⚡

Sayısal Tasarım (Logic Design) dersleri, Pre-Lab raporları ve SimulIDE laboratuvar simülasyonları için geliştirilmiş; **1–6 bit (maks. 64 hücre) görsel Karnaugh haritası çözücü**, **1–12 çoklu çıkış lojik kapı sentezleyici**, **LaTeX `tabular` üretici** ve **300-DPI kayıpsız PDF & SimulIDE (`.sim1`) şema üretici** masaüstü stüdyosu.

## ✨ Başlıca Özellikler

- **🔁 Ardışıl Devre (Flip-Flop & Latch) Şema Okuyucu ve Canlı Simülatör:**
  - Lab föyündeki **Master-Slave JK Flip-Flop (`Pr` & `Cr` dahil), SR Latch, Gated D Latch, D/T Flip-Flop** kapı şemalarını `Ctrl+V` veya görsel yükleme ile tanır; geri besleme döngülerini (cross-coupled latch & dış `Q / Q'` geri beslemeleri) otomatik kurar.
  - Şema üzerinde anahtarlara tıklayarak veya **`⚡ CLK Darbesi (0→1→0)`** butonuyla gerçek zamanlı durum geçişlerini (`Hold`, `Set`, `Reset`, `Toggle`, `Async Preset/Clear`) canlı simüle eder; hazır Flip-Flop şablonları ve netlist editörü içerir.
- **🗺️ 6-Bit Görsel Karnaugh Haritası (K-Map) Çözücü:**
  - `1..6` bitlik (`64` hücreye kadar Gray komşuluklu `4×4` alt harita matrisi) Karnaugh haritalarını çizer.
  - Asal bileşen gruplarını (kenar ve köşe taşmalı *wrap-around* halkalar dahil) renkli halkalarla yuvarlak içine alır.
  - Hücrelere sol/sağ tıklayarak doğrudan `0 → 1 → X (Don't Care)` değiştirebilirsin.
- **📝 Hatasız Pre-Lab Cebirsel Çözüm & LaTeX Motoru:**
  - Her çıkış için `Σm + Σd`, `ΠM · ΠD`, Kanonik SOP, her grup için sabit kalan / elenen değişken kanıtı, **En Sade SOP**, **En Sade POS** ve **NAND De Morgan** dönüşümünü adım adım üretir.
  - Doğruluk tablosunun ve sadeleştirilmiş denklemlerin doğrudan Overleaf uyumlu **LaTeX `tabular` / `table`** kodunu tek tıkla kopyalar.
- **🔌 Orijinal SimulIDE 1.1.0 Şema Çizici & `.sim1` Üretici:**
  - Sarı kareli SimulIDE şema kağıdı üzerinde ortak `+5V` kaynak, **her giriş için ayrı ayrı seçilebilen `SPDT Anahtar (+5V / GND)` veya `Push Button (+5V + 1 kΩ + GND)`**, sade numaralı (`1, 2, 3...`) kapılar, `330 Ω` dirençler ve LED'lerle gerçekçi öğrenci devresi çizer.
  - SimulIDE 1.1.0-SR2 ile doğrudan açılıp simüle edilebilen yerel `.sim1` devre dosyası üretir.
- **🔀 12 Çıkışa Kadar Çoklu Çıkış & Kapı Kısıtlamalı Sentez:**
  - Tek devrede `1..12` çıkış sentezler (`7-Segment a..g`, `Tam Toplayıcı S, Cout`, `4-Bit Gray` hazır şablonları dahil).
  - İzin verilen kapıları (`AND`, `OR`, `NOT`, `NAND`, `NOR`, `XOR`, `XNOR`) ve opsiyonel **2-girişli 74xx entegre modunu** seçebilirsin; `1→2→3` breadboard bacak bağlantı rehberini otomatik hazırlar.
- **📄 300-DPI Kayıpsız PDF & Toplu Paket Çıktısı:**
  - Bulanıklaşmayan kayıpsız (`/FlateDecode`) 300+ DPI A4 yatay PDF raporu, `KMap_*.png`, seçili durumların `Durum_*.png` simülasyon görüntüleri, `.tex`, `.sim1` ve `ZIP` arşivini tek tıkla kaydeder.
- **📋 Ekran Görüntüsünden Otomatik Okuma (`Ctrl+V` — Opsiyonel):**
  - Lab föyündeki doğruluk tablosu, K-Map veya denklemi `Win+Shift+S` ile kopyalayıp `Ctrl+V` ile okutabilirsin (isteğe bağlı Gemini API anahtarı ile; anahtarsız da tüm özellikler tam çalışır).

## 🚀 Kurulum ve Çalıştırma

1. Gerekli kütüphaneleri yükleyin:
   ```bash
   pip install -r requirements.txt
   ```
2. Uygulamayı başlatın:
   ```bash
   python app.py
   ```
   *(Windows'ta doğrudan `Baslat.bat` dosyasına çift tıklayarak da açabilirsiniz.)*

## 📂 Proje Yapısı

- `app.py` — PyQt6 Aurora Glass PRO v3.0 ana masaüstü arayüzü
- `kmap_solver.py` — 1..6 bit Karnaugh haritası çözücü, grup halkası çizici ve Pre-Lab çözüm motoru
- `logic_engine.py` — Quine-McCluskey sadeleştirici, kapı dönüştürücü, 74xx rehberi ve LaTeX `tabular` üretici
- `schematic_renderer.py` — SimulIDE 1.1.0 şema görselleştirici ve yerel `.sim1` devre üretici
- `pdf_exporter.py` — Kayıpsız 300+ DPI FlateDecode PDF rapor üretici
- `vision_ocr.py` — Opsiyonel ekran görüntüsünden tablo/denklem okuyucu
