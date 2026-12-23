# 🛒 Toplamacım.net | Akıllı Fiyat Karşılaştırma ve Takip Platformu

![Python](https://img.shields.io/badge/Python-3.x-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web%20Framework-black?logo=flask&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-336791?logo=postgresql&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Web%20Scraping-2EAD33?logo=playwright&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-Llama%203.1-orange)

**Toplamacım.net**, Türkiye'deki popüler teknoloji e-ticaret sitelerinden (**Sinerji** ve **İncehesap**) ekran kartı (GPU) ve RAM bellek verilerini otomatik olarak toplayan, yapay zeka (LLM) ile yapılandıran, fiyat geçmişini kaydeden ve kullanıcıya anlık karşılaştırmalı olarak sunan uçtan uca bir veri boru hattı (ETL) ve web platformudur.

---

## 📸 Ekran Görüntüleri

![Toplamacım.net Arayüz 1](screenshots/arayuz_1.png)
![Toplamacım.net Ürün Karşılaştırma 1](screenshots/urun_karsilastirma_1.png)
![Toplamacım.net Ürün Karşılaştırma 2](screenshots/urun_karsilastirma_2.png)
![Toplamacım.net Ürün Karşılaştırma 3](screenshots/urun_karsilastirma_3.png)

---

## 🏗️ Sistem Mimarisi

Proje, modüler bir mikroservis/pipeline mantığıyla tasarlanmıştır. Ham HTML verileri Playwright ile çekilir, Groq API (Llama 3.1) ile standart JSON formatına dönüştürülür, PostgreSQL'de ilişkisel olarak saklanır ve Flask arayüzüyle son kullanıcıya sunulur.

```mermaid
flowchart LR
    subgraph Sources ["🌐 Veri Kaynakları"]
        S[Sinerji.gen.tr]
        I[İncehesap.com]
    end

    subgraph Scraping ["🤖 Otomasyon & ETL"]
        SB[sinerji_bot.py<br/>Playwright]
        IB[incehesap_bot.py<br/>Playwright]
        LLM[Groq API<br/>Llama 3.1 8B]
    end

    subgraph DB ["🗄️ PostgreSQL"]
        T1[(ekran_kartlari & ramler<br/>Güncel Veri)]
        T2[(fiyat_gecmisi<br/>Zaman Serisi Log)]
    end

    subgraph Web ["💻 Web Uygulaması"]
        F[app.py<br/>Flask Backend]
        UI[index.html<br/>Akıllı Arama & UI]
    end

    S --> SB
    I --> IB
    SB & IB -->|Ham Başlık & Özellikler| LLM
    LLM -->|Standartlaştırılmış JSON| T1
    SB & IB -->|Fiyat Değişimleri| T2
    T1 & T2 -->|SQL FULL OUTER JOIN| F
    F -->|REST JSON API| UI
```

## ✨ Öne Çıkan Özellikler

* **Modüler Bot Mimarisi:** Veri toplama (`sinerji_bot.py`, `incehesap_bot.py`), veri tamamlama (`eksikleri_doldur.py`) ve temizlik (`temizlik_robotu.py`) scriptleri hem tekil olarak hem de merkezi kontrolcü (`ana.py`) üzerinden tam otomatik çalıştırılabilir.
* **Yapay Zeka (LLM) Destekli Veri Temizleme:** E-ticaret sitelerindeki düzensiz ürün başlıkları ve HTML tabloları, Groq API (Llama 3.1) ile işlenerek Marka, Model, Bellek, DDR Tipi, Hız (MHz) ve Gecikme (CL) gibi standart JSON alanlarına ayrıştırılır.
* **Hassas Ürün Eşleştirme (SQL `FULL OUTER JOIN`):** Farklı sitelerdeki aynı ürünler SQL seviyesinde eşleştirilir. Masaüstü ve dizüstü (Notebook/SODIMM) RAM'lerin veya farklı CL değerlerine sahip ürünlerin yanlış eşleşmesini (False Positive) önlemek için URL ve esnek CL filtreleme kuralları uygulanmıştır.
* **Zaman Serisi Fiyat Geçmişi:** Ana tablolar güncel durumu (`UPDATE`) tutarken, `fiyat_gecmisi` tablosu her fiyat değişimini tarih/saat bilgisiyle yeni bir satır (`INSERT`) olarak saklar. Arayüzde fiyat kutularının üzerine gelindiğinde (hover) son 3 fiyat güncellemesi listelenir.
* **Akıllı Arama ve Kullanıcı Deneyimi (UX):** Türkçe karakter normalizasyonu (`İ/i`, `Ş/ş` vb.), çoklu kelime ayrıştırma, `32 GB` / `32GB` regex birleştirme, stokta olmayan ürünlerin filtrelenmesi, kategoriye özel popüler arama önerileri ve hata toleranslı (eksik görsel durumunda varsayılan ikon gösteren) arayüz.

---

## 📂 Proje Yapısı

```text
Toplamacim-Net/
├── app.py                  # Flask backend ve arama/geçmiş API uç noktaları
├── ana.py                  # Tüm botları sırayla çalıştıran ana kontrolcü
├── sinerji_bot.py          # Sinerji.gen.tr veri ve fiyat/stok botu
├── incehesap_bot.py        # İncehesap.com veri ve fiyat/stok botu
├── eksikleri_doldur.py     # Eksik ürün özelliklerini LLM ile tamamlayan onarım botu
├── temizlik_robotu.py      # Veritabanındaki metin ve birimleri standartlaştıran Regex botu
├── requirements.txt        # Gerekli Python kütüphaneleri
├── templates/
│   └── index.html          # Bootstrap 5 ve Vanilla JS tabanlı arayüz
└── screenshots/            # Proje ekran görüntüleri
```

## 🚀 Kurulum ve Çalıştırma

> **Not:** Hedef e-ticaret siteleri zamanla HTML yapılarını güncellediği için web scraping seçicileri (selectors) güncel site tasarımlarına göre düzenlenmelidir.

1. **Depoyu klonlayın ve bağımlılıkları kurun:**
   ```bash
   git clone https://github.com/goktansoyer/Toplamacim-Net.git
   cd Toplamacim-Net
   pip install -r requirements.txt
   playwright install chromium
   ```

2. **Yapılandırma:**
   * PostgreSQL üzerinde bir veritabanı oluşturun.
   * Bot dosyaları ve `app.py` içerisindeki `DB_SIFRE` ve `GROQ_API_KEY` alanlarına kendi bilgilerinizi girin.

3. **Botları ve Web Arayüzünü Çalıştırın:**
   ```bash
   # Veritabanını doldurmak için (opsiyonel olarak botlar tek tek çalıştırılabilir)
   python ana.py

   # Web arayüzünü başlatmak için
   python app.py
   ```

Tarayıcınızda `[http://127.0.0.1:5000](http://127.0.0.1:5000)` adresine giderek uygulamayı görüntüleyebilirsiniz.
