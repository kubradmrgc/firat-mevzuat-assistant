# Fırat Üniversitesi Mevzuat Asistanı

[mevzuat.firat.edu.tr](https://mevzuat.firat.edu.tr/) üzerindeki yürürlükteki yönetmelik ve yönergelere dayanarak soruları yanıtlayan, her yanıtta dayandığı madde ve PDF sayfasını gösteren asistan. Mevzuatta dayanağı olmayan sorularda tahmin yürütmez; sabit bir ret cümlesiyle yanıt verir.

![Kaynaklı yanıt: devam zorunluluğu sorusu, dört yönetmelikten madde ve sayfa bilgisiyle](docs/img/yanit-kaynaklar.png)

**İçindekiler:** [Öne çıkanlar](#öne-çıkanlar) · [Ekran görüntüleri](#ekran-görüntüleri) · [Nasıl çalışır](#nasıl-çalışır) · [Proje durumu](#proje-durumu) · [Veri analizi bulguları](#veri-analizi-bulguları) · [Ölçüm sonuçları](#ölçüm-sonuçları) · [Docker ile çalıştırma](#docker-ile-çalıştırma) · [Geliştirme](#kurulum-geliştirme)

## Öne çıkanlar

- **Yalnızca mevzuattan yanıt:** Yanıttaki her sayı seçilen hükümlerde de geçmek zorunda; geçmiyorsa yanıt gösterilmez. Dayanak bulunamazsa sabit ret cümlesi döner.
- **Doğrulanabilir kaynak kartları:** Alıntı modelin yazdığı metin değil, PDF'ten çıkan hükmün kendisi. "PDF'te aç" bağlantısı belgeyi doğru sayfada açar.
- **Çelişkileri saklamaz:** Yürürlükteki iki belge farklı süre veriyorsa asistan birini seçmez, ikisini de kaynağıyla gösterir.
- **Güncel sürüm:** Sitede aynı anda yürürlükte görünen eski sürümler ayıklanır; belirsiz durumlar yetkili birimin onayına bırakılır.
- **Kurumsal tasarım:** Renk, yazı tipi ve köşe değerleri sitenin kendi CSS değişkenlerinden alındı. Tam sayfa asistan ve siteye tek satırla eklenen pencere (widget) var; telefonda tam ekran açılır.
- **Kişisel veri tutmaz:** Soru metni günlüğe yazılmaz; konuşma yalnızca tarayıcı sekmesinde saklanır.
- **Yerelde çalışır:** Varsayılan dil modeli kurum sunucusundaki ekran kartında çalışır (Ollama); istenirse `.env` ile Claude, Groq veya Gemini seçilir.

## Ekran görüntüleri

Görüntüler Docker ile çalışan asistandan, yerel `qwen2.5:7b` modeliyle alınmıştır.

| Çelişen hükümler | Kapsam dışı soru |
|---|---|
| ![Muafiyet başvuru süresi: yönetmelikte bir ay, yönergede iki hafta; ikisi de kaynağıyla gösteriliyor](docs/img/celiski.png) | ![Yemekhane sorusuna sabit ret cümlesi](docs/img/kapsam-disi-ret.png) |
| Muafiyet başvurusunda yönetmelik "bir ay", yönerge "2 hafta" diyor; asistan ikisini de gösterir. | Mevzuatta dayanağı olmayan sorularda model hiç tahmin yürütmez. |

| Siteye eklenen pencere (widget) | Telefon |
|---|---|
| ![Örnek bir sayfanın sağ altında açılan asistan penceresi](docs/img/widget.png) | <img src="docs/img/mobil.png" alt="Telefonda hazırlık sınıfı devam sorusunun yanıtı" width="300"> |
| Tek satırlık `<script>` ile her sayfaya eklenir; sitenin stilleriyle çakışmaz. Arka plandaki sayfa yalnızca gösterim için hazırlanmış nötr bir örnektir. | Telefonda asistan tam ekran kullanılır. Kaynak kartlarındaki uzun hükümler kısaltılır, "Hükmün tamamını göster" ile açılır. |

<details>
<summary>Karşılama ekranı</summary>

![Örnek sorularla karşılama ekranı](docs/img/karsilama.png)

</details>

## Nasıl çalışır

```mermaid
flowchart LR
    subgraph Veri["Veri hazırlığı (gecelik)"]
        S[mevzuat.firat.edu.tr] --> I[Toplama<br/>PDF, OCR, sürüm kararları]
        I --> R[(SQLite<br/>belge ve sayfa metni)]
        R --> X[İndeksleme<br/>madde bazlı parçalar]
        X --> Q[(Qdrant<br/>BGE-M3 + BM25)]
    end
    subgraph Soru["Soru-yanıt"]
        U[Kullanıcı] --> N[Nginx] --> A[FastAPI]
        A --> H[Hibrit arama<br/>RRF]
        H --> Q
        H --> M1[Model: ilgili<br/>hükümleri seçer]
        M1 --> M2[Model: yalnızca seçilen<br/>hükümlerle yanıt yazar]
        M2 --> D[Kod denetimi<br/>sayılar, kaynaklar, çelişkiler]
        D -->|SSE| U
    end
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
| 4. Yanıt üretimi ve kaynaklar | Hazır (yerel model): kapsam dışı 35 sorunun 33'ü reddedildi, yanıtlı 111 sorunun 6'sı yanlışlıkla reddedildi |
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
- **E-imza ön yazısı:** Afet ve Acil Durum Koordinatörlüğü Yönergesinin ilk sayfası e-imza ön yazısıydı; personel adı, telefon ve belge doğrulama kodu içeriyordu. Bu tür sayfalar artık indekse alınmıyor; indekste "Pin Kodu" geçen parça kalmadığı doğrulandı.

## Ölçüm sonuçları

Sorular `backend/evaluation/questions.txt` dosyasında: 111 yanıtlı, 35 kapsam dışı. Ayarlar yalnızca `dev` sorularıyla yapıldı, ardından `test` soruları bir kez çalıştırıldı.

| Ölçüm | Sonuç |
|---|---|
| Arama: doğru madde ilk 8 sonuçta (test) | %96 |
| Kapsam dışı soruda doğru ret | 33/35 (%94,3; hedef %95) |
| Yanıtlı soruda yanlış ret | 6/111 |
| Yanıtta beklenen madde kaynak olarak var | 94/105 |

Yanıt ölçümleri yerel `qwen2.5:7b-instruct-q4_K_M` modeliyle (6 GB ekran kartı) yapıldı. Bilinen zayıflıklar: yanıt bazen kaynaktaki bilginin bir kısmını atlıyor (yemekhane saatleri sorusunda yalnızca akşam saati), birkaç kapsam dışı soruya yakın konulu bir maddeyle yanıt veriyor. Daha güçlü bir modelle karşılaştırma `.env` üzerinden yapılabilir. Ayrıntılar: [yanit-olcumu.txt](data/reports/yanit-olcumu.txt), örnek yanıtlar: [ornek-yanitlar.txt](data/reports/ornek-yanitlar.txt).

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

Aynı adlı belgelerde en yeni tarihli olan geçerli sayılır. Belirsiz durumlarda **hiçbir belge çıkarılmaz**, durum onay listesine yazılır. Onaylanan kararlar `config/version_decisions.json` dosyasına eklenir:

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

1. Arama sonucu yeterince benzer değilse model hiç çağrılmaz; sabit ret cümlesi döner.
2. Soru `config/conflicts.json` içindeki bilinen bir çelişkiye denk geliyorsa model çağrılmaz; iki madde de kaynağıyla gösterilir.
3. Model, numaralı fıkra ve bentlerden soruyu yanıtlayanları seçer. Hiçbiri seçilmezse ret.
4. Model yalnızca seçtiği hükümleri görerek yanıt yazar ya da bilginin kaynakta olmadığını söyler.
5. Yanıttaki her sayı seçilen hükümlerde de geçmelidir; geçmiyorsa ret. “On beş (15) gün” ile “15 gün” aynı sayılır.
6. `[n]` işaretlerini ve kaynak kartlarını kod üretir. Alıntı modelin yazdığı metin değil, PDF'ten çıkan hükmün kendisidir. Bağlantı alıntının bulunduğu sayfayı açar (`#page=N`).
7. Model çelişen iki hükümden yalnızca birini söylerse o cümle çıkarılır, iki madde birlikte eklenir.

Dil modeli `.env` dosyasından değiştirilir (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`); örnekler `.env.example` içindedir. Modelin yanıtları `data/answers.sqlite3` içinde saklanır, aynı ölçüm ikinci kez ücretsiz çalışır.

Yerel model (`qwen2.5:7b-instruct-q4_K_M`, 6 GB ekran kartı) ile ölçüm:

| | dev | test |
|---|---|---|
| Kapsam dışı soruda doğru ret | 16/17 | 17/18 |
| Yanıtlı soruda yanlış ret | 4/56 | 2/55 |
| Yanıtta beklenen madde kaynak olarak var | 48/52 | 46/53 |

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
