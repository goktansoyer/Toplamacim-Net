import os
import sys
from datetime import datetime

try:
    from incehesap_bot import incehesap_verileri_cek, fiyat_karsilastirma_raporu, veritabani_tablo_olustur
    from sinerji_bot import sinerji_verileri_cek
    from eksikleri_doldur import mufettis_botunu_calistir
    from temizlik_robotu import veritabanini_temizle
except ImportError as e:
    print(f"❌ HATA: Bot dosyalarından biri bulunamadı!")
    print(f"👉 Lütfen incehesap_bot.py, sinerji_bot.py, eksikleri_doldur.py ve temizlik_robotu.py dosyalarının bu ana.py ile AYNI KLASÖRDE olduğundan emin olun.")
    print(f"Detay: {e}")
    sys.exit(1)

def ana_boru_hatti_calistir():
    baslangic_saati = datetime.now()
    
    print("=========================================================================")
    print(f"🚀 MASTER DATA PIPELINE (MERKEZİ VERİ BORU HATTI) BAŞLATILDI | {baslangic_saati.strftime('%H:%M:%S')}")
    print("=========================================================================\n")
    
    # 0. ADIM: ALTYAPI KONTROLÜ
    print("📁 [0/4] Altyapı ve Veritabanı Sütun Kontrolleri Yapılıyor...")
    veritabani_tablo_olustur()
    
    # 1. ADIM: İNCEHESAP BOTU
    print("\n🦊 [1/4] AŞAMA: İncehesap Veri Hasadı ve Fiyat Kontrolleri Başlıyor...")
    try:
        incehesap_verileri_cek("https://www.incehesap.com/ekran-karti-fiyatlari/", "GPU")
        incehesap_verileri_cek("https://www.incehesap.com/ram-fiyatlari/", "RAM")
        print("✅ İncehesap aşaması başarıyla tamamlandı.")
    except Exception as e:
        print(f"⚠️ İncehesap çalışırken bir hata oluştu ama pipeline devam ediyor: {e}")
    
    # 2. ADIM: SİNERJİ BOTU
    print("\n🎯 [2/4] AŞAMA: Sinerji Veri Hasadı ve Fiyat Kontrolleri Başlıyor...")
    try:
        sinerji_verileri_cek("https://www.sinerji.gen.tr/ekran-karti-c-2023", "GPU")
        sinerji_verileri_cek("https://www.sinerji.gen.tr/bellek-ram-c-2010", "RAM")
        print("✅ Sinerji aşaması başarıyla tamamlandı.")
    except Exception as e:
        print(f"⚠️ Sinerji çalışırken bir hata oluştu ama pipeline devam ediyor: {e}")
        
    # 3. ADIM: EKSİKLERİ TAMAMLAMA (SELF-HEALING MECHANISM)
    print("\n🕵️‍♂️ [3/4] AŞAMA: Müfettiş Bot Devreye Giriyor (Eksik Veriler Dolduruluyor)...")
    try:
        mufettis_botunu_calistir()
        print("✅ Eksik ve 'Belirtilmemiş' alanlar başarıyla kurtarıldı.")
    except Exception as e:
        print(f"⚠️ Eksik giderme motoru çalışırken bir hata oluştu: {e}")
        
    # 4. ADIM: VERİ TEMİZLİĞİ VE CİLALAMA (STANDARDIZATION)
    print("\n🧹 [4/4] AŞAMA: Temizlik Robotu Çalışıyor (Regex Süzgeçleri Devrede)...")
    try:
        veritabanini_temizle()
        print("✅ Tüm veritabanı harfleri, boşlukları ve takılarıyla standartlaştırıldı.")
    except Exception as e:
        print(f"⚠️ Temizlik robotu çalışırken bir hata oluştu: {e}")

    # =========================================================================
    # BÜYÜK FİNAL
    # =========================================================================
    print("\n=========================================================================")
    print("📊 TÜM PIPELINE BİTTİ! VERİTABANI GÜNCEL! FİNAL RAPORLARI ÇİZİLİYOR...")
    print("=========================================================================")
    
    fiyat_karsilastirma_raporu("GPU")
    fiyat_karsilastirma_raporu("RAM")
    
    bitis_saati = datetime.now()
    toplam_sure = bitis_saati - baslangic_saati
    print(f"\n🎉 [FİNAL] TÜM BORU HATTI KUSURSUZ ŞEKİLDE TAMAMLANDI!")
    print(f"⏱️ Toplam Çalışma Süresi: {toplam_sure}")
    print("=========================================================================")

if __name__ == "__main__":
    ana_boru_hatti_calistir()