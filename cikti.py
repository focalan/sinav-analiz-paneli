"""Rapor ve karneleri tür / seviye / şube bazında klasöre kaydeder (Streamlit'ten bağımsız).

Klasör düzeni:
    <cikti>/<TÜR>/<seviye>_sinif[_<alan>]/
        yonetici_raporu_<tarih>.pdf / .xlsx
        karneler/<okul>_<şube>[_<alan>]_karneler.pdf     (şube başına çok sayfalı PDF)
        bireysel/<okul>_<şube>/<öğrenci>_<şube>.pdf       (isteğe bağlı, öğrenci başına tek sayfa)
"""
import re
from datetime import date
from pathlib import Path

import pandas as pd

import karne
import rapor
import veri

ADAYLAR = ["Puan", "SAY", "EA", "SÖZ", "TYT Puanı"]


def _ad(s):
    return re.sub(r"[^\w\-.]+", "_", str(s), flags=re.UNICODE).strip("_") or "adsiz"


def varsayilan_olcut(d):
    for c in ADAYLAR:
        if c in d and d[c].notna().any():
            return c
    return "Toplam N"


def _kapsam_dosyalari(d, kapsam):
    sirali = d[["Tarih", "Dosya"]].drop_duplicates().sort_values(["Tarih", "Dosya"])["Dosya"].tolist()
    m = re.fullmatch(r"son(\d*)", kapsam or "")
    if not m:
        return sirali
    return sirali[-(int(m.group(1)) if m.group(1) else 1):]


def etiketler(df):
    """'Okul · Şube' etiketleri (arayüzdeki şube seçimi için)."""
    return sorted((df["Okul"].map(veri._kisa_okul) + " · " + df["ŞubeAd"]).unique())


def planla(tum, dersler, tur, seviyeler=None, subeler=None, alanlar=None, kapsam="tum", rapor_pdf=True, rapor_excel=True,
           sube_karne=True, bireysel_karne=False, olcut=None, sube_mod="Okul + şube", min_n=1, karne_ayar=None):
    """Üretilecek dosyaların planını döndürür: [{'yol': göreli yol, 'uret': callable -> bytes}, ...]."""
    ayar = {"okul_karsilastirma": True, "kurum_karsilastirma": True, "veli_ozeti": True, "ders_detayi": True}
    ayar.update(karne_ayar or {})
    d = tum[tum["Tür"] == tur]
    if alanlar:
        d = d[d["Sınav Alanı"].isin(alanlar)]
    if d.empty:
        return []
    mevcut = sorted(int(x) for x in d["Seviye"].dropna().unique())
    seviyeler = [int(x) for x in (seviyeler or mevcut) if int(x) in mevcut]
    bugun = f"{date.today():%Y-%m-%d}"
    plan = []
    for sev in seviyeler:
        ds = d[d["Seviye"] == sev]
        dosyalar = _kapsam_dosyalari(ds, kapsam)
        ds = veri.hazirla_kisi(ds[ds["Dosya"].isin(dosyalar)])  # karne ortalamaları için tüm kurum
        ds["_etiket"] = ds["Okul"].map(veri._kisa_okul) + " · " + ds["ŞubeAd"]
        hedef = ds if not subeler else ds[ds["_etiket"].isin(subeler) | ds["ŞubeAd"].isin(subeler)]
        if hedef.empty:
            continue
        col = olcut if olcut and olcut in ds and ds[olcut].notna().any() else varsayilan_olcut(ds)
        dd = [x for x in dersler if f"{x} N" in ds and ds[f"{x} N"].notna().any()]
        klasor = Path(tur) / (f"{sev}_sinif" + ("_" + "-".join(sorted(alanlar)) if alanlar else ""))
        bilgi = {"tur": tur, "seviye": str(sev), "sinavlar": list(dict.fromkeys(ds.sort_values(["Tarih", "Dosya"])["Sınav"]))}
        onbellek = {}

        def rapor_verisi(hedef=hedef, col=col, dd=dd, onbellek=onbellek):
            if "R" not in onbellek:
                onbellek["R"] = rapor.hazirla(hedef, col, veri.ETIKET, dd, veri._kisa_okul, sube_mod, min_n)
            return onbellek["R"]

        ek = "_secili_subeler" if subeler else ""
        if rapor_pdf:
            plan.append({"yol": klasor / f"yonetici_raporu{ek}_{bugun}.pdf",
                         "uret": lambda f=rapor_verisi, b=bilgi: rapor.pdf_rapor(f(), b)})
        if rapor_excel:
            plan.append({"yol": klasor / f"yonetici_raporu{ek}_{bugun}.xlsx",
                         "uret": lambda f=rapor_verisi, b=bilgi: rapor.excel_rapor(f(), b)})
        if sube_karne or bireysel_karne:
            kisiler = (hedef.sort_values(["Tarih", "Dosya"])
                       .drop_duplicates("Kişi", keep="last")[["Kişi", "Öğrenci", "Okul", "ŞubeAd", "Sınav Alanı"]])
            for (okul, sube, alan), g in kisiler.groupby(["Okul", "ŞubeAd", "Sınav Alanı"]):
                alan_s = "" if alan in ("Genel", "nan") else f"_{alan}"
                grup_ad = f"{_ad(veri._kisa_okul(okul))}_{_ad(sube)}{alan_s}"
                liste = g.sort_values("Öğrenci")
                if sube_karne:
                    plan.append({"yol": klasor / "karneler" / f"{grup_ad}_karneler.pdf",
                                 "uret": lambda ds=ds, k=list(liste["Kişi"]), col=col, dd=dd: karne.karne_pdf(
                                     ds, k, col, veri.ETIKET, dd, tur, **ayar)})
                if bireysel_karne:
                    for _, r in liste.iterrows():
                        plan.append({"yol": klasor / "bireysel" / grup_ad / f"{_ad(r['Öğrenci'])}_{_ad(sube)}.pdf",
                                     "uret": lambda ds=ds, k=r["Kişi"], col=col, dd=dd: karne.karne_pdf(
                                         ds, [k], col, veri.ETIKET, dd, tur, **ayar)})
    return plan


def calistir(plan, cikti_klasoru, ilerleme=None):
    """Planı çalıştırır, dosyaları yazar. Döner: (yazılanlar [(yol, bayt)], hatalar [str])."""
    kok = Path(cikti_klasoru)
    yazilan, hatalar = [], []
    for i, is_ in enumerate(plan):
        yol = kok / is_["yol"]
        if ilerleme:
            ilerleme(i, len(plan), str(is_["yol"]))
        try:
            veri_b = is_["uret"]()
            yol.parent.mkdir(parents=True, exist_ok=True)
            yol.write_bytes(veri_b)
            yazilan.append((yol, len(veri_b)))
        except Exception as e:  # tek dosyadaki hata diğerlerini durdurmasın
            hatalar.append(f"{is_['yol']}: {e}")
    if ilerleme:
        ilerleme(len(plan), len(plan), "")
    return yazilan, hatalar
