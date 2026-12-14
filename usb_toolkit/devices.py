"""Enumerate USB disks and find the mounted Ventoy data partition (Linux + Windows)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .util import IS_WINDOWS

SYSTEM_MOUNTS = {"/", "/boot", "/boot/efi", "/efi", "/home", "/usr", "/var", "[SWAP]"}


@dataclass
class Disk:
    ref: str            # /dev/sdb  or  PhysicalDrive number as a string on Windows
    model: str
    size: int
    usb: bool
    system: bool
    mounts: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)

    @property
    def has_ventoy(self) -> bool:
        return any(l in ("VTOYEFI", "Ventoy") for l in self.labels)

    @property
    def confirm_text(self) -> str:
        return self.ref if not IS_WINDOWS else f"disk {self.ref}"


def _truthy(v) -> bool:
    return str(v).lower() in ("1", "true")


def _lsblk() -> list[dict]:
    cols = "NAME,PATH,SIZE,TYPE,RM,HOTPLUG,TRAN,MODEL,VENDOR,LABEL,FSTYPE,MOUNTPOINTS"
    for c in (cols, cols.replace("MOUNTPOINTS", "MOUNTPOINT")):
        r = subprocess.run(["lsblk", "-J", "-b", "-o", c], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)["blockdevices"]
    raise RuntimeError("lsblk failed: " + r.stderr.strip())


def _walk(dev: dict):
    yield dev
    for c in dev.get("children", []) or []:
        yield from _walk(c)


def _mounts(dev: dict) -> list[str]:
    m = dev.get("mountpoints") or [dev.get("mountpoint")]
    return [x for x in m if x]


def _ps() -> str:
    exe = shutil.which("powershell") or shutil.which("pwsh")
    if not exe:
        raise RuntimeError("PowerShell not found")
    return exe


def _ps_json(script: str) -> list[dict]:
    r = subprocess.run([_ps(), "-NoProfile", "-Command", script], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    data = json.loads(r.stdout) if r.stdout.strip() else []
    return data if isinstance(data, list) else [data]


def list_disks(include_all: bool = False) -> list[Disk]:
    disks: list[Disk] = []
    if IS_WINDOWS:
        for d in _ps_json("Get-Disk | Select-Object Number,FriendlyName,Size,BusType,IsSystem,"
                          "IsBoot | ConvertTo-Json -Compress"):
            disks.append(Disk(ref=str(d["Number"]), model=d["FriendlyName"] or "", size=int(d["Size"]),
                              usb=str(d["BusType"]).upper() == "USB",
                              system=bool(d["IsSystem"] or d["IsBoot"])))
    else:
        for dev in _lsblk():
            if dev.get("type") != "disk":
                continue
            parts = list(_walk(dev))
            mounts = [m for p in parts for m in _mounts(p)]
            usb = dev.get("tran") == "usb" or _truthy(dev.get("rm")) or _truthy(dev.get("hotplug"))
            disks.append(Disk(
                ref=dev["path"],
                model=f"{(dev.get('vendor') or '').strip()} {(dev.get('model') or '').strip()}".strip(),
                size=int(dev["size"]), usb=usb,
                system=any(m in SYSTEM_MOUNTS for m in mounts),
                mounts=mounts, labels=[p["label"] for p in parts if p.get("label")]))
    return [d for d in disks if include_all or (d.usb and not d.system)]


def find_ventoy_mount() -> Path | None:
    """Return the mounted Ventoy data partition, mounting it via udisks if needed (Linux)."""
    if IS_WINDOWS:
        for v in _ps_json("Get-Volume -FileSystemLabel Ventoy | Select-Object DriveLetter "
                          "| ConvertTo-Json -Compress"):
            if v.get("DriveLetter"):
                return Path(f"{v['DriveLetter']}:\\")
        return None
    for dev in _lsblk():
        for p in _walk(dev):
            if p.get("label") == "Ventoy":
                if _mounts(p):
                    return Path(_mounts(p)[0])
                if shutil.which("udisksctl"):
                    r = subprocess.run(["udisksctl", "mount", "-b", p["path"]],
                                       capture_output=True, text=True)
                    m = re.search(r" at (.+?)\.?\s*$", r.stdout.strip())
                    if r.returncode == 0 and m:
                        return Path(m.group(1))
    return None
