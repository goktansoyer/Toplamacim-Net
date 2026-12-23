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

INCEHESAP_CEREZ = "incehesap_cerez.json"
SABIT_KIMLIK = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# --- FİYAT TEMİZLEME NEŞTERİ ---
def fiyati_sayiya_cevir(fiyat_metni):
    if not fiyat_metni: return None
    if ',' in fiyat_metni: fiyat_metni = fiyat_metni.split(',')[0]
    sadece_sayi = re.sub(r'[^0-9]', '', fiyat_metni)
    return int(sadece_sayi) if sadece_sayi.isdigit() else None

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
        print("Veritabanı tabloları ve güncel sütunlar (Resim URL dahil) hazır.\n")
    except Exception as e:
        print(f"Veritabanı bağlantı/güncelleme hatası: {e}")

# --- VERİTABANI HAFIZASI (LİNKLER VE ESKİ FİYATLAR) ---
def kayitli_linkleri_ve_fiyatlari_al(urun_tipi):
    try:
        conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
        cur = conn.cursor()
        tablo_adi = "ekran_kartlari" if urun_tipi == "GPU" else "ramler"
        
        cur.execute(f"SELECT urun_linki, fiyat FROM {tablo_adi} WHERE satici = 'İncehesap';")
        kayitli_veriler = {row[0]: row[1] for row in cur.fetchall()}
        cur.close()
        conn.close()
        return kayitli_veriler
    except Exception as e:
        print(f"Hafıza kontrol hatası: {e}")
        return {}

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

    prompt = f"""Sen veri çıkaran bir robotsun. Aşağıdaki metinden özellikleri bul ve SADECE JSON formatında çıktı ver. Sohbet etme, açıklama yapma. Bulamadıklarına "Belirtilmemiş" yaz.
ÖNEMLİ İPUCU: {urun_ipucu}
İstenen Özellikler: {", ".join(beklenen_anahtarlar)}
({ek_bilgi})

Ürün Başlığı: {baslik}
Ham Metin: {ham_metin}"""
    
    try:
        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        print(f"LLM Format Hatası: {e}")
        return None

# --- LİNK TOPLAMA ---
def incehesap_link_topla(page, ana_url, beklenen_kategori_adi):
    tum_linkler = set()
    sayfa_no = 1
    ana_url = ana_url.rstrip('/') 
    
    if beklenen_kategori_adi == "Ekran Kartı":
        beyaz_liste = ["ekran-karti", "geforce", "radeon", "rtx", "gtx", "rx", "arc", "vga"]
        kara_liste = [
            "laptop", "notebook", "hazir-sistem", "tutucu", "kablo", "gamepad", 
            "islemci", "anakart", "kulaklik", "kasa", "monitor", "sogutucu"
        ]
    else:
        beyaz_liste = ["ram", "bellek", "ddr", "mhz", "gb"]
        kara_liste = [
            "usb", "flash", "anakart", "hazir-sistem", "kablo", "gamepad", 
            "tutucu", "oyuncu-koltugu", "mouse", "klavye", 
            "islemci", "onbellek", "islemcisi", "ekran-karti", "vga",
            "kulaklik", "kasa", "monitor", "sogutucu"
        ]

    print(f"\n[{beklenen_kategori_adi}] Sayfaları taranıyor...")
    engellenen_linkler = set() 

    while True:
        try:
            guncel_url = f"{ana_url}/sayfa-{sayfa_no}/" if sayfa_no > 1 else ana_url
            page.goto(guncel_url, timeout=60000)
            page.wait_for_timeout(3000) 

            sayfa_kategorisi = page.evaluate("""() => {
                let bc = document.querySelector('.breadcrumb, .category-title, h1');
                return bc ? bc.innerText : '';
            }""")

            if beklenen_kategori_adi.lower() not in sayfa_kategorisi.lower():
                break
            if ana_url not in page.url:
                break
                
        except Exception as e:
            break
            
        all_links = page.evaluate("Array.from(document.querySelectorAll('a')).map(a => a.href)")
        sayfadaki_linkler = []
        for link in all_links:
            if link and "-fiyati-" in link and "incehesap.com" in link:
                link_kucuk = link.lower()
                if any(kara_kelime in link_kucuk for kara_kelime in kara_liste): continue 
                if any(beyaz_kelime in link_kucuk for beyaz_kelime in beyaz_liste):
                    sayfadaki_linkler.append(link)
        
        if not sayfadaki_linkler: break
        onceki_size = len(tum_linkler)
        tum_linkler.update(sayfadaki_linkler)
        if len(tum_linkler) == onceki_size: break 
        
        print(f"Sayfa {sayfa_no} tarandı. Toplam link: {len(tum_linkler)}")
        sayfa_no += 1
        time.sleep(random.uniform(2, 4))
        
    return list(tum_linkler)

def urunu_cek_ve_kaydet(page, cur, conn, link, urun_tipi):
    page.goto(link, timeout=60000)
    page.wait_for_timeout(3000) 
    
    try:
        baslik = page.locator("h1").first.inner_text()
        
        ham_fiyat = page.evaluate("""() => {
            let f = document.querySelector('.current-price, .price, .product-price, .urun-fiyat, .price-new');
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
            let tablolar = Array.from(document.querySelectorAll('table')).map(t => t.innerText).join('\\n');
            let aciklama = document.querySelector('.product-desc, #product-detail, .tech-specs');
            let ekstra = aciklama ? aciklama.innerText : '';
            return tablolar + '\\n' + ekstra;
        }""")
    except Exception as e:
        print(f"Sayfa okunurken hata: {e}")
        return None
    
    veri = llm_ile_veriyi_duzenle(baslik, ozellikler.strip(), urun_tipi)
    
    if veri:
        for anahtar, deger in veri.items():
            if deger is not None: veri[anahtar] = str(deger)

        stok_bilgisi = 'Stokta' if guncel_fiyat else 'Tükendi'

        # --- YENİ EKLENEN: SQL INSERT İÇİNE RESİM URL EKLENDİ ---
        if urun_tipi == "GPU":
            cur.execute("""INSERT INTO ekran_kartlari (marka, gpu_uretici, gpu_model, bellek, bellek_tipi, bit_degeri, urun_linki, satici, fiyat, son_guncelleme, stok_durumu, resim_url) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (urun_linki) DO NOTHING;""", 
                (veri.get('marka'), veri.get('gpu_uretici'), veri.get('gpu_model'), veri.get('bellek'), veri.get('bellek_tipi'), veri.get('bit_degeri'), link, 'İncehesap', guncel_fiyat, su_an, stok_bilgisi, resim_url))
        elif urun_tipi == "RAM":
            cur.execute("""INSERT INTO ramler (marka, kapasite, bellek_tipi, frekans_hizi, gecikme_degeri, urun_linki, satici, fiyat, son_guncelleme, stok_durumu, resim_url) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (urun_linki) DO NOTHING;""", 
                (veri.get('marka'), veri.get('kapasite'), veri.get('bellek_tipi'), veri.get('frekans_hizi'), veri.get('gecikme_degeri'), link, 'İncehesap', guncel_fiyat, su_an, stok_bilgisi, resim_url))
        
        if guncel_fiyat:
            cur.execute("INSERT INTO fiyat_gecmisi (urun_linki, fiyat, tarih) VALUES (%s, %s, %s)", (link, guncel_fiyat, su_an))
        
        conn.commit()
        veri['kaydedilen_fiyat_tl'] = guncel_fiyat
        veri['stok_durumu'] = stok_bilgisi
        return veri
    return None

# --- ANA VERİ ÇEKME MOTORU ---
def incehesap_verileri_cek(kategori_url, urun_tipi):
    print(f"\n========== İNCEHESAP {urun_tipi} KONTROL VE HASAT MERKEZİ ==========")
    conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
    cur = conn.cursor()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context_args = {"viewport": {"width": 1920, "height": 1080}, "user_agent": SABIT_KIMLIK}
        if os.path.exists(INCEHESAP_CEREZ):
            context_args["storage_state"] = INCEHESAP_CEREZ
            
        context = browser.new_context(**context_args)
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        
        if not os.path.exists(INCEHESAP_CEREZ):
            print("İncehesap ana sayfasına giriliyor (Güvenlik kontrolü)...")
            page.goto("https://www.incehesap.com/", timeout=60000)
            time.sleep(10)
            context.storage_state(path=INCEHESAP_CEREZ)

        beklenen_kategori = "Ekran Kartı" if urun_tipi == "GPU" else "Ram"
        tum_linkler = incehesap_link_topla(page, kategori_url, beklenen_kategori)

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
            print("🔍 1. AŞAMA: Eski ürünlerin fiyat/stok değişimleri kontrol ediliyor...")
            tablo = "ekran_kartlari" if urun_tipi == "GPU" else "ramler"
            su_an = datetime.now()
            
            for index, link in enumerate(eski_linkler):
                try:
                    page.goto(link, timeout=40000)
                    ham_fiyat = page.evaluate("() => { let f = document.querySelector('.current-price, .price, .product-price, .urun-fiyat, .price-new'); return f ? f.innerText : null; }")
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
                            # Fiyat değişmemiş olsa bile resmi veritabanına kaydet
                            cur.execute(f"UPDATE {tablo} SET son_guncelleme = %s, stok_durumu = 'Stokta', resim_url = %s WHERE urun_linki = %s", (su_an, resim_url, link))
                            conn.commit()
                            print(f"[{index+1}/{len(eski_linkler)}] Fiyat Sabit: {link.split('/')[-1][:30]}...")
                    else:
                        # Tükense bile resmini veritabanına kaydet
                        cur.execute(f"UPDATE {tablo} SET son_guncelleme = %s, stok_durumu = 'Tükendi', resim_url = %s WHERE urun_linki = %s", (su_an, resim_url, link))
                        conn.commit()
                        print(f"[{index+1}/{len(eski_linkler)}] ❌ STOKTA YOK: {link.split('/')[-1][:30]}...")
                        
                except Exception as e:
                    pass
                time.sleep(0.5) 
            print("✅ Fiyat ve Stok kontrolleri tamamlandı!\n")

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
        print(f"✅ {urun_tipi} kategorisi için tüm işlemler tamamlandı!")

def fiyat_karsilastirma_raporu(urun_tipi):
    print(f"\n\n=========================================================================================")
    print(f" 🏆 {urun_tipi.upper()} DETAYLI ORTAK ÜRÜNLER FİYAT KIYASLAMA RAPORU (SİNERJİ vs İNCEHESAP) 🏆")
    print(f"=========================================================================================")
    try:
        conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
        cur = conn.cursor()
        
        if urun_tipi == "GPU":
            cur.execute("""
                SELECT s1.marka, s1.gpu_model, s1.bellek, s1.bellek_tipi, s1.fiyat, s2.fiyat, s1.stok_durumu, s2.stok_durumu
                FROM ekran_kartlari s1
                JOIN ekran_kartlari s2 
                  ON LOWER(s1.marka) = LOWER(s2.marka) 
                 AND LOWER(s1.gpu_model) = LOWER(s2.gpu_model)
                 AND REPLACE(LOWER(s1.bellek), ' ', '') = REPLACE(LOWER(s2.bellek), ' ', '')
                WHERE s1.satici = 'Sinerji' AND s2.satici = 'İncehesap' AND s1.fiyat IS NOT NULL AND s2.fiyat IS NOT NULL;
            """)
        else:
            cur.execute("""
                SELECT s1.marka, s1.kapasite, s1.frekans_hizi, s1.gecikme_degeri, s1.fiyat, s2.fiyat, s1.stok_durumu, s2.stok_durumu
                FROM ramler s1
                JOIN ramler s2 
                  ON LOWER(s1.marka) = LOWER(s2.marka) 
                 AND REPLACE(LOWER(s1.kapasite), ' ', '') = REPLACE(LOWER(s2.kapasite), ' ', '')
                 AND REPLACE(LOWER(s1.frekans_hizi), ' ', '') = REPLACE(LOWER(s2.frekans_hizi), ' ', '')
                 AND REPLACE(LOWER(s1.gecikme_degeri), ' ', '') = REPLACE(LOWER(s2.gecikme_degeri), ' ', '')
                WHERE s1.satici = 'Sinerji' AND s2.satici = 'İncehesap' AND s1.fiyat IS NOT NULL AND s2.fiyat IS NOT NULL;
            """)
            
        ortak_urunler = cur.fetchall()
        if not ortak_urunler:
            print("  Henüz her iki sitede tam eşleşen bir ürün tespit edilemedi.")
        else:
            print(f"{'MARKA MODEL & ÖZELLİKLER':<45} | {'SİNERJİ':<10} | {'İNCEHESAP':<10} | {'DURUM'}")
            print("-" * 100)
            for urun in ortak_urunler:
                isim = f"{urun[0]} {urun[1]} ({urun[2]} {urun[3]})"[:43]
                sinerji_fiyat = urun[4]
                incehesap_fiyat = urun[5]
                
                if urun[6] == 'Tükendi' or urun[7] == 'Tükendi': durum = "⚠️ Biri veya İkisi Tükendi"
                elif sinerji_fiyat < incehesap_fiyat: durum = "🔥 Sinerji Daha Ucuz"
                elif incehesap_fiyat < sinerji_fiyat: durum = "🔥 İncehesap Daha Ucuz"
                else: durum = "⚖️ Fiyatlar Aynı"
                print(f"{isim:<45} | {sinerji_fiyat:<7} TL | {incehesap_fiyat:<7} TL | {durum}")
                
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Rapor oluşturulurken hata: {e}")

if __name__ == "__main__":
    veritabani_tablo_olustur()
    print("========== İNCEHESAP TAM OTOMATİK BOT BAŞLATILDI ==========")
    incehesap_verileri_cek("https://www.incehesap.com/ekran-karti-fiyatlari/", "GPU")
    fiyat_karsilastirma_raporu("GPU")
    incehesap_verileri_cek("https://www.incehesap.com/ram-fiyatlari/", "RAM")
    fiyat_karsilastirma_raporu("RAM")
    print("\n🎉 TÜM KATEGORİLER İÇİN İŞLEMLER KUSURSUZ ŞEKİLDE BİTİRİLDİ!")