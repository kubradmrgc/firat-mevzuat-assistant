import hashlib
from pathlib import Path

import httpx

from .http import PoliteClient
from .models import StoredFile


class DownloadError(RuntimeError):
    pass


def download_pdf(
    client: PoliteClient, url: str, doc_id: int, raw_dir: Path, previous: StoredFile | None
) -> StoredFile:
    """PDF'i indirir; sunucu dosyanın değişmediğini bildirirse eldeki kopyayı kullanır.

    Dosyalar içerik özetiyle adlandırılır, bu yüzden eski sürümün üzerine yazılmaz.
    """
    has_copy = previous is not None and (raw_dir / previous.filename).exists()
    headers = {"If-None-Match": previous.etag} if has_copy and previous.etag else {}
    response = client.get(url, headers=headers)
    if response.status_code == httpx.codes.NOT_MODIFIED:
        return StoredFile(previous.sha256, previous.filename, previous.size, previous.etag, changed=False)

    content = response.content
    if not content.startswith(b"%PDF-"):
        raise DownloadError(f"{url} bir PDF değil ({response.headers.get('content-type')})")

    sha256 = hashlib.sha256(content).hexdigest()
    filename = f"{doc_id}-{sha256[:12]}.pdf"
    raw_dir.mkdir(parents=True, exist_ok=True)
    temporary = raw_dir / f"{filename}.part"
    temporary.write_bytes(content)
    temporary.replace(raw_dir / filename)
    changed = previous is None or previous.sha256 != sha256
    return StoredFile(sha256, filename, len(content), response.headers.get("etag"), changed)
