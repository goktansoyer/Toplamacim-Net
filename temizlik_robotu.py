import psycopg2
import re

DB_SIFRE = "BURAYA_KENDI_DB_SIFRENIZI_GIRIN"

def formati_standartlastir(deger, tur):
    if not deger or "belirtilmemiş" in str(deger).lower():
        return "Belirtilmemiş"
        
    deger = str(deger).strip()
    
    # --- ORTAK: Kapasite / Bellek (GB) ---
    if tur in ["kapasite", "gpu_bellek"]:
        if deger.isdigit(): return f"{deger} GB"
        return re.sub(r'(\d+)\s*gb', r'\1 GB', deger, flags=re.IGNORECASE)

    # --- RAM ÖZEL ---
    elif tur == "hiz":
        if deger.isdigit(): return f"{deger} MHz"
        return re.sub(r'(\d+)\s*mhz', r'\1 MHz', deger, flags=re.IGNORECASE)
    elif tur == "gecikme":
        if deger.isdigit() or re.match(r'^\d+(-\d+)*$', deger): return f"CL{deger}"
        return re.sub(r'cl\s*(\d+)', r'CL\1', deger, flags=re.IGNORECASE)
    elif tur == "ram_bellek_tipi":
        match = re.search(r'DDR\s*(\d)', deger, flags=re.IGNORECASE)
        if match: return f"DDR{match.group(1)}"
        if deger.lower() in ["ram", "bellek", "yok", "var", "-"] or "ram" in deger.lower(): return "Belirtilmemiş"

    # --- GPU ÖZEL ---
    elif tur == "gpu_bellek_tipi":
        match = re.search(r'(GDDR\d[X]?)', deger, flags=re.IGNORECASE)
        if match: return match.group(1).upper()
        if "ddr" not in deger.lower(): return "Belirtilmemiş"
        
    elif tur == "bit_degeri":
        match = re.search(r'(\d+)\s*[-]*\s*bit', deger, flags=re.IGNORECASE)
        if match: return f"{match.group(1)} Bit"
        if deger.isdigit(): return f"{deger} Bit"

    # --- YENİ: GPU MODEL STANDARTLAŞTIRICI ---
    elif tur == "gpu_model":
        silinecek_kelimeler = ["geforce", "radeon", "quadro", "intel", "vga"]
        
        for kelime in silinecek_kelimeler:
            deger = re.sub(rf'\b{kelime}\b', '', deger, flags=re.IGNORECASE)
            
        # --- TI VE SUPER DÜZELTMESİ ---
        # Ne şekilde yazılırsa yazılsın (TI, ti, Ti, tı) bitişik olsa bile ayırıp " Ti" yapar
        deger = re.sub(r'\s*t[ıi]\b', ' Ti', deger, flags=re.IGNORECASE)
        
        # Bitişik yazılmış Super'leri ayırır ve ilk harfini büyük yapar
        deger = re.sub(r'\s*super\b', ' Super', deger, flags=re.IGNORECASE)
        # ------------------------------

        deger = " ".join(deger.split())
        return deger

    return deger

def veritabanini_temizle():
    print("========== EVRENSEL VERİ TEMİZLİĞİ BAŞLIYOR ==========")
    conn = psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")
    cur = conn.cursor()

    # 1. RAM TEMİZLİĞİ 
    print("\n--- RAM Tablosu Temizleniyor ---")
    cur.execute("SELECT id, frekans_hizi, kapasite, gecikme_degeri, bellek_tipi FROM ramler;")
    for kayit in cur.fetchall():
        db_id, e_hiz, e_kap, e_gec, e_tip = kayit
        y_hiz = formati_standartlastir(e_hiz, "hiz")
        y_kap = formati_standartlastir(e_kap, "kapasite")
        y_gec = formati_standartlastir(e_gec, "gecikme")
        y_tip = formati_standartlastir(e_tip, "ram_bellek_tipi")
        if e_hiz != y_hiz or e_kap != y_kap or e_gec != y_gec or e_tip != y_tip:
            cur.execute("UPDATE ramler SET frekans_hizi=%s, kapasite=%s, gecikme_degeri=%s, bellek_tipi=%s WHERE id=%s", (y_hiz, y_kap, y_gec, y_tip, db_id))
            print(f"RAM ID {db_id} Düzeltildi.")

    # 2. GPU TEMİZLİĞİ (MODEL SÜTUNU EKLENDİ)
    print("\n--- EKRAN KARTI Tablosu Temizleniyor ---")
    # gpu_model sütununu da veritabanından çekiyoruz
    cur.execute("SELECT id, bellek, bellek_tipi, bit_degeri, gpu_model FROM ekran_kartlari;")
    for kayit in cur.fetchall():
        db_id, e_bel, e_tip, e_bit, e_mod = kayit
        
        y_bel = formati_standartlastir(e_bel, "gpu_bellek")
        y_tip = formati_standartlastir(e_tip, "gpu_bellek_tipi")
        y_bit = formati_standartlastir(e_bit, "bit_degeri")
        y_mod = formati_standartlastir(e_mod, "gpu_model") # Modeli süzgeçten geçir
        
        if e_bel != y_bel or e_tip != y_tip or e_bit != y_bit or e_mod != y_mod:
            cur.execute("UPDATE ekran_kartlari SET bellek=%s, bellek_tipi=%s, bit_degeri=%s, gpu_model=%s WHERE id=%s", (y_bel, y_tip, y_bit, y_mod, db_id))
            print(f"GPU ID {db_id} Düzeltildi:")
            if e_mod != y_mod: print(f"  Model: {e_mod} -> {y_mod}")
            if e_bel != y_bel: print(f"  Bellek: {e_bel} -> {y_bel}")
            if e_tip != y_tip: print(f"  Tip: {e_tip} -> {y_tip}")
            if e_bit != y_bit: print(f"  Bit: {e_bit} -> {y_bit}")
            print("-" * 30)

    conn.commit()
    cur.close()
    conn.close()
    print("\nİşlem Tamam! Tüm veritabanı parlatıldı.")

if __name__ == "__main__":
    veritabanini_temizle()