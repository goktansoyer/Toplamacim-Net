from playwright.sync_api import sync_playwright
import time
import json
import psycopg2
import re
from groq import Groq

# --- AYARLAR ---
GROQ_API_KEY = "BURAYA_KENDI_API_ANAHTARINIZI_GIRIN" 
client = Groq(api_key=GROQ_API_KEY)
DB_SIFRE = "BURAYA_KENDI_DB_SIFRENIZI_GIRIN"

SABIT_KIMLIK = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

def eksik_verileri_getir(cur):
    eksikler = []
    
    # 1. RAM Tablosundaki Eksikler
    cur.execute("""
        SELECT id, marka, kapasite, bellek_tipi, frekans_hizi, gecikme_degeri, urun_linki, 'RAM' as urun_tipi
        FROM ramler 
        WHERE marka ILIKE '%Belirtilmemiş%' OR kapasite ILIKE '%Belirtilmemiş%' 
           OR bellek_tipi ILIKE '%Belirtilmemiş%' OR frekans_hizi ILIKE '%Belirtilmemiş%' 
           OR gecikme_degeri ILIKE '%Belirtilmemiş%';
    """)
    eksikler.extend(cur.fetchall())

    # 2. GPU Tablosundaki Eksikler
    cur.execute("""
        SELECT id, marka, gpu_uretici, gpu_model, bellek, bellek_tipi, bit_degeri, urun_linki, 'GPU' as urun_tipi
        FROM ekran_kartlari 
        WHERE marka ILIKE '%Belirtilmemiş%' OR gpu_uretici ILIKE '%Belirtilmemiş%' 
           OR gpu_model ILIKE '%Belirtilmemiş%' OR bellek ILIKE '%Belirtilmemiş%' 
           OR bellek_tipi ILIKE '%Belirtilmemiş%' OR bit_degeri ILIKE '%Belirtilmemiş%';
    """)
    
    # --- DÜZELTME 1: Tuple Hatası Giderildi ---
    # İki tablodan gelen sonuçları direkt listeye ekliyoruz, zorla sıralama yapmıyoruz
    eksikler.extend(cur.fetchall())
    
    return eksikler

def eksikleri_llm_ile_tamamla(baslik, ham_metin, mevcut_veri, urun_tipi):
    if urun_tipi == "GPU":
        ipucu = "Bu bir Ekran Kartıdır. Bellek (GB), Bellek Tipi (GDDR) ve Bit değerleri genellikle başlıkta açıkça yazar."
    else:
        ipucu = "Bu bir RAM'dir. Kapasite (GB), hız (MHz), gecikme (CL) ve DDR tipleri genellikle başlıkta açıkça yazar."

    prompt = f"""Sen bir veritabanı uzmanısın. Görevin aşağıdaki mevcut JSON verisindeki 'Belirtilmemiş' yazan alanları, Ürün Başlığı ve Metne bakarak doldurmak.
{ipucu}

Ürün Başlığı: {baslik}
Ham Metin: {ham_metin}
Mevcut Veri: {json.dumps(mevcut_veri, ensure_ascii=False)}

KURALLAR:
1. SADECE tek bir geçerli JSON objesi döndür.
2. Açıklama veya sohbet metni yazma.
"""
    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e: 
        print(f"LLM Format Hatası: {e}")
        return None

def mufettis_botunu_calistir():
    conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
    cur = conn.cursor()
    eksik_kayitlar = eksik_verileri_getir(cur)
    
    if not eksik_kayitlar:
        print("🎉 Harika! Veritabanında hiçbir eksik veya 'Belirtilmemiş' veri bulunamadı.")
        cur.close()
        conn.close()
        return

    print(f"Veritabanında toplam {len(eksik_kayitlar)} adet eksik kayıt bulundu. Kurtarma başlıyor...\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(user_agent=SABIT_KIMLIK)
        page = context.new_page()

        for index, kayit in enumerate(eksik_kayitlar):
            db_id = kayit[0]
            urun_tipi = kayit[-1] # En sona eklediğimiz etiket (RAM veya GPU)
            link = kayit[-2]      # Link sondan bir önceki
            
            # Veriyi dinamik olarak paketliyoruz
            if urun_tipi == "RAM":
                mevcut_veri = {"marka": kayit[1], "kapasite": kayit[2], "bellek_tipi": kayit[3], "frekans_hizi": kayit[4], "gecikme_degeri": kayit[5]}
            else:
                mevcut_veri = {"marka": kayit[1], "gpu_uretici": kayit[2], "gpu_model": kayit[3], "bellek": kayit[4], "bellek_tipi": kayit[5], "bit_degeri": kayit[6]}

            print(f"[{index+1}/{len(eksik_kayitlar)}] [{urun_tipi}] İşleniyor: {link}")
            
            try:
                page.goto(link, timeout=60000)
                
                # --- ORTAK GÜVENLİK BEKÇİSİ ---
                try:
                    page.wait_for_selector("h1", timeout=5000)
                except:
                    print("🚨 DİKKAT: Sayfa yüklenemedi. Cloudflare veya Güvenlik duvarına takılmış olabiliriz!")
                    print("👉 Lütfen açılan tarayıcıda varsa CAPTCHA'yı çözün veya sayfanın açılmasını bekleyin.")
                    page.wait_for_selector("h1", timeout=300000) # 5 dakika bekle
                    print("✅ Duvar aşıldı! İşleme devam ediliyor...")
                # -------------------------------------
                
                baslik = page.locator("h1").first.inner_text()
                ozellikler = page.evaluate("document.body.innerText")

                yeni_veri = eksikleri_llm_ile_tamamla(baslik, ozellikler, mevcut_veri, urun_tipi)

                if yeni_veri:
                    
                    # --- DÜZELTME 2: Tip Dönüştürücü Zırhı Eklendi ---
                    # Yapay zekanın gönderdiği sayıları (int/float) zorla metne (string) çevirir.
                    for anahtar, deger in yeni_veri.items():
                        if deger is not None:
                            yeni_veri[anahtar] = str(deger)
                    # ------------------------------------------------

                    if urun_tipi == "RAM":
                        cur.execute("UPDATE ramler SET marka=%s, kapasite=%s, bellek_tipi=%s, frekans_hizi=%s, gecikme_degeri=%s WHERE id=%s",
                            (yeni_veri.get('marka', mevcut_veri['marka']), yeni_veri.get('kapasite', mevcut_veri['kapasite']), yeni_veri.get('bellek_tipi', mevcut_veri['bellek_tipi']), yeni_veri.get('frekans_hizi', mevcut_veri['frekans_hizi']), yeni_veri.get('gecikme_degeri', mevcut_veri['gecikme_degeri']), db_id))
                    else:
                        cur.execute("UPDATE ekran_kartlari SET marka=%s, gpu_uretici=%s, gpu_model=%s, bellek=%s, bellek_tipi=%s, bit_degeri=%s WHERE id=%s",
                            (yeni_veri.get('marka', mevcut_veri['marka']), yeni_veri.get('gpu_uretici', mevcut_veri['gpu_uretici']), yeni_veri.get('gpu_model', mevcut_veri['gpu_model']), yeni_veri.get('bellek', mevcut_veri['bellek']), yeni_veri.get('bellek_tipi', mevcut_veri['bellek_tipi']), yeni_veri.get('bit_degeri', mevcut_veri['bit_degeri']), db_id))
                    
                    conn.commit()
                    print("=> Başarıyla Güncellendi.")
                else:
                    print("=> LLM yeni veri üretemedi.")

            except Exception as e:
                print(f"Hata oluştu (Bu ürün atlanıyor): {e}")
                conn.rollback()
            
            import random
            time.sleep(random.uniform(3, 6))

        browser.close()
    cur.close()
    conn.close()
    print("\n========== EVRENSEL EKSİK GİDERME TAMAMLANDI ==========")

if __name__ == "__main__":
    mufettis_botunu_calistir()