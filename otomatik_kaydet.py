"""Komut satırından rapor ve karneleri klasöre kaydeder (zamanlanmış görev olarak da kullanılabilir).

Örnekler:
    python otomatik_kaydet.py --hepsi
    python otomatik_kaydet.py --tur AYT --seviye 12
    python otomatik_kaydet.py --tur KTS --seviye 11 --alan MF --kapsam son
    python otomatik_kaydet.py --tur TYT --seviye 12 --sube "12-A,12-B" --bireysel
Karnelerde okul/kurum ortalaması varsayılan olarak KAPALIDIR; gerekirse --karne-okul-ort / --karne-kurum-ort ekleyin.
"""
import argparse
import os
import sys
from pathlib import Path

import cikti
import veri

TEMEL = Path(__file__).parent


def liste(s):
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sinavlar", default=os.environ.get("SINAV_KLASORU") or str(TEMEL / "sinavlar"), help="Sınav Excel dosyalarının klasörü (varsayılan: SINAV_KLASORU ortam değişkeni veya ./sinavlar)")
    ap.add_argument("--cikti", default=str(TEMEL / "ciktilar"), help="Çıktıların kaydedileceği klasör")
    ap.add_argument("--hepsi", action="store_true", help="Tüm tür ve seviyeleri kaydet")
    ap.add_argument("--tur", help="Sınav türü: TYT, AYT, KTS (virgülle birden fazla)")
    ap.add_argument("--seviye", help="Seviye: 9,10,11,12 (boşsa tümü)")
    ap.add_argument("--sube", help="Şube: '12-A' veya 'Merkez Fen · 12-A' (virgülle; boşsa tümü)")
    ap.add_argument("--alan", help="Sınav alanı: MF, TM, ... (boşsa tümü)")
    ap.add_argument("--kapsam", default="tum", help="tum | son | son3 (son N sınav)")
    ap.add_argument("--olcut", help="Puan, SAY, EA, SÖZ, 'TYT Puanı' veya 'Toplam N' (boşsa otomatik)")
    ap.add_argument("--rapor", action=argparse.BooleanOptionalAction, default=True, help="Yönetici raporu (PDF + Excel)")
    ap.add_argument("--karne", action=argparse.BooleanOptionalAction, default=True, help="Şube başına çok sayfalı karne PDF'i")
    ap.add_argument("--bireysel", action="store_true", help="Öğrenci başına ayrı karne PDF'leri de üret")
    ap.add_argument("--karne-okul-ort", action="store_true", help="Karnelerde okul ortalaması karşılaştırması")
    ap.add_argument("--karne-kurum-ort", action="store_true", help="Karnelerde kurum ortalaması karşılaştırması")
    ap.add_argument("--veli-ozeti", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--ders-detayi", action=argparse.BooleanOptionalAction, default=True)
    a = ap.parse_args()
    if not a.hepsi and not a.tur:
        ap.error("--tur veya --hepsi belirtin")

    tum, dersler, notlar = veri.yukle_tum(a.sinavlar)
    for n in notlar:
        print("NOT:", n)
    if tum.empty:
        sys.exit(f"'{a.sinavlar}' klasöründe okunabilir sınav dosyası yok.")
    turler = sorted(tum["Tür"].unique(), key=lambda t: (veri.TUR_SIRASI.index(t) if t in veri.TUR_SIRASI else 99, t)) if a.hepsi else liste(a.tur)
    ayar = {"okul_karsilastirma": a.karne_okul_ort, "kurum_karsilastirma": a.karne_kurum_ort,
            "veli_ozeti": a.veli_ozeti, "ders_detayi": a.ders_detayi}
    plan = []
    for t in turler:
        plan += cikti.planla(tum, dersler, t, seviyeler=None if a.hepsi else liste(a.seviye), subeler=liste(a.sube),
                             alanlar=liste(a.alan), kapsam=a.kapsam, rapor_pdf=a.rapor, rapor_excel=a.rapor, sube_karne=a.karne,
                             bireysel_karne=a.bireysel, olcut=a.olcut, karne_ayar=ayar)
    if not plan:
        sys.exit("Seçime uyan kayıt bulunamadı.")
    print(f"{len(plan)} dosya üretilecek → {a.cikti}")
    yazilan, hatalar = cikti.calistir(plan, a.cikti, ilerleme=lambda i, n, m: print(f"[{i + 1}/{n}] {m}") if m else None)
    print(f"\nTamamlandı: {len(yazilan)} dosya, {sum(b for _, b in yazilan) / 1024 / 1024:.1f} MB")
    for h in hatalar:
        print("HATA:", h)
    sys.exit(1 if hatalar else 0)


if __name__ == "__main__":
    main()
