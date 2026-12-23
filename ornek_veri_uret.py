"""Uydurma (sentetik) örnek sınav dosyaları üretir; gerçek öğrenci verisi İÇERMEZ.

Kullanım:  python ornek_veri_uret.py [hedef_klasor]      (varsayılan: ./ornek_veri)
Çıktı, uygulamanın okuduğu Excel biçimlerini taklit eder: TYT (Deneme-1 eski tek satırlı başlıkla, Deneme-2 ve 3 ayrıntılı
(bölüm / alt ders) üç satırlı başlıkla), AYT (2 deneme), KTS-9, KTS-10, KTS-11 MF ve TM.
"""
import itertools
import sys
from datetime import date
from pathlib import Path

import numpy as np
import openpyxl

ADLAR = ["Ahmet", "Mehmet", "Mustafa", "Ali", "Hasan", "Hüseyin", "İbrahim", "Yusuf", "Emre", "Burak", "Can", "Deniz", "Kaan", "Berk", "Arda",
         "Ayşe", "Fatma", "Elif", "Zeynep", "Merve", "Büşra", "Esra", "Selin", "Defne", "Ece", "Nehir", "Derya", "Gül", "Nisa", "Irmak",
         "Kerem", "Onur", "Tuna", "Efe", "Mert", "Sude", "Yağmur", "İpek", "Duru", "Aslı"]
SOYADLAR = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Yıldız", "Aydın", "Özdemir", "Arslan", "Doğan", "Kılıç", "Aslan", "Çetin", "Kara",
            "Koç", "Kurt", "Özkan", "Şimşek", "Polat", "Erdem", "Güneş", "Aksoy", "Tekin", "Bulut", "Karaca", "Uçar", "Taş", "Ateş", "Sezer", "Bayram",
            "Eren", "Duman", "Çakır", "Yavuz", "Acar", "Korkmaz", "Turan", "Işık", "Toprak", "Akın"]
KURUM = "Örnek Koleji"
# okul -> şube etiketleri (iki farklı yazım biçimi bilerek karışık: '12. Sınıf-A' ve '12-C SAY')
OKULLAR12 = {"Merkez Fen Lisesi": ["12. Sınıf-A", "12. Sınıf-B"], "Merkez Anadolu Lisesi": ["12-C SAY", "12-D EA"], "Kuzey Anadolu Lisesi": ["12. Sınıf-C"]}
OKUL_ETKISI = {"Merkez Fen Lisesi": 0.7, "Merkez Anadolu Lisesi": 0.0, "Kuzey Anadolu Lisesi": -0.3}


def _adlar(n, rng):
    kombin = list(itertools.product(ADLAR, SOYADLAR))
    rng.shuffle(kombin)
    kombin = [tuple(map(str, k)) for k in kombin]
    return [f"{a} {s}" for a, s in kombin[:n]]


def ogrenciler(n, sev, rng, okullar=None):
    okullar = okullar or OKULLAR12
    liste = []
    for ad in _adlar(n, rng):
        okul = str(rng.choice(list(okullar)))
        sube = str(rng.choice(okullar[okul]))
        liste.append({"ad": ad, "okul": okul, "sube": sube, "yetenek": rng.normal(OKUL_ETKISI.get(okul, 0), 1.0), "sev": sev})
    return liste


def _dyb(soru, basari, rng):
    """Başarı oranına göre doğru/yanlış/boş sayıları ve net üretir."""
    deneme = rng.uniform(0.7, 1.0)
    d = int(round(soru * deneme * np.clip(basari, 0.05, 0.98)))
    y = int(round(soru * deneme * (1 - np.clip(basari, 0.05, 0.98))))
    y = min(y, soru - d)
    return d, y, soru - d - y, d - y / 4


def _kolonlar(dersler, puan_kolonlari, sira_etiketi=""):
    k = ["Sıra", "Öğrenci", "Okul", "Şube"]
    for ders, _ in dersler:
        k += [f"{ders} D", f"{ders} Y", f"{ders} B", f"{ders} N"]
    k += ["Toplam D", "Toplam Y", "Toplam B", "Toplam N"] + puan_kolonlari
    k += [f"Kurum sırası{sira_etiketi}", f"Okul sırası{sira_etiketi}", f"Şube sırası{sira_etiketi}"]
    return k


def _yaz(yol, baslik, tur_metni, tarih, kolonlar, satirlar, ozet):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([baslik])
    ws.append([f"{KURUM} · {tur_metni} · {tarih:%d.%m.%Y}"])
    ws.append(["Süzgeç yok — sınavın bütün sonuçları · Sıralama: Puan (yüksek→düşük) ·"])
    ws.append(kolonlar)
    for r in satirlar + [ozet]:
        ws.append([None if (isinstance(v, float) and np.isnan(v)) else v for v in r])
    wb.save(yol)


def _siralar(kayitlar, anahtar):
    """kayitlar: dict listesi. anahtar puanına göre Sıra, Kurum/Okul/Şube sırası ekler (NaN puanlılar sıralanmaz)."""
    gecerli = sorted([k for k in kayitlar if not np.isnan(k[anahtar])], key=lambda k: -k[anahtar])
    for i, k in enumerate(gecerli, 1):
        k["sira"] = i
    for grup in ("okul", "sube"):
        sayac = {}
        for k in gecerli:
            sayac[k[grup]] = sayac.get(k[grup], 0) + 1
            k[grup + "_sira"] = sayac[k[grup]]
    for k in kayitlar:
        k.setdefault("sira", np.nan)
        k.setdefault("okul_sira", np.nan)
        k.setdefault("sube_sira", np.nan)
    return sorted(kayitlar, key=lambda k: (np.isnan(k[anahtar]), -(k[anahtar] if not np.isnan(k[anahtar]) else 0)))


def _ozet_satiri(satirlar, kolonlar, etiket):
    ozet = [np.nan, etiket, "", ""]
    for j in range(4, len(kolonlar)):
        vals = [r[j] for r in satirlar if r[j] is not None and not (isinstance(r[j], float) and np.isnan(r[j]))]
        ozet.append(round(float(np.mean(vals)), 2) if vals and j < len(kolonlar) - 3 else np.nan)
    return ozet + []


def sinav_uret(yol, baslik, tur_metni, tarih, ogr, dersler, rng, trend=0.0, puan_fn=None, tamamen_bos=None, sira_etiketi="", ek_puan=()):
    """Genel (TYT/KTS) sınav dosyası. dersler: [(ad, soru)]. puan_fn(toplam_net) -> puan."""
    kayit = []
    for o in ogr:
        k = {"o": o, "ad": o["ad"], "okul": o["okul"], "sube": o["sube"], "d": {}}
        tn = 0.0
        for ders, soru in dersler:
            basari = 0.66 + 0.15 * o["yetenek"] + trend + rng.normal(0, 0.07)
            d, y, b, n = _dyb(soru, basari, rng)
            k["d"][ders] = (d, y, b, n)
            tn += n
        k["tn"] = tn
        k["puan"] = puan_fn(tn)
        kayit.append(k)
    kayit = _siralar(kayit, "puan")
    kolonlar = _kolonlar(dersler, ["Puan"])
    satirlar = []
    for k in kayit:
        row = [k["sira"], k["ad"], k["okul"], k["sube"]]
        for ders, _ in dersler:
            row += list(k["d"][ders])
        td = sum(v[0] for v in k["d"].values())
        ty = sum(v[1] for v in k["d"].values())
        tb = sum(v[2] for v in k["d"].values())
        row += [td, ty, tb, round(k["tn"], 2), round(k["puan"], 2), k["sira"], k["okul_sira"], k["sube_sira"]]
        satirlar.append(row)
    ozet = _ozet_satiri(satirlar, kolonlar, f"Ortalama · Bu liste ({len(satirlar)} öğrenci)")
    _yaz(yol, baslik, tur_metni, tarih, kolonlar, satirlar, ozet)
    return kayit


# Ayrıntılı TYT: bölümler alt derslere ayrılır (Sosyal Bilimler → Tarih, Coğrafya, Felsefe, Din Kültürü …)
TYT_AYRINTILI = [("Türkçe", [("Türkçe", 40)]),
                 ("Sosyal Bilimler", [("Tarih", 5), ("Coğrafya", 5), ("Felsefe", 5), ("Din Kültürü", 5)]),
                 ("Temel Matematik", [("Matematik", 30), ("Geometri", 10)]),
                 ("Fen Bilimleri", [("Fizik", 7), ("Kimya", 7), ("Biyoloji", 6)])]


def tyt_ayrintili_uret(yol, baslik, tarih, ogr, rng, trend=0.0):
    """Üç satırlı başlıklı (bölüm / alt ders / D-Y-B-N) TYT dosyası; ortalama satırı başlığın üstündedir."""
    kayit = []
    for o in ogr:
        k = {"ad": o["ad"], "okul": o["okul"], "sube": o["sube"], "d": {}, "tn": 0.0}
        for bolum, altlar in TYT_AYRINTILI:
            for ders, soru in altlar:
                k["d"][(bolum, ders)] = _dyb(soru, 0.66 + 0.15 * o["yetenek"] + trend + rng.normal(0, 0.09), rng)
                k["tn"] += k["d"][(bolum, ders)][3]
        k["puan"] = float(np.clip(100 + 3.3 * k["tn"], 100, 500))
        kayit.append(k)
    kayit = _siralar(kayit, "puan")

    # sütun blokları: (grup başlığı, alt başlık, toplanacak (bölüm, ders) anahtarları)
    bloklar = []
    for bolum, altlar in TYT_AYRINTILI:
        if len(altlar) == 1:
            bloklar.append((bolum, None, [(bolum, altlar[0][0])]))
        else:
            bloklar += [(bolum if i == 0 else None, a, [(bolum, a)]) for i, (a, _) in enumerate(altlar)]
            bloklar.append((None, "Bölüm toplamı", [(bolum, a) for a, _ in altlar]))
    grup, alt, bas = [None] * 4, [None] * 4, ["Sıra", "Öğrenci", "Okul", "Şube"]
    for g, a, _ in bloklar + [("Toplam", None, None)]:
        grup += [g, None, None, None]
        alt += [a, None, None, None]
        bas += ["D", "Y", "B", "N"]
    grup += [None] * 4
    alt += [None] * 4
    bas += ["Puan", "Kurum sırası", "Okul sırası", "Şube sırası"]

    def blok_degerleri(k, anahtarlar):
        v = [k["d"][a] for a in anahtarlar]
        return [sum(x[0] for x in v), sum(x[1] for x in v), sum(x[2] for x in v), round(sum(x[3] for x in v), 2)]

    satirlar = []
    for k in kayit:
        row = [k["sira"], k["ad"], k["okul"], k["sube"]]
        for _, _, anahtarlar in bloklar:
            row += blok_degerleri(k, anahtarlar)
        row += blok_degerleri(k, list(k["d"]))
        row += [round(k["puan"], 2), k["sira"], k["okul_sira"], k["sube_sira"]]
        satirlar.append(row)

    def ortalama(etiket):
        o = [None, etiket, None, None]
        for j in range(4, len(bas) - 3):
            o.append(round(float(np.mean([r[j] for r in satirlar])), 2))
        return o + [None, None, None]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([baslik])
    ws.append([f"{KURUM} · TYT (120 Soru) · {tarih:%d.%m.%Y} · Süzgeç yok — sınavın bütün sonuçları · {len(satirlar)} öğrenci"])
    ws.append(["Renk = net ÷ soru: yeşil %70+, açık yeşil %45+, sarı %25+, kırmızı %25 altı."])
    ws.append(ortalama(f"Ortalama · görünen {len(satirlar)} öğrenci"))
    for r in (grup, alt, bas):
        ws.append(r)
    for r in satirlar:
        ws.append(r)
    ws.append([])
    ws.append(ortalama(f"Ortalama · Bu liste ({len(satirlar)} öğrenci)"))
    wb.save(yol)


def ayt_uret(yol, baslik, tarih, ogr, rng, trend=0.0):
    dersler = [("Türk Dili ve Edebiyatı — Sosyal Bilimler-1", 40), ("Sosyal Bilimler-2", 40), ("Matematik", 40), ("Fen Bilimleri", 40)]
    alan_dersleri = {"SAY": ["Matematik", "Fen Bilimleri"], "EA": ["Türk Dili ve Edebiyatı — Sosyal Bilimler-1", "Matematik"],
                     "SÖZ": ["Türk Dili ve Edebiyatı — Sosyal Bilimler-1", "Sosyal Bilimler-2"]}
    kayit = []
    for o in ogr:
        alan = "EA" if "EA" in o["sube"] else "SÖZ" if (o["okul"].startswith("Kuzey") and o["yetenek"] < 0) else "SAY"
        k = {"ad": o["ad"], "okul": o["okul"], "sube": o["sube"], "d": {}, "alan": alan}
        for ders, soru in dersler:
            if ders in alan_dersleri[alan]:
                d, y, b, n = _dyb(soru, 0.5 + 0.15 * o["yetenek"] + trend + rng.normal(0, 0.06), rng)
            else:
                d, y, b, n = 0, 0, soru, 0.0  # girilmeyen bölüm: hepsi boş
            k["d"][ders] = (d, y, b, n)
        k["tn"] = sum(v[3] for v in k["d"].values())
        tyt = float(np.clip(260 + 55 * o["yetenek"] + rng.normal(0, 15), 100, 500))
        net = {a: sum(k["d"][x][3] for x in alan_dersleri[a]) for a in alan_dersleri}
        k["TYT"] = round(tyt, 2)
        for a in ("SAY", "EA", "SÖZ"):
            k[a] = round(float(np.clip(150 + 2.3 * net[a] + 0.8 * (tyt - 250), 100, 500)), 2) if alan == a else float("nan")
        k["puan"] = k["SAY"]
        kayit.append(k)
    kayit = _siralar(kayit, "puan")
    kolonlar = _kolonlar(dersler, ["TYT", "SAY", "EA", "SÖZ"], " (SAY)")
    satirlar = []
    for k in kayit:
        row = [k["sira"], k["ad"], k["okul"], k["sube"]]
        for ders, _ in dersler:
            row += list(k["d"][ders])
        row += [sum(v[0] for v in k["d"].values()), sum(v[1] for v in k["d"].values()), sum(v[2] for v in k["d"].values()),
                round(k["tn"], 2), k["TYT"], k["SAY"], k["EA"], k["SÖZ"], k["sira"], k["okul_sira"], k["sube_sira"]]
        satirlar.append(row)
    ozet = _ozet_satiri(satirlar, kolonlar, f"Ortalama · Bu liste ({len(satirlar)} öğrenci)")
    _yaz(yol, baslik, "AYT (160 Soru)", tarih, kolonlar, satirlar, ozet)


def uret(klasor, tohum=7):
    klasor = Path(klasor)
    klasor.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(tohum)
    r12 = ogrenciler(90, 12, rng)
    tyt = [("Türkçe", 40), ("Sosyal Bilimler", 20), ("Temel Matematik", 40), ("Fen Bilimleri", 20)]
    tyt_puan = lambda tn: float(np.clip(100 + 3.3 * tn, 100, 500))  # noqa: E731
    for i, (tarih, trend) in enumerate([(date(2026, 10, 15), 0.0), (date(2026, 11, 12), 0.03), (date(2026, 12, 10), 0.06)], 1):
        ogr = list(r12)
        if i == 1:  # okul/şube bilgisi eksik bir kayıt (uygulamadaki "Belirtilmemiş" durumunu göstermek için)
            ogr.append({"ad": "Eksik Bilgi", "okul": "", "sube": "", "yetenek": 0.0, "sev": 12})
        yol = klasor / f"exam-results-1000{i:02d}-12-Sinif-TYT-Deneme-{i}.xlsx"
        if i == 1:  # eski biçim: tek satırlı başlık, bölüm düzeyi
            sinav_uret(yol, f"12. Sınıf TYT Deneme-{i}", "TYT (120 Soru)", tarih, ogr, tyt, rng, trend, tyt_puan)
        else:  # yeni biçim: bölüm / alt ders / D-Y-B-N üç satırlı başlık
            tyt_ayrintili_uret(yol, f"12. Sınıf TYT Deneme-{i}", tarih, ogr, rng, trend)
    ayt_uret(klasor / "exam-results-100010-12-Sinif-AYT-1.xlsx", "12. Sınıf AYT-1", date(2026, 11, 18), r12[:70], rng)
    ayt_uret(klasor / "exam-results-100011-12-Sinif-AYT-2.xlsx", "12. Sınıf AYT-2", date(2026, 12, 5), r12[:40], rng, trend=0.04)

    kts_d = [("Türk Dili ve Edebiyatı", 20), ("Sosyal Bilimler", 20), ("Matematik", 30), ("Fen Bilimleri", 30)]
    for sev, n in ((9, 60), (10, 50)):
        okullar = {"Merkez Fen Lisesi": [f"{sev}. Sınıf-A", f"{sev}. Sınıf-B"], "Merkez Anadolu Lisesi": [f"{sev}. Sınıf-C"]}
        ogr = ogrenciler(n, sev, rng, okullar)
        toplam = sum(s for _, s in kts_d)
        sinav_uret(klasor / f"exam-results-10002{sev % 10}-{sev}-Sinif-KTS-2.xlsx", f"{sev}. Sınıf KTS-2", f"KTS-{sev}.2",
                   date(2026, 12, 9), ogr, kts_d, rng, 0.0, lambda tn, t=toplam: float(np.clip(tn / t * 100, 0, 100)))
    okullar11 = {"Merkez Fen Lisesi": ["11. Sınıf-A"], "Merkez Anadolu Lisesi": ["11. Sınıf-B", "11. Sınıf-C"]}
    mf = [("Türk Dili ve Edebiyatı", 15), ("Sosyal Bilimler", 15), ("Matematik", 30), ("Fen Blimleri", 30)]  # 'Blimleri': gerçek dışa aktarımlardaki yazım hatası; uygulama düzeltir
    tm = [("Türk Dili ve Edebiyatı", 30), ("Sosyal Bilimler", 30), ("Matematik", 30)]
    sinav_uret(klasor / "exam-results-100030-11-Sinif-KTS-2-MF.xlsx", "11. Sınıf KTS-2 (MF)", "KTS-11 MF (OKY)", date(2026, 12, 9),
               ogrenciler(40, 11, rng, okullar11), mf, rng, 0.0, lambda tn: float(np.clip(tn / 90 * 100, 0, 100)))
    sinav_uret(klasor / "exam-results-100031-11-Sinif-KTS-2-TM.xlsx", "11. Sınıf KTS-2 (TM)", "KTS-11 TM (OKY)", date(2026, 12, 9),
               ogrenciler(25, 11, rng, {"Merkez Anadolu Lisesi": ["11. Sınıf-F"], "Kuzey Anadolu Lisesi": ["11. Sınıf-D"]}), tm, rng, 0.0,
               lambda tn: float(np.clip(tn / 90 * 100, 0, 100)))
    return sorted(klasor.glob("*.xlsx"))


if __name__ == "__main__":
    hedef = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "ornek_veri"
    dosyalar = uret(hedef)
    print(f"{len(dosyalar)} örnek dosya üretildi → {hedef}")
