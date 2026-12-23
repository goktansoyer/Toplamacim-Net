from playwright.sync_api import sync_playwright
import time
import random
import os
import json
import psycopg2
import re
from datetime import datetime
from groq import Groq

# --- AYARLAR ---
GROQ_API_KEY = "BURAYA_KENDI_API_ANAHTARINIZI_GIRIN" 
client = Groq(api_key=GROQ_API_KEY)

DB_SIFRE = "BURAYA_KENDI_DB_SIFRENIZI_GIRIN"

CEREZ_DOSYASI = "cerezler.json"
SABIT_KIMLIK = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# --- FİYAT TEMİZLEME NEŞTERİ ---
def fiyati_sayiya_cevir(fiyat_metni):
    if not fiyat_metni: return None
    if ',' in fiyat_metni: fiyat_metni = fiyat_metni.split(',')[0]
    sadece_sayi = re.sub(r'[^0-9]', '', fiyat_metni)
    return int(sadece_sayi) if sadece_sayi.isdigit() else None

def veriyi_standartlastir(veri):
    if not veri: return veri
    if veri.get('frekans_hizi') and veri['frekans_hizi'] != "Belirtilmemiş":
        veri['frekans_hizi'] = re.sub(r'(\d+)\s*mhz', r'\1 MHz', veri['frekans_hizi'], flags=re.IGNORECASE)
    if veri.get('kapasite') and veri['kapasite'] != "Belirtilmemiş":
        veri['kapasite'] = re.sub(r'(\d+)\s*gb', r'\1 GB', veri['kapasite'], flags=re.IGNORECASE)
    if veri.get('gecikme_degeri') and veri['gecikme_degeri'] != "Belirtilmemiş":
        veri['gecikme_degeri'] = re.sub(r'cl\s*(\d+)', r'CL\1', veri['gecikme_degeri'], flags=re.IGNORECASE)
    return veri

# --- VERİTABANI TABLO OLUŞTURMA VE GÜNCELLEME ---
def veritabani_tablo_olustur():
    try:
        conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
        cur = conn.cursor()
        
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ekran_kartlari (
                id SERIAL PRIMARY KEY, marka VARCHAR(255), gpu_uretici VARCHAR(255), gpu_model VARCHAR(255),
                bellek VARCHAR(50), bellek_tipi VARCHAR(50), bit_degeri VARCHAR(50), urun_linki TEXT UNIQUE
            );
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ramler (
                id SERIAL PRIMARY KEY, marka VARCHAR(255), kapasite VARCHAR(50), bellek_tipi VARCHAR(50),
                frekans_hizi VARCHAR(50), gecikme_degeri VARCHAR(50), urun_linki TEXT UNIQUE
            );
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS fiyat_gecmisi (
                id SERIAL PRIMARY KEY,
                urun_linki TEXT NOT NULL,
                fiyat INTEGER,
                tarih TIMESTAMP NOT NULL
            );
        """)
        
        for tablo in ["ekran_kartlari", "ramler"]:
            cur.execute(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS satici VARCHAR(50);")
            cur.execute(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS fiyat INTEGER;")
            cur.execute(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS son_guncelleme TIMESTAMP;")
            cur.execute(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS stok_durumu VARCHAR(20) DEFAULT 'Stokta';")
            # --- YENİ EKLENEN: RESİM SÜTUNU ---
            cur.execute(f"ALTER TABLE {tablo} ADD COLUMN IF NOT EXISTS resim_url TEXT;")
            
        conn.commit()
        cur.close()
        conn.close()
        print("Veritabanı tabloları ve yeni fiyat/stok sütunları hazır.\n")
    except Exception as e:
        print(f"Veritabanı bağlantı/güncelleme hatası: {e}")

# --- VERİTABANI HAFIZASI (LİNKLER VE ESKİ FİYATLAR) ---
def kayitli_linkleri_ve_fiyatlari_al(urun_tipi):
    try:
        conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
        cur = conn.cursor()
        tablo_adi = "ekran_kartlari" if urun_tipi == "GPU" else "ramler"
        
        cur.execute(f"SELECT urun_linki, fiyat FROM {tablo_adi} WHERE satici = 'Sinerji';")
        kayitli_veriler = {row[0]: row[1] for row in cur.fetchall()}
        cur.close()
        conn.close()
        return kayitli_veriler
    except Exception as e:
        print(f"Hafıza kontrol hatası: {e}")
        return {}

# --- ÇEREZ OLUŞTURMA ---
def cerezleri_olustur():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(viewport={"width": 1920, "height": 1080}, user_agent=SABIT_KIMLIK)
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        print("\n--- AŞAMA 0: GÜVENİLİR ÇEREZ OLUŞTURMA ---")
        page.goto("https://www.sinerji.gen.tr/", timeout=60000)
        print("Cloudflare doğrulaması için 15 saniye bekleniyor...")
        page.wait_for_timeout(15000)
        context.storage_state(path=CEREZ_DOSYASI)
        print(f"Çerezler '{CEREZ_DOSYASI}' dosyasına kaydedildi.\n")
        browser.close()

# --- GROQ API (LLAMA 3.1) AKILLI DOĞRULAMA ---
def llm_ile_veriyi_duzenle(baslik, ham_metin, urun_tipi):
    if urun_tipi == "GPU":
        beklenen_anahtarlar = ["marka", "gpu_uretici", "gpu_model", "bellek", "bellek_tipi", "bit_degeri"]
        ek_bilgi = "Örn: marka: ASUS, gpu_uretici: NVIDIA, gpu_model: RTX 4070 Ti, bellek: 12 GB, bellek_tipi: GDDR6X, bit_degeri: 192 Bit"
        urun_ipucu = "Ekran kartlarının Bellek (GB), Bellek Tipi (GDDR) ve Bit değerleri genellikle ÜRÜN BAŞLIĞINDA açıkça yazar. Tablolara inmeden önce başlığı analiz et!"
    elif urun_tipi == "RAM":
        beklenen_anahtarlar = ["marka", "kapasite", "bellek_tipi", "frekans_hizi", "gecikme_degeri"]
        ek_bilgi = "Örn: marka: Corsair, kapasite: 32 GB (2x16), bellek_tipi: DDR5, frekans_hizi: 6000 MHz, gecikme_degeri: CL30"
        urun_ipucu = "Bilgisayar parçalarının kapasite (GB), hız (MHz), gecikme (CL) ve DDR tipleri genellikle ÜRÜN BAŞLIĞINDA açıkça yazar."
    else: return None

    ana_prompt = f"""Sen bir veri uzmanısın. Aşağıdaki metinden özellikleri bul ve SADECE JSON formatında çıktı ver.
ÖNEMLİ İPUCU: {urun_ipucu}
Bulamadıklarına "Belirtilmemiş" yaz.
İstenen Özellikler: {", ".join(beklenen_anahtarlar)}
({ek_bilgi})
Ürün Başlığı: {baslik}
Ham Metin: {ham_metin}"""
    
    hata_gecmisi = "" 
    max_deneme = 3
    
    for deneme in range(max_deneme):
        guncel_prompt = ana_prompt
        if hata_gecmisi: guncel_prompt += f"\n\nDİKKAT! ÖNCEKİ HATAN:\n{hata_gecmisi}"
            
        try:
            response = client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": guncel_prompt}]
            )
            icerik = response.choices[0].message.content
            match = re.search(r'\{.*\}', icerik, re.DOTALL)
            if match: temiz_metin = match.group(0)
            else: temiz_metin = icerik.replace('```json', '').replace('```', '').strip()
            
            veri = json.loads(temiz_metin)
            eksik_anahtarlar = [k for k in beklenen_anahtarlar if k not in veri]
            tembel_cevaplar = [k for k, v in veri.items() if str(v).strip() == "" or "belirtilmemiş" in str(v).strip().lower()]
            
            if eksik_anahtarlar or tembel_cevaplar:
                hata_mesaji = ""
                if eksik_anahtarlar: hata_mesaji += f"Şu anahtarları JSON'a eklemeyi unuttun: {eksik_anahtarlar}. "
                if tembel_cevaplar and deneme < (max_deneme - 1): hata_mesaji += f"Şu değerlere 'Belirtilmemiş' dedin ama ÜRÜN BAŞLIĞINDA veya metnin içinde gizli olabilir, lütfen satır satır tekrar ara: {tembel_cevaplar}."
                if hata_mesaji: raise ValueError(hata_mesaji)
            return veri
            
        except json.JSONDecodeError as e:
            hata_gecmisi = "JSON formatı bozuk. Sadece süslü parantezlerle başlayan geçerli bir JSON gönder."
            time.sleep(1)
        except ValueError as e:
            hata_gecmisi = str(e)
            time.sleep(1)
        except Exception as e:
            time.sleep(3)
            
    return veri if 'veri' in locals() else None

# --- LİNK TOPLAMA ---
def sinerji_link_topla(page, ana_url):
    tum_linkler = set()
    sayfa_no = 1
    while True:
        try:
            page.goto(f"{ana_url}?px={sayfa_no}", timeout=60000)
            page.wait_for_timeout(3000) 
        except: break
            
        all_links = page.evaluate("Array.from(document.querySelectorAll('a')).map(a => a.href)")
        sayfadaki_linkler = [link for link in all_links if link and "-p-" in link]
        if not sayfadaki_linkler: break
            
        onceki_link_sayisi = len(tum_linkler)
        tum_linkler.update(sayfadaki_linkler)
        if len(tum_linkler) == onceki_link_sayisi: break
        sayfa_no += 1
        time.sleep(random.uniform(2, 4))
        
    print(f"Sitede Toplam {len(tum_linkler)} link bulundu.\n")
    return list(tum_linkler)

def urunu_cek_ve_kaydet(page, cur, conn, link, urun_tipi):
    page.goto(link, timeout=60000)
    page.wait_for_timeout(3000) 
    
    try:
        baslik = page.locator("h1").inner_text()
        
        ham_fiyat = page.evaluate("""() => {
            let f = document.querySelector('.price, span[itemprop="price"], .product-price');
            return f ? f.innerText : null;
        }""")
        guncel_fiyat = fiyati_sayiya_cevir(ham_fiyat)
        su_an = datetime.now()

        # --- YENİ EKLENEN: RESİM LİNKİNİ ÇEKME ---
        resim_url = page.evaluate("""() => {
            let metaImg = document.querySelector('meta[property="og:image"]');
            return metaImg ? metaImg.content : null;
        }""")

        ozellikler = page.evaluate("""() => {
            let tablolar = Array.from(document.querySelectorAll('table')).filter(t => !t.innerText.includes('Taksit') && !t.innerText.includes('Tutar'));
            if (tablolar.length > 0) return tablolar.map(t => t.innerText).join('\\n');
            let aciklama = document.querySelector('.tab-content, .product-description, #product-detail');
            return aciklama ? aciklama.innerText : 'Bulunamadı';
        }""")
    except Exception as e:
        print(f"Sayfa okuma hatası: {e}")
        return None
    
    veri = llm_ile_veriyi_duzenle(baslik, ozellikler.strip(), urun_tipi)
    
    if veri:
        for anahtar, deger in veri.items():
            if deger is not None: veri[anahtar] = str(deger)

        stok_bilgisi = 'Stokta' if guncel_fiyat else 'Tükendi'

        # --- YENİ EKLENEN: SQL INSERT İÇİNE RESİM URL EKLENDİ ---
        if urun_tipi == "GPU":
            cur.execute("""INSERT INTO ekran_kartlari (marka, gpu_uretici, gpu_model, bellek, bellek_tipi, bit_degeri, urun_linki, satici, fiyat, son_guncelleme, stok_durumu, resim_url) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (urun_linki) DO NOTHING;""", 
                (veri.get('marka'), veri.get('gpu_uretici'), veri.get('gpu_model'), veri.get('bellek'), veri.get('bellek_tipi'), veri.get('bit_degeri'), link, 'Sinerji', guncel_fiyat, su_an, stok_bilgisi, resim_url))
        elif urun_tipi == "RAM":
            cur.execute("""INSERT INTO ramler (marka, kapasite, bellek_tipi, frekans_hizi, gecikme_degeri, urun_linki, satici, fiyat, son_guncelleme, stok_durumu, resim_url) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (urun_linki) DO NOTHING;""", 
                (veri.get('marka'), veri.get('kapasite'), veri.get('bellek_tipi'), veri.get('frekans_hizi'), veri.get('gecikme_degeri'), link, 'Sinerji', guncel_fiyat, su_an, stok_bilgisi, resim_url))
        
        if guncel_fiyat:
            cur.execute("INSERT INTO fiyat_gecmisi (urun_linki, fiyat, tarih) VALUES (%s, %s, %s)", (link, guncel_fiyat, su_an))
            
        conn.commit()
        veri['kaydedilen_fiyat_tl'] = guncel_fiyat
        veri['stok_durumu'] = stok_bilgisi
        return veri
        
    return None

# --- ANA VERİ ÇEKME MOTORU ---
def sinerji_verileri_cek(kategori_url, urun_tipi):
    print(f"\n========== SİNERJİ {urun_tipi} KONTROL VE HASAT MERKEZİ ==========")
    conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
    cur = conn.cursor()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(storage_state=CEREZ_DOSYASI, viewport={"width": 1920, "height": 1080}, user_agent=SABIT_KIMLIK)
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        
        tum_linkler = sinerji_link_topla(page, kategori_url)
        if not tum_linkler:
            browser.close()
            return
            
        kayitli_veriler = kayitli_linkleri_ve_fiyatlari_al(urun_tipi) 
        eski_linkler = [link for link in tum_linkler if link in kayitli_veriler]
        yeni_linkler = [link for link in tum_linkler if link not in kayitli_veriler]
        
        print(f"Sitede Toplam: {len(tum_linkler)} Ürün")
        print(f"Kayıtlı (Fiyatı Kontrol Edilecek): {len(eski_linkler)} Ürün")
        print(f"Yeni Eklenecek: {len(yeni_linkler)} Ürün\n")
        
        if eski_linkler:
            print("🔍 1. AŞAMA: Eski ürünlerin fiyat değişimleri kontrol ediliyor...")
            tablo = "ekran_kartlari" if urun_tipi == "GPU" else "ramler"
            su_an = datetime.now()
            
            for index, link in enumerate(eski_linkler):
                try:
                    page.goto(link, timeout=40000)
                    ham_fiyat = page.evaluate("() => { let f = document.querySelector('.price, span[itemprop=\"price\"]'); return f ? f.innerText : null; }")
                    guncel_fiyat = fiyati_sayiya_cevir(ham_fiyat)
                    eski_fiyat = kayitli_veriler[link]

                    # --- YENİ EKLENEN: ESKİ ÜRÜNLERİN DE RESMİNİ ÇEK VE GÜNCELLE ---
                    resim_url = page.evaluate("() => { let metaImg = document.querySelector('meta[property=\"og:image\"]'); return metaImg ? metaImg.content : null; }")

                    if guncel_fiyat: 
                        if guncel_fiyat != eski_fiyat:
                            cur.execute(f"UPDATE {tablo} SET fiyat = %s, son_guncelleme = %s, stok_durumu = 'Stokta', resim_url = %s WHERE urun_linki = %s", (guncel_fiyat, su_an, resim_url, link))
                            cur.execute("INSERT INTO fiyat_gecmisi (urun_linki, fiyat, tarih) VALUES (%s, %s, %s)", (link, guncel_fiyat, su_an))
                            conn.commit()
                            print(f"[{index+1}/{len(eski_linkler)}] FİYAT DEĞİŞTİ: {link.split('/')[-1][:30]}...")
                        else:
                            # Fiyat sabit kalsa da resmi güncelle
                            cur.execute(f"UPDATE {tablo} SET son_guncelleme = %s, stok_durumu = 'Stokta', resim_url = %s WHERE urun_linki = %s", (su_an, resim_url, link))
                            conn.commit()
                            print(f"[{index+1}/{len(eski_linkler)}] Fiyat Sabit: {link.split('/')[-1][:30]}...")
                    else:
                        # Tükense de resmi güncelle
                        cur.execute(f"UPDATE {tablo} SET son_guncelleme = %s, stok_durumu = 'Tükendi', resim_url = %s WHERE urun_linki = %s", (su_an, resim_url, link))
                        conn.commit()
                        print(f"[{index+1}/{len(eski_linkler)}] ❌ STOKTA YOK: {link.split('/')[-1][:30]}...")
                        
                except Exception as e:
                    pass
                time.sleep(0.5) 
            print("✅ Fiyat kontrolleri tamamlandı!\n")

        if yeni_linkler:
            print("🚀 2. AŞAMA: Yeni ürünler veritabanına ekleniyor...")
            for index, link in enumerate(yeni_linkler):
                try:
                    veri = urunu_cek_ve_kaydet(page, cur, conn, link, urun_tipi)
                    if veri: print(f"[{index+1}/{len(yeni_linkler)}] => Yeni Kaydedildi: {link.split('/')[-1][:30]}")
                except Exception as e: pass
                time.sleep(random.uniform(2, 4))
            
        browser.close()
        cur.close()
        conn.close()

def fiyat_karsilastirma_raporu(urun_tipi):
    print(f"\n\n=========================================================================")
    print(f" 🏆 {urun_tipi.upper()} ORTAK ÜRÜNLER FİYAT KIYASLAMA RAPORU (SİNERJİ vs İNCEHESAP) 🏆")
    print(f"=========================================================================")
    try:
        conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
        cur = conn.cursor()
        
        if urun_tipi == "GPU":
            cur.execute("""
                SELECT s1.marka, s1.gpu_model, s1.fiyat, s2.fiyat
                FROM ekran_kartlari s1
                JOIN ekran_kartlari s2 ON s1.marka = s2.marka AND s1.gpu_model = s2.gpu_model
                WHERE s1.satici = 'Sinerji' AND s2.satici = 'İncehesap' AND s1.fiyat IS NOT NULL AND s2.fiyat IS NOT NULL;
            """)
        else:
            cur.execute("""
                SELECT s1.marka, s1.kapasite, s1.fiyat, s2.fiyat
                FROM ramler s1
                JOIN ramler s2 ON s1.marka = s2.marka AND s1.kapasite = s2.kapasite AND s1.frekans_hizi = s2.frekans_hizi
                WHERE s1.satici = 'Sinerji' AND s2.satici = 'İncehesap' AND s1.fiyat IS NOT NULL AND s2.fiyat IS NOT NULL;
            """)
            
        ortak_urunler = cur.fetchall()
        if not ortak_urunler:
            print("  Henüz her iki sitede ortak olarak satılan bir ürün tespit edilemedi.")
        else:
            print(f"{'MARKA MODEL':<35} | {'SİNERJİ':<12} | {'İNCEHESAP':<12} | {'DURUM'}")
            print("-" * 85)
            for urun in ortak_urunler:
                isim = f"{urun[0]} {urun[1]}"[:33] 
                sinerji_fiyat = urun[2]
                incehesap_fiyat = urun[3]
                
                if sinerji_fiyat < incehesap_fiyat: durum = "🔥 Sinerji Daha Ucuz"
                elif incehesap_fiyat < sinerji_fiyat: durum = "🔥 İncehesap Daha Ucuz"
                else: durum = "⚖️ Fiyatlar Aynı"
                print(f"{isim:<35} | {sinerji_fiyat:<9} TL | {incehesap_fiyat:<9} TL | {durum}")
                
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Rapor oluşturulurken hata: {e}")

if __name__ == "__main__":
    veritabani_tablo_olustur()
    if not os.path.exists(CEREZ_DOSYASI): cerezleri_olustur()
    
    if os.path.exists(CEREZ_DOSYASI):
        sinerji_verileri_cek("https://www.sinerji.gen.tr/ekran-karti-c-2023", "GPU")
        fiyat_karsilastirma_raporu("GPU") 
        sinerji_verileri_cek("https://www.sinerji.gen.tr/bellek-ram-c-2010", "RAM")
        fiyat_karsilastirma_raporu("RAM")