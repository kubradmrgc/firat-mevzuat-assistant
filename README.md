# Fırat Üniversitesi Mevzuat Asistanı

[mevzuat.firat.edu.tr](https://mevzuat.firat.edu.tr/) üzerindeki yürürlükteki belgelere dayanarak, kaynak göstererek yanıt veren asistan.

| Aşama | Durum |
|---|---|
| 1. Veri toplama | Hazır |
| 2. Parçalama ve indeksleme | Hazır |
| 3. Hibrit arama ve ölçüm | Hazır: test sorularının %96'sında doğru madde ilk 8 sonuçta |
| 4. Yanıt üretimi ve kaynaklar | Hazır (yerel model): kapsam dışı 35 sorunun 33'ü reddedildi, yanıtlı 111 sorunun 6'sı yanlışlıkla reddedildi |
| 5. Arayüz ve widget | Hazır: tam sayfa asistan ve siteye tek satırla eklenen pencere |
| 6. Dağıtım | Başlamadı |

## Kurulum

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
