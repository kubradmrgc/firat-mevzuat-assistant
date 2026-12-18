# Dağıtım rehberi

Bu rehber asistanı bir Linux sunucuda Docker Compose ile çalıştırmayı, düzenli güncellemeyi ve üniversitenin mevcut ters vekil sunucusunun (reverse proxy) arkasına yerleştirmeyi anlatır.

## Mimari

| Servis | İmaj | Görevi | Dışarıya açık mı |
|---|---|---|---|
| `web` | `firat-mevzuat-web` (Nginx 1.29) | Arayüzü sunar, `/api` isteklerini API'ye iletir, güvenlik başlıklarını ekler | Evet, yalnızca bu (`WEB_BIND:WEB_PORT`, varsayılan `127.0.0.1:8080`) |
| `api` | `firat-mevzuat-backend` | Soru-yanıt API'si (FastAPI, SSE) | Hayır |
| `qdrant` | `qdrant/qdrant:v1.20.4-unprivileged` | Vektör ve BM25 indeksi | Hayır |
| `ollama` | `ollama/ollama:0.40.3` | Gömme modeli (`bge-m3`) ve yerel dil modeli, NVIDIA GPU ile | Hayır |

Tek seferlik işler `jobs` profilindedir ve `docker compose up` ile başlamaz:

| İş | Ne yapar |
|---|---|
| `models` | Gömme modelini, `LLM_PROVIDER=ollama` ise dil modelini de Ollama birimine indirir |
| `ingest` | Siteden belgeleri toplar, metne çevirir (gerekirse OCR), sürüm kararlarını uygular |
| `index` | Belgeleri parçalayıp Qdrant'ta yeni bir koleksiyon kurar; bitince takma ad tek adımda yeni koleksiyona geçer |

Kalıcı veriler Docker birimlerindedir: `mevzuat-data` (PDF'ler, kayıt veritabanı, gömme önbelleği, raporlar), `qdrant-storage` ve `ollama-models`.

## Gereksinimler

- Docker Engine ve Docker Compose v2.
- NVIDIA ekran kartı (en az 6 GB bellek; `qwen2.5:7b` ile denendi) ve [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). `ollama` servisi GPU olmadan başlamaz. Dil modeli olarak Claude, Groq veya Gemini seçilirse GPU yalnızca gömme için kullanılır; bu durum için ayrı bir işlemci yapılandırması henüz yok.
- Disk: imajlar yaklaşık 1,5 GB (Ollama imajı hariç), modeller 5,5 GB, veriler yaklaşık 150 MB.
- Taranmış belgeler için Türkçe OCR dosyası `tessdata/tur.traineddata` (README'deki komutla indirilir). `ingest` işi bu klasörü salt okunur bağlar.

## İlk kurulum

```sh
git clone git@github.com:kubradmrgc/firat-mevzuat-assistant.git /opt/firat-mevzuat
cd /opt/firat-mevzuat
cp .env.example .env          # gerekirse LLM_*, WEB_*, FRAME_ANCESTORS ayarlarını düzenleyin
curl -L --create-dirs -o tessdata/tur.traineddata https://github.com/tesseract-ocr/tessdata_best/raw/main/tur.traineddata

docker compose build
docker compose up -d qdrant ollama
docker compose --profile jobs run --rm models
docker compose --profile jobs run --rm ingest
docker compose --profile jobs run --rm index
docker compose up -d
```

Sıra önemlidir: `models` → `ingest` → `index`, en son `up -d`. Kontrol:

```sh
docker compose ps
curl -s http://127.0.0.1:8080/api/health
# {"status":"ok","documents":137,"model":"ollama/qwen2.5:7b-instruct-q4_K_M"}
```

`.env` içindeki `API_HOST` ve `OLLAMA_URL`/`QDRANT_URL` değerleri Compose tarafından container'a uygun olanlarla değiştirilir; elle ayarlamaya gerek yoktur.

### Mevcut verileri taşımak (isteğe bağlı)

Belgeler ve gömmeler başka bir makinede zaten hazırsa yeniden indirme ve OCR yapmadan birimlere kopyalanabilir. `data/qdrant` klasörü kopyalanmaz; indeks Qdrant sunucusunda `index` işiyle gömme önbelleğinden birkaç dakikada yeniden kurulur.

```sh
docker compose create              # birimleri Compose etiketleriyle oluşturur
docker run --rm --user 0 --entrypoint sh \
  -v "$PWD/data:/src:ro" -v firat-mevzuat_mevzuat-data:/app/data firat-mevzuat-backend -c \
  'cp -r /src/raw /app/data/ && cp /src/registry.sqlite3 /src/embeddings.sqlite3 /app/data/ \
   && mkdir -p /app/data/reports && cp /src/reports/*.csv /app/data/reports/ && chown -R 10001 /app/data'
# Ollama modelleri (~/.ollama/models) için:
docker run --rm --user 0 --entrypoint sh \
  -v "$HOME/.ollama/models:/src:ro" -v firat-mevzuat_ollama-models:/dst firat-mevzuat-backend -c \
  'mkdir -p /dst/models && cp -r /src/. /dst/models/'
```

`chown` gereklidir: API ve işler root olmayan `asistan` kullanıcısıyla (uid 10001) çalışır.

## Yerel geliştirme: bilgisayardaki Ollama ile

[`compose.host-ollama.yaml`](../compose.host-ollama.yaml), API ve `index` işini Ollama container'ı yerine bilgisayarda zaten çalışan Ollama'ya bağlar. Docker Desktop (Windows/macOS) `host.docker.internal` adını kendisi çözer.

```powershell
ollama serve                # ayrı bir pencerede; modeller yüklü olmalı (ollama pull bge-m3, ollama pull <LLM_MODEL>)
docker compose -f compose.yaml -f compose.host-ollama.yaml up -d qdrant api web
docker compose -f compose.yaml -f compose.host-ollama.yaml --profile jobs run --rm --no-deps index
```

Sunucuda kullanmayın; orada Ollama container'ı GPU ile çalışır.

### Bu makinede ne doğrulandı

Yerel uçtan uca deneme (Windows 11, Docker Desktop 29.1.2, RTX 4050 6 GB) **`compose.host-ollama.yaml` ile** yapıldı:

- İmajlar derlendi; arayüz testleri derleme sırasında geçti.
- Veriler ve modeller birimlere kopyalandı; `index` işi Qdrant sunucusunda 137 belge ve 3.980 parçalık indeksi kurdu (yerel indeksle aynı).
- `ingest --versions-only` root olmayan kullanıcıyla birime yazabildi.
- Nginx üzerinden: SSE akışı tamponlanmadan geldi (ilk olay 0,03 sn), kaynaklı yanıt ve ret doğru döndü; güvenlik başlıkları, `frame-ancestors`, iki katmanlı hız sınırı ve tarayıcıda tam sayfa asistan ile widget denendi.

**Ollama container'ı bu makinede denenemedi.** Docker Desktop, `ollama/ollama:0.40.3` imajını indirirken ilk katmanda takılı kaldı ve "TLS handshake timeout" hatası verdi; aynı anda bilgisayardan Docker Hub'a doğrudan erişim normaldi. Sorun proje dosyalarından değil Docker Desktop'ın ağ bağlantısından kaynaklanıyor. Bu nedenle `ollama` servisinin GPU ayrılması, sağlık kontrolü ve `models` işi henüz gerçek bir sunucuda doğrulanmadı; ilk sunucu kurulumunda yukarıdaki kontrol adımlarıyla denenmelidir.

## Düzenli güncelleme

[`deploy/update.sh`](../deploy/update.sh) belgeleri yeniden toplar, indeksi günceller ve yanıt önbelleğini temizlemek için API'yi yeniden başlatır (birkaç saniyelik kesinti). İndeks değişimi sırasında API eski koleksiyondan yanıt vermeye devam eder.

Örnek crontab (her gece 03.00):

```cron
0 3 * * * cd /opt/firat-mevzuat && sh deploy/update.sh >> /var/log/firat-mevzuat-update.log 2>&1
```

| `ingest` çıkış kodu | Betiğin davranışı |
|---|---|
| 0 | İndeks güncellenir |
| 1 | Bazı belgeler işlenemedi: uyarı yazılır, onların önceki sürümü kullanılır, indeks yine güncellenir |
| 2 | Belge listesi doğrulanamadı ya da belge sayısı sert düştü (`MAX_DOCUMENT_DROP_RATIO`): betik durur, indeks eski haliyle kalır |

`.env` içinde `UPDATE_ALERT_URL` doluysa 1 ve 2 durumları, ayrıca indeksleme ya da yeniden başlatma hataları bu adrese `{"text": "..."}` biçiminde bildirilir (ör. kurum içi sohbet uygulamasının gelen webhook adresi). Boşsa yalnızca günlüğe yazılır; o durumda eski indeksin sessizce hizmet vermeye devam ettiği ancak günlük okunarak fark edilir.

Yeni belgelerde çıkan sürüm belirsizlikleri `reports/onay-listesi.csv` dosyasına yazılır. Bu listedeki belgeler aranmaya devam eder, ama kaynak kartlarında "Yürürlüğü teyit edilmedi" uyarısıyla gösterilir (`reports/teyit-bekleyen.json`). Listeyi okumak için:

```sh
docker compose run --rm --no-deps --entrypoint cat api /app/data/reports/onay-listesi.csv
```

Onaylanan kararlar `config/version_decisions.json` dosyasına eklenir, imaj yeniden derlenir (`docker compose build api`) ve güncelleme çalıştırılır.

## Ters vekil sunucu ve HTTPS

`web` container'ı yalnızca HTTP (80) dinler ve varsayılan olarak yalnızca `127.0.0.1:8080` adresine açılır. HTTPS'i ve alan adını üniversitenin mevcut ters vekil sunucusunun sağlaması beklenir.

### Ön sunucu (örnek Nginx)

```nginx
server {
    listen 443 ssl http2;
    server_name asistan.firat.edu.tr;            # örnek alan adı
    ssl_certificate     /etc/ssl/asistan.crt;
    ssl_certificate_key /etc/ssl/asistan.key;
    add_header Strict-Transport-Security "max-age=31536000" always;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;   # istemcinin gönderdiğini ekleme, üzerine yaz
        proxy_set_header X-Forwarded-Proto https;
    }

    location = /api/ask {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;                     # SSE aşama bilgileri anında gitsin
        proxy_read_timeout 600s;                 # yerel model yavaş yanıt verebilir
    }
}
```

Ön sunucu Nginx değilse aynı üç kural geçerlidir: `X-Forwarded-For` istemci adresiyle **üzerine yazılmalı**, `/api/ask` için tamponlama kapalı olmalı ve okuma zaman aşımı en az 10 dakika olmalıdır.

### Gerçek istemci adresi: `set_real_ip_from`

Ön sunucu araya girince `web` container'ı tüm istekleri ön sunucunun adresinden geliyor görür. Bu durumda Nginx'in dakikada 30 soruluk sel koruması bütün kullanıcılara birlikte uygulanır; API de kullanıcıları ayıramaz. Bunu önlemek için [`deploy/nginx/default.conf.template`](../deploy/nginx/default.conf.template) içindeki `server { ... }` bloğunun başına ekleyin:

```nginx
set_real_ip_from 172.16.0.0/12;   # ön sunucunun web container'ına ulaştığı adres(ler)
real_ip_header X-Forwarded-For;
real_ip_recursive on;
```

- Ön sunucu aynı makinedeyse bağlantı Docker ağının geçidinden gelir. Adresi öğrenmek için: `docker network inspect firat-mevzuat_default -f '{{(index .IPAM.Config 0).Gateway}}'`; `172.16.0.0/12` yerine bu adresi yazmak daha dardır.
- Ön sunucu başka bir makinedeyse onun IP adresini yazın ve `WEB_BIND` değerini o makinenin erişebileceği adrese ayarlayın.
- Yalnızca güvendiğiniz vekil sunucuların adreslerini yazın; aksi halde biri sahte `X-Forwarded-For` başlığıyla hız sınırını aşabilir.
- Sonra `docker compose build web && docker compose up -d web`.

`web` container'ı API'ye kullanıcı adresini kendisi yazar (`X-Forwarded-For $remote_addr`); API yalnızca iç ağdan gelen bu başlığa güvenir ve dışarıdan erişilemez.

### Siteye gömme

- Widget, mevzuat.firat.edu.tr sayfasına `</body>` öncesi tek satırla eklenir: `<script src="https://ASISTAN-ADRESI/widget.js" defer></script>`. Site HTTPS olduğu için asistan da HTTPS ile sunulmalıdır; aksi halde tarayıcı karışık içerik olarak engeller.
- `widget.html` yalnızca `FRAME_ANCESTORS` içindeki sitelerde iframe olarak açılabilir (varsayılan `https://mevzuat.firat.edu.tr`). Birden fazla site için boşlukla ayırın.
- Tam sayfa asistan hiçbir siteye gömülemez (`frame-ancestors 'none'`).
- Logo varsayılan olarak mevzuat.firat.edu.tr'den yüklenir. Asistanın kendi alan adından sunmak için logoyu `frontend/public/` altına koyup `VITE_LOGO_URL=./logo.png` yapın ve `web` imajını yeniden derleyin. CSP `img-src` kendi adresine zaten izin verir.

## Kişisel veriler

Asistan kullanıcı hesabı tutmaz; konuşma yalnızca kullanıcının tarayıcı sekmesinde saklanır. Sunucu tarafında:

- **Soru metni:** Günlüğe yazılmaz. Soruda T.C. kimlik numarası, telefon veya e-posta varsa modele, önbelleğe ve aramaya gitmeden `[kimlik no]`, `[telefon]`, `[e-posta]` ile değiştirilir. Sağlık bilgisi gibi serbest metinler otomatik ayıklanamaz; arayüz kullanıcıyı bunları yazmaması konusunda uyarır.
- **IP adresi:** API erişim günlüğü kapalıdır; Nginx erişim günlüğü IP adresi olmadan yazılır (zaman, istek, durum, süre). Hız sınırı için IP adresleri yalnızca bellekte ve bir dakika tutulur. Üniversitenin ön sunucusu kendi günlüğünde IP tutuyorsa o günlüğün saklama süresi bu projenin dışındadır.
- **Günlük boyutu:** Bütün container'ların günlükleri en çok 3 × 10 MB tutulur (`compose.yaml`, `x-logging`), eskileri silinir.
- **Harici dil modeli:** `LLM_PROVIDER` olarak `anthropic`, `groq` veya `gemini` seçilirse soru metni ve ilgili hükümler yurt dışındaki bir sağlayıcıya gönderilir. Bu, KVKK m.9 ve 2019/12 sayılı Cumhurbaşkanlığı Genelgesi açısından kurumca değerlendirilmeden açılmamalıdır. Varsayılan yerel Ollama'dır; soru kurum sunucusundan çıkmaz.

Yayından önce kurumun karar vermesi gerekenler: günlük saklama süresi (KVKK ölçülülük ilkesi ile 5651 sayılı Kanun kapsamındaki trafik kaydı yükümlülükleri birlikte), hizmetin kişisel veri envanterine işlenmesi ve aydınlatma metni (KVK Komisyonu). Ayrıntılı liste README'de, "Yayın öncesi açık konular" bölümündedir.

## Günlükler ve sorun giderme

```sh
docker compose logs -f api web     # soru metni ve IP adresi günlüğe yazılmaz
docker compose restart api         # yanıt önbelleğini temizler
curl -s http://127.0.0.1:8080/api/health   # Ollama veya Qdrant yanıt vermiyorsa 503
```

| Belirti | Olası neden |
|---|---|
| `api` sağlıklı olmuyor | Ollama veya Qdrant ayakta değil; `docker compose logs ollama qdrant` |
| `/api/health` `documents: 0` | `index` işi çalıştırılmamış |
| `/api/health` 503, `dependencies` içinde `false` | O servis (Ollama/Qdrant) kapalı ya da erişilemiyor |
| Kullanıcılar "Asistan şu anda çok yoğun" görüyor | Sıradaki soru sayısı `MAX_WAITING` sınırında (varsayılan 20); ekran kartı yetişmiyor |
| Yanıtlar tamamı bir anda geliyor, aşama bilgisi yok | Ön sunucuda `/api/ask` için tamponlama açık |
| Herkes hemen "Çok sık soru gönderdiniz" görüyor | Ön sunucu var ama `set_real_ip_from` ayarlanmamış |
| Widget sitede açılmıyor, konsolda `frame-ancestors` hatası | `FRAME_ANCESTORS` sitenin tam adresini (https dahil) içermiyor |
