# usb-toolkit

A command-line tool that prepares a multiboot USB stick. It installs [Ventoy](https://www.ventoy.net) and downloads Linux distributions, Windows 10/11, rescue ISOs, common utilities, and drivers onto the stick.

It runs on Linux and Windows and requires Python 3.9 or later. It uses only the standard library, so there are no packages to install.

## Quick start

```bash
./run.sh devices
./run.sh ventoy --device /dev/sdX
./run.sh download --profile standard --stick
./run.sh configure --stick
```

1. `devices` lists candidate USB disks.
2. `ventoy` installs Ventoy. This erases the target disk and requires you to type the device name to confirm.
3. `download` fetches the selected profile onto the mounted Ventoy partition.
4. `configure` writes friendly menu names to `ventoy/ventoy.json`.

On Windows, use `run.bat` and run the `ventoy` step from an Administrator terminal. Identify the disk by the number shown by `devices` (for example, `--device 2`).

To stage files before writing them to the stick, run `./run.sh download --profile full` to fill `./downloads`, then `./run.sh sync` to copy them to the mounted Ventoy partition.

## Profiles

Each profile includes the smaller ones.

| Profile  | Items | Approx. size | Contents |
|----------|------:|-------------:|----------|
| minimal  | 13 | 19 GB | Linux Mint, Debian netinst, Windows 10 and 11, SystemRescue, GParted, Clonezilla, Memtest86+, 7-Zip, Notepad++, Rufus, Sysinternals, Firefox |
| standard | 41 | 39 GB | Adds Ubuntu, Debian Live, Fedora, Arch, Hiren's BootCD PE, Rescuezilla, common Windows tools and browsers, VeraCrypt, KeePassXC, balenaEtcher, driver links |
| full     | 65 | 79 GB | Adds Ubuntu Server, Xubuntu, openSUSE Tumbleweed, Pop!_OS, Rocky Linux, Windows 11 ARM64, ShredOS, remote-support and security tools, linux-firmware |

Sizes are estimates. `./run.sh list --profile standard` shows the exact contents of a profile. To select items directly, use `--only id,id`, `--category linux,drivers`, or `--skip id`.

## Commands

| Command | Description |
|---------|-------------|
| `list` | Show catalog items, filtered by the selectors above. |
| `devices` | List candidate USB disks. `--all` lists every disk. |
| `ventoy` | Download Ventoy, verify its SHA-256 checksum, and run its installer. `--update` upgrades in place and keeps existing files. Other options: `--no-secure-boot`, `--mbr`, `--reserve-mb`, `--label`. |
| `download` | Fetch a profile or selection. Downloads are resumable and checksum-verified. Current files are skipped and outdated versions are replaced. Options: `--dest PATH`, `--stick`, `--force`, `--open-manual`. |
| `verify` | Re-hash every file recorded in the download state. |
| `sync` | Copy `./downloads` to the mounted Ventoy partition. |
| `configure` | Write `ventoy/ventoy.json` menu aliases for the ISOs present. |
| `check` | Resolve and probe every catalog URL without downloading, to find dead links. |

## Safety

- `ventoy` offers only removable USB disks. It never offers a disk that holds `/`, `/boot`, or `/home`, or the Windows system or boot disk.
- Wiping a disk requires typing the device name. `--yes` skips this confirmation.
- Checksums are verified where the vendor publishes them. Items without a published checksum are reported as unverified in the `download` and `check` output.

## Manual downloads

Some items cannot be automated: those behind login or form pages, hardware-specific drivers, and torrent-only ISOs. They are marked `[manual]` in `list`. `download` writes their links to `MANUAL_DOWNLOADS.txt` in the destination folder, and `--open-manual` opens them in a browser.

Manual items include the NVIDIA, AMD, Intel, and Realtek drivers, Kali, Tails, Zorin, Manjaro, EndeavourOS, Kaspersky Rescue Disk, Snappy Driver Installer, HWiNFO, and CPU-Z.

### Windows ISOs

Windows ISOs are requested from Microsoft's servers through [Fido](https://github.com/pbatard/Fido). This requires PowerShell, which is built into Windows and available as `pwsh` on Linux. Without PowerShell, the tool falls back to manual download links. The links Microsoft issues expire after about 24 hours, and the ISOs are not activated.

## Customization

All items are defined in [`catalog.json`](catalog.json). Add, remove, or change the tier of an item there. The supported source types are:

- `direct`: a fixed URL.
- `github`: the latest release asset matching a regular expression.
- `scrape`: follows regular-expression matches through one or more pages to find the latest file.
- `json`: reads a URL from a JSON API response.
- `fido`: a Windows ISO requested through Fido.
- `manual`: a page the user opens in a browser.

To test a new entry, run `./run.sh check --only your-new-id`.

## Development

```bash
python3 -m unittest discover -s tests -t .
./run.sh check
```

The second command checks every catalog entry over the network.

## Verification status

Tested on Linux: catalog resolution, downloads, resume and skip logic, checksum verification, Ventoy download and extraction, and `configure`.

Not yet tested on real hardware: the Ventoy installation step on Linux, and all Windows-specific code (the Ventoy CLI call, PowerShell disk detection, and Fido). Run `ventoy` on a spare stick first.

Not implemented: Ventoy persistence files and Windows unattended-install configuration.
