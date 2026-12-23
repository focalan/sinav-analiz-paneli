"""Uçtan uca duman testleri: uydurma örnek veriyle okuma, rapor, karne, klasöre kaydetme ve arayüz açılışı."""
from pathlib import Path

import pytest

import cikti
import karne
import ornek_veri_uret
import rapor
import veri

KOK = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def klasor(tmp_path_factory):
    k = tmp_path_factory.mktemp("sinavlar")
    ornek_veri_uret.uret(k)
    return k


@pytest.fixture(scope="session")
def veri_seti(klasor):
    return veri.yukle_tum(klasor)


def test_yukleme(veri_seti):
    df, dersler, notlar = veri_seti
    assert set(df["Tür"]) == {"TYT", "AYT", "KTS"}
    assert set(df["Seviye"].dropna().astype(int)) == {9, 10, 11, 12}
    assert not df["Öğrenci"].astype(str).str.startswith("Ortalama").any()  # özet satırları atlanır
    assert "Fen Bilimleri" in dersler and "Fen Blimleri" not in dersler  # dışa aktarım yazım hatası düzeltilir
    assert (df["Okul"] == veri.BELIRSIZ).sum() == 1  # okul/şube bilgisi eksik tek kayıt


def test_ayrintili_ders_basligi(veri_seti):
    """Yeni biçim: üç satırlı başlık (bölüm / alt ders / D-Y-B-N) 'Bölüm › Ders' adlarına çözülür; eski biçimle karışık çalışır."""
    df, dersler, _ = veri_seti
    assert veri.ayrintili_mi(dersler) and "Sosyal Bilimler › Tarih" in dersler and "Fen Bilimleri › Kimya" in dersler
    tyt = df[df["Tür"] == "TYT"]
    yeni = tyt[tyt["Sınav"].str.contains("Deneme-2")]
    eski = tyt[tyt["Sınav"].str.contains("Deneme-1")]
    assert yeni["Sosyal Bilimler › Tarih N"].notna().all() and eski["Sosyal Bilimler › Tarih N"].isna().all()
    assert eski["Sosyal Bilimler N"].notna().all()  # bölüm adı iki biçimde de ortak
    d_adlari = [d for d in veri.ders_adlari(dersler) if yeni[f"{d} N"].notna().all()]
    assert abs(yeni[[f"{d} N" for d in d_adlari]].sum(axis=1) - yeni["Toplam N"]).max() < 1e-6  # alt ders netleri toplam nete eşit
    for bolum in ("Sosyal Bilimler", "Temel Matematik", "Fen Bilimleri"):
        alt = [d for d in dersler if d.startswith(bolum + veri.AYRAC)]
        assert abs(yeni[[f"{d} N" for d in alt]].sum(axis=1) - yeni[f"{bolum} N"]).max() < 1e-6
        assert (yeni[[f"{d} Soru" for d in alt]].sum(axis=1) == yeni[f"{bolum} Soru"]).all()


def test_ders_duzeyleri():
    dd = ["Türkçe", "Sosyal Bilimler › Tarih", "Sosyal Bilimler › Coğrafya", "Sosyal Bilimler", "Matematik"]
    assert veri.bolum_adlari(dd) == ["Türkçe", "Sosyal Bilimler", "Matematik"]
    assert veri.ders_adlari(dd) == ["Türkçe", "Sosyal Bilimler › Tarih", "Sosyal Bilimler › Coğrafya", "Matematik"]
    assert veri.goster("Sosyal Bilimler › Tarih") == "Tarih" and veri.bolum_of("Sosyal Bilimler › Tarih") == "Sosyal Bilimler"
    assert veri.ders_adlari(["Matematik", "Fen Bilimleri"]) == ["Matematik", "Fen Bilimleri"]  # ayrıntısız dosyada değişmez


def test_okul_adi_temizleme(monkeypatch):
    monkeypatch.setattr(veri, "OKUL_ADINDAN_CIKAR", ("Örnek",))
    assert veri._okul_temizle("Merkez Örnek Fen Lisesi") == "Merkez Fen Lisesi"
    assert veri._okul_temizle("Merkez Fen Lisesi") == "Merkez Fen Lisesi"


def test_ayt_girilmeyen_bolum_ve_puan_turleri(veri_seti):
    df = veri_seti[0]
    ayt = df[df["Tür"] == "AYT"]
    assert ayt["Matematik %"].notna().sum() < len(ayt)  # hiç işaretlenmeyen bölüm 'girmedi' sayılır
    assert ayt[["SAY", "EA", "SÖZ"]].notna().any().all()


def test_kts11_alanlari(veri_seti):
    df = veri_seti[0]
    k11 = df[(df["Tür"] == "KTS") & (df["Seviye"] == 11)]
    assert set(k11["Sınav Alanı"]) == {"MF", "TM"}
    assert k11[k11["Sınav Alanı"] == "TM"]["Fen Bilimleri %"].isna().all()  # TM sınavında Fen yok


def test_yardimcilar():
    assert veri._sube_coz("12. Sınıf-A") == ("12-A", "")
    assert veri._sube_coz("12-C SAY") == ("12-C", "SAY")
    assert veri._kisa_okul("Merkez Fen Lisesi") == "Merkez Fen"


def _tyt(veri_seti):
    df, dersler, _ = veri_seti
    t = veri.hazirla_kisi(df[df["Tür"] == "TYT"])
    dd = [d for d in dersler if t[f"{d} N"].notna().any()]
    return t, dd


def test_rapor(veri_seti):
    t, dd = _tyt(veri_seti)
    R = rapor.hazirla(t, "Puan", veri.ETIKET, dd, veri._kisa_okul, "Okul + şube", 1)
    assert len(R["okul"]) >= 2 and R["gelisim"] is not None
    assert R["detay"] and len(R["ders_ozet_d"]) == 10 and len(R["ders_ozet"]) == 4  # bölüm ve ders düzeyi
    assert rapor.pdf_rapor(R, {"tur": "TYT", "seviye": "12", "sinavlar": []})[:4] == b"%PDF"
    assert rapor.excel_rapor(R, {"tur": "TYT", "seviye": "12", "sinavlar": []})[:2] == b"PK"


@pytest.mark.parametrize("okul,kurum,veli,detay", [(True, True, True, True), (False, False, True, True), (False, False, False, False)])
def test_karne(veri_seti, okul, kurum, veli, detay):
    t, dd = _tyt(veri_seti)
    pdf = karne.karne_pdf(t, list(t["Kişi"].unique()[:3]), "Puan", veri.ETIKET, dd, "TYT", okul_karsilastirma=okul,
                          kurum_karsilastirma=kurum, veli_ozeti=veli, ders_detayi=detay)
    assert pdf[:4] == b"%PDF"


def test_karne_ayrintili_tablo(veri_seti):
    t, dd = _tyt(veri_seti)
    kisi = t.groupby("Kişi")["Dosya"].nunique().loc[lambda x: x == 3].index[0]  # üç sınava da giren öğrenci
    for kw in ({}, {"okul_karsilastirma": False, "kurum_karsilastirma": False}, {"ders_detayi": False}):
        assert karne.karne_pdf(t, [kisi], "Puan", veri.ETIKET, dd, "TYT", **kw)[:4] == b"%PDF"


def test_cikti(veri_seti, tmp_path):
    df, dersler, _ = veri_seti
    plan = cikti.planla(df, dersler, "KTS", seviyeler=[11], alanlar=["MF"], kapsam="son", bireysel_karne=False)
    yazilan, hatalar = cikti.calistir(plan, tmp_path)
    assert not hatalar and len(yazilan) == len(plan) >= 3
    assert all(y.exists() and y.stat().st_size > 0 for y, _ in yazilan)


def test_arayuz_aciliyor(klasor, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("SINAV_KLASORU", str(klasor))
    at = AppTest.from_file(str(KOK / "app.py"), default_timeout=180).run()
    assert not at.exception
    for bolum in ("🎓 Öğrenci", "📑 Raporlar", "🗂️ Veri"):
        at.session_state["bolum"] = bolum
        at.run()
        assert not at.exception, bolum
