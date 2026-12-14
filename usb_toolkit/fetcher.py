"""Download catalog items into a destination tree, tracking state for updates."""
from __future__ import annotations

import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import util
from .resolvers import ResolveError, resolve

STATE_NAME = ".usb-toolkit-state.json"


def load_state(dest: Path) -> dict:
    p = dest / STATE_NAME
    return json.loads(p.read_text()) if p.exists() else {}


def save_state(dest: Path, state: dict) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / STATE_NAME).write_text(json.dumps(state, indent=2, sort_keys=True))


def _unzip_member(zip_path: Path, pattern: str, out_dir: Path) -> Path:
    rx = re.compile(pattern)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if not info.is_dir() and rx.search(info.filename):
                target = out_dir / Path(info.filename).name  # flatten; no zip-slip
                with z.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                return target
    raise ResolveError(f"no member matching /{pattern}/ in {zip_path.name}")


def is_current(entry: dict | None, dest: Path, res_name: str, max_age_days: int | None) -> bool:
    if not entry or entry.get("name") != res_name:
        return False
    f = dest / entry["file"]
    if not f.exists():
        return False
    if max_age_days and time.time() - f.stat().st_mtime > max_age_days * 86400:
        return False
    return True


def fetch_item(item: dict, dest: Path, state: dict, cache: Path, force: bool = False) -> tuple[str, dict | None]:
    """Returns (status, manual_info). status: ok | current | manual | failed."""
    print(f"[{item['id']}] {item['name']}")
    try:
        res = resolve(item, cache)
    except ResolveError as e:
        print(f"  FAILED to resolve: {e}")
        return "failed", None
    if res.manual:
        print(f"  manual download: {res.manual['url']}")
        return "manual", res.manual

    entry = state.get(item["id"])
    if not force and is_current(entry, dest, res.filename, item.get("max_age_days")):
        print(f"  up to date ({entry['file']})")
        return "current", None

    out_dir = dest / item["dest"]
    target = out_dir / res.filename
    print(f"  {res.url}")
    try:
        util.download(res.url, target)
    except Exception as e:
        print(f"  FAILED: {e}")
        return "failed", None

    algo, digest = res.checksum or (None, None)
    if algo:
        actual = util.hash_file(target, algo)
        if actual != digest:
            print(f"  CHECKSUM MISMATCH ({algo}): expected {digest}, got {actual}; deleting")
            target.unlink()
            return "failed", None
        print(f"  {algo} verified")
    else:
        print("  (no checksum available; unverified)")

    final = target
    if item.get("unzip"):
        try:
            final = _unzip_member(target, item["unzip"], out_dir)
        except Exception as e:
            print(f"  FAILED to unzip: {e}")
            return "failed", None
        target.unlink()

    old = state.get(item["id"])
    if old and old["file"] != str(final.relative_to(dest)):
        (dest / old["file"]).unlink(missing_ok=True)
        print(f"  removed old version {old['file']}")
    state[item["id"]] = {
        "name": res.filename,
        "file": final.relative_to(dest).as_posix(),
        "size": final.stat().st_size,
        "algo": algo,
        "sha": digest,
    }
    save_state(dest, state)
    print(f"  saved {state[item['id']]['file']} ({util.human(final.stat().st_size)})")
    return "ok", None


def verify(dest: Path, items_by_id: dict) -> int:
    state = load_state(dest)
    bad = 0
    for iid, e in sorted(state.items()):
        f = dest / e["file"]
        if not f.exists():
            print(f"MISSING  {e['file']}")
            bad += 1
        elif e.get("algo") and util.hash_file(f, e["algo"]) != e["sha"]:
            print(f"BAD      {e['file']}")
            bad += 1
        elif f.stat().st_size != e["size"]:
            print(f"SIZE     {e['file']}")
            bad += 1
        else:
            print(f"ok       {e['file']}" + ("" if e.get("algo") else "  (no checksum on record)"))
    return bad
