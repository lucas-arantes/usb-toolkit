"""Turn a catalog `source` entry into a concrete download URL + checksum.

Source types:
  direct   {"url", "filename"?}
  github   {"repo", "asset": regex}                latest release asset
  scrape   {"page", "steps": [{"pattern", "pick"?}]}  follow regex matches through pages
  json     {"url", "url_path", "sha_path"?, "sha_algo"?}
  fido     {"win", "rel", "edition", "arch", "lang"}   Microsoft ISO via Fido.ps1
  manual   {"url", "note"?}                        cannot be automated; user opens the page
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

from .util import (github_headers, http_get, http_json, natural_key,
                   parse_single, parse_sums)

FIDO_URL = "https://raw.githubusercontent.com/pbatard/Fido/master/Fido.ps1"


class ResolveError(Exception):
    pass


@dataclass
class Resolved:
    url: str | None = None
    filename: str | None = None
    checksum: tuple[str, str] | None = None  # (algo, hexdigest)
    manual: dict | None = None  # {"url": ..., "note": ...}
    assets: dict = field(default_factory=dict)  # github asset name -> url


def basename_of(url: str) -> str:
    path = urlparse(url).path
    if path.endswith("/download"):  # SourceForge
        path = path[: -len("/download")]
    return unquote(path.rsplit("/", 1)[-1])


def _pick(matches: list[str], how: str) -> str:
    if how == "first":
        return matches[0]
    if how == "last":
        return matches[-1]
    return max(matches, key=natural_key)


def _scrape(src: dict) -> Resolved:
    url = src["page"]
    for i, step in enumerate(src["steps"]):
        text = http_get(url)
        found = []
        for m in re.finditer(step["pattern"], text):
            found.append(html.unescape(m.group(1) if m.groups() else m.group(0)))
        if not found:
            raise ResolveError(f"no match for /{step['pattern']}/ at {url}")
        url = urljoin(url, _pick(found, step.get("pick", "max")))
    return Resolved(url=url, filename=src.get("filename") or basename_of(url))


def _github(src: dict) -> Resolved:
    data = http_json(f"https://api.github.com/repos/{src['repo']}/releases/latest",
                     github_headers())
    assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
    rx = re.compile(src["asset"])
    hits = [n for n in assets if rx.search(n)]
    if not hits:
        raise ResolveError(f"no asset matching /{src['asset']}/ in {src['repo']} "
                           f"{data.get('tag_name')}")
    name = max(hits, key=natural_key)
    return Resolved(url=assets[name], filename=name, assets=assets)


def _dig(obj, path: str):
    for part in path.split("."):
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj


def _json(src: dict) -> Resolved:
    data = http_json(src["url"])
    url = _dig(data, src["url_path"])
    res = Resolved(url=url, filename=src.get("filename") or basename_of(url))
    if src.get("sha_path"):
        res.checksum = (src.get("sha_algo", "sha256"), str(_dig(data, src["sha_path"])).lower())
    return res


def _powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


def _fido(src: dict, cache: Path) -> Resolved:
    ps = _powershell()
    page = src.get("page", "https://www.microsoft.com/software-download/windows11")
    if not ps:
        return Resolved(manual={
            "url": page,
            "note": "PowerShell not found (install `pwsh` on Linux to automate this)"})
    script = cache / "Fido.ps1"
    if not script.exists():
        cache.mkdir(parents=True, exist_ok=True)
        script.write_text(http_get(FIDO_URL), encoding="utf-8-sig")
    cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
           "-Win", src["win"], "-Rel", src.get("rel", "Latest"),
           "-Ed", src["edition"], "-Lang", src.get("lang", "English"),
           "-Arch", src.get("arch", "x64"), "-GetUrl"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=180).stdout
    except (subprocess.SubprocessError, OSError) as e:
        raise ResolveError(f"Fido failed: {e}")
    urls = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("http")]
    if not urls:
        return Resolved(manual={"url": page, "note": "Fido returned no URL "
                                "(Microsoft may be rate limiting; retry later)"})
    return Resolved(url=urls[-1], filename=basename_of(urls[-1]))


def resolve_source(src: dict, cache: Path) -> Resolved:
    kind = src["type"]
    if kind == "direct":
        return Resolved(url=src["url"], filename=src.get("filename") or basename_of(src["url"]))
    if kind == "github":
        return _github(src)
    if kind == "scrape":
        return _scrape(src)
    if kind == "json":
        return _json(src)
    if kind == "fido":
        return _fido(src, cache)
    if kind == "manual":
        return Resolved(manual={"url": src["url"], "note": src.get("note", "")})
    raise ResolveError(f"unknown source type {kind!r}")


def _checksum(spec: dict, res: Resolved) -> tuple[str, str] | None:
    algo = spec.get("algo", "sha256")
    if "value" in spec:
        return algo, spec["value"].lower()
    base = res.url.rsplit("/", 1)[0]
    if "asset" in spec:
        rx = re.compile(spec["asset"])
        names = [n for n in res.assets if rx.search(n)]
        if not names:
            raise ResolveError(f"checksum asset /{spec['asset']}/ not found")
        url = res.assets[names[0]]
    elif "find" in spec:  # locate the checksum file in the same directory listing
        m = re.search(spec["find"], http_get(base + "/"))
        if not m:
            raise ResolveError(f"checksum file /{spec['find']}/ not found in {base}/")
        url = urljoin(base + "/", html.unescape(m.group(1) if m.groups() else m.group(0)))
    else:
        url = spec["url"].format(base=base, url=res.url, filename=res.filename)
    text = http_get(url)
    digest = parse_single(text) if spec.get("mode") == "single" else parse_sums(text, res.filename)
    if not digest:
        raise ResolveError(f"{res.filename} not listed in {url}")
    return algo, digest


def resolve(item: dict, cache: Path) -> Resolved:
    """Resolve an item to a download. Raises ResolveError on any failure."""
    try:
        res = resolve_source(item["source"], cache)
    except ResolveError:
        raise
    except Exception as e:  # network, parse, KeyError...
        raise ResolveError(f"{type(e).__name__}: {e}") from e
    spec = item.get("checksum")
    if spec and res.url and not res.checksum:
        try:
            res.checksum = _checksum(spec, res)
        except Exception as e:
            print(f"  warning: no checksum for {item['id']}: {e}")
    return res
