"""Download the corpus. PDFs are cached in data/raw/ (gitignored)."""

from __future__ import annotations

import hashlib
import warnings
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124 Safari/537.36"
)
MAX_BYTES = 40 * 1024 * 1024
CHUNK = 64 * 1024


@dataclass
class Source:
    id: str
    title: str
    category: str
    publisher: str
    url: str
    insecure_tls: bool = False


@dataclass
class Fetched:
    source: Source
    path: Path
    sha256: str
    size: int
    skipped: bool = False


def load_sources(path: Path) -> list[Source]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Source(**item) for item in raw["documents"]]


def _download(source: Source, dest: Path) -> None:
    warnings.filterwarnings("ignore", message="Unverified HTTPS request")
    with httpx.Client(
        follow_redirects=True,
        timeout=90,
        headers={"User-Agent": UA},
        verify=not source.insecure_tls,
    ) as client:
        with client.stream("GET", source.url) as resp:
            resp.raise_for_status()
            it = resp.iter_bytes(CHUNK)
            first = next(it, b"")
            if not first.lstrip().startswith(b"%PDF"):
                raise ValueError(f"not a PDF (content-type={resp.headers.get('content-type')})")
            tmp = dest.with_suffix(".part")
            size = 0
            with tmp.open("wb") as fh:
                fh.write(first)
                size += len(first)
                for block in it:
                    size += len(block)
                    if size > MAX_BYTES:
                        raise ValueError(f"exceeds {MAX_BYTES // 1024 // 1024} MB cap")
                    fh.write(block)
            tmp.replace(dest)


def fetch(source: Source, raw_dir: Path, force: bool = False) -> Fetched:
    raw_dir.mkdir(parents=True, exist_ok=True)
    dest = raw_dir / f"{source.id}.pdf"
    skipped = dest.exists() and not force
    if not skipped:
        _download(source, dest)
    data = dest.read_bytes()
    return Fetched(
        source=source,
        path=dest,
        sha256=hashlib.sha256(data).hexdigest(),
        size=len(data),
        skipped=skipped,
    )
