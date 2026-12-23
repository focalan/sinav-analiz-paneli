"""Yönetici raporu: seçili kapsam için özet PDF ve biçimlendirilmiş Excel üretir."""
import io
import textwrap
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
from reportlab.platypus import Paragraph  # noqa: E402

import veri  # noqa: E402
import karne as K  # yazı tipi, kutu, tablo ve grafik yardımcıları  # noqa: E402

W, H = A4
M = 14 * mm
CW = W - 2 * M
BELIRSIZ = "Belirtilmemiş"
MAVI, TURUNCU, GRI = K.MAVI, K.TURUNCU, K.GRI


# ------------------------------------------------------------------ hesaplama
def _stat(df, grup, olcut, min_n):
    df = df[df[olcut].notna()]
    df = df[df.groupby(grup)[grup].transform("size") >= min_n]
    if df.empty:
        return pd.DataFrame()
    g = df.groupby(grup)[olcut]
    t = pd.DataFrame({"Katılım": g.count(), "Ortalama": g.mean(), "Medyan": g.median(),
                      "Std. Sapma": g.std(), "En Düşük": g.min(), "En Yüksek": g.max()})
    t["Genel Ort. Farkı"] = t["Ortalama"] - df[olcut].mean()
    return t.sort_values("Ortalama", ascending=False).round(2)


def _ders_yuzde(df, grup, dersler):
    d = [x for x in dersler if df[f"{x} %"].notna().any()]
    if not d or df.empty:
        return pd.DataFrame()
    t = df.groupby(grup)[[f"{x} %" for x in d]].mean()
    t.columns = d
    return t.round(1)


def _ders_ozeti(sec, dd, ders_okul):
    oz = pd.DataFrame({
        "Soru sayısı": [sec[f"{x} Soru"].mean() for x in dd], "Ort. Doğru": [sec[f"{x} D"].mean() for x in dd],
        "Ort. Yanlış": [sec[f"{x} Y"].mean() for x in dd], "Ort. Boş": [sec[f"{x} B"].mean() for x in dd],
        "Ort. Net": [sec[f"{x} N"].mean() for x in dd], "Başarı %": [sec[f"{x} %"].mean() for x in dd]}, index=dd).round(2)
    if len(ders_okul) >= 2 and len(dd):
        oz["En başarılı okul"] = ders_okul.idxmax()
        oz["En zayıf okul"] = ders_okul.idxmin()
    return oz.rename_axis("Ders")


def hazirla(sec, olcut, etiket, dersler, kisa_okul, sube_mod, min_n):
    """Seçili kapsamdan tüm rapor tablolarını üretir (arayüzdeki seçimlerden bağımsız)."""
    ad = etiket.get(olcut, olcut)
    R = {"ad": ad, "olcut": olcut}
    sec = sec.copy()
    kar = sec[sec["Okul"] != BELIRSIZ].copy()
    kar["Etiket"] = (kar["Okul"].map(kisa_okul) + " · " + kar["ŞubeAd"]) if sube_mod == "Okul + şube" else kar["ŞubeAd"]
    kar = kar[kar["ŞubeKod"] != BELIRSIZ]
    R["kar"] = kar
    v = sec[olcut].dropna()
    R["kpi"] = {"kayit": len(sec), "ort": v.mean(), "medyan": v.median(), "en_yuksek": v.max(),
                "n_sinav": sec["Dosya"].nunique(), "belirsiz": int((sec["Okul"] == BELIRSIZ).sum())}
    R["sinavlar"] = (sec.groupby(["Tarih", "Sınav"]).agg(Katılım=("Toplam N", "count"), **{f"Ort. {ad}": (olcut, "mean"),
                     "Ort. Toplam Net": ("Toplam N", "mean"), "En Yüksek": (olcut, "max")})
                     .round(2).reset_index().sort_values("Tarih"))
    R["okul"] = _stat(kar, "Okul", olcut, min_n).rename_axis("Okul")
    R["sube"] = _stat(kar, "Etiket", olcut, min_n).rename_axis("Şube")
    dd_all = [x for x in dersler if f"{x} %" in sec and sec[f"{x} %"].notna().any()]
    dd = veri.bolum_adlari(dd_all)           # bölüm düzeyi (eski ve yeni dosyalarda ortak)
    R["dersler"] = dd
    R["ders_okul"] = _ders_yuzde(kar, "Okul", dd).rename_axis("Okul")
    R["ders_sube"] = _ders_yuzde(kar, "Etiket", dd).rename_axis("Şube")
    R["ders_ozet"] = _ders_ozeti(sec, dd, R["ders_okul"])
    R["detay"] = veri.ayrintili_mi(dd_all)   # alt dersli (ayrıntılı) dosya var mı?
    if R["detay"]:
        dd_d = veri.ders_adlari(dd_all)
        R["ders_okul_d"] = _ders_yuzde(kar, "Okul", dd_d).rename_axis("Okul")
        R["ders_sube_d"] = _ders_yuzde(kar, "Etiket", dd_d).rename_axis("Şube")
        oz = _ders_ozeti(sec, dd_d, R["ders_okul_d"])
        oz.insert(0, "Bölüm", [veri.bolum_of(x) for x in oz.index])
        R["ders_ozet_d"] = oz

    # ---- gelişim
    R["gelisim"], R["dus"], R["yuk"], R["okul_degisim"], R["k_son"] = None, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), 0
    d = sec[sec[olcut].notna()].copy()
    if d["Dosya"].nunique() >= 2:
        d["Kişi"] = d["Öğrenci"].astype(str).str.strip() + " · " + d["Okul"].map(kisa_okul)
        sirali = sec[["Tarih", "Dosya"]].drop_duplicates().sort_values(["Tarih", "Dosya"])["Dosya"].tolist()
        d["_no"] = d["Dosya"].map({x: i for i, x in enumerate(sirali)})
        sayim = d.groupby("Kişi")["Dosya"].nunique()
        d = d[d["Kişi"].isin(sayim[sayim >= 2].index)].sort_values(["Tarih", "Dosya"])
        if not d.empty:
            g = d.groupby("Kişi")
            o = pd.DataFrame({"Okul": g["Okul"].last(), "Şube": g["ŞubeAd"].last(), "Sınav sayısı": g.size(),
                              "İlk sınav": g[olcut].first(), "Son sınav": g[olcut].last(), "Ortalama": g[olcut].mean()})
            o["Değişim"] = o["Son sınav"] - o["İlk sınav"]
            o["Eğim (sınav başına)"] = pd.Series({k: (float(np.polyfit(x["_no"], x[olcut], 1)[0]) if x["_no"].nunique() >= 2 else np.nan) for k, x in g})
            R["gelisim"] = o.round(2).sort_values("Değişim", ascending=False)
            R["okul_degisim"] = R["gelisim"][R["gelisim"]["Okul"] != BELIRSIZ].groupby("Okul")["Değişim"].agg(Öğrenci="count", Ort_Değişim="mean").round(2).sort_values("Ort_Değişim", ascending=False)
            k_son = min(3, R["kpi"]["n_sinav"])
            R["k_son"] = k_son
            yuk, dus = [], []
            for kisi, x in d.groupby("Kişi"):
                y = x[olcut].tolist()
                if len(y) < k_son:
                    continue
                s = y[-k_son:]
                f = np.diff(s)
                satir = {"Öğrenci": kisi, "Okul": x["Okul"].iloc[-1], "Şube": x["ŞubeAd"].iloc[-1],
                         f"Son {k_son} sınav": " → ".join(f"{z:.1f}" for z in s), "Toplam değişim": round(s[-1] - s[0], 2)}
                if (f > 0).all():
                    yuk.append(satir)
                elif (f < 0).all():
                    dus.append(satir)
            R["yuk"] = pd.DataFrame(yuk).sort_values("Toplam değişim", ascending=False) if yuk else pd.DataFrame()
            R["dus"] = pd.DataFrame(dus).sort_values("Toplam değişim") if dus else pd.DataFrame()
            R["trend_okul"] = d[d["Okul"] != BELIRSIZ].groupby(["Tarih", "Okul"])[olcut].mean().reset_index()
    if "trend_okul" not in R:
        R["trend_okul"] = pd.DataFrame()
    R["ozetler"] = _ozetler(R)
    return R


def _kucuk(t):
    return K._kucuk(t)


def _ozetler(R):
    ad = _kucuk(R["ad"])
    o = []
    k = R["kpi"]
    s = f"{k['kayit']} öğrenci kaydı, {k['n_sinav']} sınav; ortalama {ad} {k['ort']:.2f}."
    if k["belirsiz"]:
        s += f" Okul/şube bilgisi olmayan {k['belirsiz']} kayıt okul-şube analizlerine dahil edilmedi."
    o.append(s)
    for t, ne in ((R["okul"], "okul"), (R["sube"], "şube")):
        if len(t) >= 2:
            o.append(f"{ne.capitalize()} bazında {ad} ortalaması en yüksek: {t.index[0]} ({t.iloc[0]['Ortalama']:.2f}); "
                     f"en düşük: {t.index[-1]} ({t.iloc[-1]['Ortalama']:.2f}); fark {t.iloc[0]['Ortalama'] - t.iloc[-1]['Ortalama']:.2f}.")
    oz = R["ders_ozet_d"] if R.get("detay") else R["ders_ozet"]
    if len(oz) >= 2:
        o.append(f"Kurum genelinde başarı yüzdesi en yüksek ders: {veri.goster(oz['Başarı %'].idxmax())} (%{oz['Başarı %'].max():.0f}); "
                 f"en düşük: {veri.goster(oz['Başarı %'].idxmin())} (%{oz['Başarı %'].min():.0f}).")
    gel = R["gelisim"]
    if gel is not None and len(gel):
        o.append(f"{len(gel)} öğrenci birden fazla sınava girdi; ilk–son ortalama değişim {gel['Değişim'].mean():+.2f} "
                 f"({int((gel['Değişim'] > 0).sum())} yükselen, {int((gel['Değişim'] < 0).sum())} düşen).")
        o.append(f"Son {R['k_son']} sınavında sürekli düşen {len(R['dus'])}, sürekli yükselen {len(R['yuk'])} öğrenci var.")
    return o


# -------------------------------------------------------------------- grafikler
def _bar(t, ad, baslik):
    n = len(t)
    fig, ax = plt.subplots(figsize=(7.1, 0.7 + 0.36 * n))
    y = np.arange(n)
    renk = plt.cm.Blues(np.linspace(0.85, 0.45, n))
    ax.barh(y, t["Ortalama"], color=renk)
    ort = t["Ortalama"].mean()
    ax.axvline(ort, color=TURUNCU, ls="--", lw=1)
    for yi, (v, k) in enumerate(zip(t["Ortalama"], t["Katılım"])):
        ax.text(v, yi, f" {v:.1f}  (n={int(k)})", va="center", fontsize=7)
    ax.set_yticks(y)
    ax.set_yticklabels(["\n".join(textwrap.wrap(str(i), 34)) for i in t.index], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, t["Ortalama"].max() * 1.22)
    ax.tick_params(axis="x", labelsize=7)
    ax.grid(axis="x", alpha=0.25)
    ax.set_title(baslik, fontsize=9, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return K._png(fig)[0]


def _box(df, grup, olcut, sirasi, baslik):
    veri = [df.loc[df[grup] == g, olcut].dropna().values for g in sirasi]
    fig, ax = plt.subplots(figsize=(7.1, 2.3))
    bp = ax.boxplot(veri, tick_labels=["\n".join(textwrap.wrap(str(g), 18 if len(sirasi) <= 5 else 11)) for g in sirasi], patch_artist=True, widths=0.55)
    for p in bp["boxes"]:
        p.set(facecolor="#cfe0f1", edgecolor=MAVI)
    for m in bp["medians"]:
        m.set(color=TURUNCU, lw=1.6)
    ax.tick_params(labelsize=7)
    ax.grid(axis="y", alpha=0.25)
    ax.set_title(baslik, fontsize=9, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return K._png(fig)[0]


def _trend(tr, grup, olcut, baslik):
    fig, ax = plt.subplots(figsize=(7.1, 2.3))
    tarihler = sorted(tr["Tarih"].unique())
    pos = {t: i for i, t in enumerate(tarihler)}
    for g, x in tr.groupby(grup):
        x = x.sort_values("Tarih")
        ax.plot([pos[t] for t in x["Tarih"]], x[olcut], "-o", ms=4, lw=1.8, label=str(g))
    ax.set_xticks(range(len(tarihler)))
    ax.set_xticklabels([pd.Timestamp(t).strftime("%d.%m") for t in tarihler], fontsize=7)
    ax.tick_params(axis="y", labelsize=7)
    ax.margins(x=0.1)
    ax.grid(alpha=0.25)
    ax.set_title(baslik, fontsize=9, loc="left")
    ax.legend(fontsize=7, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.12), frameon=False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return K._png(fig)[0]


def _isi(t, baslik):
    n, m = t.shape
    fig, ax = plt.subplots(figsize=(7.1, 0.9 + 0.42 * n))
    im = ax.imshow(t.values.astype(float), cmap="RdYlGn", aspect="auto", vmin=0, vmax=100)
    ax.set_xticks(range(m))
    ax.set_xticklabels(["\n".join(textwrap.wrap(veri.goster(c), 14)) for c in t.columns], fontsize=7)
    ax.set_yticks(range(n))
    ax.set_yticklabels(["\n".join(textwrap.wrap(str(i), 30)) for i in t.index], fontsize=7)
    ax.xaxis.tick_top()
    for i in range(n):
        for j in range(m):
            v = t.values[i, j]
            if pd.notna(v):
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7)
    ax.set_title(baslik, fontsize=9, loc="left", pad=34)
    return K._png(fig)[0]


def _degisim(t, baslik):
    n = len(t)
    fig, ax = plt.subplots(figsize=(7.1, 0.6 + 0.35 * n))
    v = t["Ort_Değişim"].values
    ax.barh(range(n), v, color=["#1e8a4c" if x > 0 else "#c0392b" for x in v])
    for i, x in enumerate(v):
        ax.text(x, i, f" {x:+.1f}", va="center", ha="left" if x >= 0 else "right", fontsize=7)
    ax.set_yticks(range(n))
    ax.set_yticklabels([str(i) for i in t.index], fontsize=7)
    ax.invert_yaxis()
    ax.axvline(0, color="#444", lw=0.8)
    ax.tick_params(axis="x", labelsize=7)
    ax.margins(x=0.2)
    ax.set_title(baslik, fontsize=9, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return K._png(fig)[0]


# --------------------------------------------------------------------- PDF
def _resim(c, img, y, maxh=None, x=M, w=CW):
    iw, ih = img.getSize()
    h = w * ih / iw
    if maxh and h > maxh:
        w, h = maxh * iw / ih, maxh
    c.drawImage(img, x, y - h, w, h)
    return y - h - 3 * mm


def _tablo(c, y, kolonlar, satirlar, genislik, hiza=None, punto=7.3, sat_h=5 * mm, x0=M, w_toplam=CW):
    olcek = w_toplam / (sum(genislik) * mm)
    hiza = hiza or ["l"] * len(kolonlar)
    c.setFillColor(colors.HexColor(MAVI))
    c.rect(x0, y - sat_h, w_toplam, sat_h, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("KF-B", punto)

    def yaz(x, w, txt, h, font="KF"):
        txt = K._kisalt(txt, w - 3 * mm, punto, font)
        if h == "r":
            c.drawRightString(x + w - 1.5 * mm, yaz.y, txt)
        else:
            c.drawString(x + 1.5 * mm, yaz.y, txt)

    x = x0
    yaz.y = y - sat_h * 0.7
    for kol, gw, h in zip(kolonlar, genislik, hiza):
        yaz(x, gw * mm * olcek, kol, h, "KF-B")
        x += gw * mm * olcek
    y -= sat_h
    for i, satir in enumerate(satirlar):
        if i % 2 == 0:
            c.setFillColor(colors.HexColor("#f5f8fb"))
            c.rect(x0, y - sat_h, w_toplam, sat_h, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#1b2733"))
        c.setFont("KF", punto)
        x = x0
        yaz.y = y - sat_h * 0.7
        for v, gw, h in zip(satir, genislik, hiza):
            yaz(x, gw * mm * olcek, v, h)
            x += gw * mm * olcek
        y -= sat_h
    return y - 3 * mm


def _sayfa(c, baslik, alt, no, bilgi):
    c.setFillColor(colors.HexColor(MAVI))
    c.rect(0, H - 20 * mm, W, 20 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("KF-B", 15)
    c.drawString(M, H - 12 * mm, baslik)
    c.setFont("KF", 8)
    c.drawString(M, H - 17 * mm, alt)
    c.setFillColor(colors.HexColor("#8a8a8a"))
    c.setFont("KF", 6.5)
    c.drawString(M, 7 * mm, f"Sınav Analiz Raporu · {bilgi['tur']} · {date.today():%d.%m.%Y}")
    c.drawRightString(W - M, 7 * mm, f"Sayfa {no}")
    return H - 20 * mm - 6 * mm


def _f(v, n=2):
    return "—" if v is None or pd.isna(v) else f"{v:.{n}f}"


def pdf_rapor(R, bilgi):
    K._fontlari_hazirla()
    ad, olcut, kar = R["ad"], R["olcut"], R["kar"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Sınav Analiz Raporu")
    alt = f"{bilgi['tur']} · seviye: {bilgi['seviye']} · {R['kpi']['n_sinav']} sınav · ölçüt: {ad}"
    stil = ParagraphStyle("o", fontName="KF", fontSize=9, leading=13, textColor=colors.HexColor("#1b2733"))
    no = 1

    # ---- 1. Özet
    c.setFillColor(colors.HexColor(MAVI))
    c.rect(0, H - 38 * mm, W, 38 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("KF", 9)
    c.drawString(M, H - 11 * mm, "YÖNETİCİ RAPORU")
    c.drawRightString(W - M, H - 11 * mm, f"{date.today():%d.%m.%Y}")
    c.setFont("KF-B", 22)
    c.drawString(M, H - 22 * mm, "Deneme Sınavı Analizi")
    c.setFont("KF", 9)
    c.drawString(M, H - 30 * mm, K._kisalt(alt, CW, 9))
    y = H - 38 * mm - 6 * mm
    gap = 3 * mm
    bw, bh = (CW - 3 * gap) / 4, 17 * mm
    k = R["kpi"]
    for i, (b, v) in enumerate([("Öğrenci kaydı", f"{k['kayit']}"), (f"Ortalama {_kucuk(ad)}", _f(k["ort"])),
                                (f"Medyan {_kucuk(ad)}", _f(k["medyan"])), (f"En yüksek {_kucuk(ad)}", _f(k["en_yuksek"]))]):
        K._kutu(c, M + i * (bw + gap), y - bh, bw, bh, b, v)
    y -= bh + 6 * mm
    c.setFillColor(colors.HexColor(MAVI))
    c.setFont("KF-B", 10)
    c.drawString(M, y, "Öne çıkanlar")
    y -= 3 * mm
    p = Paragraph("<br/>".join("• " + s.replace("&", "&amp;").replace("<", "&lt;") for s in R["ozetler"]), stil)
    _, ph = p.wrap(CW, 120 * mm)
    p.drawOn(c, M, y - ph)
    y -= ph + 6 * mm
    c.setFillColor(colors.HexColor(MAVI))
    c.setFont("KF-B", 10)
    c.drawString(M, y, "Sınavlar")
    y -= 2 * mm
    s = R["sinavlar"].tail(14)
    satirlar = [[f"{r['Tarih']:%d.%m.%Y}", str(r["Sınav"]).split(" · ", 1)[-1], str(int(r["Katılım"])), _f(r[f"Ort. {ad}"]),
                 _f(r["Ort. Toplam Net"]), _f(r["En Yüksek"])] for _, r in s.iterrows()]
    y = _tablo(c, y, ["Tarih", "Sınav", "Katılım", f"Ort. {ad}", "Ort. net", "En yüksek"], satirlar,
               [22, 70, 18, 28, 22, 22], ["l", "l", "r", "r", "r", "r"])
    if len(R["sinavlar"]) > 14:
        c.setFillColor(colors.HexColor("#5b6b7a"))
        c.setFont("KF", 6.5)
        c.drawString(M, y, f"Not: {len(R['sinavlar'])} sınavdan son 14'ü gösterilmiştir. Tümü Excel raporundadır.")
    c.setFillColor(colors.HexColor("#8a8a8a"))
    c.setFont("KF", 6.5)
    c.drawString(M, 7 * mm, f"Sınav Analiz Raporu · {bilgi['tur']} · {date.today():%d.%m.%Y}")
    c.drawRightString(W - M, 7 * mm, f"Sayfa {no}")
    c.showPage()

    def grup_sayfasi(t, grup_adi, grup_kolonu, baslik):
        nonlocal no
        no += 1
        y = _sayfa(c, baslik, alt, no, bilgi)
        if t.empty:
            c.setFillColor(colors.HexColor("#5b6b7a"))
            c.setFont("KF", 9)
            c.drawString(M, y - 5 * mm, "Bu kapsamda karşılaştırılacak veri yok.")
            c.showPage()
            return
        gt = t
        if len(t) > 20:
            gt = pd.concat([t.head(10), t.tail(10)])
            c.setFillColor(colors.HexColor("#5b6b7a"))
            c.setFont("KF", 7)
            c.drawString(M, y, f"{len(t)} grubun en yüksek 10 ve en düşük 10 ortalaması gösterilmiştir. Tümü Excel raporundadır.")
            y -= 4 * mm
        y = _resim(c, _bar(gt, ad, f"Ortalama {_kucuk(ad)} (kesikli çizgi: grupların ortalaması)"), y, 120 * mm)
        if len(t) <= 8:
            y = _resim(c, _box(kar[kar[olcut].notna()], grup_kolonu, olcut, list(t.index), f"{ad} dağılımı"), y, 58 * mm)
        satirlar = [[str(i), str(int(r["Katılım"])), _f(r["Ortalama"]), _f(r["Medyan"]), _f(r["Std. Sapma"]),
                     _f(r["En Düşük"]), _f(r["En Yüksek"]), f"{r['Genel Ort. Farkı']:+.2f}"] for i, r in gt.iterrows()]
        y = _tablo(c, y, [grup_adi, "Katılım", "Ortalama", "Medyan", "Std. S.", "En düşük", "En yüksek", "Fark"], satirlar,
                   [58, 17, 20, 18, 17, 18, 20, 16], ["l"] + ["r"] * 7)
        if grup_adi == "Okul" and len(R["trend_okul"]) and R["trend_okul"]["Tarih"].nunique() >= 2 and y > 90 * mm:
            _resim(c, _trend(R["trend_okul"], "Okul", olcut, f"Sınavlara göre okul ortalaması ({_kucuk(ad)})"), y, 60 * mm)
        c.showPage()

    grup_sayfasi(R["okul"], "Okul", "Okul", "Okullar arası karşılaştırma")
    grup_sayfasi(R["sube"], "Şube", "Etiket", "Şubeler arası karşılaştırma")

    # ---- Ders bazında
    no += 1
    y = _sayfa(c, "Ders bazında karşılaştırma", alt, no, bilgi)
    if R["ders_okul"].empty:
        c.setFillColor(colors.HexColor("#5b6b7a"))
        c.setFont("KF", 9)
        c.drawString(M, y - 5 * mm, "Ders verisi yok.")
    else:
        y = _resim(c, _isi(R["ders_okul"], "Okul × ders başarı % (net ÷ soru sayısı)"), y, 100 * mm)
        oz = R["ders_ozet"]
        sat = []
        for i, r in oz.iterrows():
            sat.append([str(i), _f(r["Soru sayısı"], 0), _f(r["Ort. Net"]), f"%{r['Başarı %']:.1f}",
                        str(r.get("En başarılı okul", "—")), str(r.get("En zayıf okul", "—"))])
        y = _tablo(c, y, ["Ders", "Soru", "Ort. net", "Başarı", "En başarılı okul", "En zayıf okul"], sat,
                   [40, 11, 15, 15, 50, 51], ["l", "r", "r", "r", "l", "l"])
    c.showPage()

    # ---- Ders bazında (ayrıntılı): alt dersler
    if R.get("detay") and not R["ders_okul_d"].empty:
        no += 1
        y = _sayfa(c, "Ders bazında karşılaştırma (ayrıntılı)", alt, no, bilgi)
        y = _resim(c, _isi(R["ders_okul_d"], "Okul × ders başarı % (alt dersler, net ÷ soru sayısı)"), y, 100 * mm)
        sat = []
        for i, r in R["ders_ozet_d"].iterrows():
            sat.append([str(r["Bölüm"]), veri.goster(i), _f(r["Soru sayısı"], 0), _f(r["Ort. Net"]), f"%{r['Başarı %']:.1f}",
                        str(r.get("En başarılı okul", "—")), str(r.get("En zayıf okul", "—"))])
        y = _tablo(c, y, ["Bölüm", "Ders", "Soru", "Ort. net", "Başarı", "En başarılı okul", "En zayıf okul"], sat,
                   [30, 28, 10, 14, 14, 43, 43], ["l", "l", "r", "r", "r", "l", "l"])
        c.showPage()

    # ---- Gelişim
    gel = R["gelisim"]
    if gel is not None and len(gel):
        no += 1
        y = _sayfa(c, "Öğrenci gelişimi", alt, no, bilgi)
        bw, bh = (CW - 3 * gap) / 4, 17 * mm
        egim = gel["Eğim (sınav başına)"]
        for i, (b, v, r) in enumerate([("Ortak öğrenci", f"{len(gel)}", None), ("Ort. değişim (ilk→son)", K._isaretli(gel["Değişim"].mean()), K._renk(gel["Değişim"].mean())),
                                       ("Ort. eğim / sınav", K._isaretli(egim.mean()), K._renk(egim.mean())),
                                       ("Yükselen / düşen", f"{int((gel['Değişim'] > 0).sum())} / {int((gel['Değişim'] < 0).sum())}", None)]):
            K._kutu(c, M + i * (bw + gap), y - bh, bw, bh, b, v, r)
        y -= bh + 5 * mm
        if len(R["okul_degisim"]):
            y = _resim(c, _degisim(R["okul_degisim"], f"Okul bazında ortalama değişim ({_kucuk(ad)}, ilk → son)"), y, 55 * mm)
        yarim = (CW - 4 * mm) / 2
        for baslik, tablo, x0, renk in (("En çok yükselen 10", gel.head(10), M, K.YESIL), ("En çok düşen 10", gel.tail(10).iloc[::-1], M + yarim + 4 * mm, K.KIRMIZI)):
            yy = y
            c.setFillColor(renk)
            c.setFont("KF-B", 9)
            c.drawString(x0, yy, baslik)
            sat = [[str(i), _f(r["İlk sınav"], 1), _f(r["Son sınav"], 1), f"{r['Değişim']:+.1f}"] for i, r in tablo.iterrows()]
            _tablo(c, yy - 2 * mm, ["Öğrenci", "İlk", "Son", "Değişim"], sat, [60, 14, 14, 16], ["l", "r", "r", "r"], punto=6.5, sat_h=4.6 * mm, x0=x0, w_toplam=yarim)
        y -= 66 * mm
        if R["k_son"] >= 2 and y > 40 * mm:
            c.setFillColor(colors.HexColor(MAVI))
            c.setFont("KF-B", 10)
            c.drawString(M, y, f"Uyarı: son {R['k_son']} sınavında sürekli düşen {len(R['dus'])} · sürekli yükselen {len(R['yuk'])} öğrenci")
            y -= 3 * mm
            for baslik, tablo, x0, renk in (("Sürekli düşenler (ilk 8)", R["dus"], M, K.KIRMIZI), ("Sürekli yükselenler (ilk 8)", R["yuk"], M + yarim + 4 * mm, K.YESIL)):
                c.setFillColor(renk)
                c.setFont("KF-B", 8.5)
                c.drawString(x0, y - 3 * mm, baslik)
                if len(tablo):
                    sat = [[str(r["Öğrenci"]), str(r[f"Son {R['k_son']} sınav"]), f"{r['Toplam değişim']:+.1f}"] for _, r in tablo.head(8).iterrows()]
                    _tablo(c, y - 5 * mm, ["Öğrenci", f"Son {R['k_son']} sınav", "Toplam"], sat, [48, 36, 18], ["l", "l", "r"], punto=6.5, sat_h=4.6 * mm, x0=x0, w_toplam=yarim)
                else:
                    c.setFillColor(colors.HexColor("#5b6b7a"))
                    c.setFont("KF", 7)
                    c.drawString(x0, y - 8 * mm, "Yok.")
        c.showPage()
    c.save()
    return buf.getvalue()


# -------------------------------------------------------------------- Excel
def excel_rapor(R, bilgi):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as w:
        wb = w.book
        bas = wb.add_format({"bold": True, "font_color": "white", "bg_color": MAVI, "border": 1, "text_wrap": True, "valign": "vcenter"})
        baslik_f = wb.add_format({"bold": True, "font_size": 16, "font_color": MAVI})
        kalin = wb.add_format({"bold": True})
        sar = wb.add_format({"text_wrap": True, "valign": "top"})
        ad = R["ad"]

        # Özet sayfası
        ws = wb.add_worksheet("Özet")
        w.sheets["Özet"] = ws
        ws.set_column(0, 0, 28)
        ws.set_column(1, 1, 110)
        ws.write(0, 0, "Deneme Sınavı Analizi · Yönetici Raporu", baslik_f)
        k = R["kpi"]
        satirlar = [("Sınav türü", bilgi["tur"]), ("Seviye", bilgi["seviye"]), ("Ölçüt", ad), ("Rapor tarihi", f"{date.today():%d.%m.%Y}"),
                    ("Sınav sayısı", k["n_sinav"]), ("Öğrenci kaydı", k["kayit"]), (f"Ortalama {ad}", round(float(k["ort"]), 2)),
                    (f"Medyan {ad}", round(float(k["medyan"]), 2)), (f"En yüksek {ad}", round(float(k["en_yuksek"]), 2))]
        for i, (a, b) in enumerate(satirlar, start=2):
            ws.write(i, 0, a, kalin)
            ws.write(i, 1, b)
        r0 = len(satirlar) + 3
        ws.write(r0, 0, "Öne çıkanlar", kalin)
        for i, s in enumerate(R["ozetler"]):
            ws.write(r0 + 1 + i, 1, "• " + s, sar)
        r1 = r0 + len(R["ozetler"]) + 3
        ws.write(r1, 0, "Kapsamdaki sınavlar", kalin)
        for i, s in enumerate(bilgi["sinavlar"]):
            ws.write(r1 + 1 + i, 1, s)

        def sayfa(ad_s, df, indeks=True, renk_kolon=None, grafik=None, renk_hepsi=False):
            if df is None or len(df) == 0:
                return
            d = df.reset_index() if indeks else df
            d.to_excel(w, sheet_name=ad_s[:31], index=False)
            ws = w.sheets[ad_s[:31]]
            for j, kol in enumerate(d.columns):
                ws.write(0, j, kol, bas)
                uz = max([len(str(kol))] + [len(str(x)) for x in d[kol].head(200)])
                ws.set_column(j, j, min(max(11, uz + 2), 60))
            ws.set_row(0, 30)
            ws.freeze_panes(1, 1)
            ws.autofilter(0, 0, len(d), len(d.columns) - 1)
            n = len(d)
            if renk_kolon and renk_kolon in d.columns:
                j = list(d.columns).index(renk_kolon)
                ws.conditional_format(1, j, n, j, {"type": "3_color_scale", "min_color": "#f8696b", "mid_color": "#ffeb84", "max_color": "#63be7b"})
            if renk_hepsi:
                ws.conditional_format(1, 1, n, len(d.columns) - 1, {"type": "3_color_scale", "min_color": "#f8696b", "mid_color": "#ffeb84", "max_color": "#63be7b"})
            if grafik and grafik in d.columns:
                j = list(d.columns).index(grafik)
                ch = wb.add_chart({"type": "bar"})
                ch.add_series({"name": grafik, "categories": [ad_s[:31], 1, 0, n, 0], "values": [ad_s[:31], 1, j, n, j],
                               "fill": {"color": MAVI}, "data_labels": {"value": True, "num_format": "0.0"}})
                ch.set_title({"name": f"{ad_s} · {grafik}"})
                ch.set_legend({"none": True})
                ch.set_y_axis({"reverse": True})
                ch.set_size({"width": 720, "height": max(300, 26 * n + 90)})
                ws.insert_chart(1, len(d.columns) + 1, ch)

        sayfa("Sınavlar", R["sinavlar"].drop(columns="Tarih"), indeks=False)
        sayfa("Okullar", R["okul"], grafik="Ortalama")
        sayfa("Şubeler", R["sube"], grafik="Ortalama")
        sayfa("Ders×Okul başarı %", R["ders_okul"], renk_hepsi=True)
        sayfa("Ders×Şube başarı %", R["ders_sube"], renk_hepsi=True)
        sayfa("Ders özeti", R["ders_ozet"], renk_kolon="Başarı %")
        if R.get("detay"):
            sayfa("Ders×Okul (ayrıntı) %", R["ders_okul_d"], renk_hepsi=True)
            sayfa("Ders×Şube (ayrıntı) %", R["ders_sube_d"], renk_hepsi=True)
            sayfa("Ders özeti (ayrıntı)", R["ders_ozet_d"], renk_kolon="Başarı %")
        sayfa("Öğrenci gelişimi", R["gelisim"], renk_kolon="Değişim")
        sayfa("Uyarı-Düşenler", R["dus"], indeks=False)
        sayfa("Uyarı-Yükselenler", R["yuk"], indeks=False)
    return buf.getvalue()
