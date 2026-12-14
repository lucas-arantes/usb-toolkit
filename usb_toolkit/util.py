"""Small stdlib-only helpers: HTTP, hashing, resumable downloads."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "usb-toolkit/0.1"
IS_WINDOWS = os.name == "nt"


def human(n: float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def natural_key(s: str):
    """Sort key so that 1.10 > 1.9 and 24.04.3 > 24.04."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s.rstrip("/"))]


def _request(url: str, headers: dict | None = None, method: str = "GET"):
    h = {"User-Agent": UA}
    h.update(headers or {})
    return urllib.request.Request(url, headers=h, method=method)


def http_get(url: str, headers: dict | None = None, timeout: int = 30, tries: int = 3) -> str:
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(_request(url, headers), timeout=timeout) as r:
                data = r.read()
                charset = r.headers.get_content_charset() or "utf-8"
            return data.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == tries:
                raise
        except (urllib.error.URLError, TimeoutError):  # incl. transient DNS failures
            if attempt == tries:
                raise
        time.sleep(attempt)
    raise AssertionError("unreachable")


def http_json(url: str, headers: dict | None = None):
    return json.loads(http_get(url, headers))


def github_headers() -> dict:
    h = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def probe(url: str, timeout: int = 20) -> tuple[int, int | None]:
    """Return (http_status, content_length) without downloading the body."""
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        try:
            with urllib.request.urlopen(_request(url, extra, method), timeout=timeout) as r:
                size = None
                cr = r.headers.get("Content-Range")
                if cr and "/" in cr and cr.rsplit("/", 1)[1].isdigit():
                    size = int(cr.rsplit("/", 1)[1])
                elif r.headers.get("Content-Length", "").isdigit():
                    size = int(r.headers["Content-Length"])
                return r.status, size
        except urllib.error.HTTPError as e:
            if method == "GET":
                return e.code, None
        except (urllib.error.URLError, TimeoutError):
            if method == "GET":
                time.sleep(1)
                return probe(url, timeout) if _retry_once(url) else (0, None)
    return 0, None


_retried: set[str] = set()


def _retry_once(url: str) -> bool:
    if url in _retried:
        return False
    _retried.add(url)
    return True


def hash_file(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_SUMS_GNU = re.compile(r"^([0-9a-fA-F]{32,128})\s+\*?(.+?)\s*$")
_SUMS_BSD = re.compile(r"^[A-Za-z0-9-]+\s*\((.+)\)\s*=\s*([0-9a-fA-F]{32,128})\s*$")


def parse_sums(text: str, filename: str) -> str | None:
    """Find the hash for `filename` in a SHA256SUMS / BSD-style CHECKSUM file."""
    for line in text.splitlines():
        line = line.strip()
        m = _SUMS_GNU.match(line)
        if m and Path(m.group(2)).name == filename:
            return m.group(1).lower()
        m = _SUMS_BSD.match(line)
        if m and Path(m.group(1)).name == filename:
            return m.group(2).lower()
    return None


def parse_single(text: str) -> str | None:
    m = re.search(r"\b([0-9a-fA-F]{32,128})\b", text)
    return m.group(1).lower() if m else None


class Progress:
    def __init__(self, label: str, total: int | None, have: int = 0):
        self.label, self.total, self.done = label, total, have
        self.tty = sys.stderr.isatty()
        self.last = 0.0

    def update(self, n: int):
        self.done += n
        now = time.monotonic()
        if self.tty and now - self.last > 0.25:
            self.last = now
            if self.total:
                pct = self.done * 100 // self.total
                msg = f"  {self.label}: {human(self.done)} / {human(self.total)} ({pct}%)"
            else:
                msg = f"  {self.label}: {human(self.done)}"
            sys.stderr.write("\r" + msg.ljust(78))
            sys.stderr.flush()

    def finish(self):
        if self.tty:
            sys.stderr.write("\r" + " " * 78 + "\r")


def _download_once(url: str, part: Path, label: str):
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with urllib.request.urlopen(_request(url, headers), timeout=60) as r:
        if have and r.status != 206:
            have = 0  # server ignored Range; start over
        length = r.headers.get("Content-Length")
        total = int(length) + have if length and length.isdigit() else None
        prog = Progress(label, total, have)
        with open(part, "ab" if have else "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                prog.update(len(chunk))
        prog.finish()
    if total is not None and part.stat().st_size != total:
        raise OSError("incomplete download")


def download(url: str, dest: Path, retries: int = 3) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, retries + 1):
        try:
            _download_once(url, part, dest.name)
            os.replace(part, dest)
            return dest
        except urllib.error.HTTPError as e:
            if e.code == 416:  # stale partial; restart clean
                part.unlink(missing_ok=True)
            elif 400 <= e.code < 500:
                raise
            err: Exception = e
        except (urllib.error.URLError, OSError) as e:
            err = e
        print(f"  retry {attempt}/{retries} after error: {err}", file=sys.stderr)
        time.sleep(2 * attempt)
    raise RuntimeError(f"download failed: {url}")
