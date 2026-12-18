#!/bin/sh
# Mevzuatı siteden yeniden toplar ve indeksi günceller; API çalışmaya devam eder.
# Sunucuda zamanlanmış görev olarak çalıştırılabilir, örneğin her gece 03.00'te (crontab):
#   0 3 * * * cd /opt/firat-mevzuat && sh deploy/update.sh >> /var/log/firat-mevzuat-update.log 2>&1
# .env içinde UPDATE_ALERT_URL doluysa başarısız ya da uyarılı çalıştırmalar bu adrese bildirilir;
# böylece eski indeksin sessizce hizmet vermeye devam etmesi fark edilir.
set -eu

cd "$(dirname "$0")/.."
echo "== $(date '+%Y-%m-%d %H:%M') güncelleme başladı"

alert_url=""
if [ -f .env ]; then
  alert_url=$(sed -n 's/^UPDATE_ALERT_URL=//p' .env | tail -n 1)
fi

notify() {
  echo "$1"
  if [ -n "$alert_url" ]; then
    message=$(printf '%s' "Fırat Mevzuat Asistanı ($(hostname)): $1" | sed 's/\\/\\\\/g; s/"/\\"/g')
    curl -fsS -m 20 -H 'Content-Type: application/json' -d "{\"text\": \"$message\"}" "$alert_url" >/dev/null \
      || echo "UYARI: bildirim gönderilemedi"
  fi
}

finished=0
on_exit() {
  status=$?
  if [ "$finished" -eq 0 ]; then
    notify "HATA: gece güncellemesi tamamlanmadı (çıkış kodu $status); asistan eski indeksle çalışıyor."
  fi
}
trap on_exit EXIT

# Çıkış kodu 2: belge sayısı bir önceki çalıştırmaya göre çok düştü (MAX_DOCUMENT_DROP_RATIO). Site geçici
# olarak bozuk olabilir; indeks eski haliyle kalır, belge yanlışlıkla silinmez.
# Çıkış kodu 1: bazı belgeler işlenemedi; onların önceki sürümü kullanılır, güncelleme sürer.
status=0
docker compose --profile jobs run --rm ingest || status=$?
if [ "$status" -eq 1 ]; then
  notify "UYARI: bazı belgeler işlenemedi; önceki sürümleri kullanılıyor. Ayrıntı data/reports içinde."
elif [ "$status" -ne 0 ]; then
  exit "$status"
fi
docker compose --profile jobs run --rm index

# Yeni belgeler yanıtları değiştirebilir; API'nin yanıt önbelleği yeniden başlatınca temizlenir.
docker compose restart api
finished=1
echo "== $(date '+%Y-%m-%d %H:%M') güncelleme bitti"
