"""Kullanım: python -m ingestion [--versions-only] [--verbose]"""

import argparse
import logging
import sys

from .config import Settings
from .discover import DiscoveryError
from .http import PoliteClient
from .pipeline import refresh_versions, run
from .store import Registry


def main() -> int:
    parser = argparse.ArgumentParser(prog="ingestion", description="Mevzuat belgelerini toplar ve işler.")
    parser.add_argument(
        "--versions-only", action="store_true", help="siteye bağlanmadan sürüm kararlarını uygula"
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = Settings()
    registry = Registry(settings.db_path)
    try:
        if args.versions_only:
            versions = refresh_versions(settings, registry)
            print(f"Aramadan çıkarılan: {len(versions.superseded_by)}, onay bekleyen: {len(versions.review)}")
            return 0
        with PoliteClient(settings) as client:
            summary = run(settings, client, registry)
    except DiscoveryError as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 2
    finally:
        registry.close()

    for name, value in vars(summary).items():
        print(f"{name:16} {value}")
    print(f"Raporlar: {settings.reports_path}")
    return 1 if summary.errors else 0


if __name__ == "__main__":
    sys.exit(main())
