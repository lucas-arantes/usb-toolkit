# usb-toolkit

One script to turn a USB stick into a daily-driver tinkering kit: installs [Ventoy](https://www.ventoy.net),
then downloads Linux distros, Windows 10/11, rescue ISOs, common tools and drivers onto it.
Runs on **Linux and Windows**. Python 3.9+, standard library only (no `pip install`).

## Quick start

```bash
./run.sh devices                       # find your stick (Windows: run.bat devices)
./run.sh ventoy --device /dev/sdX      # install Ventoy (ERASES the disk; asks you to type the device name)
./run.sh download --profile standard --stick   # download straight onto the Ventoy partition
./run.sh configure --stick             # friendly menu names in ventoy/ventoy.json
```

Windows: use `run.bat` from an **Administrator** terminal for the `ventoy` step. On Windows the
disk reference is the disk number from `devices` (e.g. `--device 2`).

Prefer staging first? `./run.sh download --profile full` fills `./downloads`, then `./run.sh sync`
copies it to the stick.

## Profiles

| Profile  | Items | Approx. size | Contents |
|----------|------:|-------------:|----------|
| minimal  | 13 | ~19 GB | Mint, Debian netinst, Win 10 + 11, SystemRescue, GParted, Clonezilla, Memtest86+, 7-Zip, Notepad++, Rufus, Sysinternals, Firefox |
| standard | 41 | ~39 GB | + Ubuntu, Debian Live, Fedora, Arch, Hiren's BootCD PE, Rescuezilla, common Windows tools, browsers, VeraCrypt, KeePassXC, Etcher, driver links |
| full     | 65 | ~79 GB | + Ubuntu Server, Xubuntu, Tumbleweed, Pop!_OS, Rocky, Win 11 ARM64, ShredOS, remote-support/security tools, linux-firmware |

Sizes are estimates. `./run.sh list --profile standard` shows exactly what's included.
Select by hand with `--only id,id`, `--category linux,drivers`, `--skip id`.

## Commands

| Command | What it does |
|---------|--------------|
| `list` | Show catalog items (filter with the selectors above) |
| `devices` | List candidate USB disks (`--all` to show everything) |
| `ventoy` | Download, verify (sha256) and run Ventoy's installer. `--update` upgrades in place and keeps your files. Options: `--no-secure-boot`, `--mbr`, `--reserve-mb`, `--label` |
| `download` | Fetch a profile/selection; resumable, checksum-verified, skips what's current, replaces old versions. `--dest PATH`, `--stick`, `--force`, `--open-manual` |
| `verify` | Re-hash everything recorded in the download state |
| `sync` | Copy `./downloads` onto the mounted Ventoy partition |
| `configure` | Write `ventoy/ventoy.json` menu aliases for the ISOs present |
| `check` | Resolve every catalog URL and probe it (no download); use it to spot dead links |

## Safety

- `ventoy` only offers removable/USB disks and never a disk holding `/`, `/boot`, `/home`, or the Windows system/boot disk.
- Wiping requires typing the device name back (`--yes` skips this; use with care).
- Checksums are verified where the vendor publishes them; items without a published checksum are
  marked "unverified" in the output and `check`.

## Things that are manual

Some downloads can't be scripted (login/form pages, per-hardware drivers, torrent-only ISOs).
Those are listed as `[manual]` and written to `MANUAL_DOWNLOADS.txt` in the download folder
(`--open-manual` opens them in your browser): NVIDIA/AMD/Intel/Realtek drivers, Kali, Tails,
Zorin, Manjaro, EndeavourOS, Kaspersky Rescue Disk, Snappy Driver Installer, HWiNFO, CPU-Z, etc.

**Windows ISOs** are requested from Microsoft's own servers through
[Fido](https://github.com/pbatard/Fido) (needs PowerShell: built into Windows, `pwsh` on Linux).
Without PowerShell they fall back to manual download links. The links Microsoft hands out expire
after about 24 hours and the ISOs aren't activated.

## Customising

Everything lives in [`catalog.json`](catalog.json): add, remove or retier items there. Source types:
`direct`, `github` (latest release asset by regex), `scrape` (follow regex matches through pages to
find "latest"), `json`, `fido`, `manual`. Run `./run.sh check --only your-new-id` to test an entry.

## Development

```bash
python3 -m unittest discover -s tests -t .
./run.sh check          # network check of every catalog entry
```

## Status / known gaps

- Verified on Linux: catalog resolution, downloads, resume/skip, checksums, Ventoy fetch/extract, `configure`.
- Not yet exercised on real hardware: the actual Ventoy install step on Linux, and everything Windows-specific
  (Ventoy CLI call, PowerShell disk detection, Fido). Try `ventoy` on a spare stick first.
- Ventoy persistence files and Windows unattended-install config are not generated yet.
