# 📊 Sınav Analiz Paneli

Deneme sınavı sonuç Excel'lerini **okullar, şubeler ve dersler arasında karşılaştıran**, öğrencilerin sınavlar arası gelişimini izleyen ve **PDF karne / yönetici raporu** üreten, kendi bilgisayarınızda çalışan bir [Streamlit](https://streamlit.io) uygulamasıdır. Sınav dosyalarını bir klasöre atmanız yeterli; tek sınav, birkaç sınav ya da tüm sınavlar için analiz yapılabilir.

> **Gizlilik:** Uygulama tamamen yerelde çalışır; hiçbir veri internete gönderilmez. Depodaki örnek veriler **uydurmadır**. Gerçek sınav dosyalarınız ve üretilen çıktılar `.gitignore` ile depodan hariç tutulur.

![Genel özet](docs/ozet.png)

## Özellikler

- **Okullar arası / şubeler arası karşılaştırma:** ortalama, medyan, standart sapma, en düşük/yüksek, dağılım grafikleri, sınavlara göre trend.
- **Ders bazında analiz:** okul/şube × ders ısı haritası, başarı % (net ÷ soru sayısı), doğru/yanlış/boş dağılımı. Ayrıntılı dosyalarda **bölüm** (Sosyal Bilimler) ve **ders** (Tarih, Coğrafya, Felsefe, Din Kültürü…) düzeyleri arasında geçiş yapılır.
- **Filtreler:** sınav türü (TYT, AYT, KTS), seviye (9–12), sınav alanı (MF, TM…), sınav kapsamı (tek / seçili / tümü), okul.
- **Öğrenci gelişimi:** ilk–son değişim ve trend eğimi (regresyon), en çok yükselen/düşen öğrenciler, "sürekli düşen/yükselen" uyarı tablosu.
- **PDF karne:** tek sayfa, veli için sade özet, ders bazlı tablo (ayrıntılı dosyalarda bölüm/alt ders hiyerarşisi ve renk ölçeğiyle); okul/kurum karşılaştırmaları **isteğe bağlı kapatılabilir**. Tek öğrenci veya şube bazında toplu PDF.
- **Yönetici raporu:** çok sayfalı PDF ve grafikli, biçimli Excel.
- **Klasöre otomatik kaydetme:** seviye/şube bazında arayüzden veya komut satırından (`otomatik_kaydet.py`).
- AYT'de puan türleri (SAY/EA/SÖZ), girilmeyen bölümler ve KTS-11 MF/TM gibi farklı ders dağılımları desteklenir.

| Okullar arası | Ders bazında |
|---|---|
| ![Okullar](docs/okullar.png) | ![Ders](docs/ders.png) |

| Öğrenci gelişimi | PDF karne | Yönetici raporu |
|---|---|---|
| ![Gelişim](docs/gelisim.png) | ![Karne](docs/karne.png) | ![Rapor](docs/yonetici_raporu.png) |

## Hızlı başlangıç

Python 3.10 veya üzeri gerekir.

```bash
git clone <[bu-deponun-adresi](https://focalan.github.io/sinav-analiz-paneli/)>
cd sinav-analiz-paneli
```

- **Windows:** `baslat.bat` dosyasına çift tıklayın.
- **macOS / Linux:** `./baslat.sh`
- **Elle:**
  ```bash
  pip install -r requirements.txt
  python -m streamlit run app.py
  ```

Tarayıcıda panel açılır. Sınav dosyası yoksa **"🧪 Örnek verilerle dene"** düğmesiyle uydurma örnek sınavları yükleyebilirsiniz (`ornek_veri/`).

## Kendi verinizle kullanım

1. Sınav Excel dosyalarını (`.xlsx`) `sinavlar/` klasörüne kopyalayın (veya panelde *Sınav dosyaları → Excel yükle*).
2. Panelde **🔄 Klasörü yeniden tara**'ya basın.

Başka bir klasör kullanmak için `SINAV_KLASORU` ortam değişkenini ayarlayın.

### Beklenen Excel biçimi

Uygulama, bir sınav-yönetim sisteminden dışa aktarılan `.xlsx` dosyalarını okur; örnekler için `ornek_veri/` klasörüne bakın. İki başlık biçimi desteklenir ve **aynı klasörde karışık kullanılabilir**:

| Satır | İçerik |
|---|---|
| 1 | Sınav adı, ör. `12. Sınıf TYT Deneme-1` |
| 2 | `Kurum · TÜR (…) · gg.aa.yyyy`, ör. `Örnek Koleji · TYT (120 Soru) · 15.10.2026` — tür ve tarih buradan okunur |
| … | Açıklama satırları ve (yeni biçimde) başlığın üstündeki `Ortalama · görünen N öğrenci` satırı yok sayılır |
| başlık | `Öğrenci` ve `Okul` sütunlarını içeren satır otomatik bulunur |
| sonrası | Öğrenci satırları; sonda isteğe bağlı `Ortalama · …` özet satırı (otomatik atlanır) |

**Bölüm düzeyi (eski biçim):** tek satırlı başlık — her ders için `Türkçe D`, `Türkçe Y`, `Türkçe B`, `Türkçe N` (doğru, yanlış, boş, net) gibi sütunlar.

**Ayrıntılı (yeni biçim):** üç satırlı başlık — bölüm / alt ders / `D Y B N`. Örneğin *Sosyal Bilimler* bölümü *Tarih, Coğrafya, Felsefe, Din Kültürü* ve *Bölüm toplamı* sütun gruplarına ayrılır. Uygulama bunları `Sosyal Bilimler › Tarih` gibi adlandırır; *Bölüm toplamı* ise bölüm adıyla (`Sosyal Bilimler`) saklanır, böylece eski ve yeni dosyalar bölüm düzeyinde birlikte karşılaştırılabilir.

Ortak sütunlar: `Sıra`, `Öğrenci`, `Okul`, `Şube`, `Toplam D/Y/B/N`, `Puan` (TYT/KTS) ya da `TYT`, `SAY`, `EA`, `SÖZ` (AYT) ve sıra sütunları. Şube etiketleri `12. Sınıf-A` ve `12-C SAY` biçimlerinde olabilir.

## Komut satırı

```bash
python otomatik_kaydet.py --hepsi                       # tüm tür ve seviyeler
python otomatik_kaydet.py --tur AYT --seviye 12
python otomatik_kaydet.py --tur KTS --seviye 11 --alan MF --kapsam son
python otomatik_kaydet.py --tur TYT --seviye 12 --sube "12-A,12-B" --bireysel
```

Çıktılar `ciktilar/<TÜR>/<seviye>_sinif/` altına yazılır (yönetici raporu PDF/Excel, şube başına karne PDF'i, isteğe bağlı öğrenci başına PDF). Karnelerde okul/kurum ortalaması komut satırında varsayılan olarak **kapalıdır**; `--karne-okul-ort` ve `--karne-kurum-ort` ile açılır. Windows'ta `kaydet_hepsi.bat` ve Görev Zamanlayıcı ile otomatikleştirilebilir.

## Proje yapısı

| Dosya | Görev |
|---|---|
| `app.py` | Streamlit arayüzü |
| `veri.py` | Excel okuma ve normalleştirme, bölüm/ders hiyerarşisi (Streamlit'ten bağımsız) |
| `ayarlar.ornek.json` | Yerel ayarlar için örnek |
| `karne.py` | PDF karne üretimi |
| `rapor.py` | Yönetici raporu (PDF + Excel) |
| `cikti.py`, `otomatik_kaydet.py` | Klasöre toplu kaydetme (arayüz + komut satırı) |
| `ornek_veri_uret.py` | Uydurma örnek veri üretici |
| `tests/` | Uçtan uca testler |

## Geliştirme

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
python ornek_veri_uret.py          # ornek_veri/ klasörünü yeniden üretir
```

Renk teması `.streamlit/config.toml` ile ayarlanır. Yerel ayarlar için `ayarlar.ornek.json` dosyasını `ayarlar.json` olarak kopyalayıp düzenleyin (`ayarlar.json` git'e girmez):

- `okul_adindan_cikar`: okul adlarından çıkarılacak sözcükler (ör. `["Örnek"]`). Farklı dönemlerde farklı yazılan okul adlarını (`X Örnek Fen Lisesi` / `X Fen Lisesi`) tek okul sayar.
- `kisa_okul_sozcukleri`: yalnızca grafik ve tablo etiketlerinde kısaltma için çıkarılan sözcükler (varsayılan `Lisesi`, `Koleji`).

## Bilinmesi gerekenler

- **Kişisel veri:** Sınav sonuçları öğrenci adlarını içerir. Verileri ve üretilen karne/raporları depoya yüklemeyin; paylaşırken kurumunuzun veri koruma (KVKK) kurallarına uyun.
- **Karşılaştırmalar:** Öğrencileri okul/kurum ortalamasıyla kıyaslamanın kurumunuzun uygulamasına ve ilgili mevzuata uygunluğunu kendiniz değerlendirmelisiniz. Karnelerde bu karşılaştırmalar kapatılabilir.
- Otomatik üretilen yorumlar bir öğretmen değerlendirmesinin yerini tutmaz.
- Eğim ve ilk–son değişimi az sayıda sınavda (özellikle 2) dikkatle yorumlayın.

## Lisans

[MIT](LICENSE) — telif satırındaki `[Ad Soyad]` alanını kendi adınızla değiştirin.

---

## English summary

**Sınav Analiz Paneli** is a local Streamlit app for analysing Turkish mock-exam (TYT/AYT/KTS) result spreadsheets: compare schools, classes and subjects, track student progress over time, and generate one-page PDF report cards and management reports (PDF/Excel). Drop exports into `sinavlar/`, run `python -m streamlit run app.py`. A synthetic dataset is included (`ornek_veri/`); real data and outputs are git-ignored. UI language: Turkish.
