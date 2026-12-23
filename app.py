from flask import Flask, render_template, request, jsonify
import psycopg2
from psycopg2.extras import RealDictCursor
import re

app = Flask(__name__)

DB_SIFRE = "BURAYA_KENDI_DB_SIFRENIZI_GIRIN" # Kendi şifreni kontrol et

def get_db_connection():
    return psycopg2.connect(dbname="postgres", user="postgres", password=DB_SIFRE, host="localhost", port="5432")

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    category = request.args.get('cat', 'GPU')
    sort_param = request.args.get('sort', 'default')
    
    query_words = []
    if query:
        query_normalized = query.replace('İ', 'i').replace('I', 'ı').replace('Ğ', 'ğ').replace('Ü', 'ü').replace('Ş', 'ş').replace('Ö', 'ö').replace('Ç', 'ç').lower()
        query_normalized = re.sub(r'(\d+)\s+(gb|mhz|bit|ti)', r'\1\2', query_normalized) 
        query_words = query_normalized.split()

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    
    order_clause = ""
    if sort_param == "asc":
        order_clause = "ORDER BY LEAST(s1.fiyat, s2.fiyat) ASC"
    elif sort_param == "desc":
        order_clause = "ORDER BY GREATEST(s1.fiyat, s2.fiyat) DESC"
    else:
        order_clause = "ORDER BY (CASE WHEN s1.stok_durumu = 'Stokta' AND s2.stok_durumu = 'Stokta' THEN 1 ELSE 0 END) DESC, RANDOM()"
    
    where_clauses = []
    params = []

    if category == "GPU":
        for word in query_words:
            where_clauses.append("REPLACE(LOWER(CONCAT_WS(' ', s1.marka, s2.marka, s1.gpu_model, s2.gpu_model, s1.bellek, s2.bellek, s1.bellek_tipi, s2.bellek_tipi)), ' ', '') LIKE %s")
            params.append(f"%{word}%")
        
        where_str = " AND ".join(where_clauses) if where_clauses else "1=1"
        where_str += " AND (s1.stok_durumu = 'Stokta' OR s2.stok_durumu = 'Stokta')"
        
        sql = f"""
            SELECT 
                COALESCE(s1.marka, s2.marka) as marka,
                COALESCE(s1.gpu_model, s2.gpu_model) as model,
                COALESCE(s1.bellek, s2.bellek) as bellek,
                COALESCE(s1.bellek_tipi, s2.bellek_tipi) as tip,
                COALESCE(s1.bit_degeri, s2.bit_degeri) as bit,
                s1.fiyat as sinerji_fiyat,
                s1.urun_linki as sinerji_link,
                s1.stok_durumu as sinerji_stok,
                s2.fiyat as incehesap_fiyat,
                s2.urun_linki as incehesap_link,
                s2.stok_durumu as incehesap_stok,
                COALESCE(s1.resim_url, s2.resim_url) as resim_url
            FROM (SELECT * FROM ekran_kartlari WHERE satici = 'Sinerji') s1
            FULL OUTER JOIN (SELECT * FROM ekran_kartlari WHERE satici = 'İncehesap') s2 
                ON LOWER(s1.marka) = LOWER(s2.marka) 
                AND LOWER(s1.gpu_model) = LOWER(s2.gpu_model) 
                AND REPLACE(LOWER(s1.bellek), ' ', '') = REPLACE(LOWER(s2.bellek), ' ', '')
            WHERE {where_str}
            {order_clause}
            LIMIT 30;
        """
    else:
        for word in query_words:
            where_clauses.append("REPLACE(LOWER(CONCAT_WS(' ', s1.marka, s2.marka, s1.kapasite, s2.kapasite, s1.bellek_tipi, s2.bellek_tipi, s1.frekans_hizi, s2.frekans_hizi, s1.gecikme_degeri, s2.gecikme_degeri)), ' ', '') LIKE %s")
            params.append(f"%{word}%")
        
        where_str = " AND ".join(where_clauses) if where_clauses else "1=1"
        where_str += " AND (s1.stok_durumu = 'Stokta' OR s2.stok_durumu = 'Stokta')"

        sql = f"""
            SELECT 
                COALESCE(s1.marka, s2.marka) as marka,
                COALESCE(s1.kapasite, s2.kapasite) as model,
                COALESCE(s1.bellek_tipi, s2.bellek_tipi) as tip,
                COALESCE(s1.frekans_hizi, s2.frekans_hizi) as hiz,
                COALESCE(s1.gecikme_degeri, s2.gecikme_degeri) as cl,
                s1.fiyat as sinerji_fiyat,
                s1.urun_linki as sinerji_link,
                s1.stok_durumu as sinerji_stok,
                s2.fiyat as incehesap_fiyat,
                s2.urun_linki as incehesap_link,
                s2.stok_durumu as incehesap_stok,
                COALESCE(s1.resim_url, s2.resim_url) as resim_url
            FROM (SELECT * FROM ramler WHERE satici = 'Sinerji') s1
            FULL OUTER JOIN (SELECT * FROM ramler WHERE satici = 'İncehesap') s2 
                ON LOWER(s1.marka) = LOWER(s2.marka) 
                AND REPLACE(LOWER(s1.kapasite), ' ', '') = REPLACE(LOWER(s2.kapasite), ' ', '')
                AND REPLACE(LOWER(s1.frekans_hizi), ' ', '') = REPLACE(LOWER(s2.frekans_hizi), ' ', '')
                
                -- DÜZELTİLEN KISIM: %% kullanarak psycopg2 kütüphanesinin çökmesi engellendi!
                AND (CASE WHEN s1.urun_linki ILIKE '%%notebook%%' OR s1.urun_linki ILIKE '%%sodimm%%' THEN 1 ELSE 0 END) = (CASE WHEN s2.urun_linki ILIKE '%%notebook%%' OR s2.urun_linki ILIKE '%%sodimm%%' THEN 1 ELSE 0 END)
                
                -- CL değeri uyuşmazlığı zırhı (Biri boşsa esneklik gösterir)
                AND (REPLACE(LOWER(s1.gecikme_degeri), ' ', '') = REPLACE(LOWER(s2.gecikme_degeri), ' ', '') OR s1.gecikme_degeri IS NULL OR s2.gecikme_degeri IS NULL OR s1.gecikme_degeri = 'Belirtilmemiş' OR s2.gecikme_degeri = 'Belirtilmemiş')
                
            WHERE {where_str}
            {order_clause}
            LIMIT 30;
        """

    cur.execute(sql, tuple(params))
    results = cur.fetchall()
    cur.close()
    conn.close()

    for row in results:
        link = row['sinerji_link'] or row['incehesap_link']
        if link:
            raw_slug = link.rstrip('/').split('/')[-1]
            temiz_slug = re.sub(r'-fiyati-\d+|-p-\d+', '', raw_slug)
            temiz_slug = temiz_slug.replace('-', ' ').upper()
            row['ekstra_bilgi'] = temiz_slug
        else:
            row['ekstra_bilgi'] = "STANDART SÜRÜM"

    return jsonify(results)

@app.route('/history')
def get_history():
    link = request.args.get('link')
    if not link: return jsonify([])
    
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    cur.execute("""
        SELECT fiyat, TO_CHAR(tarih, 'DD.MM.YYYY HH24:MI') as tarih_format 
        FROM fiyat_gecmisi 
        WHERE urun_linki = %s 
        ORDER BY tarih DESC LIMIT 3;
    """, (link,))
    results = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify(results)

if __name__ == '__main__':
    app.run(debug=True)