#!/bin/sh
# Mevzuatı siteden yeniden toplar ve indeksi günceller; API çalışmaya devam eder.
# Sunucuda zamanlanmış görev olarak çalıştırılabilir, örneğin her gece 03.00'te (crontab):
#   0 3 * * * cd /opt/firat-mevzuat && sh deploy/update.sh >> /var/log/firat-mevzuat-update.log 2>&1
set -eu

cd "$(dirname "$0")/.."
echo "== $(date '+%Y-%m-%d %H:%M') güncelleme başladı"

# Çıkış kodu 2: belge sayısı bir önceki çalıştırmaya göre çok düştü (MAX_DOCUMENT_DROP_RATIO). Site geçici
# olarak bozuk olabilir; indeks eski haliyle kalır, belge yanlışlıkla silinmez.
# Çıkış kodu 1: bazı belgeler işlenemedi; onların önceki sürümü kullanılır, güncelleme sürer.
status=0
docker compose --profile jobs run --rm ingest || status=$?
if [ "$status" -eq 1 ]; then
  echo "UYARI: bazı belgeler işlenemedi; ayrıntı data/reports içinde."
elif [ "$status" -ne 0 ]; then
  echo "HATA: toplama durdu (çıkış kodu $status); indeks güncellenmedi."
  exit "$status"
fi
docker compose --profile jobs run --rm index

# Yeni belgeler yanıtları değiştirebilir; API'nin yanıt önbelleği yeniden başlatınca temizlenir.
docker compose restart api
echo "== $(date '+%Y-%m-%d %H:%M') güncelleme bitti"
