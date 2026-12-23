"""Öğrenci karnesi (tek sayfalık PDF) üretimi: reportlab + matplotlib."""
import io
import textwrap
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
from reportlab.platypus import Paragraph  # noqa: E402

import veri  # noqa: E402

W, H = A4
M = 14 * mm
MAVI, TURUNCU, GRI = "#1f4e79", "#e08a1e", "#8a8a8a"
YESIL, KIRMIZI = colors.HexColor("#1e8a4c"), colors.HexColor("#c0392b")
ADAYLAR = ["SAY", "EA", "SÖZ", "TYT Puanı", "Puan", "Toplam N"]
_ok = {}


def _fontlari_hazirla():
    """Türkçe karakterleri destekleyen bir TTF bulup hem reportlab hem matplotlib'e tanıtır."""
    if _ok:
        return
    mpl = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    secenekler = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        (str(mpl / "DejaVuSans.ttf"), str(mpl / "DejaVuSans-Bold.ttf")),
    ]
    for normal, kalin in secenekler:
        if Path(normal).exists() and Path(kalin).exists():
            pdfmetrics.registerFont(TTFont("KF", normal))
            pdfmetrics.registerFont(TTFont("KF-B", kalin))
            pdfmetrics.registerFontFamily("KF", normal="KF", bold="KF-B", italic="KF", boldItalic="KF-B")
            font_manager.fontManager.addfont(normal)
            plt.rcParams["font.family"] = font_manager.FontProperties(fname=normal).get_name()
            _ok["ok"] = True
            return
    raise RuntimeError("Türkçe karakter destekli yazı tipi bulunamadı")


def _kucuk(t):
    """Cümle içinde kullanmak için ilk harfi küçültür (SAY gibi kısaltmalara dokunmaz)."""
    t = str(t)
    return t[:1].translate(str.maketrans("İI", "iı")).lower() + t[1:] if len(t) > 1 and t[1].islower() else t


def _veli_maddeleri(col, ad, ogr, egim, son, dersler):
    """Yalnızca öğrencinin kendi verisinden, karşılaştırmasız ve sade maddeler üretir."""
    m = []
    adk = _kucuk(ad)
    net = son.get("Toplam N", np.nan)
    if ogr:
        ilk = f"Bu sınavda {adk} <b>{ogr[-1]:.2f}</b>"
        if col != "Toplam N" and pd.notna(net):
            ilk += f", toplam net <b>{net:.2f}</b>"
        m.append(ilk + " oldu.")
    if len(ogr) >= 2:
        fark = ogr[-1] - ogr[-2]
        yon = "arttı" if fark > 0 else "azaldı" if fark < 0 else "aynı kaldı"
        t = f"Bir önceki sınava göre {adk} " + (f"<b>{abs(fark):.2f}</b> {yon}." if fark != 0 else "aynı kaldı.")
        if fark > 0 and ogr[-1] >= max(ogr):
            t += " Bu, katıldığı sınavlar içindeki en yüksek sonuç."
        if len(ogr) >= 3 and pd.notna(egim):
            esik = 0.01 * abs(np.mean(ogr))
            t += " Genel gidişat: " + ("yükseliş eğiliminde." if egim > esik else "düşüş eğiliminde." if egim < -esik else "dengeli.")
        m.append(t)
    elif ogr:
        m.append("Henüz tek sınav sonucu var; sonraki sınavlarla birlikte gelişim izlenebilecek.")
    yuzde = {d: son.get(f"{d} %", np.nan) for d in dersler}
    yuzde = {d: v for d, v in yuzde.items() if pd.notna(v)}
    if len(yuzde) >= 2:
        en_i, en_d = max(yuzde, key=yuzde.get), min(yuzde, key=yuzde.get)
        if yuzde[en_i] - yuzde[en_d] < 5:
            m.append("Dersler arasındaki başarı oranları birbirine yakın (fark 5 puandan az).")
        else:
            m.append(f"Başarı oranı en yüksek ders: <b>{escape(veri.goster(en_i))}</b> (%{yuzde[en_i]:.0f}). "
                     + (f"Biraz daha destek gerektirebilecek ders: <b>{escape(veri.goster(en_d))}</b> (%{yuzde[en_d]:.0f})." if yuzde[en_d] < 70
                     else f"Kendi içinde başarı oranı en düşük ders: <b>{escape(veri.goster(en_d))}</b> (%{yuzde[en_d]:.0f}) — bu da iyi bir düzey."))
    if yuzde:
        dy = [(son[f"{d} D"], son[f"{d} Y"], son[f"{d} B"]) for d in yuzde]
        m.append(f"Sınavda toplam <b>{sum(x[0] for x in dy):.0f}</b> doğru, <b>{sum(x[1] for x in dy):.0f}</b> yanlış, "
                 f"<b>{sum(x[2] for x in dy):.0f}</b> boş cevap var.")
    return m


def _kisa_ders(d):
    return veri.goster(d).replace("Türk Dili ve Edebiyatı", "TDE").replace("Sosyal Bilimler", "Sosyal Bil.")


def _basari_rengi(v):
    """Kaynak dosyadaki renk ölçeği: %70+ yeşil, %45+ açık yeşil, %25+ sarı, altı kırmızı."""
    return colors.HexColor("#bfe3c8" if v >= 70 else "#dff0c2" if v >= 45 else "#fdeeb0" if v >= 25 else "#f4c3bd")


def _olcut_sec(d, olcut):
    for c in [olcut] + [a for a in ADAYLAR if a != olcut]:
        if c in d and d[c].notna().any():
            return c
    return "Toplam N"


def _kisalt(metin, genislik, punto, font="KF"):
    metin = str(metin)
    while pdfmetrics.stringWidth(metin, font, punto) > genislik and len(metin) > 4:
        metin = metin[:-2]
        if pdfmetrics.stringWidth(metin + "…", font, punto) <= genislik:
            return metin.rstrip() + "…"
    return metin


def _png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=170, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return ImageReader(buf), fig


def _trend_grafigi(tarihler, ogr, okul, kurum, baslik, yuk=2.1):
    fig, ax = plt.subplots(figsize=(7.1, yuk))
    x = np.arange(len(ogr))
    if kurum is not None:
        ax.plot(x, kurum, ":^", color=GRI, lw=1.4, ms=4, label="Kurum ort.")
    if okul is not None:
        ax.plot(x, okul, "--s", color=TURUNCU, lw=1.6, ms=4, label="Okul ort.")
    ax.plot(x, ogr, "-o", color=MAVI, lw=2.2, ms=5, label="Öğrenci")
    for xi, yi in zip(x, ogr):
        ax.annotate(f"{yi:.1f}", (xi, yi), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=7, color=MAVI)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{t:%d.%m}" for t in tarihler], fontsize=7)
    ax.tick_params(axis="y", labelsize=7)
    ax.margins(x=0.12, y=0.18)
    ax.grid(alpha=0.25)
    ax.set_title(baslik, fontsize=9, loc="left", pad=14)
    if okul is not None or kurum is not None:
        ax.legend(fontsize=7, ncol=3, loc="lower right", bbox_to_anchor=(1, 1.0), frameon=False)
    for k in ("top", "right"):
        ax.spines[k].set_visible(False)
    return _png(fig)[0]


def _ders_grafigi(adlar, ogr, okul, kurum):
    n = len(adlar)
    seriler = [(v, r, e) for v, r, e in ((kurum, GRI, "Kurum ort."), (okul, TURUNCU, "Okul ort."), (ogr, MAVI, "Öğrenci")) if v is not None]
    fig, ax = plt.subplots(figsize=(7.1, 0.5 + (0.18 + 0.12 * len(seriler)) * n))
    y = np.arange(n)
    h = 0.78 / len(seriler)
    for i, (v, r, e) in enumerate(seriler):
        konum = y + (i - (len(seriler) - 1) / 2) * h
        ax.barh(konum, v, h, color=r, label=e)
        if v is ogr:
            for yi, val in zip(konum, v):
                ax.text(val + 1, yi, f"%{val:.0f}", va="center", fontsize=7, color=MAVI)
    ax.set_yticks(y)
    ax.set_yticklabels(["\n".join(textwrap.wrap(a, 30)) for a in adlar], fontsize=7)
    ax.invert_yaxis()
    alt = min(0, np.nanmin(np.concatenate([np.asarray(v, dtype=float) for v, _, _ in seriler]))) - 3
    ax.set_xlim(alt, 108)
    ax.tick_params(axis="x", labelsize=7)
    ax.grid(axis="x", alpha=0.25)
    ax.set_title("Ders bazında başarı % (son sınav)", fontsize=9, loc="left", pad=14)
    if len(seriler) > 1:
        ax.legend(fontsize=7, ncol=3, loc="lower right", bbox_to_anchor=(1, 1.0), frameon=False)
    for k in ("top", "right"):
        ax.spines[k].set_visible(False)
    return _png(fig)[0]


def _kutu(c, x, y, w, h, baslik, deger, renk=None):
    c.setFillColor(colors.HexColor("#f2f6fa"))
    c.setStrokeColor(colors.HexColor("#d5dfe8"))
    c.roundRect(x, y, w, h, 3 * mm, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#5b6b7a"))
    c.setFont("KF", 7)
    c.drawString(x + 3 * mm, y + h - 5.5 * mm, baslik)
    c.setFillColor(renk or colors.HexColor("#12263a"))
    c.setFont("KF-B", 15)
    c.drawString(x + 3 * mm, y + 3.5 * mm, deger)


def _isaretli(v, nokta=2):
    return "—" if v is None or pd.isna(v) else f"{v:+.{nokta}f}"


def _renk(v):
    return None if v is None or pd.isna(v) else (YESIL if v > 0 else KIRMIZI if v < 0 else None)


def karne_pdf(sec, kisiler, olcut, etiket, dersler, tur, ilerleme=None, okul_karsilastirma=True, kurum_karsilastirma=True, veli_ozeti=True, ders_detayi=True):
    """sec: seçili sınavların satırları ('Kişi' sütunlu). kisiler: Kişi listesi (sayfa sırası).
    ilerleme: isteğe bağlı callback(i, n).
    okul_karsilastirma / kurum_karsilastirma: False ise karnede ilgili ortalama çizgisi, sütunu, kutusu ve yorumu yer almaz.
    veli_ozeti: True ise KPI kutularının altına sade "Bu sınavda öne çıkanlar" bölümü eklenir (hiçbir karşılaştırma içermez)
    ve alt kısımdaki teknik yorum kutusu yerine geçer.
    ders_detayi: True ise son sınav için ders bazlı tablo (soru, doğru, yanlış, boş, net, başarı %, önceki sınava göre değişim) eklenir;
    farklı ders ve soru dağılımlı sınavlar (ör. KTS-11 MF / TM) kendi derslerine göre gösterilir.
    Döner: PDF baytları."""
    _fontlari_hazirla()
    sec = sec.copy()
    sirali = sec[["Tarih", "Dosya"]].drop_duplicates().sort_values(["Tarih", "Dosya"])["Dosya"].tolist()
    sec["_no"] = sec["Dosya"].map({d: i for i, d in enumerate(sirali)})
    n_sinav = len(sirali)
    okul_ort, kurum_ort = {}, {}

    def ortalamalar(col):
        if col not in okul_ort:
            okul_ort[col] = sec.groupby(["Dosya", "Okul"])[col].mean()
            kurum_ort[col] = sec.groupby("Dosya")[col].mean()
        return okul_ort[col], kurum_ort[col]

    stil = ParagraphStyle("y", fontName="KF", fontSize=8.5, leading=11.5, textColor=colors.HexColor("#1b2733"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Öğrenci Karnesi")
    cw = W - 2 * M

    for sayac, kisi in enumerate(kisiler):
        if ilerleme:
            ilerleme(sayac, len(kisiler))
        d = sec[sec["Kişi"] == kisi].sort_values(["Tarih", "Dosya"])
        if d.empty:
            continue
        col = _olcut_sec(d, olcut)
        ad = etiket.get(col, col)
        dv = d[d[col].notna()]
        son = d.iloc[-1]

        # ---- üst bant
        c.setFillColor(colors.HexColor(MAVI))
        c.rect(0, H - 34 * mm, W, 34 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("KF", 8)
        c.drawString(M, H - 9 * mm, "ÖĞRENCİ SINAV KARNESİ")
        c.drawRightString(W - M, H - 9 * mm, f"{tur} · {n_sinav} sınav · {date.today():%d.%m.%Y}")
        c.setFont("KF-B", 20)
        c.drawString(M, H - 19 * mm, _kisalt(son["Öğrenci"], cw, 20, "KF-B"))
        c.setFont("KF", 9.5)
        sev = f"{int(son['Seviye'])}. sınıf" if pd.notna(son["Seviye"]) else ""
        son_ders_all = [x for x in dersler if pd.notna(son.get(f"{x} %", np.nan))]
        hier = veri.ayrintili_mi(son_ders_all)          # ayrıntılı (alt dersli) dosya mı?
        detay_listesi = veri.ders_adlari(son_ders_all)   # çift saymayı önlemek için ders düzeyi
        bolum_listesi = veri.bolum_adlari(son_ders_all)
        kompakt = hier and ders_detayi                   # ders tablosu uzun: sayfayı sıkıştır
        alan_b = str(son.get("Sınav Alanı", "")) if str(son.get("Sınav Alanı", "Genel")) not in ("Genel", "nan", "") else ""
        c.drawString(M, H - 26.5 * mm, " · ".join(x for x in (str(son["Okul"]), str(son["ŞubeAd"]), sev, alan_b) if x and x != "nan"))
        y = H - 34 * mm - 5 * mm

        # ---- sayılar
        okul_s, kurum_s = ortalamalar(col)
        if len(dv):
            ogr = dv[col].tolist()
            okul = [okul_s.get((f, o), np.nan) for f, o in zip(dv["Dosya"], dv["Okul"])]
            kurum = [kurum_s.get(f, np.nan) for f in dv["Dosya"]]
            son_deger = ogr[-1]
            fark_okul = son_deger - okul[-1] if pd.notna(okul[-1]) else np.nan
            degisim = ogr[-1] - ogr[0] if len(ogr) >= 2 else np.nan
            egim = np.nan
            if len(ogr) >= 2 and dv["_no"].nunique() >= 2:
                egim = float(np.polyfit(dv["_no"].values, dv[col].values, 1)[0])
        else:
            ogr, okul, kurum = [], [], []
            son_deger = fark_okul = degisim = egim = np.nan
        gap = 3 * mm
        bw, bh = (cw - 3 * gap) / 4, 17 * mm
        kutular = [
            (f"Son sınav · {ad}", "—" if pd.isna(son_deger) else f"{son_deger:.2f}", None),
            (("Okul ortalamasına fark", _isaretli(fark_okul), _renk(fark_okul)) if okul_karsilastirma
             else (f"Ortalama · {ad}", "—" if not ogr else f"{np.mean(ogr):.2f}", None)),
            ("İlk → son değişim", _isaretli(degisim), _renk(degisim)),
            ("Trend eğimi / sınav", _isaretli(egim), _renk(egim)),
        ]
        for i, (b, v, r) in enumerate(kutular):
            _kutu(c, M + i * (bw + gap), y - bh, bw, bh, b, v, r)
        y -= bh + 5 * mm

        # ---- veli için sade özet
        if veli_ozeti:
            maddeler = _veli_maddeleri(col, ad, ogr, egim, son, detay_listesi)
            if maddeler:
                pv = Paragraph("<br/>".join("• " + x for x in maddeler),
                               ParagraphStyle("v", fontName="KF", fontSize=9.2, leading=13, textColor=colors.HexColor("#1b2733")))
                _, phv = pv.wrap(cw - 9 * mm, 90 * mm)
                bh2 = phv + 11 * mm
                c.setFillColor(colors.HexColor("#fff8e6"))
                c.setStrokeColor(colors.HexColor("#f0d9a0"))
                c.roundRect(M, y - bh2, cw, bh2, 3 * mm, fill=1, stroke=1)
                c.setFillColor(colors.HexColor(MAVI))
                c.setFont("KF-B", 10)
                c.drawString(M + 4 * mm, y - 6.5 * mm, "Bu sınavda öne çıkanlar")
                pv.drawOn(c, M + 4.5 * mm, y - 9 * mm - phv)
                y -= bh2 + 4 * mm

        # ---- trend grafiği
        if len(dv):
            img = _trend_grafigi(dv["Tarih"].tolist(), ogr, okul if okul_karsilastirma else None,
                                 kurum if kurum_karsilastirma else None, f"{ad} — sınavlara göre gelişim", yuk=1.65 if kompakt else 2.1)
            iw, ih = img.getSize()
            gh = cw * ih / iw
            c.drawImage(img, M, y - gh, cw, gh)
            y -= gh + 3 * mm
        else:
            c.setFillColor(colors.HexColor("#5b6b7a"))
            c.setFont("KF", 9)
            c.drawString(M, y - 8 * mm, "Bu öğrencinin seçili ölçütte puanı yok.")
            y -= 14 * mm

        # ---- sınav tablosu (son 8 sınav)
        kolonlar = [("Tarih", 21), ("Sınav", 66), (ad, 24), ("Toplam net", 22)] + ([("Okul ort.", 21)] if okul_karsilastirma else []) + [("Önceki farkı", 28)]
        toplam_w = sum(k[1] for k in kolonlar) * mm
        olcek = cw / toplam_w
        max_sat = 4 if kompakt else 6 if ders_detayi else 8
        satirlar = d.tail(max_sat)
        c.setFillColor(colors.HexColor(MAVI))
        c.rect(M, y - 5.5 * mm, cw, 5.5 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("KF-B", 7.5)
        x = M
        for ad_k, w_k in kolonlar:
            c.drawString(x + 1.5 * mm, y - 3.9 * mm, _kisalt(ad_k, w_k * mm * olcek - 3 * mm, 7.5, "KF-B"))
            x += w_k * mm * olcek
        y -= 5.5 * mm
        onceki = np.nan
        for i, (_, r) in enumerate(satirlar.iterrows()):
            if i % 2 == 0:
                c.setFillColor(colors.HexColor("#f5f8fb"))
                c.rect(M, y - 5 * mm, cw, 5 * mm, fill=1, stroke=0)
            v = r[col]
            fark = v - onceki if pd.notna(v) and pd.notna(onceki) else np.nan
            okul_v = okul_s.get((r["Dosya"], r["Okul"]), np.nan)
            hucre = [f"{r['Tarih']:%d.%m.%Y}", str(r["Sınav"]).split(" · ", 1)[-1], "—" if pd.isna(v) else f"{v:.2f}",
                     "—" if pd.isna(r["Toplam N"]) else f"{r['Toplam N']:.2f}"]
            if okul_karsilastirma:
                hucre.append("—" if pd.isna(okul_v) else f"{okul_v:.2f}")
            hucre.append(_isaretli(fark))
            x = M
            for j, (txt, (_, w_k)) in enumerate(zip(hucre, kolonlar)):
                c.setFillColor(_renk(fark) if (j == len(kolonlar) - 1 and _renk(fark)) else colors.HexColor("#1b2733"))
                c.setFont("KF", 7.5)
                c.drawString(x + 1.5 * mm, y - 3.6 * mm, _kisalt(txt, w_k * mm * olcek - 3 * mm, 7.5))
                x += w_k * mm * olcek
            y -= 5 * mm
            if pd.notna(v):
                onceki = v
        if len(d) > max_sat:
            c.setFillColor(colors.HexColor("#5b6b7a"))
            c.setFont("KF", 6.5)
            c.drawString(M, y - 3 * mm, f"Not: {len(d)} sınavdan son {max_sat}'sı gösterilmiştir.")
            y -= 3.5 * mm
        y -= 4 * mm

        # ---- ders bölümü (öğrencinin son sınavı)
        son_dosya = son["Dosya"]
        ayni = sec[sec["Dosya"] == son_dosya]
        ayni_okul = ayni[ayni["Okul"] == son["Okul"]]

        def _liste(adlar):
            ad_, og_, ok_, ku_ = [], [], [], []
            for dr in adlar:
                v = son.get(f"{dr} %", np.nan)
                if pd.notna(v):
                    ad_.append(dr)
                    og_.append(v)
                    ok_.append(ayni_okul[f"{dr} %"].mean())
                    ku_.append(ayni[f"{dr} %"].mean())
            return ad_, og_, ok_, ku_

        ders_ad, d_ogr, d_okul, d_kurum = _liste(detay_listesi)   # yorumlar ve (ayrıntısız dosyada) tablo için
        if ders_detayi and ders_ad:
            onceki_d = d[d["Dosya"] != son_dosya]
            # satırlar: (ders adı, girinti, kalın)
            if hier:
                satirlar_t = []
                for bolum in dict.fromkeys(veri.bolum_of(x) for x in son_ders_all):
                    alt = [x for x in son_ders_all if veri.AYRAC in x and veri.bolum_of(x) == bolum]
                    satirlar_t.append((bolum, 0, bool(alt)))
                    satirlar_t += [(x, 1, False) for x in alt]
            else:
                satirlar_t = [(x, 0, False) for x in ders_ad]
            kol = ["Ders", "Soru", "Doğru", "Yanlış", "Boş", "Net", "Başarı %", "Önceki farkı"]
            gen = [38, 11, 13, 13, 11, 14, 17, 22]
            hiza = ["l"] + ["r"] * 7
            if okul_karsilastirma:
                kol.append("Okul ort. %")
                gen.append(25)
                hiza.append("r")
            if kurum_karsilastirma:
                kol.append("Kurum ort. %")
                gen.append(25)
                hiza.append("r")
            sat = []
            for dr, girinti, kalin in satirlar_t:
                v = son[f"{dr} %"]
                pv = onceki_d[f"{dr} %"].dropna()
                fark_d = v - pv.iloc[-1] if len(pv) else np.nan
                satir = [_kisa_ders(dr) if girinti else (veri.goster(dr) if hier else _kisa_ders(dr)), f"{son[f'{dr} Soru']:.0f}", f"{son[f'{dr} D']:.0f}",
                         f"{son[f'{dr} Y']:.0f}", f"{son[f'{dr} B']:.0f}", f"{son[f'{dr} N']:.2f}", f"%{v:.1f}", _isaretli(fark_d, 1)]
                if okul_karsilastirma:
                    satir.append(f"%{ayni_okul[f'{dr} %'].mean():.1f}")
                if kurum_karsilastirma:
                    satir.append(f"%{ayni[f'{dr} %'].mean():.1f}")
                sat.append((satir, fark_d, v, girinti, kalin))
            sat_h = (4.3 if hier else 5) * mm
            olcek_d = cw / (sum(gen) * mm)
            c.setFillColor(colors.HexColor(MAVI))
            c.setFont("KF-B", 7.5)
            c.drawString(M, y - 1 * mm, f"Ders bazlı sonuçlar (son sınav · {son['Tarih']:%d.%m.%Y})")
            y -= 3 * mm
            c.rect(M, y - 5.5 * mm, cw, 5.5 * mm, fill=1, stroke=0)
            c.setFillColor(colors.white)
            x = M
            for k_, g_, h_ in zip(kol, gen, hiza):
                w_ = g_ * mm * olcek_d
                txt = _kisalt(k_, w_ - 3 * mm, 7, "KF-B")
                (c.drawRightString(x + w_ - 1.5 * mm, y - 3.9 * mm, txt) if h_ == "r" else c.drawString(x + 1.5 * mm, y - 3.9 * mm, txt))
                x += w_
            y -= 5.5 * mm
            for i, (satir, fark_d, v, girinti, kalin) in enumerate(sat):
                if kalin or (i % 2 == 0 and not hier):
                    c.setFillColor(colors.HexColor("#e3edf7" if kalin else "#f5f8fb"))
                    c.rect(M, y - sat_h, cw, sat_h, fill=1, stroke=0)
                x = M
                for j, (txt, g_, h_) in enumerate(zip(satir, gen, hiza)):
                    w_ = g_ * mm * olcek_d
                    if j == 6:  # başarı %: kaynak dosyadaki renk ölçeği
                        c.setFillColor(_basari_rengi(v))
                        c.rect(x + 0.4 * mm, y - sat_h + 0.3 * mm, w_ - 0.8 * mm, sat_h - 0.6 * mm, fill=1, stroke=0)
                    c.setFillColor(_renk(fark_d) if (j == 7 and _renk(fark_d)) else colors.HexColor("#1b2733"))
                    c.setFont("KF-B" if kalin and j in (0, 5, 6) else "KF", 7.2)
                    ofs = 1.5 * mm + (4 * mm if (j == 0 and girinti) else 0)
                    t_ = _kisalt(txt, w_ - ofs - 1.5 * mm, 7.2)
                    (c.drawRightString(x + w_ - 1.5 * mm, y - sat_h * 0.72, t_) if h_ == "r" else c.drawString(x + ofs, y - sat_h * 0.72, t_))
                    x += w_
                y -= sat_h
            y -= 4 * mm
        if not kompakt:  # ayrıntılı tabloda grafik yerine renkli tablo kullanılır
            g_ad, g_ogr, g_okul, g_kurum = _liste(bolum_listesi) if hier else (ders_ad, d_ogr, d_okul, d_kurum)
            if g_ad:
                ders_img = _ders_grafigi([veri.goster(x) for x in g_ad], g_ogr, g_okul if okul_karsilastirma else None, g_kurum if kurum_karsilastirma else None)
                iw, ih = ders_img.getSize()
                gh = min(cw * ih / iw, 70 * mm, y - 14 * mm)
                if gh > 25 * mm:
                    gw = gh * iw / ih
                    c.drawImage(ders_img, M, y - gh, gw, gh)
                    y -= gh + 3 * mm

        # ---- yorumlar
        yorum = []
        if pd.notna(son_deger):
            ek = "."
            if okul_karsilastirma and pd.notna(fark_okul) and fark_okul != 0:
                ek = f"; okul ortalamasının <b>{abs(fark_okul):.2f}</b> puan {'üstünde' if fark_okul > 0 else 'altında'}."
            yorum.append(f"• Son sınavda {_kucuk(ad)} <b>{son_deger:.2f}</b>" + ek)
        if pd.notna(degisim):
            yorum.append(f"• İlk sınava göre <b>{degisim:+.2f}</b>, sınav başına eğim <b>{egim:+.2f}</b> "
                         f"({'yükseliş' if egim > 0 else 'düşüş' if egim < 0 else 'yatay'} eğilimi; {len(ogr)} sınava dayanır).")
        if len(ders_ad) >= 2:
            if kurum_karsilastirma:
                fark = [a - b for a, b in zip(d_ogr, d_kurum)]
                i_max, i_min = int(np.nanargmax(fark)), int(np.nanargmin(fark))
                yorum.append(f"• Kurum ortalamasına göre farkı en yüksek ders: <b>{escape(veri.goster(ders_ad[i_max]))}</b> ({fark[i_max]:+.0f} puan %); "
                             f"en düşük olan: <b>{escape(veri.goster(ders_ad[i_min]))}</b> ({fark[i_min]:+.0f} puan %).")
            else:
                i_max, i_min = int(np.nanargmax(d_ogr)), int(np.nanargmin(d_ogr))
                yorum.append(f"• Son sınavda başarı yüzdesi en yüksek ders: <b>{escape(veri.goster(ders_ad[i_max]))}</b> (%{d_ogr[i_max]:.0f}); "
                             f"en düşük olan: <b>{escape(veri.goster(ders_ad[i_min]))}</b> (%{d_ogr[i_min]:.0f}).")
        if yorum and y > 22 * mm and not veli_ozeti:
            p = Paragraph("<br/>".join(yorum), stil)
            _, ph = p.wrap(cw - 6 * mm, 60 * mm)
            c.setFillColor(colors.HexColor("#f2f6fa"))
            c.setStrokeColor(colors.HexColor("#d5dfe8"))
            c.roundRect(M, y - ph - 4 * mm, cw, ph + 4 * mm, 2.5 * mm, fill=1, stroke=1)
            p.drawOn(c, M + 3 * mm, y - ph - 2 * mm)

        # ---- alt bilgi
        c.setFillColor(colors.HexColor("#8a8a8a"))
        c.setFont("KF", 6.5)
        c.drawString(M, 7 * mm, ("Okul ve kurum ortalamaları seçili sınavlara katılan öğrencilerden hesaplanır. " if (okul_karsilastirma or kurum_karsilastirma) else "")
                     + "Eğim: sınav sırasına göre doğrusal regresyon.")
        c.drawRightString(W - M, 7 * mm, f"{sayac + 1}/{len(kisiler)}")
        c.showPage()
    if ilerleme:
        ilerleme(len(kisiler), len(kisiler))
    c.save()
    return buf.getvalue()
