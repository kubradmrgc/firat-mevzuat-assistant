# Fırat Üniversitesi Mevzuat Asistanı

[mevzuat.firat.edu.tr](https://mevzuat.firat.edu.tr/) üzerindeki yürürlükteki yönetmelik ve yönergelere dayanarak soruları yanıtlayan, her yanıtta dayandığı madde ve PDF sayfasını gösteren asistan. Mevzuatta dayanağı olmayan sorularda tahmin yürütmez; sabit bir ret cümlesiyle yanıt verir.

> **Durum:** Prototip. Yayına alınmadan önce üniversitenin ilgili birimlerinin karar vermesi gereken konular [Yayın öncesi açık konular](#yayın-öncesi-açık-konular) bölümündedir. Yanıtlar yapay zekâ ile üretilir ve resmî görüş değildir.

![Kaynaklı yanıt: devam zorunluluğu sorusu, dört yönetmelikten madde ve sayfa bilgisiyle](docs/img/yanit-kaynaklar.png)

**İçindekiler:** [Öne çıkanlar](#öne-çıkanlar) · [Ekran görüntüleri](#ekran-görüntüleri) · [Nasıl çalışır](#nasıl-çalışır) · [Proje durumu](#proje-durumu) · [Veri analizi bulguları](#veri-analizi-bulguları) · [Ölçüm sonuçları](#ölçüm-sonuçları) · [Yayın öncesi açık konular](#yayın-öncesi-açık-konular) · [Docker ile çalıştırma](#docker-ile-çalıştırma) · [Geliştirme](#kurulum-geliştirme)

## Öne çıkanlar

- **Yalnızca mevzuattan yanıt:** Yanıttaki her sayı seçilen hükümlerde de geçmek zorunda (sorudaki sayılar dayanak sayılmaz); geçmiyorsa yanıt gösterilmez. İlgili hüküm bulunamazsa "hüküm bulunamadı", hüküm bulunduğu halde güvenilir yanıt kurulamazsa "güvenilir yanıt üretemedim, ilgili birime başvurun" denir.
- **Doğrulanabilir kaynak kartları:** Alıntı modelin yazdığı metin değil, PDF'ten çıkan hükmün kendisi. "PDF'te aç" bağlantısı belgeyi doğru sayfada açar.
- **Çelişkileri saklamaz:** Yürürlükteki iki belge farklı süre veriyorsa asistan birini seçmez, ikisini de belge türü ve kaynağıyla gösterir; yönetmelik–yönerge çelişkisinde normlar hiyerarşisini hatırlatır.
- **Sürüm denetimi:** Sitede aynı anda yürürlükte görünen eski sürümler ayıklanır. Kararı verilemeyen belgeler (onay listesi) aranmaya devam eder ama kaynak kartında **"Yürürlüğü teyit edilmedi"** uyarısıyla gösterilir; listenin yetkili birimce kapatılması gerekir.
- **Tarih farkındalığı:** Modele bugünün tarihi verilir; yıllara göre değişen oran ve sürelerde (geçiş hükümleri) hangi dönemin geçerli olduğunu belirtir.
- **Kurumsal tasarım:** Renk, yazı tipi ve köşe değerleri sitenin kendi CSS değişkenlerinden alındı. Tam sayfa asistan ve siteye tek satırla eklenen pencere (widget) var; telefonda tam ekran açılır.
- **Kişisel veriyi en aza indirir:** Soru metni ve IP adresi günlüğe yazılmaz; sorudaki kimlik no, telefon ve e-posta modele gitmeden maskelenir; günlükler en çok 30 MB tutulur; konuşma yalnızca tarayıcı sekmesinde saklanır. Aydınlatma metni ve saklama süresi kurumca belirlenmelidir ([ayrıntı](docs/dagitim.md#kişisel-veriler)).
- **Yerelde çalışır:** Varsayılan dil modeli kurum sunucusundaki ekran kartında çalışır (Ollama). `.env` ile Claude, Groq veya Gemini de seçilebilir; ancak bu durumda soru metni yurt dışındaki sağlayıcıya gider ve KVKK açısından kurumca değerlendirilmeden açılmamalıdır.

## Ekran görüntüleri

Görüntüler Docker ile çalışan asistandan, yerel `qwen2.5:7b` modeliyle alınmıştır.

| Çelişen hükümler | Kapsam dışı soru |
|---|---|
| ![Muafiyet başvuru süresi: yönetmelikte bir ay, yönergede iki hafta; ikisi de kaynağıyla gösteriliyor](docs/img/celiski.png) | ![Yemekhane sorusuna sabit ret cümlesi](docs/img/kapsam-disi-ret.png) |
| Muafiyet başvurusunda yönetmelik "bir ay", yönerge "2 hafta" diyor; asistan ikisini de belge türüyle gösterir ve normlar hiyerarşisini hatırlatır. | Mevzuatta dayanağı olmayan sorularda model hiç tahmin yürütmez. |

| Siteye eklenen pencere (widget) | Telefon |
|---|---|
| ![Örnek bir sayfanın sağ altında açılan asistan penceresi](docs/img/widget.png) | <img src="docs/img/mobil.png" alt="Telefonda hazırlık sınıfı devam sorusunun yanıtı" width="300"> |
| Tek satırlık `<script>` ile her sayfaya eklenir; sitenin stilleriyle çakışmaz. Arka plandaki sayfa yalnızca gösterim için hazırlanmış nötr bir örnektir. | Telefonda asistan tam ekran kullanılır. Yürürlüğü teyit edilmemiş belgeye dayanan yanıtlarda kaynak kartında uyarı çıkar. |

<details>
<summary>Karşılama ekranı</summary>

![Örnek sorularla karşılama ekranı](docs/img/karsilama.png)

</details>

## Nasıl çalışır

**Veri hazırlığı** (ilk kurulumda ve her gece):

```mermaid
flowchart LR
    S[mevzuat.firat.edu.tr] --> I[Toplama<br/>PDF, OCR,<br/>sürüm kararları] --> R[(SQLite)] --> X[İndeksleme<br/>madde bazlı<br/>parçalar] --> Q[(Qdrant<br/>BGE-M3 + BM25)]
```

**Soru-yanıt:**

```mermaid
flowchart LR
    U[Kullanıcı] --> A[Nginx<br/>FastAPI] --> H[Hibrit arama<br/>Qdrant + RRF] --> M[Model<br/>hükümleri seçer,<br/>yanıtı yazar] --> D[Kod denetimi<br/>sayılar, kaynaklar,<br/>çelişkiler]
    D -->|SSE| U
```

1. Belgeler siteden toplanır; taranmış sayfalar Türkçe OCR ile okunur, eski sürümler ayıklanır.
2. Metin madde, fıkra ve bent sınırlarından bölünür; her parça belge, madde ve sayfa bilgisini taşır.
3. Soru hem anlam (BGE-M3) hem sözcük (Türkçe BM25) ile aranır, sonuçlar RRF ile birleştirilir.
4. Model önce soruyu yanıtlayan hükümleri seçer, sonra yalnızca onları görerek yanıt yazar.
5. Kod, yanıttaki sayıların kaynakta geçtiğini denetler, kaynak kartlarını ve bilinen çelişkileri ekler.

| Katman | Teknoloji |
|---|---|
| Veri ve arama | Python 3.12, SQLite, Tesseract OCR, Qdrant, BGE-M3, BM25 |
| Dil modeli | Ollama (`qwen2.5:7b`), isteğe bağlı Claude / Groq / Gemini |
| API | FastAPI, Server-Sent Events |
| Arayüz | React 19, TypeScript, Vite |
| Dağıtım | Docker Compose, Nginx |

## Proje durumu

| Aşama | Durum |
|---|---|
| 1. Veri toplama | Hazır |
| 2. Parçalama ve indeksleme | Hazır |
| 3. Hibrit arama ve ölçüm | Hazır: test sorularının %96'sında doğru madde ilk 8 sonuçta |
| 4. Yanıt üretimi ve kaynaklar | Hazır (yerel model): kapsam dışı 35 sorunun 33'ü reddedildi, yanıtlı 111 sorunun 7'si yanlışlıkla reddedildi |
| 5. Arayüz ve widget | Hazır: tam sayfa asistan ve siteye tek satırla eklenen pencere |
| 6. Dağıtım | Hazır: Docker Compose, Nginx, güncelleme betiği ([dağıtım rehberi](docs/dagitim.md)). Yerelde bilgisayardaki Ollama ile doğrulandı; Ollama container'ı henüz denenmedi |

## Veri analizi bulguları

Sitedeki belgeler indekslenmeden önce incelendi; şu sorunlar bulundu ve kodda ele alındı:

- **API sayfalama hatası:** Sitenin JSON API'si yürürlükteki belgeler için 149 satır döndürüyor, ancak aynı tarihli kayıtları sayfalar arasında tekrarladığı için yalnızca 141'i benzersiz.
- **8 kayıp belge:** Bu yüzden 8 belge API'den hiç gelmiyor. Yalnızca API'yi gezen bir toplayıcı bunları fark etmeden atlar. Belge listesi bu nedenle ana sayfa HTML'inden alınıyor, eksikler kategori sorgularından tamamlanıyor; sayılar tutmazsa işlem durur. Sonuç: 149/149 belge.
- **Çift sürüm sorunu:** Aynı yönergenin eski ve yeni sürümü sitede aynı anda "yürürlükte" görünüyor (örneğin Lisansüstü Eğitim-Öğretim Yönergesi 20.02.2025 ve 15.01.2026). Aynı başlıklı 7 eski sürüm kendiliğinden, yeni metnin adıyla kaldırdığı 5 belge de proje sahibinin onayıyla aramadan çıkarıldı. Aramaya açık belge sayısı 137. Karar verilemeyen 15 durum [onay listesinde](data/reports/onay-listesi.csv) yetkili birimi bekliyor.
- **Çelişen hükümler:** Yürürlükteki belgeler bazı konularda farklı süreler veriyor. Asistan bunlarda tek bir süre seçmez, iki maddeyi de kaynağıyla gösterir ([config/conflicts.json](config/conflicts.json)):
  - Muafiyet başvurusu: Ön Lisans ve Lisans Eğitim-Öğretim Yönetmeliği Madde 9 "en geç bir ay", Muafiyet ve İntibak İşlemleri Yönergesi Madde 5 "en geç 2 hafta".
  - Tıp Fakültesinde sınav sonucuna itiraz: Eğitim-Öğretim ve Sınav Yönetmeliği Madde 25 "yedi gün", Sınav Uygulama, Ölçme ve Değerlendirme Yönergesi Madde 24 "5 (beş) iş günü".
  - Hazırlık muafiyetinde sınav belgesinin geçerliliği: Yabancı Dil Eğitim ve Öğretim Yönetmeliği "son üç yıl", İngilizce Hazırlık Sınıfları Yönergesi "son iki yıl".
- **Yürürlük durumu belirsiz belgeler:** Onay listesindeki belgelerin bir kısmı aynı konuyu farklı düzenliyor. Örnek: İngilizce Hazırlık Sınıfları Yönergesi'nin 2020 sürümü son modülde devamsızlıktan kalanın Eylül sınavına girebileceğini, 2025 sürümü (Madde 7/2) iki modülden kalanın başarısız sayılacağını söylüyor. Bu belgeler aramada kalıyor ama uyarıyla gösteriliyor.
- **Site kayıt sorunları:** Doçentlik e-sözlü sınav yönergesi (233) "yürürlükte" görünüyor ama "Yürürlükten Kaldırılan" kategorisinde; lisansüstü yönetmeliğinin yalnızca değişiklik metni (82) var, ana metni yok; 2547 sayılı Kanun ve YÖK yönetmelikleri sitede yok, var olan ulusal metinler de güncel değil.
- **E-imza ön yazısı:** Afet ve Acil Durum Koordinatörlüğü Yönergesinin ilk sayfası e-imza ön yazısıydı; personel adı, telefon ve belge doğrulama kodu içeriyordu. Bu tür sayfalar artık indekse alınmıyor; indekste "Pin Kodu" geçen parça kalmadığı doğrulandı.

## Ölçüm sonuçları

Sorular `backend/evaluation/questions.txt` dosyasında: 111 yanıtlı, 35 kapsam dışı. Ayarlar yalnızca `dev` sorularıyla yapıldı, ardından `test` soruları bir kez çalıştırıldı.

| Ölçüm | Sonuç |
|---|---|
| Arama: doğru madde ilk 8 sonuçta (test) | %96 |
| Kapsam dışı soruda doğru ret | 33/35 (%94,3; hedef %95) |
| Yanıtlı soruda yanlış ret | 7/111 |
| Yanıtta beklenen madde kaynak olarak var | 93/104 |

Yanıt ölçümleri yerel `qwen2.5:7b-instruct-q4_K_M` modeliyle (6 GB ekran kartı) yapıldı. Ölçüm, yürürlük uyarısı, tarih farkındalığı ve ret mesajı düzeltmelerinden sonra yenilendi (18.12.2026). Bilinen zayıflıklar: yanıt bazen kaynaktaki bilginin bir kısmını atlıyor (kayıt dondurma gerekçelerinde "tutukluluk" bendi, yemekhane saatlerinde yalnızca akşam saati); "mezuniyet töreni" gibi birkaç kapsam dışı soruya yakın konulu bir maddeyle yanıt veriyor; öğrenci kimliği kaybı sorusu diploma kaybı hükmüyle yanıtlanıyor. Daha güçlü bir modelle karşılaştırma `.env` üzerinden yapılabilir. Ayrıntılar: [yanit-olcumu.txt](data/reports/yanit-olcumu.txt), örnek yanıtlar: [ornek-yanitlar.txt](data/reports/ornek-yanitlar.txt).

## Yayın öncesi açık konular

Bunlar kodla çözülemez; üniversitenin ilgili birimlerinin kararı gerekir.

| Konu | İlgili birim |
|---|---|
| Onay listesindeki 15 belgenin ve `config/version_decisions.json` içindeki 5 kararın teyidi (kararlar şu an proje sahibi onayıyla) | Genel Sekreterlik, Hukuk Müşavirliği |
| Üç yönetmelik–yönerge çelişkisi; Hazırlık yönergesi Madde 15/1'in bir yönetmeliği "yürürlükten kaldırması" (yönetmelik Madde 22/1 ile birebir aynı, muhtemel kopyalama hatası) | Hukuk Müşavirliği |
| 233'ün kategori/durum çelişkisi, eksik lisansüstü ana yönetmeliği, eski sürümlerin sitede yürürlükte listelenmesi | Genel Sekreterlik |
| Kişisel veri envanteri, aydınlatma metni, günlük saklama süresi; harici model sağlayıcı kullanılıp kullanılmayacağı | KVK Komisyonu, Bilgi İşlem |
| Kurumsal kimlik (logo ve tasarım) denetimi | Kurumsal İletişim Koordinatörlüğü |
| Gereksinim analizi ve yayın koordinasyonu | Dijital Dönüşüm ve Yazılım Ofisi |
| Erişilebilirlik (WCAG) denetimi | Bilgi İşlem |

Kodda henüz olmayan, sonraki adım olarak düşünülenler: kullanıcı grubu seçimi (lisans, lisansüstü, Tıp, hazırlık, personel), üst mevzuatın (2547, YÖK yönetmelikleri) eklenmesi, liste sorularında tamlık denetimi, yanıtlara geri bildirim düğmesi, CI ve lisans dosyası.

## Docker ile çalıştırma

Sunucu kurulumu, güncelleme, ters vekil sunucu ve HTTPS ayrıntıları [docs/dagitim.md](docs/dagitim.md) içindedir. Kısaca:

```sh
cp .env.example .env
docker compose build
docker compose up -d qdrant ollama
docker compose --profile jobs run --rm models
docker compose --profile jobs run --rm ingest
docker compose --profile jobs run --rm index
docker compose up -d
```

Asistan `http://127.0.0.1:8080/` adresinde açılır. NVIDIA GPU ve NVIDIA Container Toolkit gerekir. Bilgisayarda zaten çalışan Ollama ile denemek için `compose.host-ollama.yaml` eklenir:

```powershell
docker compose -f compose.yaml -f compose.host-ollama.yaml up -d qdrant api web
```

Yerel uçtan uca deneme bu ikinci yolla yapıldı. Ollama container imajı bu makinede Docker Desktop'ın TLS zaman aşımı ("TLS handshake timeout") nedeniyle indirilemediği için `ollama` servisi ve `models` işi henüz gerçek ortamda denenmedi.

Düzenli güncelleme için `deploy/update.sh` cron ile çalıştırılır; asistan üniversitenin ters vekil sunucusunun arkasındaysa Nginx şablonuna `set_real_ip_from` eklenmelidir (rehberde anlatılıyor).

## Kurulum (geliştirme)

Gerekenler: Python 3.12, [uv](https://docs.astral.sh/uv/) ve arayüz için Node.js 22.

```powershell
Copy-Item .env.example .env
uv sync --project backend
```

Taranmış belgeler için Türkçe OCR dosyası gerekir; Tesseract'ı ayrıca kurmaya gerek yoktur:

```powershell
curl.exe -L --create-dirs -o tessdata/tur.traineddata https://github.com/tesseract-ocr/tessdata_best/raw/main/tur.traineddata
```

## Veri toplama

```powershell
uv run --directory backend python -m ingestion
```

Komut tekrar çalıştırılabilir; yalnızca yeni veya değişen dosyaları indirir ve işler.

| Çıkış kodu | Anlamı |
|---|---|
| 0 | Sorunsuz |
| 1 | Bazı belgeler işlenemedi, diğerleri güncellendi |
| 2 | Belge listesi doğrulanamadı, hiçbir şey değiştirilmedi |

Çıktılar `data/` klasöründedir:

- `registry.sqlite3`: belge kayıtları ve sayfa sayfa metin. Aramaya girecek belgeler `searchable_documents` görünümündedir.
- `raw/`: indirilen PDF'ler.
- `reports/onay-listesi.csv`: yetkili birimin karar vermesi gereken belgeler.
- `reports/eski-surumler.csv`: yenisi bulunduğu için aramadan çıkarılan belgeler.

### Sürüm kararları

Aynı adlı belgelerde en yeni tarihli olan geçerli sayılır. Belirsiz durumlarda **hiçbir belge çıkarılmaz**, durum onay listesine yazılır ve bu belgeler kaynak kartında "Yürürlüğü teyit edilmedi" uyarısıyla gösterilir (`data/reports/teyit-bekleyen.json`). Onaylanan kararlar `config/version_decisions.json` dosyasına eklenir:

```json
{
  "decisions": [
    { "document_ids": [136, 206], "keep": [136], "note": "Onaylayan birim ve tarih" }
  ]
}
```

İkisi de geçerliyse `keep` alanına iki numara da yazılır. Kararı siteye bağlanmadan uygulamak için:

```powershell
uv run --directory backend python -m ingestion --versions-only
```

Aramanın değişmesi için ardından indeksleme de çalıştırılmalıdır.

## İndeksleme

[Ollama](https://ollama.com) açık olmalı ve model bir kez indirilmelidir:

```powershell
ollama pull bge-m3
```

```powershell
uv run --directory backend python -m indexing
```

- Metin madde sınırlarından bölünür; uzun maddeler önce fıkra, sonra bentlere ayrılır. Her parça belge, madde ve sayfa bilgisini taşır.
- Her parça iki biçimde aranır: anlam (BGE-M3 vektörü) ve sözcük (Türkçe BM25).
- Vektörler `data/embeddings.sqlite3` dosyasında saklanır; yarıda kalan işlem kaldığı yerden sürer.
- Yeni indeks tamamlanmadan eskisi devreden çıkmaz.

## Arama ölçümü

```powershell
uv run --directory backend python -m evaluation --misses
```

- Sorular `backend/evaluation/questions.txt` dosyasındadır: 111 yanıtlı, 35 kapsam dışı soru.
- Ayarlar yalnızca `dev` sorularıyla yapılır; başarı `test` sorularından okunur.
- Ölçümden önce cevap anahtarı güncel mevzuatla karşılaştırılır; bir madde değiştiyse komut hangi sorunun bozulduğunu söyler.
- Benzerlik eşiği (`MIN_SIMILARITY`) yalnızca bariz ilgisiz soruları eler. Konuyla ilgili görünen ama mevzuatta yanıtı olmayan soruları ayıramaz.

## Yanıt üretimi

```powershell
uv run --directory backend python -m answering "Muafiyet başvurusunu ne zamana kadar yapmalıyım?"
uv run --directory backend python -m evaluation.answers --split dev
```

Bir soru şu adımlardan geçer:

0. Sorudaki T.C. kimlik no, telefon ve e-posta maskelenir.
1. Arama sonucu yeterince benzer değilse model hiç çağrılmaz; sabit ret cümlesi ("hüküm bulunamadı") döner.
2. Soru `config/conflicts.json` içindeki bilinen bir çelişkiye denk geliyorsa model çağrılmaz; iki madde de belge türü ve kaynağıyla gösterilir.
3. Model, numaralı fıkra ve bentlerden soruyu yanıtlayanları seçer. Hiçbiri seçilmezse ret.
4. Model yalnızca seçtiği hükümleri ve bugünün tarihini görerek yanıt yazar ya da bilginin kaynakta olmadığını söyler.
5. Yanıttaki her sayı seçilen hükümlerde de geçmelidir (sorudaki sayılar sayılmaz); geçmiyorsa "güvenilir yanıt üretemedim" retti. “On beş (15) gün” ile “15 gün” aynı sayılır.
6. `[n]` işaretlerini ve kaynak kartlarını kod üretir. Alıntı modelin yazdığı metin değil, PDF'ten çıkan hükmün kendisidir. Bağlantı alıntının bulunduğu sayfayı açar (`#page=N`).
7. Model çelişen iki hükümden yalnızca birini söylerse o cümle çıkarılır, iki madde birlikte eklenir.

Dil modeli `.env` dosyasından değiştirilir (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`); örnekler `.env.example` içindedir. Modelin yanıtları `data/answers.sqlite3` içinde saklanır, aynı ölçüm ikinci kez ücretsiz çalışır.

Yerel model (`qwen2.5:7b-instruct-q4_K_M`, 6 GB ekran kartı) ile ölçüm:

| | dev | test |
|---|---|---|
| Kapsam dışı soruda doğru ret | 16/17 | 17/18 |
| Yanıtlı soruda yanlış ret | 5/56 | 2/55 |
| Yanıtta beklenen madde kaynak olarak var | 47/51 | 46/53 |

## API ve arayüz

```powershell
uv run --directory backend python -m api
```

```powershell
npm --prefix frontend install
```

```powershell
npm --prefix frontend run dev
```

Tam sayfa asistan `http://localhost:5173/`, site içi pencere denemesi `http://localhost:5173/widget-demo.html` adresindedir. Geliştirmede Vite `/api` isteklerini 8000 numaralı porta yönlendirir.

- `POST /api/ask` gövdesi `{"question": "..."}`; yanıt `text/event-stream` olarak gelir: önce `status` olayları (`queued`, `searching`, `writing`), sonra tek bir `answer` ya da `error` olayı. Yanıt denetimden geçmeden gösterilmediği için metin parça parça değil, tamamlanınca gelir.
- `GET /api/health`: aramaya açık belge sayısı ve kullanılan model.
- Ekran kartı aynı anda tek soruya yanıt verir; bekleyen soruya sırası bildirilir. Aynı soru (yazım farkı gözetmeden) önbellekten döner.
- İstemci başına dakikada 10 soru (`RATE_LIMIT_PER_MINUTE`). Soru metni günlüğe yazılmaz; yalnızca sonuç türü ve süre yazılır.
- Renkler, yazı tipi (Ubuntu), köşe ve gölgeler mevzuat.firat.edu.tr'nin kendi CSS değişkenlerinden alınmıştır.

Siteye eklemek için `</body>` etiketinden önce tek satır yeterlidir:

```html
<script src="https://ASISTAN-ADRESI/widget.js" defer></script>
```

Pencere iframe içinde açılır; sitenin Bootstrap stilleriyle çakışmaz. Telefonda tam ekran açılır, Esc ile kapanır. Konuşma yalnızca o sekmede (`sessionStorage`) saklanır.

## Testler

```powershell
uv run --directory backend pytest
```

```powershell
npm --prefix frontend test
```
