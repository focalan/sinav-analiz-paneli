"""Deneme Sınavı Analiz Paneli
Sınav Excel dosyalarını 'sinavlar' klasörüne atın; okul, şube ve ders bazında
karşılaştırmaları tek, birden fazla veya tüm sınavlar için görün.
"""
import copy
import io
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.io as pio
import streamlit as st

KLASOR = Path(os.environ.get("SINAV_KLASORU") or Path(__file__).parent / "sinavlar")
ORNEK = Path(__file__).parent / "ornek_veri"
from veri import (AYRAC, BELIRSIZ, ETIKET, TUR_SIRASI, _dosya_oku, _kisa_okul, _kucuk, _seviye_dosya,  # noqa: F401
                  _sube_coz, duzey, goster, yukle_tum)
KIMLIK = {"Sıra", "Öğrenci", "Okul", "Şube", "Kurum sırası", "Okul sırası", "Şube sırası"}

st.set_page_config(page_title="Sınav Analiz Paneli", page_icon="📊", layout="wide")

# ---- ortak görünüm: PDF raporlarla aynı lacivert / turuncu / gri palet
PALET = ["#1f4e79", "#e08a1e", "#2e9e5b", "#8a8a8a", "#c0392b", "#5b8fc7", "#7a5195", "#b8860b"]


def _sablon():
    t = copy.deepcopy(pio.templates["plotly_white"])
    t.layout.colorway = PALET
    t.layout.font = {"family": "Segoe UI, Arial, sans-serif", "size": 12, "color": "#1b2733"}
    t.layout.title = {"font": {"size": 15, "color": "#1f4e79"}, "x": 0, "xanchor": "left"}
    t.layout.margin = {"l": 10, "r": 10, "t": 96, "b": 10}
    t.layout.legend = {"orientation": "h", "yanchor": "bottom", "y": 1.0, "xanchor": "right", "x": 1, "title": {"text": ""}}
    t.layout.paper_bgcolor = "rgba(0,0,0,0)"
    return t


pio.templates["sinav"] = _sablon()
pio.templates.default = "sinav"


def _pc(fig, kap=st, **kw):
    """Plotly grafiğini kendi şablonumuzla (Streamlit temasını devre dışı bırakarak) çizer."""
    kw.setdefault("theme", None)
    kw.setdefault("width", "stretch")
    fig.update_layout(legend_title_text="")
    return kap.plotly_chart(fig, **kw)


def _f(v, n=2):
    return "—" if v is None or pd.isna(v) else f"{v:.{n}f}"


CSS = """
<style>
.block-container {padding-top: 2.4rem; max-width: 1400px;}
h1, h2, h3 {color: #1f4e79; letter-spacing: -0.01em;}
.stTabs [data-baseweb="tab"] {font-weight: 600;}
[data-testid="stSidebar"] h3 {margin-bottom: 0.2rem;}
[data-testid="stMetricLabel"] p {font-size: 0.8rem; color: #5b6b7a;}
</style>
"""


@st.cache_data(show_spinner="Sınavlar okunuyor…")
def yukle(klasor: str, imza: tuple):
    return yukle_tum(klasor)



# ------------------------------------------------------------------ analizler
def gruplu_ozet(df, grup, olcut):
    g = df.groupby(grup)[olcut]
    t = pd.DataFrame({
        "Katılım": g.count(), "Ortalama": g.mean(), "Medyan": g.median(),
        "Std. Sapma": g.std(), "En Düşük": g.min(), "En Yüksek": g.max(),
    })
    t["Genel Ort. Farkı"] = t["Ortalama"] - df[olcut].mean()
    return t.sort_values("Ortalama", ascending=False).round(2)


def ders_tablosu(df, grup, dersler, deger):
    kolon = {d: f"{d} {deger}" for d in dersler}
    if grup is None:
        t = pd.DataFrame([df[list(kolon.values())].mean().values], index=["Tüm kurum"], columns=dersler)
    else:
        t = df.groupby(grup)[list(kolon.values())].mean()
        t.columns = dersler
    return t


def en_az_katilim(df, grup, n):
    return df[df.groupby(grup)[grup].transform("size") >= n]


def karsilastirma(df, grup, olcut, key):
    df = df[df[olcut].notna()]
    ad = ETIKET.get(olcut, olcut)
    if df.empty or df[grup].nunique() == 0:
        st.info("Bu seçimde karşılaştırılacak veri yok.")
        return None
    t = gruplu_ozet(df, grup, olcut)
    if len(t) >= 2:
        st.info(
            f"**{ad}** ortalaması en yüksek: **{t.index[0]}** ({t.iloc[0]['Ortalama']:.2f}) · "
            f"en düşük: **{t.index[-1]}** ({t.iloc[-1]['Ortalama']:.2f}) · fark: {t.iloc[0]['Ortalama'] - t.iloc[-1]['Ortalama']:.2f}"
        )
    c1, c2 = st.columns(2)
    with c1:
        d = t.reset_index()
        fig = px.bar(d, x="Ortalama", y=grup, orientation="h", text="Ortalama", title=f"Ortalama {ad}",
                     color_discrete_sequence=[PALET[0]])
        fig.update_layout(yaxis={"categoryorder": "total ascending", "title": ""})
        _pc(fig, width="stretch", key=f"bar_{key}")
    with c2:
        fig = px.box(df, x=grup, y=olcut, points="all", color=grup, title=f"{ad} dağılımı")
        fig.update_layout(showlegend=False, xaxis_title="")
        _pc(fig, width="stretch", key=f"box_{key}")
    st.dataframe(t, width="stretch")
    if df["Dosya"].nunique() > 1:
        tr = df.groupby(["Tarih", "Sınav", grup])[olcut].mean().reset_index()
        fig = px.line(tr, x="Tarih", y=olcut, color=grup, markers=True, hover_data=["Sınav"],
                      title=f"Sınavlara göre ortalama {ad}")
        _pc(fig, width="stretch", key=f"trend_{key}")
    return t


def ders_bolumu(df, dersler, mod):
    if df.empty or not dersler:
        st.info("Bu seçimde ders verisi yok.")
        return {}
    grup = {"Okul": "Okul", "Şube": "Etiket", "Tüm kurum": None}[mod]
    c1, c2 = st.columns([1, 2])
    gosterim = c1.radio("Gösterim", ["Başarı % (net / soru)", "Ortalama net", "Genel ortalamaya fark (net)"], key="gosterim")
    etk = {d: goster(d) for d in dersler}   # grafiklerde alt ders adı ('Tarih'); tablolarda tam ad ('Sosyal Bilimler › Tarih')
    t_net = ders_tablosu(df, grup, dersler, "N")
    t_yuzde = ders_tablosu(df, grup, dersler, "%")
    if gosterim.startswith("Başarı"):
        t, fmt, mid = t_yuzde, ".1f", None
    elif gosterim.startswith("Ortalama"):
        t, fmt, mid = t_net, ".2f", None
    else:
        t, fmt, mid = t_net - ders_tablosu(df, None, dersler, "N").iloc[0], "+.2f", 0
    if grup is not None:
        fig = px.imshow(t.rename(columns=etk).round(2), text_auto=fmt, aspect="auto", color_continuous_scale="RdYlGn",
                        color_continuous_midpoint=mid, title=gosterim)
        fig.update_xaxes(side="top")
        _pc(fig, width="stretch", key="heat")
        fig = px.bar(t.rename(columns=etk).rename_axis("Grup").reset_index().melt(id_vars="Grup", var_name="Ders", value_name="Değer"),
                     x="Ders", y="Değer", color="Grup", barmode="group", title=gosterim)
        _pc(fig, width="stretch", key="gbar")
    else:
        fig = px.bar(t.T.rename(index=etk).rename_axis("Ders").reset_index(), x="Ders", y="Tüm kurum", text_auto=fmt, title=gosterim)
        _pc(fig, width="stretch", key="kbar")

    ozet = pd.DataFrame({
        "Soru sayısı": [round(df[f"{d} Soru"].mean(), 1) for d in dersler],
        "Ort. Doğru": [df[f"{d} D"].mean() for d in dersler],
        "Ort. Yanlış": [df[f"{d} Y"].mean() for d in dersler],
        "Ort. Boş": [df[f"{d} B"].mean() for d in dersler],
        "Ort. Net": [df[f"{d} N"].mean() for d in dersler],
        "Başarı %": [df[f"{d} %"].mean() for d in dersler],
    }, index=dersler).rename_axis("Ders").round(2)
    if grup is not None and len(t_yuzde) >= 2:
        ozet["En başarılı"] = t_yuzde.idxmax()
        ozet["En zayıf"] = t_yuzde.idxmin()
        ozet["Fark (puan %)"] = (t_yuzde.max() - t_yuzde.min()).round(1)
    st.subheader("Ders özeti")
    st.dataframe(ozet, width="stretch")

    st.subheader("Tek ders detayı")
    ders = st.selectbox("Ders", dersler, key="ders_sec", format_func=lambda d: d.replace(AYRAC, " · "))
    gd = goster(ders)
    if grup is not None:
        c1, c2 = st.columns(2)
        fig = px.box(df, x=grup, y=f"{ders} N", points="all", color=grup, title=f"{gd} · net dağılımı")
        fig.update_layout(showlegend=False, xaxis_title="")
        _pc(fig, kap=c1, key="dbox")
        dyb = df.groupby(grup)[[f"{ders} D", f"{ders} Y", f"{ders} B"]].mean()
        dyb.columns = ["Doğru", "Yanlış", "Boş"]
        fig = px.bar(dyb.reset_index().melt(id_vars=grup), x=grup, y="value", color="variable", barmode="stack",
                     title=f"{gd} · ortalama doğru / yanlış / boş", labels={"value": "Ort. soru", "variable": ""},
                     color_discrete_map={"Doğru": "#2e9e5b", "Yanlış": "#d64545", "Boş": "#b8b8b8"})
        _pc(fig, kap=c2, key="dyb")
    if df["Dosya"].nunique() > 1:
        tr = df.groupby(["Tarih", "Sınav"] + ([grup] if grup else []))[f"{ders} N"].mean().reset_index()
        fig = px.line(tr, x="Tarih", y=f"{ders} N", color=grup, markers=True, hover_data=["Sınav"],
                      title=f"{gd} · sınavlara göre ortalama net")
        _pc(fig, width="stretch", key="dtrend")
    return {"Ders Özeti": ozet, "Başarı % (grup×ders)": t_yuzde.round(2), "Net (grup×ders)": t_net.round(2)}


def gelisim_bolumu(df, olcut, dersler):
    ad = ETIKET.get(olcut, olcut)
    d = df[df[olcut].notna()].copy()
    if d["Dosya"].nunique() < 2:
        st.info("Gelişim analizi için en az iki sınav gerekir. Soldan 'Seçtiğim sınavlar' veya 'Tüm sınavlar' kapsamını seçin.")
        return {}
    d["Kişi"] = d["Öğrenci"].astype(str).str.strip() + " · " + d["Okul"].map(_kisa_okul)
    sirali = df[["Tarih", "Dosya"]].drop_duplicates().sort_values(["Tarih", "Dosya"])["Dosya"].tolist()
    d["SınavNo"] = d["Dosya"].map({x: i for i, x in enumerate(sirali)})
    sayim = d.groupby("Kişi")["Dosya"].nunique()
    ortak = sayim[sayim >= 2].index
    st.caption(f"Seçili {d['Dosya'].nunique()} sınavda {sayim.size} farklı öğrenci var; **{len(ortak)}** öğrenci en az iki sınava girmiş (eşleştirme: öğrenci adı + okul).")
    if len(ortak) == 0:
        st.info("Ortak öğrenci bulunamadı. Aynı öğrenciler seçili sınavların hepsine girmemiş ya da adlar farklı yazılmış olabilir.")
        return {}
    d = d[d["Kişi"].isin(ortak)].sort_values(["Tarih", "Dosya"])
    g = d.groupby("Kişi")
    ozet = pd.DataFrame({"Okul": g["Okul"].last(), "Şube": g["ŞubeAd"].last(), "Sınav sayısı": g.size(),
                         "İlk sınav": g[olcut].first(), "Son sınav": g[olcut].last(), "Ortalama": g[olcut].mean()})
    ozet["Değişim"] = ozet["Son sınav"] - ozet["İlk sınav"]
    egim = {k: (float(np.polyfit(v["SınavNo"], v[olcut], 1)[0]) if v["SınavNo"].nunique() >= 2 else np.nan) for k, v in g}
    ozet["Eğim (sınav başına)"] = pd.Series(egim)
    olcu = st.radio("Gelişim ölçüsü", ["İlk–son değişim", "Trend eğimi (sınav başına)"], horizontal=True, key="gel_olcu")
    kol = "Değişim" if olcu.startswith("İlk") else "Eğim (sınav başına)"
    ozet = ozet.round(2).sort_values(kol, ascending=False)
    if kol == "Değişim":
        st.caption(f"Değişim = her öğrencinin seçili sınavlardaki **son** {_kucuk(ad)} − **ilk** {_kucuk(ad)}. Aradaki sınavları dikkate almaz.")
    else:
        st.caption("Eğim = sınav sırasına göre doğrusal regresyon eğimi: öğrencinin sınav başına ortalama kazancı/kaybı. "
                   "Tüm sınavları dikkate alır; 3 ve üzeri sınavda güvenilirdir (2 sınavda ilk–son farkına eşittir).")

    c = st.columns(4)
    c[0].metric(f"Ortalama {_kucuk(kol)}", f"{ozet[kol].mean():+.2f}")
    c[1].metric("Yükselen", int((ozet[kol] > 0).sum()))
    c[2].metric("Düşen", int((ozet[kol] < 0).sum()))
    c[3].metric("Değişmeyen", int((ozet[kol] == 0).sum()))

    gr = ozet.dropna(subset=[kol])
    en = pd.concat([gr.head(10), gr.tail(10)]).loc[lambda x: ~x.index.duplicated()].reset_index()
    fig = px.bar(en, x=kol, y="Kişi", orientation="h", color=kol, color_continuous_scale="RdYlGn",
                 color_continuous_midpoint=0, title=f"En çok yükselen ve düşen öğrenciler · {_kucuk(olcu)} (ilk 10 / son 10)")
    fig.update_layout(yaxis={"categoryorder": "total ascending", "title": ""}, coloraxis_showscale=False)
    _pc(fig, width="stretch", key="gel_bar")

    c1, c2 = st.columns(2)
    for kolon_ui, bas, k in ((c1, "Okul", "Okul"), (c2, "Şube", "Şube")):
        gt = ozet.groupby(k)[kol].agg(Öğrenci="count", Ort="mean").round(2).sort_values("Ort", ascending=False)
        kolon_ui.subheader(f"{bas} bazında ortalama")
        kolon_ui.dataframe(gt.rename(columns={"Ort": f"Ort. {kol}"}), width="stretch")

    st.subheader("⚠️ Uyarı tablosu: sürekli yükselen / düşen öğrenciler")
    n_sinav = d["Dosya"].nunique()
    u1, u2 = st.columns(2)
    k_son = u1.number_input("Ardışık sınav sayısı", 2, max(2, n_sinav), min(3, n_sinav), key="uyari_k",
                            help="Öğrencinin son k sınavında her sınav bir öncekinden yüksek (veya düşük) olmalı.")
    esik = u2.number_input(f"En az toplam değişim ({_kucuk(ad)})", 0.0, 1000.0, 0.0, key="uyari_esik",
                           help="Son k sınav boyunca ilk ve son sınav arasındaki mutlak fark bu değerden küçükse listelenmez.")
    yuk, dus = [], []
    for kisi_, v in d.groupby("Kişi"):
        y = v.sort_values(["Tarih", "Dosya"])[olcut].tolist()
        if len(y) < k_son:
            continue
        son = y[-k_son:]
        fark = np.diff(son)
        top = son[-1] - son[0]
        if abs(top) < esik:
            continue
        satir = {"Öğrenci": kisi_, "Okul": v["Okul"].iloc[-1], "Şube": v["ŞubeAd"].iloc[-1],
                 f"Son {k_son} sınav": " → ".join(f"{x:.1f}" for x in son), "Toplam değişim": round(top, 2)}
        if (fark > 0).all():
            yuk.append(satir)
        elif (fark < 0).all():
            dus.append(satir)
    t1, t2 = st.columns(2)
    t1.markdown(f"**🔻 Sürekli düşenler ({len(dus)})**")
    if dus:
        t1.dataframe(pd.DataFrame(dus).sort_values("Toplam değişim"), hide_index=True, width="stretch")
    else:
        t1.caption("Bu ölçütlere uyan öğrenci yok.")
    t2.markdown(f"**🔺 Sürekli yükselenler ({len(yuk)})**")
    if yuk:
        t2.dataframe(pd.DataFrame(yuk).sort_values("Toplam değişim", ascending=False), hide_index=True, width="stretch")
    else:
        t2.caption("Bu ölçütlere uyan öğrenci yok.")
    st.subheader("Tüm öğrenciler")
    st.dataframe(ozet, width="stretch")

    st.subheader("Tek öğrenci detayı")
    kisi = st.selectbox("Öğrenci", sorted(ortak), key="gel_kisi")
    ko = d[d["Kişi"] == kisi].sort_values(["Tarih", "Dosya"])
    genel = d.groupby(["Tarih", "Sınav"])[olcut].mean().reset_index()
    fig = px.line(ko, x="Tarih", y=olcut, markers=True, text=olcut, hover_data=["Sınav"], title=f"{kisi} · {ad}")
    fig.update_traces(name=kisi, showlegend=True, textposition="top center")
    fig.add_scatter(x=genel["Tarih"], y=genel[olcut], mode="lines+markers", name="Ortak öğrenciler ort.", line={"dash": "dot"})
    _pc(fig, width="stretch", key="gel_kisi_grafik")
    kolonlar = ["Sınav", olcut] if olcut == "Toplam N" else ["Sınav", olcut, "Toplam N"]
    tab = ko[kolonlar].rename(columns={olcut: ad, "Toplam N": "Toplam net"}).set_index("Sınav")
    tab["Önceki sınava göre"] = tab[ad].diff()
    st.dataframe(tab.round(2), width="stretch")
    dn = [x for x in dersler if ko[f"{x} N"].notna().any()]
    if dn:
        ders_tab = ko.set_index("Sınav")[[f"{x} %" for x in dn]]
        ders_tab.columns = [goster(x) for x in dn]
        _pc(px.line(ders_tab.reset_index().melt(id_vars="Sınav", var_name="Ders", value_name="Başarı %"),
                                x="Sınav", y="Başarı %", color="Ders", markers=True, title="Ders bazında başarı %"),
                        width="stretch", key="gel_ders")
    cikti = {"Öğrenci Gelişimi": ozet}
    if dus:
        cikti["Uyarı - Düşenler"] = pd.DataFrame(dus).set_index("Öğrenci")
    if yuk:
        cikti["Uyarı - Yükselenler"] = pd.DataFrame(yuk).set_index("Öğrenci")
    return cikti


def karne_bolumu(sec, olcut, dersler, tur):
    try:
        import karne
    except Exception as e:
        st.error(f"PDF karne için `reportlab` ve `matplotlib` paketleri gerekir ({e}). Komut: `pip install reportlab matplotlib`")
        return
    kisiler = (sec.sort_values(["Tarih", "Dosya"])[["Kişi", "Okul", "ŞubeAd", "Sınav Alanı"]].drop_duplicates("Kişi", keep="last")
               .sort_values(["Okul", "ŞubeAd", "Kişi"]))
    st.caption("Karne, soldaki seçimlere (tür, seviye, sınav kapsamı) göre hazırlanır: sınavlara göre gelişim, okul/kurum ortalamasıyla karşılaştırma, "
               "son sınavda ders bazında başarı ve otomatik yorumlar. AYT'de seçili puan türü öğrencide yoksa kendi puan türü (EA/SÖZ…) kullanılır.")

    with st.container(border=True):
        st.markdown("**Karşılaştırmalar** (kapatılırsa ilgili çizgi, sütun, kutu ve yorumlar karneden tamamen çıkar)")
        ck1, ck2 = st.columns(2)
        okul_k = ck1.checkbox("Okul ortalamasıyla karşılaştırma", value=True, key="karne_okul_k")
        kurum_k = ck2.checkbox("Kurum ortalamasıyla karşılaştırma", value=True, key="karne_kurum_k")
        st.caption("Öğrencilerin okul/kurum ortalamasıyla kıyaslanması, kurumunuzun uygulaması veya ilgili mevzuat açısından uygun olmayabilir; "
                   "emin değilseniz iki seçeneği de kapatın. Kapalıyken karnede yalnızca öğrencinin kendi sonuçları ve gelişimi yer alır.")
        veli_k = st.checkbox("Veli için sade özet ekle (\"Bu sınavda öne çıkanlar\")", value=True, key="karne_veli_k",
                             help="Yalnızca öğrencinin kendi sonuçlarından üretilir; okul/kurum karşılaştırması içermez. Açıkken karnenin altındaki teknik yorum kutusu yerine gösterilir.")
        detay_k = st.checkbox("Ders bazlı detay tablosu ekle", value=True, key="karne_detay_k",
                              help="Son sınav için her dersin soru, doğru, yanlış, boş, net ve başarı %'si; önceki sınava göre değişim. "
                                   "KTS-11 MF/TM gibi farklı ders ve soru dağılımlı sınavlar kendi derslerine göre gösterilir.")
        secenek = (okul_k, kurum_k, veli_k, detay_k)

    st.subheader("Tek öğrenci")
    kisi = st.selectbox("Öğrenci", kisiler["Kişi"].tolist(), key="karne_kisi")
    if st.button("PDF karne oluştur", key="karne_tek_btn"):
        with st.spinner("Karne hazırlanıyor…"):
            st.session_state["karne_tek"] = (kisi, secenek, karne.karne_pdf(sec, [kisi], olcut, ETIKET, dersler, tur,
                                                                          okul_karsilastirma=okul_k, kurum_karsilastirma=kurum_k, veli_ozeti=veli_k, ders_detayi=detay_k))
    k = st.session_state.get("karne_tek")
    if k and k[0] == kisi and k[1] == secenek:
        st.download_button(f"⬇️ {kisi} karnesini indir", k[2], file_name=re.sub(r"[^\w\-]+", "_", kisi) + "_karne.pdf",
                           mime="application/pdf", key="karne_tek_dl")

    st.subheader("Toplu karne (her öğrenci için bir sayfa)")
    c1, c2, c3 = st.columns(3)
    okul = c1.selectbox("Okul", ["Tümü"] + sorted(kisiler["Okul"].unique()), key="karne_okul")
    h = kisiler if okul == "Tümü" else kisiler[kisiler["Okul"] == okul]
    sube = c2.selectbox("Şube", ["Tümü"] + sorted(h["ŞubeAd"].unique()), key="karne_sube")
    h = h if sube == "Tümü" else h[h["ŞubeAd"] == sube]
    alan = c3.selectbox("Sınav alanı", ["Tümü"] + sorted(h["Sınav Alanı"].unique()), key="karne_alan")
    h = h if alan == "Tümü" else h[h["Sınav Alanı"] == alan]
    st.caption(f"{len(h)} öğrenci · tahmini süre ≈ {max(1, round(len(h) * 0.5))} sn")
    if st.button("Toplu PDF oluştur", key="karne_toplu_btn", disabled=h.empty):
        bar = st.progress(0.0, text="Karneler hazırlanıyor…")
        veri = karne.karne_pdf(sec, h["Kişi"].tolist(), olcut, ETIKET, dersler, tur,
                               ilerleme=lambda i, n: bar.progress(i / n if n else 1.0, text=f"{i}/{n} karne"),
                               okul_karsilastirma=okul_k, kurum_karsilastirma=kurum_k, veli_ozeti=veli_k, ders_detayi=detay_k)
        bar.empty()
        st.session_state["karne_toplu"] = (okul, sube, alan, len(h), veri, secenek)
    t = st.session_state.get("karne_toplu")
    if t and t[0] == okul and t[1] == sube and t[2] == alan and t[5] == secenek:
        st.download_button(f"⬇️ {t[3]} öğrencilik karne PDF'ini indir", t[4], file_name="karneler.pdf",
                           mime="application/pdf", key="karne_toplu_dl")


def yonetici_bolumu(sec, olcut, dersler, tur, sube_mod, min_n):
    try:
        import rapor
    except Exception as e:
        st.error(f"Yönetici raporu için `reportlab` ve `matplotlib` gerekir ({e}). Komut: `pip install reportlab matplotlib`")
        return
    bilgi = {"tur": tur, "seviye": ", ".join(str(int(x)) for x in sorted(sec["Seviye"].dropna().unique())) or "—",
             "sinavlar": list(dict.fromkeys(sec.sort_values(["Tarih", "Dosya"])["Sınav"]))}

    def hazir():
        return rapor.hazirla(sec, olcut, ETIKET, dersler, _kisa_okul, sube_mod, min_n)

    st.caption("Soldaki seçimlere (tür, seviye, alan, sınav kapsamı, okul, ölçüt) göre hazırlanır. Düğmeye basınca rapor üretilir ve iner.")
    c1, c2 = st.columns(2)
    c1.download_button("⬇️ PDF yönetici raporu", data=lambda: rapor.pdf_rapor(hazir(), bilgi), file_name="yonetici_raporu.pdf",
                       mime="application/pdf", on_click="ignore", key="yon_pdf", width="stretch",
                       help="Özet, okullar, şubeler, dersler ve (2+ sınavda) öğrenci gelişimi sayfaları")
    c2.download_button("⬇️ Excel yönetici raporu", data=lambda: rapor.excel_rapor(hazir(), bilgi), file_name="yonetici_raporu.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore", key="yon_xlsx", width="stretch",
                       help="Özet + tüm tablolar (okul, şube, ders×okul, ders×şube, gelişim, uyarılar), grafikler ve renk skalaları")
    st.subheader("Rapor özeti (öne çıkanlar)")
    for satir in hazir()["ozetler"]:
        st.write("• " + satir)


def kaydet_bolumu(tum, dersler, tur0, sev0):
    try:
        import cikti
    except Exception as e:
        st.error(f"Klasöre kaydetme için `reportlab` ve `matplotlib` gerekir ({e}). Komut: `pip install reportlab matplotlib`")
        return
    st.caption("Seçtiğiniz tür, seviye ve şubeler için yönetici raporu ve karneleri **klasöre dosya olarak** kaydeder. "
               "Aynı işi komut satırından da yapabilirsiniz: `python otomatik_kaydet.py --hepsi` (veya `kaydet_hepsi.bat`).")
    turler = sorted(tum["Tür"].unique(), key=lambda t: (TUR_SIRASI.index(t) if t in TUR_SIRASI else 99, t))
    c1, c2 = st.columns(2)
    tur_sec = c1.multiselect("Sınav türü", turler, default=[tur0])
    d = tum[tum["Tür"].isin(tur_sec)]
    sev_opts = sorted(int(x) for x in d["Seviye"].dropna().unique())
    sev_sec = c2.multiselect("Seviye (boşsa tümü)", sev_opts, default=[x for x in sev0 if x in sev_opts])
    d = d[d["Seviye"].isin(sev_sec)] if sev_sec else d
    c3, c4 = st.columns(2)
    alan_opts = sorted(d["Sınav Alanı"].unique())
    alan_sec = c3.multiselect("Sınav alanı (boşsa tümü)", alan_opts) if len(alan_opts) > 1 else []
    d2 = d[d["Sınav Alanı"].isin(alan_sec)] if alan_sec else d
    sube_sec = c4.multiselect("Şube (boşsa tümü)", cikti.etiketler(d2), help="Seçilirse yönetici raporu yalnızca bu şubelerin öğrencileriyle, "
                              "karneler yalnızca bu şubeler için üretilir. Okul/kurum ortalamaları yine tüm öğrencilerden hesaplanır.")
    c5, c6 = st.columns(2)
    kapsam = c5.radio("Sınav kapsamı", ["Tüm sınavlar", "Son sınav", "Son 3 sınav"], horizontal=True)
    olcut = c6.selectbox("Ölçüt", ["Otomatik", "Puan", "SAY", "EA", "SÖZ", "TYT Puanı", "Toplam N"],
                         help="Otomatik: türe göre uygun puan (TYT/KTS: Puan, AYT: SAY).")
    st.markdown("**Neler kaydedilsin?**")
    k1, k2, k3, k4 = st.columns(4)
    r_pdf = k1.checkbox("Yönetici raporu (PDF)", value=True, key="ks_rpdf")
    r_xlsx = k2.checkbox("Yönetici raporu (Excel)", value=True, key="ks_rxlsx")
    s_karne = k3.checkbox("Şube başına karne PDF'i", value=True, key="ks_skarne", help="Her şube için tek, çok sayfalı PDF (öğrenci başına bir sayfa).")
    b_karne = k4.checkbox("Öğrenci başına ayrı PDF", value=False, key="ks_bkarne", help="Her öğrenci için ayrı dosya. Çok sayıda dosya üretir.")
    ayar = {"okul_karsilastirma": st.session_state.get("karne_okul_k", True), "kurum_karsilastirma": st.session_state.get("karne_kurum_k", True),
            "veli_ozeti": st.session_state.get("karne_veli_k", True), "ders_detayi": st.session_state.get("karne_detay_k", True)}
    ac = lambda v: "açık" if v else "kapalı"  # noqa: E731
    st.caption(f"Karne ayarları (🧾 PDF karne sekmesindeki seçimler kullanılır): okul ortalaması {ac(ayar['okul_karsilastirma'])}, "
               f"kurum ortalaması {ac(ayar['kurum_karsilastirma'])}, veli özeti {ac(ayar['veli_ozeti'])}, ders detayı {ac(ayar['ders_detayi'])}.")
    klasor = st.text_input("Kayıt klasörü", value="ciktilar", help="Göreli yol uygulama klasörüne göre değerlendirilir.")
    kok = Path(klasor) if Path(klasor).is_absolute() else Path(__file__).parent / klasor

    kap = {"Tüm sınavlar": "tum", "Son sınav": "son", "Son 3 sınav": "son3"}[kapsam]
    plan = []
    for t in tur_sec:
        plan += cikti.planla(tum, dersler, t, seviyeler=sev_sec or None, subeler=sube_sec or None, alanlar=alan_sec or None, kapsam=kap,
                             rapor_pdf=r_pdf, rapor_excel=r_xlsx, sube_karne=s_karne, bireysel_karne=b_karne,
                             olcut=None if olcut == "Otomatik" else olcut, karne_ayar=ayar)
    st.info(f"**{len(plan)} dosya** üretilecek → `{kok}`" if plan else "Seçime uyan kayıt yok.")
    if st.button("📁 Klasöre kaydet", disabled=not plan, key="ks_btn", type="primary"):
        bar = st.progress(0.0, text="Başlıyor…")
        yazilan, hatalar = cikti.calistir(plan, kok, ilerleme=lambda i, n, m: bar.progress(i / n if n else 1.0, text=f"{i}/{n} · {m}"))
        bar.empty()
        st.session_state["ks_sonuc"] = (str(kok), [(str(y.relative_to(kok)), b) for y, b in yazilan], hatalar)
    sonuc = st.session_state.get("ks_sonuc")
    if sonuc:
        yol, dosyalar, hatalar = sonuc
        st.success(f"{len(dosyalar)} dosya kaydedildi → {yol}")
        for h in hatalar:
            st.error(h)
        if st.button("📂 Klasörü aç", key="ks_ac"):
            try:
                if sys.platform.startswith("win"):
                    os.startfile(yol)  # noqa: S606
                else:
                    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", yol])
            except Exception as e:
                st.warning(f"Klasör açılamadı ({e}). Yol: {yol}")
        st.dataframe(pd.DataFrame({"Dosya": [x for x, _ in dosyalar], "Boyut (KB)": [round(b / 1024, 1) for _, b in dosyalar]}),
                     hide_index=True, width="stretch")


# ------------------------------------------------------------------------ UI
st.markdown(CSS, unsafe_allow_html=True)
KLASOR.mkdir(exist_ok=True)

with st.sidebar:
    st.markdown("### 📊 Sınav Analiz")
    with st.expander("📁 Sınav dosyaları"):
        yuklenen = st.file_uploader("xlsx dosyaları", type="xlsx", accept_multiple_files=True)
        if st.button("Klasöre kaydet", disabled=not yuklenen):
            for f in yuklenen:
                (KLASOR / Path(f.name).name).write_bytes(f.getbuffer())
            st.cache_data.clear()
            st.success(f"{len(yuklenen)} dosya kaydedildi.")
        st.caption(f"Klasör: `{KLASOR}`")
        if st.button("🔄 Klasörü yeniden tara"):
            st.cache_data.clear()

imza = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(KLASOR.glob("*.xlsx")))
tum, tum_dersler, notlar = yukle(str(KLASOR), imza)
if tum.empty:
    st.title("📊 Sınav Analiz Paneli")
    st.warning(f"`{KLASOR}` klasöründe okunabilir sınav dosyası yok. .xlsx dosyalarını oraya atın "
               "ya da soldaki menüden yükleyin.")
    for n in notlar:
        st.error(n)
    if ORNEK.exists() and any(ORNEK.glob("*.xlsx")):
        st.info("Önce uygulamayı denemek isterseniz uydurma verilerden oluşan örnek sınavları yükleyebilirsiniz.")
        if st.button("🧪 Örnek verilerle dene", type="primary"):
            for f in ORNEK.glob("*.xlsx"):
                (KLASOR / f.name).write_bytes(f.read_bytes())
            st.cache_data.clear()
            st.rerun()
    st.stop()

with st.sidebar:
    with st.container(border=True):
        st.markdown("**Kapsam**")
        turler = sorted(tum["Tür"].unique(), key=lambda t: (TUR_SIRASI.index(t) if t in TUR_SIRASI else 99, t))
        tur = st.selectbox("Sınav türü", turler, help="Farklı türlerin puanları birbiriyle karşılaştırılmaz.")
        d1 = tum[tum["Tür"] == tur]
        seviyeler = sorted(int(x) for x in d1["Seviye"].dropna().unique())
        sev_sec = st.multiselect("Seviye", seviyeler, default=seviyeler, format_func=lambda x: f"{x}. sınıf")
        d1 = d1[d1["Seviye"].isin(sev_sec)]
        alanlar = sorted(d1["Sınav Alanı"].unique())
        alan_sec = alanlar
        if len(alanlar) > 1:
            alan_sec = st.multiselect("Sınav alanı", alanlar, default=alanlar, help="Sınav adından/başlığından okunur (MF, TM, SAY, EA…). 'Genel' = alan belirtilmemiş.")
            d1 = d1[d1["Sınav Alanı"].isin(alan_sec)]
        if d1.empty:
            st.warning("Bu tür ve seviye için kayıt yok.")
            st.stop()
        sinavlar = (d1[["Dosya", "Sınav", "Tarih"]].drop_duplicates().sort_values(["Tarih", "Dosya"], ascending=[False, True]))
        etiketler = list(dict.fromkeys(sinavlar["Sınav"]))
        kapsam = st.radio("Sınav kapsamı", ["Tek sınav", "Seçtiğim sınavlar", "Tüm sınavlar"])
        if kapsam == "Tek sınav":
            secili = [st.selectbox("Sınav", etiketler)]
        elif kapsam == "Seçtiğim sınavlar":
            secili = st.multiselect("Sınavlar", etiketler, default=etiketler[:2])
        else:
            secili = etiketler
            st.caption(f"{len(secili)} sınav dahil.")
        okullar = sorted(d1["Okul"].unique())
    adaylar = [c for c in ["Puan", "SAY", "EA", "SÖZ", "TYT Puanı"] if c in d1 and d1[c].notna().any()] + ["Toplam N"]
    olcut = st.selectbox("Karşılaştırma ölçütü", adaylar, format_func=lambda c: ETIKET.get(c, c))
    ayrintili_var = any(c.endswith(" N") and AYRAC in c and d1[c].notna().any() for c in d1.columns)
    ders_duzeyi = "Ders (ayrıntılı)"
    if ayrintili_var:
        ders_duzeyi = st.radio("Ders düzeyi", ["Ders (ayrıntılı)", "Bölüm"], horizontal=True,
                               help="Ayrıntılı dosyalarda bölümler alt derslere ayrılır (Sosyal Bilimler → Tarih, Coğrafya, Felsefe, Din Kültürü). "
                                    "'Bölüm' seçeneği eski ve yeni dosyaları ortak bölüm adlarıyla karşılaştırır.")
    with st.expander("⚙️ Gelişmiş ayarlar"):
        okul_sec = st.multiselect("Okullar", okullar, default=okullar)
        sube_mod = st.radio("Şube karşılaştırması", ["Okul + şube", "Yalnızca şube kodu (okullar birleşik)"])
        min_n = st.number_input("Gruptaki en az katılım", 1, 50, 1)

sec = d1[d1["Sınav"].isin(secili) & d1["Okul"].isin(okul_sec)].copy()
if sec.empty:
    st.warning("Seçimle eşleşen kayıt yok.")
    st.stop()
sec["Kişi"] = sec["Öğrenci"].astype(str).str.strip() + " · " + sec["Okul"].map(_kisa_okul)
dersler_tum = [d for d in tum_dersler if f"{d} N" in sec and sec[f"{d} N"].notna().any()]
dersler = duzey(dersler_tum, ders_duzeyi.startswith("Ders"))   # analiz sekmelerinde gösterilen düzey
olcut_ad = ETIKET.get(olcut, olcut)

kar = sec[sec["Okul"] != BELIRSIZ].copy()
kar["Etiket"] = (kar["Okul"].map(_kisa_okul) + " · " + kar["ŞubeAd"]) if sube_mod == "Okul + şube" else kar["ŞubeAd"]
kar = kar[kar["ŞubeKod"] != BELIRSIZ]

# ---- başlık, kapsam rozetleri ve notlar
n_belirsiz = int((sec["Okul"] == BELIRSIZ).sum())
sev_listesi = sorted(sec["Seviye"].dropna().astype(int).unique())
rozetler = [f":blue-badge[{tur}]"] + [f":gray-badge[{x}. sınıf]" for x in sev_listesi]
if len(alanlar) > 1 and set(alan_sec) != set(alanlar):
    rozetler += [f":violet-badge[{a}]" for a in alan_sec]
rozetler.append(f":gray-badge[{len(secili)} sınav]")
if len(okul_sec) != len(okullar):
    rozetler.append(f":orange-badge[{len(okul_sec)}/{len(okullar)} okul]")
rozetler.append(f":green-badge[{olcut_ad}]")
not_sayisi = len(notlar) + int(n_belirsiz > 0) + int(tur == "AYT")
h1, h2 = st.columns([7, 1], vertical_alignment="center")
h1.markdown("## Sınav Analiz Paneli")
with h2.popover(f"ℹ️ Notlar ({not_sayisi})" if not_sayisi else "ℹ️ Notlar", width="stretch"):
    if n_belirsiz:
        st.write(f"• Okul/şube bilgisi olmayan **{n_belirsiz}** kayıt okul ve şube analizlerine dahil edilmedi.")
    if tur == "AYT":
        st.write("• AYT'de puan türü alana göre değişir (SAY/EA/SÖZ); yalnızca ilgili puanı olan öğrenciler ortalamaya girer. "
                 "Hiç işaretlenmeyen bölümler 'girmedi' sayılır ve ders ortalamalarına katılmaz.")
    for n in notlar:
        st.write("• " + n)
    if not not_sayisi:
        st.write("Not yok.")
st.markdown(" ".join(rozetler))
if sec["Seviye"].nunique() > 1:
    st.warning("Birden fazla seviye seçili: farklı seviyelerin puanları aynı havuzda birleştiriliyor. Seviye bazında bakmak için soldan tek seviye seçin.", icon="⚠️")

k = st.columns(5)
k[0].metric("Sınav", len(secili), border=True)
k[1].metric("Öğrenci kaydı", len(sec), border=True)
k[2].metric(f"Ortalama {_kucuk(olcut_ad)}", _f(sec[olcut].mean()), border=True)
k[3].metric(f"Medyan {_kucuk(olcut_ad)}", _f(sec[olcut].median()), border=True)
k[4].metric(f"En yüksek {_kucuk(olcut_ad)}", _f(sec[olcut].max()), border=True)

# ---- ana bölümler
BOLUMLER = ["📊 Analiz", "🎓 Öğrenci", "📑 Raporlar", "🗂️ Veri"]
bolum = st.segmented_control("Bölüm", BOLUMLER, default=BOLUMLER[0], key="bolum", label_visibility="collapsed", width="stretch") or BOLUMLER[0]

if bolum == BOLUMLER[0]:
    t_ozet, t_okul, t_sube, t_ders = st.tabs(["Genel özet", "🏫 Okullar arası", "👥 Şubeler arası", "📚 Ders bazında"])
    with t_ozet:
        ex = sec.groupby(["Tarih", "Sınav"]).agg(Katılım=("Toplam N", "count"), **{f"Ort. {olcut_ad}": (olcut, "mean"),
             "Ort. Toplam Net": ("Toplam N", "mean"), "En Yüksek": (olcut, "max")}).round(2).reset_index().sort_values("Tarih")
        st.dataframe(ex.drop(columns="Tarih"), width="stretch", hide_index=True)
        if len(ex) > 1:
            _pc(px.line(ex, x="Tarih", y=f"Ort. {olcut_ad}", markers=True, hover_data=["Sınav"], title=f"Sınavlara göre ortalama {_kucuk(olcut_ad)}"),
                key="ozet_trend")
        _pc(px.histogram(sec, x=olcut, nbins=20, color="Okul", title=f"{olcut_ad} dağılımı"), key="hist")
    with t_okul:
        karsilastirma(en_az_katilim(kar, "Okul", min_n), "Okul", olcut, "okul")
    with t_sube:
        karsilastirma(en_az_katilim(kar, "Etiket", min_n), "Etiket", olcut, "sube")
    with t_ders:
        mod = st.radio("Karşılaştırma düzeyi", ["Okul", "Şube", "Tüm kurum"], horizontal=True)
        kaynak = sec if mod == "Tüm kurum" else kar
        if mod == "Şube":
            kaynak = en_az_katilim(kar, "Etiket", min_n)
        elif mod == "Okul":
            kaynak = en_az_katilim(kar, "Okul", min_n)
        ders_bolumu(kaynak, dersler, mod)

elif bolum == BOLUMLER[1]:
    t_gel, t_karne = st.tabs(["📈 Öğrenci gelişimi", "🧾 PDF karne"])
    with t_gel:
        gelisim_bolumu(sec, olcut, dersler)
    with t_karne:
        karne_bolumu(sec, olcut, dersler_tum, tur)

elif bolum == BOLUMLER[2]:
    t_yon, t_kayit = st.tabs(["📑 Yönetici raporu", "📁 Klasöre kaydet"])
    with t_yon:
        yonetici_bolumu(sec, olcut, dersler_tum, tur, sube_mod, min_n)
    with t_kayit:
        kaydet_bolumu(tum, tum_dersler, tur, sev_sec)

else:
    gosterilecek = [c for c in sec.columns if not c.endswith(" Soru") and c not in ("Dosya", "ŞubeKod", "Alan", "ŞubeAd")]
    st.dataframe(sec[gosterilecek], width="stretch", hide_index=True)
