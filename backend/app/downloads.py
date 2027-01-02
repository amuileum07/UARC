"""Fetch one pinned release file over HTTPS and check it before use."""

from collections.abc import Callable
from hashlib import sha256
from http.client import HTTPException
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import urlopen

from app.http import https_context

DOWNLOAD_SECONDS = 600


def fetch(
    url: str,
    size: int,
    digest: str,
    name: str,
    version: str,
    progress: Callable[[str], None],
) -> bytes:
    """Return the file, or raise OSError when the network fails.

    `progress` is called for every received block and may raise to cancel.
    """
    label = f"{name} {version}"
    progress(f"{label} 내려받는 중")
    deadline = monotonic() + DOWNLOAD_SECONDS
    data = bytearray()
    try:
        with urlopen(url, timeout=30, context=https_context()) as response:
            # Release hosts may redirect to their storage host.
            if urlsplit(response.geturl()).scheme != "https":
                raise ValueError(f"{name} 다운로드 주소가 안전하지 않아 중단했습니다.")
            while chunk := response.read(256 * 1024):
                data += chunk
                if len(data) > size:
                    break
                if monotonic() > deadline:
                    raise TimeoutError("제한 시간을 초과했습니다.")
                progress(
                    f"{label} 내려받는 중 · {len(data) / 1e6:.0f}/{size / 1e6:.0f} MB"
                )
    except HTTPException as error:
        raise OSError(str(error) or type(error).__name__) from error
    if sha256(data).hexdigest() != digest:
        raise ValueError(
            f"{name} 다운로드의 SHA-256이 공식 배포판과 달라 중단했습니다."
        )
    return bytes(data)
