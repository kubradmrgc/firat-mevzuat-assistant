"""Kullanım: python -m api"""

import logging

import uvicorn

from .app import create_app
from .config import ApiSettings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = ApiSettings()
    uvicorn.run(
        create_app(settings),
        host=settings.api_host,
        port=settings.api_port,
        proxy_headers=True,
        forwarded_allow_ips=settings.trusted_proxies,
        # Erişim günlüğü istemci IP adresini yazar (kişisel veri);
        # uygulama yalnızca sonuç türünü ve süreyi yazar.
        access_log=False,
    )


if __name__ == "__main__":
    main()
