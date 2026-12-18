// Logo sitenin kendi dosyasıdır; dağıtımda aynı alan adından sunulacağı için kopyalanmaz.
export const LOGO_URL =
  (import.meta.env.VITE_LOGO_URL as string | undefined) ?? "https://mevzuat.firat.edu.tr/firat-logo-yeni.png";
export const SITE_URL = "https://mevzuat.firat.edu.tr";
