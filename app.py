from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import pyodbc

app = Flask(__name__)
app.secret_key = "aobalist_cok_gizli_anahtar_2026"

CONN_STR = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=localhost;"
    "DATABASE=AnimeTakipDB;"
    "Trusted_Connection=yes;"
)

def get_db():
    return pyodbc.connect(CONN_STR)

# 1. ANA SAYFA (Home)
@app.route("/")
def index():
    arama = request.args.get("q", "")
    conn = get_db()
    cursor = conn.cursor()

    if arama:
        cursor.execute("""
            SELECT AnimeID, Baslik, Format, BolumSayisi, MalPuani, PosterURL, OrtalamaPuan 
            FROM Anime 
            WHERE Baslik LIKE ? 
            ORDER BY MalPuani DESC
        """, f"%{arama}%")
    else:
        cursor.execute("""
            SELECT TOP 30 AnimeID, Baslik, Format, BolumSayisi, MalPuani, PosterURL, OrtalamaPuan 
            FROM Anime 
            ORDER BY MalPuani DESC
        """)

    animeler = cursor.fetchall()
    conn.close()
    return render_template("index.html", animeler=animeler, arama=arama)

# 2. KATALOG & FİLTRELEME (Catalog)
@app.route("/catalog")
def catalog():
    secili_tur = request.args.get("tur", "")
    secili_format = request.args.get("format", "")
    secili_studyo = request.args.get("studyo", "")
    sirala = request.args.get("sort", "puan")
    arama = request.args.get("q", "")

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT TurID, Ad FROM Tur ORDER BY Ad")
    turler = cursor.fetchall()

    cursor.execute("SELECT DISTINCT Format FROM Anime WHERE Format IS NOT NULL ORDER BY Format")
    formatlar = [row[0] for row in cursor.fetchall()]

    cursor.execute("SELECT TOP 20 StudyoID, Ad FROM Studyo ORDER BY Ad")
    studyolar = cursor.fetchall()

    sorgu = """
        SELECT DISTINCT a.AnimeID, a.Baslik, a.Format, a.BolumSayisi, a.MalPuani, a.PosterURL
        FROM Anime a
        LEFT JOIN Anime_Tur at ON a.AnimeID = at.AnimeID
        WHERE 1=1
    """
    params = []

    if arama:
        sorgu += " AND a.Baslik LIKE ?"
        params.append(f"%{arama}%")
    if secili_tur:
        sorgu += " AND at.TurID = ?"
        params.append(secili_tur)
    if secili_format:
        sorgu += " AND a.Format = ?"
        params.append(secili_format)
    if secili_studyo:
        sorgu += " AND a.StudyoID = ?"
        params.append(secili_studyo)

    if sirala == "isim":
        sorgu += " ORDER BY a.Baslik ASC"
    elif sirala == "bolum":
        sorgu += " ORDER BY a.BolumSayisi DESC"
    else:
        sorgu += " ORDER BY a.MalPuani DESC"

    cursor.execute(sorgu, params)
    animeler = cursor.fetchall()
    conn.close()

    return render_template(
        "catalog.html",
        animeler=animeler,
        turler=turler,
        formatlar=formatlar,
        studyolar=studyolar,
        secili_tur=secili_tur,
        secili_format=secili_format,
        secili_studyo=secili_studyo,
        sirala=sirala,
        arama=arama
    )

# 3. ANİME DETAY SAYFASI
@app.route("/anime/<int:anime_id>")
def detail(anime_id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT a.AnimeID, a.Baslik, a.BaslikJaponca, a.Format, a.BolumSayisi, 
               a.Durum, a.YayinBaslangic, a.Ozet, a.MalPuani, a.PosterURL, 
               a.OrtalamaPuan, a.PuanSayisi, s.Ad AS StudyoAd
        FROM Anime a
        LEFT JOIN Studyo s ON a.StudyoID = s.StudyoID
        WHERE a.AnimeID = ?
    """, anime_id)
    anime = cursor.fetchone()

    cursor.execute("""
        SELECT k.Ad, k.ResimURL, ak.Rol
        FROM Anime_Karakter ak
        JOIN Karakter k ON ak.KarakterID = k.KarakterID
        WHERE ak.AnimeID = ?
    """, anime_id)
    karakterler = cursor.fetchall()

    cursor.execute("""
        SELECT e.Ad, e.Kategori, ae.Oy
        FROM Anime_Etiket ae
        JOIN Etiket e ON ae.EtiketID = e.EtiketID
        WHERE ae.AnimeID = ?
        ORDER BY ae.Oy DESC
    """, anime_id)
    etiketler = cursor.fetchall()

    # Kullanıcı giriş yaptıysa mevcut liste durumunu ve puanını çek
    mevcut_durum = None
    kullanici_puan = None
    if "kullanici_id" in session:
        cursor.execute("""
            SELECT Durum FROM Izleme_Listesi 
            WHERE KullaniciID = ? AND AnimeID = ?
        """, session["kullanici_id"], anime_id)
        row = cursor.fetchone()
        if row:
            mevcut_durum = row[0]

        cursor.execute("""
            SELECT Puan, Yorum FROM Puan_Yorum 
            WHERE KullaniciID = ? AND AnimeID = ?
        """, session["kullanici_id"], anime_id)
        kullanici_puan = cursor.fetchone()

    # Animeye yapılan tüm yorumları çek
    cursor.execute("""
        SELECT k.KullaniciAdi, p.Puan, p.Yorum, p.Tarih
        FROM Puan_Yorum p
        JOIN Kullanici k ON p.KullaniciID = k.KullaniciID
        WHERE p.AnimeID = ?
        ORDER BY p.Tarih DESC
    """, anime_id)
    yorumlar = cursor.fetchall()

    conn.close()
    return render_template(
        "detail.html",
        anime=anime,
        karakterler=karakterler,
        etiketler=etiketler,
        mevcut_durum=mevcut_durum,
        kullanici_puan=kullanici_puan,
        yorumlar=yorumlar
    )

# 4. İZLEME LİSTESİNE EKLE / GÜNCELLE (Stored Procedure: sp_ListeyeEkle)
@app.route("/listeye-ekle/<int:anime_id>", methods=["POST"])
def listeye_ekle(anime_id):
    if "kullanici_id" not in session:
        return redirect(url_for("login"))

    durum = request.form.get("durum")
    if durum in ["Izliyorum", "Bitirdim", "Izlenecek", "Biraktim"]:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("EXEC sp_ListeyeEkle ?, ?, ?", session["kullanici_id"], anime_id, durum)
        conn.commit()
        conn.close()

    return redirect(url_for("detail", anime_id=anime_id))

# 5. PUAN VE YORUM KAYDET (Trigger: trg_PuanGuncelle otomatik tetiklenir)
@app.route("/puan-ver/<int:anime_id>", methods=["POST"])
def puan_ver(anime_id):
    if "kullanici_id" not in session:
        return redirect(url_for("login"))

    puan = int(request.form.get("puan", 8))
    yorum = request.form.get("yorum", "").strip()
    kid = session["kullanici_id"]

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT 1 FROM Puan_Yorum WHERE KullaniciID = ? AND AnimeID = ?", kid, anime_id)
    if cursor.fetchone():
        cursor.execute("""
            UPDATE Puan_Yorum 
            SET Puan = ?, Yorum = ?, Tarih = GETDATE() 
            WHERE KullaniciID = ? AND AnimeID = ?
        """, puan, yorum, kid, anime_id)
    else:
        cursor.execute("""
            INSERT INTO Puan_Yorum (KullaniciID, AnimeID, Puan, Yorum) 
            VALUES (?, ?, ?, ?)
        """, kid, anime_id, puan, yorum)

    conn.commit()
    conn.close()
    return redirect(url_for("detail", anime_id=anime_id))

# 6. PROFİL / KÜTÜPHANEM SAYFASI (Stored Procedure: sp_OneriGetir)
@app.route("/profile")
def profile():
    if "kullanici_id" not in session:
        return redirect(url_for("login"))

    kid = session["kullanici_id"]
    secili_sekme = request.args.get("tab", "Tumu")

    conn = get_db()
    cursor = conn.cursor()

    # Kullanıcının izleme listesi
    if secili_sekme in ["Izliyorum", "Izlenecek", "Bitirdim", "Biraktim"]:
        cursor.execute("""
            SELECT a.AnimeID, a.Baslik, a.Format, a.BolumSayisi, a.MalPuani, a.PosterURL, il.Durum
            FROM Izleme_Listesi il
            JOIN Anime a ON il.AnimeID = a.AnimeID
            WHERE il.KullaniciID = ? AND il.Durum = ?
            ORDER BY il.EklenmeTarihi DESC
        """, kid, secili_sekme)
    else:
        cursor.execute("""
            SELECT a.AnimeID, a.Baslik, a.Format, a.BolumSayisi, a.MalPuani, a.PosterURL, il.Durum
            FROM Izleme_Listesi il
            JOIN Anime a ON il.AnimeID = a.AnimeID
            WHERE il.KullaniciID = ?
            ORDER BY il.EklenmeTarihi DESC
        """, kid)
    liste = cursor.fetchall()

    # Sekme sayaçları
    cursor.execute("""
        SELECT Durum, COUNT(*) FROM Izleme_Listesi WHERE KullaniciID = ? GROUP BY Durum
    """, kid)
    sayaclar = {row[0]: row[1] for row in cursor.fetchall()}

    # Kişisel öneriler (sp_OneriGetir)
    cursor.execute("EXEC sp_OneriGetir ?", kid)
    oneriler_raw = cursor.fetchall()
    oneriler = []
    for o in oneriler_raw:
        cursor.execute("SELECT AnimeID, Baslik, Format, BolumSayisi, MalPuani, PosterURL FROM Anime WHERE AnimeID = ?", o.AnimeID)
        detay = cursor.fetchone()
        if detay:
            oneriler.append(detay)

    conn.close()
    return render_template(
        "profile.html",
        liste=liste,
        sayaclar=sayaclar,
        secili_sekme=secili_sekme,
        oneriler=oneriler
    )

# 7. KAYIT OL
@app.route("/register", methods=["GET", "POST"])
def register():
    hata = None
    if request.method == "POST":
        kullanici_adi = request.form.get("kullanici_adi", "").strip()
        eposta = request.form.get("eposta", "").strip()
        sifre = request.form.get("sifre", "")

        if not kullanici_adi or not eposta or not sifre:
            hata = "Lütfen tüm alanları doldurun."
        else:
            sifre_hash = generate_password_hash(sifre)
            conn = get_db()
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO Kullanici (KullaniciAdi, Eposta, SifreHash)
                    VALUES (?, ?, ?)
                """, kullanici_adi, eposta, sifre_hash)
                conn.commit()
                conn.close()
                return redirect(url_for("login", kayit="basarili"))
            except pyodbc.IntegrityError:
                conn.close()
                hata = "Bu kullanıcı adı veya e-posta zaten kayıtlı!"
            except Exception as e:
                conn.close()
                hata = f"Bir hata oluştu: {e}"

    return render_template("register.html", hata=hata)

# 8. GİRİŞ YAP
@app.route("/login", methods=["GET", "POST"])
def login():
    hata = None
    kayit_basarili = request.args.get("kayit") == "basarili"

    if request.method == "POST":
        eposta = request.form.get("eposta", "").strip()
        sifre = request.form.get("sifre", "")

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT KullaniciID, KullaniciAdi, SifreHash 
            FROM Kullanici 
            WHERE Eposta = ?
        """, eposta)
        kullanici = cursor.fetchone()
        conn.close()

        if kullanici and check_password_hash(kullanici.SifreHash, sifre):
            session["kullanici_id"] = kullanici.KullaniciID
            session["kullanici_adi"] = kullanici.KullaniciAdi
            return redirect(url_for("index"))
        else:
            hata = "E-posta adresi veya şifre hatalı!"

    return render_template("login.html", hata=hata, kayit_basarili=kayit_basarili)

# 9. ÇIKIŞ YAP
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(debug=True, port=5000)