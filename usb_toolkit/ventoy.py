"""Download the latest Ventoy release and run its installer against a chosen disk."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from . import util
from .devices import Disk
from .resolvers import resolve

ITEM = {
    "id": "ventoy-release",
    "source": {"type": "github", "repo": "ventoy/Ventoy",
               "asset": r"^ventoy-[\d.]+-(windows\.zip|linux\.tar\.gz)$"},
}


def _asset_for_platform() -> str:
    return r"^ventoy-[\d.]+-windows\.zip$" if util.IS_WINDOWS else r"^ventoy-[\d.]+-linux\.tar\.gz$"


def fetch(cache: Path) -> Path:
    """Download + verify + extract Ventoy; returns the directory containing Ventoy2Disk.*"""
    item = {"id": "ventoy", "source": {**ITEM["source"], "asset": _asset_for_platform()},
            "checksum": {"asset": r"^sha256\.txt$", "algo": "sha256"}}
    res = resolve(item, cache)
    archive = cache / res.filename
    root = archive.with_name(res.filename.removesuffix(".tar.gz").removesuffix(".zip"))
    if root.exists():
        try:
            return _find_root(root)
        except RuntimeError:  # half-extracted earlier run; redo
            shutil.rmtree(root)
    print(f"Downloading {res.filename}")
    util.download(res.url, archive)
    if res.checksum:
        if util.hash_file(archive, res.checksum[0]) != res.checksum[1]:
            archive.unlink()
            sys.exit("Ventoy checksum mismatch; aborting.")
        print("  sha256 verified")
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(root)
    else:
        with tarfile.open(archive) as t:
            try:
                t.extractall(root, filter="data")
            except TypeError:  # Python < 3.12
                t.extractall(root)
    return _find_root(root)


def _find_root(root: Path) -> Path:
    for name in ("Ventoy2Disk.sh", "Ventoy2Disk.exe"):
        for hit in root.rglob(name):
            return hit.parent
    raise RuntimeError(f"Ventoy2Disk not found under {root}")


def is_admin() -> bool:
    if util.IS_WINDOWS:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def install(cache: Path, disk: Disk, update: bool = False, secure_boot: bool = True,
            gpt: bool = True, reserve_mb: int = 0, label: str = "Ventoy") -> int:
    root = fetch(cache)
    if util.IS_WINDOWS:
        if not is_admin():
            sys.exit("Ventoy needs an Administrator shell. Re-run from an elevated terminal.")
        cmd = [str(root / "Ventoy2Disk.exe"), "VTOYCLI", "/U" if update else "/I",
               f"/PhyDrive:{disk.ref}"]
        if not update:
            if gpt:
                cmd.append("/GPT")
            if not secure_boot:
                cmd.append("/NOSB")
            if reserve_mb:
                cmd.append(f"/R:{reserve_mb}")
        print("Running:", " ".join(cmd))
        rc = subprocess.run(cmd, cwd=root).returncode
        if rc != 0:
            print("CLI install failed; opening the Ventoy GUI instead.")
            subprocess.Popen([str(root / "Ventoy2Disk.exe")], cwd=root)
        return rc

    flags = ["-u"]
    if not update:
        flags = ["-I", "-L", label]
        if gpt:
            flags.append("-g")
        if secure_boot:
            flags.append("-s")
        if reserve_mb:
            flags += ["-r", str(reserve_mb)]
    cmd = ["bash", "Ventoy2Disk.sh", *flags, disk.ref]
    if not is_admin():
        cmd.insert(0, "sudo")
    print("Running:", " ".join(cmd))
    # Ventoy2Disk.sh asks for two y/n confirmations; we already confirmed with the user.
    return subprocess.run(cmd, cwd=root, input="y\ny\n", text=True).returncode
