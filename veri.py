"""Sınav Excel dosyalarını okuyan, Streamlit'ten bağımsız veri katmanı."""
import json
import re
from pathlib import Path

import pandas as pd

BELIRSIZ = "Belirtilmemiş"
ETIKET = {"Puan": "Puan", "SAY": "SAY puanı", "EA": "EA puanı", "SÖZ": "SÖZ puanı", "TYT Puanı": "TYT puanı", "Toplam N": "Toplam net"}
TUR_SIRASI = ["TYT", "AYT", "KTS"]


def _kucuk(t):
    """Cümle içinde kullanmak için ilk harfi küçültür (SAY gibi kısaltmalara dokunmaz)."""
    t = str(t)
    return t[:1].translate(str.maketrans("İI", "iı")).lower() + t[1:] if len(t) > 1 and t[1].islower() else t


# ------------------------------------------------------------- ders düzeyleri
# Ayrıntılı dosyalarda bölümler alt derslere ayrılır: "Sosyal Bilimler › Tarih". Bölüm toplamı bölüm adıyla ("Sosyal Bilimler")
# saklanır; böylece eski (yalnızca bölümlü) ve yeni (ayrıntılı) dosyalar aynı bölüm adlarıyla karşılaştırılabilir.
AYRAC = " › "


def bolum_adlari(dersler):
    """Bölüm düzeyi: alt ders olmayanlar (Türkçe, Sosyal Bilimler, Temel Matematik, Fen Bilimleri…)."""
    return [d for d in dersler if AYRAC not in d]


def ders_adlari(dersler):
    """Ders düzeyi: alt dersler (Tarih, Coğrafya…) ve alt dersi olmayan bölümler (Türkçe); alt dersi olan bölüm toplamları hariç."""
    ebeveyn = {d.split(AYRAC)[0] for d in dersler if AYRAC in d}
    return [d for d in dersler if d not in ebeveyn]


def ayrintili_mi(dersler):
    return any(AYRAC in d for d in dersler)


def duzey(dersler, ayrintili):
    return ders_adlari(dersler) if ayrintili else bolum_adlari(dersler)


def goster(d):
    """Alt dersin kısa adı ('Sosyal Bilimler › Tarih' → 'Tarih')."""
    return str(d).split(AYRAC)[-1]


def bolum_of(d):
    return str(d).split(AYRAC)[0]


# ----------------------------------------------------------------- veri okuma
def _sube_coz(s):
    """'12. Sınıf-A' ve '12-C SAY' gibi yazımları (kod, alan) olarak ayırır."""
    if not isinstance(s, str) or not s.strip():
        return BELIRSIZ, ""
    m = re.search(r"(\d+)\s*(?:\.\s*S[ıiİI]n[ıiİI]f)?\s*-\s*([^\W\d_]+)\s*(.*)", s.strip(), re.I)
    if not m:
        return s.strip(), ""
    return f"{m.group(1)}-{m.group(2).upper()}", m.group(3).strip()


def _seviye_dosya(yol, baslik):
    for metin in (baslik, yol.name):
        m = re.search(r"(?<!\d)(\d{1,2})\s*\.?\s*[-_ ]?\s*S[ıiİI]n[ıiİI]f", metin, re.I)
        if m:
            return int(m.group(1))
    return None


# Yerel ayarlar (isteğe bağlı): proje klasöründeki ayarlar.json — örnek için ayarlar.ornek.json'a bakın.
#   okul_adindan_cikar   : okul adlarından kalıcı olarak çıkarılacak sözcükler (ör. ["Örnek"]); farklı dönemlerde farklı
#                          yazılan okul adlarını (örn. "X Örnek Fen Lisesi" / "X Fen Lisesi") tek okul sayar.
#   kisa_okul_sozcukleri : yalnızca grafik/tablo etiketlerinde kısaltma için çıkarılan sözcükler.
def _ayarlar():
    yol = Path(__file__).parent / "ayarlar.json"
    try:
        return json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}
    except Exception:
        return {}


_AYAR = _ayarlar()
OKUL_ADINDAN_CIKAR = tuple(_AYAR.get("okul_adindan_cikar", ()))
KISA_OKUL_SOZCUKLERI = tuple(_AYAR.get("kisa_okul_sozcukleri", ("Lisesi", "Koleji")))


def _okul_temizle(s):
    s = "" if pd.isna(s) else str(s).strip()
    for sozcuk in OKUL_ADINDAN_CIKAR:
        s = re.sub(rf"\s*\b{re.escape(sozcuk)}\b", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def _kisa_okul(s):
    orijinal = str(s)
    s = orijinal
    for sozcuk in KISA_OKUL_SOZCUKLERI:
        s = re.sub(rf"\s*\b{re.escape(sozcuk)}\b", "", s)
    return s.strip() or orijinal


def _basliklar(raw, h):
    """Sütun adlarını üretir. Tek satırlı başlık ('Türkçe D') ve üç satırlı başlık
    (bölüm / alt ders / D-Y-B-N) biçimlerini destekler; ikincisinde adlar 'Bölüm › Ders D' olur."""
    hdr = ["" if pd.isna(v) else str(v).strip() for v in raw.iloc[h]]
    if sum(v in ("D", "Y", "B", "N") for v in hdr) < 4 or h < 2:
        return [x.replace("Blimleri", "Bilimleri") if x else "nan" for x in hdr]
    grp = ["" if pd.isna(v) else str(v).strip() for v in raw.iloc[h - 2]]
    sub = ["" if pd.isna(v) else str(v).strip() for v in raw.iloc[h - 1]]
    adlar, g, a = [], "", ""
    for j, t in enumerate(hdr):
        if grp[j]:
            g, a = grp[j], ""
        if sub[j]:
            a = sub[j]
        if t in ("D", "Y", "B", "N") and g:
            taban = g if (not a or "toplam" in a.lower()) else f"{g}{AYRAC}{a}"
            adlar.append(f"{taban} {t}")
        else:
            adlar.append(t or "nan")
    return [x.replace("Blimleri", "Bilimleri") for x in adlar]


def _dosya_oku(yol: Path):
    raw = pd.read_excel(yol, header=None)
    h = next(
        (i for i in range(min(len(raw), 20))
         if {"Öğrenci", "Okul"} <= {str(v).strip() for v in raw.iloc[i].tolist()}),
        None,
    )
    if h is None:
        raise ValueError("Başlık satırı (Öğrenci / Okul) bulunamadı")
    baslik = str(raw.iloc[0, 0]).strip()
    satir2 = " ".join(str(v) for v in raw.iloc[1:h, 0].tolist() if str(v) != "nan")
    tur = re.search(r"·\s*([A-Za-zÇĞİÖŞÜçğıöşü]{2,6})\b", satir2)
    tur = tur.group(1).upper() if tur else "DİĞER"
    t = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", satir2)
    if t:
        tarih = pd.Timestamp(int(t.group(3)), int(t.group(2)), int(t.group(1)))
    else:
        t = re.search(r"(20\d{2})(\d{2})(\d{2})", yol.stem)
        tarih = pd.Timestamp(int(t.group(1)), int(t.group(2)), int(t.group(3))) if t else pd.Timestamp(yol.stat().st_mtime, unit="s").normalize()

    df = raw.iloc[h + 1:].copy()
    df.columns = _basliklar(raw, h)
    df = df.reset_index(drop=True)
    for c in df.columns:
        if c not in ("Öğrenci", "Okul", "Şube"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    notlar = []
    df = df[df["Öğrenci"].notna()]
    ozet = df["Öğrenci"].astype(str).str.strip().str.startswith("Ortalama")
    if "Toplam D" in df:  # ondalıklı doğru sayısı = ortalama satırı
        ozet |= df["Toplam D"].notna() & (df["Toplam D"] % 1 != 0)
    if ozet.any():
        notlar.append(f"{yol.name}: {int(ozet.sum())} satır özet/ortalama satırı sayılıp atlandı ({', '.join(df.loc[ozet, 'Öğrenci'].astype(str))}).")
    df = df[~ozet]

    cols = list(df.columns)
    dersler = [c[:-2] for c in cols if c.endswith(" N") and c[:-2] != "Toplam"
               and all(f"{c[:-2]} {s}" in cols for s in "DYB")]
    for d in dersler:
        soru = df[f"{d} D"] + df[f"{d} Y"] + df[f"{d} B"]
        df[f"{d} %"] = (df[f"{d} N"] / soru.where(soru > 0) * 100)
        df[f"{d} Soru"] = soru
        if tur == "AYT":  # AYT'de hiç işaretlenmemiş bölüm = o bölüme girilmemiş
            girmedi = (df[f"{d} D"] == 0) & (df[f"{d} Y"] == 0) & (soru > 0)
            df.loc[girmedi, [f"{d} {x}" for x in ("D", "Y", "B", "N", "%", "Soru")]] = float("nan")

    df["Okul"] = df["Okul"].map(_okul_temizle).replace("", BELIRSIZ)
    kod = df["Şube"].apply(_sube_coz)
    df["ŞubeKod"] = [k[0] for k in kod]
    df["Alan"] = [k[1] for k in kod]
    df["ŞubeAd"] = [f"{k[0]} {k[1]}".strip() for k in kod]
    alan = re.search(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])(MF|TM|TS|SAY|EA|SÖZ|DİL)(?![A-Za-zÇĞİÖŞÜçğıöşü])", f"{raw.iloc[1, 0] if len(raw) > 1 else ''} {baslik}")
    df["Sınav Alanı"] = alan.group(1) if alan else "Genel"
    df["Sınav"] = f"{tarih:%d.%m.%Y} · {baslik}"
    df["Dosya"] = yol.name
    df["Tarih"] = tarih
    df["Tür"] = tur
    if "Toplam N" not in df:
        raise ValueError("'Toplam N' sütunu yok")
    if tur == "AYT" and "Puan" not in df:
        df = df.rename(columns={"TYT": "TYT Puanı"})
    sev = pd.to_numeric(df["ŞubeKod"].str.extract(r"^(\d+)")[0], errors="coerce")
    ds = _seviye_dosya(yol, baslik)
    df["Seviye"] = sev.fillna(ds) if ds is not None else sev
    return df, dersler, notlar


def yukle_tum(klasor):
    """Klasördeki tüm .xlsx sınav dosyalarını okur: (DataFrame, ders listesi, notlar)."""
    kareler, tum_dersler, notlar = [], [], []
    for yol in sorted(Path(klasor).glob("*.xlsx")):
        if yol.name.startswith("~$"):
            continue
        try:
            df, dersler, n = _dosya_oku(yol)
            kareler.append(df)
            notlar += n
            tum_dersler += [d for d in dersler if d not in tum_dersler]
        except Exception as e:  # bozuk dosya diğerlerini engellemesin
            notlar.append(f"⚠️ {yol.name} okunamadı: {e}")
    if not kareler:
        return pd.DataFrame(), [], notlar
    return pd.concat(kareler, ignore_index=True), tum_dersler, notlar


def hazirla_kisi(df):
    """Öğrenci eşleştirme anahtarı ('Ad · Kısa okul') sütununu ekler."""
    df = df.copy()
    df["Kişi"] = df["Öğrenci"].astype(str).str.strip() + " · " + df["Okul"].map(_kisa_okul)
    return df
