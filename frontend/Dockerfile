# Arayüzü derler ve Nginx ile sunar; Nginx /api isteklerini API container'ına iletir.
# Derleme bağlamı proje köküdür: docker build -f frontend/Dockerfile .
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Logo başka bir adresten sunulacaksa derlemede verilir; boşsa sitenin kendi logosu kullanılır.
ARG VITE_LOGO_URL=""
RUN if [ -z "$VITE_LOGO_URL" ]; then unset VITE_LOGO_URL; fi; npm run build && npm test

FROM nginx:1.29-alpine
# nginx imajı başlarken templates klasöründeki dosyalarda ${...} değişkenlerini ortamdan doldurur.
COPY deploy/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
ENV API_UPSTREAM=api:8000 \
    FRAME_ANCESTORS="https://mevzuat.firat.edu.tr" \
    LOGO_ORIGIN="https://mevzuat.firat.edu.tr"
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/healthz || exit 1
