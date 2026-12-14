"""usb-toolkit command line."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import catalog, devices, fetcher, util, ventoy
from .catalog import ROOT, TIERS
from .resolvers import ResolveError, resolve

DEFAULT_DEST = ROOT / "downloads"
CACHE = ROOT / ".cache"


def _csv(v: str | None) -> list[str] | None:
    return [x.strip() for x in v.split(",") if x.strip()] if v else None


def _selection(args) -> list[dict]:
    return catalog.select(catalog.load(), args.profile, _csv(args.only),
                          _csv(args.category), _csv(args.skip))


def cmd_list(args) -> int:
    items = _selection(args)
    last = None
    for it in sorted(items, key=lambda i: (i["category"], i["name"].lower())):
        if it["category"] != last:
            last = it["category"]
            print(f"\n== {last} ==")
        kind = it["source"]["type"]
        print(f"  {it['id']:<22} {it['tier']:<9} {it.get('size_gb', 0):>5.1f} GB  {it['name']}"
              + ("  [manual]" if kind == "manual" else ""))
    print(f"\n{len(items)} items, ~{catalog.total_gb(items):.0f} GB")
    return 0


def cmd_devices(args) -> int:
    disks = devices.list_disks(args.all)
    if not disks:
        print("No removable USB disks found (use --all to show every disk).")
        return 1
    for d in disks:
        flags = ("USB " if d.usb else "") + ("SYSTEM " if d.system else "") + \
                ("has-Ventoy" if d.has_ventoy else "")
        print(f"  {d.ref:<14} {util.human(d.size):>9}  {d.model:<30} {flags}")
    return 0


def _choose_disk(args) -> devices.Disk:
    disks = devices.list_disks()
    if args.device:
        match = [d for d in disks if d.ref.lower() == args.device.lower()]
        if not match:
            sys.exit(f"{args.device} is not a removable, non-system USB disk "
                     f"(see `devices`). Refusing.")
        return match[0]
    if not disks:
        sys.exit("No removable USB disks found. Plug one in or pass --device.")
    for i, d in enumerate(disks, 1):
        print(f"  {i}) {d.ref}  {util.human(d.size)}  {d.model}")
    pick = input("Select disk number: ").strip()
    if not pick.isdigit() or not 1 <= int(pick) <= len(disks):
        sys.exit("Cancelled.")
    return disks[int(pick) - 1]


def cmd_ventoy(args) -> int:
    disk = _choose_disk(args)
    action = "UPDATE Ventoy on (data is kept)" if args.update else "ERASE EVERYTHING on"
    print(f"\nAbout to {action}:\n  {disk.ref}  {util.human(disk.size)}  {disk.model}")
    if disk.has_ventoy and not args.update:
        print("  This disk already has Ventoy; use --update to keep your ISOs.")
    if not args.yes:
        if input(f"Type '{disk.confirm_text}' to continue: ").strip() != disk.confirm_text:
            sys.exit("Confirmation did not match; nothing was changed.")
    rc = ventoy.install(CACHE, disk, update=args.update, secure_boot=not args.no_secure_boot,
                        gpt=not args.mbr, reserve_mb=args.reserve_mb, label=args.label)
    print("Ventoy done." if rc == 0 else f"Ventoy installer exited with code {rc}.")
    return rc


def _dest(args) -> Path:
    if args.stick:
        mount = devices.find_ventoy_mount()
        if not mount:
            sys.exit("No mounted Ventoy partition found. Mount it or use --dest PATH.")
        print(f"Using Ventoy partition at {mount}")
        return mount
    return Path(args.dest).expanduser() if args.dest else DEFAULT_DEST


def cmd_download(args) -> int:
    items = _selection(args)
    dest = _dest(args)
    dest.mkdir(parents=True, exist_ok=True)
    need = sum(i.get("size_gb", 0) for i in items if not i["source"]["type"] == "manual")
    free = shutil.disk_usage(dest).free / 1e9
    print(f"{len(items)} items, up to ~{need:.0f} GB; {free:.0f} GB free at {dest}")
    if need > free and not args.yes:
        if input("Probably not enough space. Continue anyway? [y/N] ").lower() != "y":
            return 1
    state = fetcher.load_state(dest)
    counts = {"ok": 0, "current": 0, "manual": 0, "failed": 0}
    manual: list[tuple[dict, dict]] = []
    for it in items:
        status, info = fetcher.fetch_item(it, dest, state, CACHE, args.force)
        counts[status] += 1
        if info:
            manual.append((it, info))
    if manual:
        lines = [f"{it['name']}: {m['url']}" + (f"  ({m['note']})" if m.get("note") else "")
                 for it, m in manual]
        (dest / "MANUAL_DOWNLOADS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\nManual downloads (also saved to MANUAL_DOWNLOADS.txt):")
        print("  " + "\n  ".join(lines))
        if args.open_manual:
            for _, m in manual:
                webbrowser.open(m["url"])
    print(f"\nDone: {counts['ok']} downloaded, {counts['current']} up to date, "
          f"{counts['manual']} manual, {counts['failed']} failed.")
    return 1 if counts["failed"] else 0


def cmd_verify(args) -> int:
    bad = fetcher.verify(_dest(args), {i["id"]: i for i in catalog.load()})
    print("All good." if not bad else f"{bad} problem(s).")
    return 1 if bad else 0


def cmd_sync(args) -> int:
    src = Path(args.src).expanduser() if args.src else DEFAULT_DEST
    if not (src / fetcher.STATE_NAME).exists():
        sys.exit(f"Nothing to sync: no downloads state in {src}")
    mount = devices.find_ventoy_mount()
    if not mount:
        sys.exit("No mounted Ventoy partition found.")
    n = 0
    for f in sorted(p for p in src.rglob("*") if p.is_file() and p.suffix != ".part"):
        target = mount / f.relative_to(src)
        if target.exists() and target.stat().st_size == f.stat().st_size:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"copy {f.relative_to(src)}")
        shutil.copyfile(f, target)
        n += 1
    print(f"Copied {n} file(s) to {mount}")
    return 0


def cmd_configure(args) -> int:
    """Write ventoy/ventoy.json with friendly menu names for every ISO in the state file."""
    root = _dest(args)
    names = {i["id"]: i["name"] for i in catalog.load()}
    aliases = []
    for iid, e in sorted(fetcher.load_state(root).items()):
        if e["file"].lower().endswith((".iso", ".img")) and e["file"].startswith("ISO/"):
            aliases.append({"image": "/" + e["file"], "alias": names.get(iid, iid)})
    path = root / "ventoy" / "ventoy.json"
    path.parent.mkdir(exist_ok=True)
    cfg = json.loads(path.read_text()) if path.exists() else {}
    cfg["menu_alias"] = aliases
    cfg.setdefault("control", [{"VTOY_DEFAULT_SEARCH_ROOT": "/ISO"}])
    path.write_text(json.dumps(cfg, indent=2))
    print(f"Wrote {path} with {len(aliases)} menu entries.")
    return 0


def _check_one(it: dict):
    try:
        res = resolve(it, CACHE)
    except ResolveError as e:
        return it, "RESOLVE-FAIL", str(e)
    if res.manual:
        return it, "manual", res.manual["url"]
    try:
        code, size = util.probe(res.url)
    except Exception as e:
        return it, "NET-FAIL", f"{res.url} ({e})"
    ok = code in (200, 206)
    note = f"{res.filename} {util.human(size) if size else '?'}" + \
           ("" if res.checksum else "  [no checksum]")
    return it, "ok" if ok else f"HTTP {code}", note if ok else res.url


def cmd_check(args) -> int:
    items = _selection(args)
    bad = 0
    with ThreadPoolExecutor(4) as pool:
        for it, status, note in pool.map(_check_one, items):
            bad += status not in ("ok", "manual")
            print(f"{status:<13} {it['id']:<22} {note}")
    print(f"\n{bad} problem(s) of {len(items)} items.")
    return 1 if bad else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="usb-toolkit", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def selectors(sp):
        sp.add_argument("--profile", choices=TIERS, help="minimal | standard | full")
        sp.add_argument("--only", help="comma-separated item ids")
        sp.add_argument("--category", help="comma-separated categories")
        sp.add_argument("--skip", help="comma-separated item ids to skip")

    def location(sp):
        sp.add_argument("--dest", help=f"target folder (default: {DEFAULT_DEST})")
        sp.add_argument("--stick", action="store_true", help="use the mounted Ventoy partition")

    sp = sub.add_parser("list", help="show catalog items"); selectors(sp); sp.set_defaults(fn=cmd_list)
    sp = sub.add_parser("devices", help="list candidate USB disks")
    sp.add_argument("--all", action="store_true"); sp.set_defaults(fn=cmd_devices)

    sp = sub.add_parser("ventoy", help="install or update Ventoy on a USB disk")
    sp.add_argument("--device", help="e.g. /dev/sdb (Linux) or disk number (Windows)")
    sp.add_argument("--update", action="store_true", help="non-destructive upgrade")
    sp.add_argument("--no-secure-boot", action="store_true")
    sp.add_argument("--mbr", action="store_true", help="MBR instead of GPT")
    sp.add_argument("--reserve-mb", type=int, default=0, help="free space left at disk end")
    sp.add_argument("--label", default="Ventoy")
    sp.add_argument("--yes", action="store_true", help="skip the typed confirmation")
    sp.set_defaults(fn=cmd_ventoy)

    sp = sub.add_parser("download", help="download a profile or selection"); selectors(sp); location(sp)
    sp.add_argument("--force", action="store_true", help="re-download even if current")
    sp.add_argument("--open-manual", action="store_true", help="open manual-download pages in browser")
    sp.add_argument("--yes", action="store_true"); sp.set_defaults(fn=cmd_download)

    sp = sub.add_parser("verify", help="re-check downloaded files"); location(sp); sp.set_defaults(fn=cmd_verify)
    sp = sub.add_parser("sync", help="copy ./downloads onto the Ventoy stick")
    sp.add_argument("--src"); sp.set_defaults(fn=cmd_sync)
    sp = sub.add_parser("configure", help="write ventoy.json menu names"); location(sp)
    sp.set_defaults(fn=cmd_configure)
    sp = sub.add_parser("check", help="resolve every URL and probe it (no download)")
    selectors(sp); sp.set_defaults(fn=cmd_check)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
