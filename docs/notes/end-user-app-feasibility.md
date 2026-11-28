# End-user app: feasibility analysis

Status: analysis only, 2026-11-28. Nothing here is implemented. Owner decisions are listed in
section 11.

Goal: one Windows app that people **without hardware knowledge, and without a paid AI plan**, can
use to:

1. check their capture card;
2. measure its latency;
3. back up its firmware;
4. apply our genlock patch, when their card and firmware build are supported;
5. restore the backup.

When the chip is a MacroSilicon MS2130/MS2131 but the firmware build is not supported, the app helps
the user open a GitHub issue in this repository with what we need to support that build later.

Summary of the recommendation:

- **One native C++20 Win32 app**, a step-by-step wizard, no runtime to install, no admin rights,
  about 1–3 MB, signed through SignPath Foundation, published on GitHub Releases with checksums and
  build attestations from CI.
- **Ship it in phases.** Phase 1 (check, measure, backup, report) has **no flash-write code in the
  binary at all** and can start now. The writer (patch and restore) ships only after FW4.4 passes on
  the reference card, the restore path has been proven on that card, and at least one more card of
  the same build has been tested.
- **The vendor firmware never leaves the user's PC.** The app patches the user's own backup, only
  when its SHA-256 matches a known stock build, and only with patch definitions that contain our own
  code.

---

## 1. What exists today and what the app reuses

| Part | State | Role in the app |
|---|---|---|
| `src/probe` (`lowlat-probe`, C++20, MF + DirectShow, D3D11 generator, CSV/JSON) | Works, v0.4.0, CI builds it | Measurement engine: link it as a library, not as a separate exe |
| `tools/usb-probe/uvcdump.ps1` + `uvcparse.py` | Works; the user must find the hub instance and port by hand | Rewrite in C++ (SetupAPI + `IOCTL_USB_GET_NODE_CONNECTION_*`), find the port automatically |
| `tools/fw-probe/hid_readonly_probe.py` | `B5` reads only | Card check |
| `tools/fw-probe/flash_backup.py` | Double `F7` read, refuses `F8`/`FE`, refuses while streaming | Backup |
| `tools/fw-probe/flash_write.py` + `test_flash_write.py` | Offline tests on a mock card; **never run on the card**; the latest review found that a HID error after the erase escapes as a traceback with exit code 1 (being fixed in another session) | Reference for the app's writer |
| `tools/fw-probe/patch_genlock.py` + `sim8051.py` + `test_genlock.py` | Builds FW4.1/4.1b/4.2 images for one build (`Apr 09 2025`, SHA-256 `22c054b0…`) | Offline tool that produces the **patch definitions** the app ships (section 4.3); the app itself needs no assembler |
| `.github/ISSUE_TEMPLATE/card-report.yml` | Exists (card name, VID/PID, descriptors, latency, PC) | Kept for "how does my card perform"; a new `firmware-report.yml` is added for unsupported builds (section 6) |
| `.github/workflows/build.yml` | Build + test + artifact upload on Windows 2022 | Extend with a release job (section 3) |

Facts that shape the design:

- The HID interface needs no driver and no admin rights: Windows' inbox `HidUsb` driver serves it,
  and every Python tool ran as a normal user.
- Reading the firmware build needs a flash read. The header and build string are not in XDATA
  (`B5` cannot see them, see FW4.0), so "which build do I have?" is answered by the backup step, not
  by the check step. The backup sends volatile pin-mux writes (`0xF01F`, SFR P2/P3), lost on
  re-plug; the check step sends only `B5`.
- In our image everything after the code and its 4 checksum bytes is `0xFF`. The EDID and the
  product string (`HD TO USB`) sit inside the code area. Two cards with the same build and the same
  vendor customisation therefore have the same SHA-256, which is what makes a SHA-256 whitelist
  work. A vendor that changes only the product name or the EDID produces a new SHA-256, and so a new
  "unsupported build".
- The XDATA chip ID `0xF800` reads `0x00` on both MS2130 and MS2131 (ms-tools), so it cannot tell
  them apart. The USB VID/PID can, together with a flash read.
- Measuring latency needs the loopback: a second GPU output cabled to the card's HDMI input. Without
  it the app can only do "capture only" (frame rate, frame intervals, slips), for example with the
  console connected.

---

## 2. Architecture and stack

### Options

| | A. Native C++ (Win32 wizard) | B. Python frozen (PyInstaller/Nuitka) + small GUI | C. .NET 8 (WinForms/WPF) calling both |
|---|---|---|---|
| Reuse | `src/probe` directly; port ~400 lines of HID/flash logic from Python | Python tools directly; `lowlat-probe` as a bundled exe | Both as child processes or P/Invoke; port nothing at first |
| Size | ~1–3 MB, one exe, static CRT | 10–30 MB (Python runtime + tkinter/Qt) | ~60–150 MB self-contained, or a .NET runtime install |
| Antivirus false positives | Lowest: signed native exe, no packer | **High**: PyInstaller onefile and Nuitka bootloaders are a known heuristic trigger; a flasher flagged as malware destroys trust | Medium: self-contained single-file extraction is sometimes flagged |
| Runtime to install | None | None (bundled) | None if self-contained, otherwise .NET Desktop Runtime |
| UI quality / accessibility | Native common controls, Narrator works, DPI-aware with a manifest | tkinter looks dated; PySide6 adds ~50 MB and LGPL obligations | Good (WinForms/WPF); WinForms/WPF do not support NativeAOT |
| Localisation | Resource string tables or a small key→string table | gettext | `.resx` |
| Maintenance | One language for app and probe; two implementations of the flash protocol (Python for research, C++ for the app) unless tests tie them together | Two languages in one product, three processes | Three languages (C#, C++, Python) |
| Licence | MIT, no third-party UI code | MIT + PSF; PySide6 would be LGPL (dynamic linking, fine but a duty) | MIT (.NET is MIT) |

### Recommendation: A, a native C++ app

- One exe the user downloads and runs, `asInvoker` (no UAC prompt), no installer needed for
  phase 1. A zip and, later, a winget manifest.
- Layout (fits PLAN.md section 7):
  - `src/core/hid/`: device discovery (SetupAPI), HID feature reports, `B5`/`C5` reads, flash read;
    write commands live in a separate target that phase 1 does not link;
  - `src/core/fw/`: image parsing (`3C C3`, code length, checksums, build string), SHA-256 (Windows
    CNG `BCryptHash`, no crypto library), whitelist, patch application;
  - `src/core/usbdesc/`: the `uvcdump` + `uvcparse` port;
  - `src/probe/`: unchanged, split into a library plus the existing CLI;
  - `src/app/`: the wizard (Win32 property-sheet pages, `TaskDialogIndirect` for warnings).
- The Python tools stay as the research and expert CLI. They are the reference the C++ port is
  tested against: the Python mock card in `test_flash_write.py` records the exact HID command
  sequence for a given image; a CI test replays the same scenarios through the C++ writer and
  requires a byte-identical sequence (golden transcripts). The same for the image checks: both
  implementations run on the same test vectors (synthetic images, never the vendor firmware).
- No Qt, no WinUI 3: WinUI 3 needs the Windows App SDK runtime and packaging; Qt adds tens of MB and
  LGPL duties for a UI that is a linear wizard of 8–10 pages.
- The OBS plugin (GPL-2.0-or-later) stays a separate folder and is not linked into the app.

Effort of the port: the HID transport and flash reader are ~150 lines of Python; the writer ~250;
the image checks ~80. In C++ that is a few days, the tests are most of the work.

---

## 3. Distribution and trust

- **GitHub Releases only**, from a tag on `main` (gitflow). No other download site, so there is one
  place to check. The README and the app's About page say so, and warn that copies elsewhere may be
  modified.
- **Builds only in CI** (`release.yml`, on `windows-2022`, triggered by a `v*` tag): configure,
  build, all tests (C++ and Python offline tests), then sign and upload. Nothing built on a personal
  PC is published.
- **Reproducibility:** pin the MSVC toolset and Windows SDK in the preset, use `/Brepro` and
  deterministic link flags, record the toolset version in the release notes. A fully bit-identical
  MSVC build is hard; the realistic target is "same source + same toolset gives the same exe", which
  is checked by building twice in CI and comparing hashes before signing.
- **Build provenance:** `actions/attest-build-provenance` (free for public repositories) ties the
  exe to the commit and the workflow run; `gh attestation verify` checks it.
- **Code signing (PLAN.md F6):** apply to the **SignPath Foundation** programme (free for open
  source; they sign artifacts that come from a CI build of a public repository, with their own
  certificate and policies). Apply once phase 1 works. Until it is accepted, releases are unsigned
  and the README says how to check the SHA-256.
- **SmartScreen:** a new exe, signed or not, shows "Windows protected your PC" until it gains
  reputation; since 2024 an EV certificate no longer skips this. Signing still matters: the warning
  names a publisher, and reputation accumulates on the certificate instead of resetting with every
  release. The README needs a short "SmartScreen warning: More info → Run anyway, only if you
  downloaded it from our Releases page and the checksum matches" section in pt-BR and English.
- **Checksums:** `SHA256SUMS.txt` in every release; the app shows its own SHA-256 on the About page.
- **Antivirus:** no packer (no UPX), no self-extraction, no download of code at run time, a version
  resource with the project name, and submit each release to Microsoft's false-positive portal if
  Defender flags it.

---

## 4. Firmware legality and safety model

### 4.1 What is never distributed

- The vendor firmware, whole or in part. Not in the repo, not in releases, not in issues, not in the
  app. `/fw-backup/` stays gitignored.
- Patch definitions contain **only our own bytes** (the genlock routine and the hook instruction)
  plus offsets and hashes. Where the app must check that the original bytes at an offset are what we
  expect, the definition carries the SHA-256 of that region, not the bytes.

This is danilobreda's model: the user makes their own backup, and the patch tool applies to it only
after a SHA-256 match. It is the same model this repo already follows (`patch_genlock.py` refuses
any backup but `22c054b0…`). It keeps the project from redistributing code whose licence is
unknown. It is not legal advice; if the app becomes widely used, the owner may want a lawyer to
read section 8.

### 4.2 Whitelist of stock builds

A stock build is identified by the SHA-256 of the full 64 KB backup, and cross-checked by the build
string (file `0x4C`), the code length (header `2..3`) and both checksums. The app accepts an image
for patching only when all of these match one whitelist entry.

```json
{
  "schema": 1,
  "stock": {
    "sha256": "22c054b0cd8635267b654287e861d0f5abee19e323b51ef964b28170545eba9b",
    "chip": "MS2131", "usb": ["345F:2131"],
    "build": "Apr 09 2025", "code_len": "0xf4c7",
    "reference_card": "8x Tech 4K USB 3.0 (Mercado Livre)",
    "status": "supported | beta | analysing | unsupported"
  }
}
```

Each supported build needs its own patch: the hook address (`0x5110` in ours), the stock routine it
chains to (`0xb525`), the htotal base variable (`0x1BC1`), the Timer 1 streak counters
(`0x1C42`/`0x1C45`), the input record (`0x22B3`) and the free area all move between builds. The
hardware registers (`0xE160`, `0xF1AC`, `0xF620/22/23`) do not.

### 4.3 Patch definitions

Produced offline by `patch_genlock.py` (extended with a `definition` mode) by someone who has the
stock image, reviewed in a pull request, and stored as `firmware/patches/<stock-sha256>/<patch-id>.json`:

```json
{
  "schema": 1,
  "patch_id": "genlock-v2",
  "stock_sha256": "22c054b0…",
  "result_sha256": "…",
  "new_code_len": "0xf85a",
  "edits": [
    {"offset": "0x5140", "region_sha256": "<sha256 of the 3 stock bytes>", "bytes": "12 f4 c7"},
    {"offset": "0xf4f7", "region_sha256": "<sha256 of the old checksum bytes + 0xFF area>", "bytes": "<routine, our code>"}
  ],
  "recompute_checksums": true,
  "tested": [{"card": "reference", "date": "…", "loopback_mean_ms": …, "soak_h": 1}],
  "min_app_version": "0.6.0"
}
```

(Offsets above are illustrative; file offsets are code addresses + `0x30`.)

The app applies the edits to the backup in memory, recomputes the checksums, and **refuses unless
the result's SHA-256 equals `result_sha256`**. Because the stock image and the edits are fixed, the
author of the definition knows that hash in advance; a match proves the patched image is exactly the
one that was tested.

**Versioning and updates:** the definitions are compiled into the signed exe (generated header from
the JSON at build time). A new build or a patch fix means a new app release. This keeps the trust
anchor in one place (the signature and the attestation) and needs no update server. Fetching
definitions at run time would need its own signature scheme (for example an ed25519 key kept
offline) and is not worth it while there are one or two builds. The app checks GitHub Releases for
a newer version only when the user clicks "check for updates" (no background network traffic).

### 4.4 What the app writes

Only two kinds of image, both checked before the write:

- a patched image whose SHA-256 equals a definition's `result_sha256`;
- the user's own backup, whose SHA-256 is recorded in the app's backup manifest (section 5.1).

No "open any .bin and flash it" button. Experts keep the Python tools for that.

---

## 5. Safety interlocks for non-experts

### 5.1 Backup

- Two full `F7` reads that must be identical (as `flash_backup.py`), then parse and verify the
  image (signature, code length, checksums).
- Saved in **two places**: `%LOCALAPPDATA%\lowlat-capture\backups\<date>-<sha8>.bin` and a second
  folder the user picks, suggested as Documents or a USB stick, with a `manifest.json` (SHA-256,
  build, code length, card VID/PID, date). Each copy is read back and hashed after saving.
- Before any write, both copies are read and hashed again. If either is missing or differs, the
  write is refused until the user makes a new backup.
- The app tells the user: keep this file, do not share it (it is the manufacturer's firmware); share
  only its SHA-256.
- Backups are never overwritten; the stock backup is marked as such in the manifest and cannot be
  deleted from the app.

### 5.2 Preconditions checked before a write (all must pass)

| Check | How | If it fails |
|---|---|---|
| Card found in normal mode (`345F:2131`) or ROM mode (`534D:2130`) | SetupAPI, HID interface 4 | Stop |
| No app is capturing | `0xF1AC` (output frame counter) not moving over 0.5 s; also try to open the camera exclusively for a moment | "Close OBS, PushFPS, Veyra, Camera" |
| Current flash = expected | Double read, SHA-256 equals the backup (restore) or the stock build (patch) | Stop, nothing written |
| Backup copies OK | Section 5.1 | Stop |
| On AC power | `GetSystemPowerStatus`: `ACLineStatus = 1`; refuse on battery even if charged | "Plug in the charger" |
| No sleep, no display-off during the write | `SetThreadExecutionState(ES_CONTINUOUS \| ES_SYSTEM_REQUIRED \| ES_DISPLAY_REQUIRED)`; also `PowerCreateRequest` | Always set |
| No pending restart | Windows Update reboot-pending keys; warn if a restart is scheduled soon | Ask to restart first |
| Card on a direct port | Parent device is a root hub (warn if behind an external hub) | Warning, not a block |
| Disclaimer accepted for this action | Section 8, per write, not once per install | Stop |
| Typed confirmation | The user types `ACEITO O RISCO` (pt-BR) or `I ACCEPT THE RISK` (en) | Stop |

### 5.3 During the write

- Full-window red screen: **"NÃO DESCONECTE A PLACA / DO NOT UNPLUG THE CARD"**, progress per page,
  no Cancel button, close button disabled (`WM_CLOSE` ignored, `WM_QUERYENDSESSION` answered with
  `ShutdownBlockReasonCreate` so a logoff or shutdown asks the user first).
- The writer follows `flash_write.py`: `FE` erase (never `FF`), poll until erased, program the used
  pages, full read-back compare, 3 attempts, then restore the content read at the start (3
  attempts).
- **Any error after the erase starts is not "nothing written".** A HID error, a timeout or a crash
  of the worker puts the app in the "card not verified" state: keep retrying, then restore, and keep
  the red screen up. (This is the gap the latest review found in `flash_write.py`; the app's writer
  must not repeat it.)
- **Done in `flash_write.py`:** the header page goes last, and the `3C C3` signature is programmed
  only after a full read-back of everything else (page 0 is written twice, signature bytes left
  `FF` the first time). An interrupted write then leaves a flash without a valid signature instead
  of a valid header over a partial body. Whether the mask ROM then comes up as `534D:2130` is not
  tested. Not covered: power loss during the chip erase itself.
- **Also in `flash_write.py`, and the app's writer must do the same:** the firmware's `F8` byte
  counter (XDATA `0x0000/0x0001`) is not cleared by the setup report, only by a completed page
  program (`0x8F62`, clear at `0x9006`). A write cut off mid-page shifts every later page, including
  the restore. The writer realigns it on the erased flash before each attempt (zero reports into the
  spare last page until it is programmed, then erase again).

### 5.4 What happens if the user unplugs mid-write

Honest answer, shown in the app's help:

- While the card is powered, it keeps running the old firmware from RAM and answers HID, so as long
  as it stays plugged in, the app can retry and restore.
- If it loses power after the erase and before the read-back passes, it boots whatever is in the
  flash. With a broken image the chip should fall back to its mask ROM and appear as `534D:2130`,
  which accepts the same flash commands. **This is documented by ms-tools and danilobreda but has
  not been tested on any card in this project.**
- If the flash holds an image that looks valid but hangs before USB comes up, the card does not
  appear at all. Only an SPI programmer (CH341A + SOIC-8 clip) on the flash chip can recover it.
  The app cannot help, and says so.

### 5.5 Recovery mode

- At start the app looks for `534D:2130` (ROM mode). If found, it opens straight into "Recovery":
  pick a backup from the manifest (SHA-256 shown), confirm, write, verify.
- **ROM mode is untested in this project.** The recovery page says so. Phase 2 cannot claim it
  works until it has been tested on purpose (for example by an expert with an SPI programmer as a
  safety net, section 9).

### 5.6 Logging for support

- One log per session in `%LOCALAPPDATA%\lowlat-capture\logs\`: app version and SHA-256, Windows
  build, device IDs, every step and its result, SHA-256 of each image read or written, page counts,
  HID error codes, attempt numbers, exit state. No firmware bytes, no user name, no computer name
  (paths are written relative to the app folder or with `%USERPROFILE%` replaced).
- "Copy report" and "Open log folder" buttons. The firmware report (section 6) reuses it.

---

## 6. Unsupported build flow

Trigger: the backup parses as an MS2130/MS2131 image (signature, checksums OK) but its SHA-256 is
not in the whitelist, or the device is a known MacroSilicon VID/PID with a chip we have not seen.

### 6.1 What the app collects

| Item | Source |
|---|---|
| Card name | Typed by the user, plus the USB product string (`HD TO USB` on ours) |
| USB VID/PID, `bcdDevice`, link speed (SuperSpeed or not) | `uvcdump` port |
| UVC formats and frame sizes | `uvcparse` port (compact, one line per format) |
| Firmware build string, code length, checksums OK/bad | Backup header |
| SHA-256 of the backup | Backup |
| Fingerprint of known code patterns (optional, later): offsets where the patch's anchor patterns match, as numbers only | Local signature search in the backup |
| Windows build, USB host controller name, root hub or external hub | SetupAPI |
| `lowlat-probe` summary (mean, p5, p95, slips/min, backend, format) if a measurement was made | Probe JSON |
| App version | App |

### 6.2 What it never uploads

- The firmware image or any part of it (including hex dumps of regions).
- The USB serial number string (`iSerialNumber`), if present: removed before display.
- User name, computer name, file paths, IP, MAC, other USB devices, crash dumps.

The user sees the whole report text before anything leaves the PC, and the app sends nothing by
itself: the browser opens GitHub, and the user submits the issue with their own (free) GitHub
account.

### 6.3 How the issue is opened without a token

GitHub issue forms can be prefilled from the URL: `template=<file>` plus one query parameter per
field `id`, and `title=`:

```
https://github.com/eumarcodev/lowlat-capture/issues/new?template=firmware-report.yml
  &title=%5Bfirmware%5D+MS2131+build+%22Jul+22+2026%22+sha256+45a74613
  &card=...&vidpid=345F%3A2131&build=Jul+22+2026&code_len=0xf86b&sha256=45a74613...
```

- Keep the URL short: browsers accept long URLs, but GitHub rejects very long ones (the exact limit
  is not documented; test it, and stay under ~4,000 characters after encoding). The small fields go
  in the URL; the full report (descriptors, probe summary) is **copied to the clipboard** and the
  page asks the user to paste it into the "Report" field. The report is also saved as a `.txt`, for
  users without a GitHub account (they can post it in a community group or send it to someone who
  has one).
- No GitHub token in the app, no OAuth: nothing to leak and no account permissions to ask for.
- Before opening, the app searches nothing online; the issue title carries the SHA-256 prefix so
  maintainers can spot duplicates. A later version could link to a GitHub search URL
  (`is:issue <sha8>`) so the user can check first.
- The template's label (`firmware-report`) must exist in the repository, or GitHub drops it.

### 6.4 Issue template

Added with this analysis: `.github/ISSUE_TEMPLATE/firmware-report.yml`. Field `id`s match the URL
parameters above. The existing `card-report.yml` stays for performance reports of any card.

### 6.5 What happens after an issue arrives

Supporting a build needs the stock image of that build, which we do not want users to send. Options,
best first:

1. The maintainer gets that card (same listing) and makes their own backup.
2. A volunteer with that build runs the analysis locally with the expert tools (Ghidra export,
   `patch_genlock.py` ported to the new addresses) and contributes only the patch definition.
3. Signature search in the app (6.1, optional) narrows the anchors down without any bytes leaving
   the PC; useful to judge "is this build close to a supported one", not enough to build a patch.

Every new build then goes through the FW4.1 → FW4.4 steps on a card of that build before its
status becomes `beta`. The issue gets a status label (`analysing`, `needs-tester`, `beta`,
`supported`, `won't support`). No promise of support is made in the template.

---

## 7. User flow (wizard pages)

1. **Welcome**: what the app does and does not do; language pt-BR / English.
2. **Check**: finds the card, shows name, VID/PID, chip family, USB speed and port; warns on USB 2,
   external hubs, unknown chips. `B5` reads only.
3. **Measure** (optional): "loopback" (guided cabling with a picture, auto-detection of which GPU
   output feeds the card by drawing a pattern on each non-primary output) or "capture only" (any
   source). Result in plain words: "Your card adds about 41 ms (33–49 ms). Typical for this chip."
4. **Backup**: read twice, save in two places, show build and support status:
   - supported: go on to 5;
   - same chip, unknown build: go to the report page (section 6);
   - not an MS213x image: stop, nothing else is offered.
5. **Disclaimer** (section 8), explicit acceptance, per action.
6. **Patch**: expected gain stated honestly (from FW4.4 numbers on the reference card, for example
   "about 3–5 ms less on average and fewer stutters, measured on one card"), preconditions (5.2),
   typed confirmation, write screen (5.3), then "unplug, wait 5 s, plug back in", then a check that
   the card enumerates, and an offer to re-measure.
7. **Restore**: same interlocks, writes the stock backup.
8. **Recovery**: only when the card is in ROM mode (5.5).
9. **Report**: the unsupported-build flow, or a normal card report.

---

## 8. Disclaimer

Shown: on first start (short version), on the About page, and **before every firmware write** (full
version, scroll to the end, checkbox, then the typed confirmation). Consistent with the README
warning and the MIT licence. Not shown before check, measure or backup (read-only), except a one-line
note on the backup page that the backup sends temporary (volatile) settings to the card.

### pt-BR (primary)

> **AVISO IMPORTANTE: USE POR SUA CONTA E RISCO**
>
> Este programa pode **gravar a memória (firmware) da sua placa de captura**. Gravar firmware é uma
> operação arriscada. Uma imagem errada, uma queda de energia, um cabo ou porta USB com mau contato,
> desconectar a placa durante a gravação ou um erro no próprio programa podem **inutilizar a placa
> de forma permanente**. Uma placa nesse estado pode não ter conserto sem equipamento próprio (um
> gravador SPI) e conhecimento técnico.
>
> Este programa foi testado em **uma única placa** (a placa de referência indicada no projeto), com
> **um único build de firmware**. Placas com o mesmo chip podem ter outro firmware ou outro hardware,
> e não foram testadas. O modo de recuperação da placa (modo ROM) **nunca foi testado**.
>
> O autor e os colaboradores deste projeto **não têm responsabilidade NENHUMA** por qualquer dano,
> defeito, perda da placa, perda de dados, perda da garantia do fabricante ou qualquer outro prejuízo,
> direto ou indireto, causado pelo uso ou pelo mau uso deste programa. Não existe suporte garantido.
> O programa é gratuito, de código aberto e fornecido **"como está", sem garantia de nenhum tipo**,
> conforme a licença MIT.
>
> Ao continuar, você declara que:
> - entende que pode perder a placa e aceita esse risco;
> - é o dono da placa e tem o direito de alterá-la;
> - fez o backup indicado pelo programa e vai guardá-lo;
> - não vai desconectar a placa, desligar ou suspender o computador durante a gravação.
>
> Se tiver qualquer dúvida, **não continue**. A placa funciona normalmente sem este patch.
>
> Para continuar, digite **ACEITO O RISCO**.

### English

> **IMPORTANT WARNING: USE AT YOUR OWN RISK**
>
> This program can **write the memory (firmware) of your capture card**. Writing firmware is risky.
> A wrong image, a power cut, a loose USB cable or port, unplugging the card during the write, or a
> bug in this program can **make the card permanently unusable**. A card in that state may not be
> recoverable without special equipment (an SPI programmer) and technical skill.
>
> This program has been tested on **one single card** (the reference card named in the project),
> with **one single firmware build**. Cards with the same chip may have a different firmware or
> different hardware and have not been tested. The card's recovery mode (ROM mode) has **never been
> tested**.
>
> The author and the contributors of this project accept **NO responsibility whatsoever** for any
> damage, malfunction, loss of the card, loss of data, loss of the manufacturer's warranty, or any
> other direct or indirect harm caused by the use or misuse of this program. No support is
> guaranteed. The program is free, open source and provided **"as is", without warranty of any
> kind**, under the MIT licence.
>
> By continuing you confirm that:
> - you understand you may lose the card and you accept that risk;
> - you own the card and have the right to modify it;
> - you made the backup the program asked for and will keep it;
> - you will not unplug the card, or shut down or suspend the computer, during the write.
>
> If you are unsure, **do not continue**. The card works normally without this patch.
>
> To continue, type **I ACCEPT THE RISK**.

### Short version (first start, About page)

> pt-BR: As funções de verificar, medir e fazer backup só leem a placa. As funções de patch e
> restauração gravam o firmware e podem inutilizar a placa. Testado em uma única placa. Use por sua
> conta e risco: o autor não se responsabiliza por nenhum dano.
>
> en: Check, measure and backup only read the card. Patch and restore write the firmware and can
> make the card unusable. Tested on one single card. Use at your own risk: the author accepts no
> responsibility for any damage.

Note: a disclaimer limits liability but may not exclude it in every jurisdiction; the real
protection for users is the safety design above and honest numbers. Not legal advice.

---

## 9. Localisation

- pt-BR is the default when Windows' UI language is Portuguese, otherwise English; switchable on the
  first page.
- All strings in one table per language (`app/strings.pt-BR.json` / `.en.json` compiled in, or RC
  string tables), with keys, so a community member can review the Portuguese without reading code.
- Warnings, error messages and the report template are translated too. The issue body the app builds
  is **English field names with the user's free text as typed**, so maintainers can read every issue
  (the template accepts Portuguese text, as CONTRIBUTING already says).

---

## 10. Phasing, gates and effort

Effort is focused working days for one developer (with an AI assistant for the owner), not calendar
time.

| Phase | Content | Gate to start | Gate to ship | Effort |
|---|---|---|---|---|
| **P0** | This analysis; `firmware-report.yml`; `firmware-report` and status labels; owner decisions (section 11) | — | Owner OK | 1 d |
| **P1 Read-only app** (`v0.6.0`) | C++ HID reads, USB descriptor port, card check, measure (loopback with auto-detected output, capture only), double-read backup in two places, report and issue flow, pt-BR + en, logging, `release.yml`, checksums, attestations; **no write code linked** | Owner OK of P0 | Tested on the reference card; backup SHA-256 equals the Python tool's; CI green; SignPath application sent | 10–15 d |
| **P1.1 Signing** | SignPath integration in `release.yml` | SignPath accepts the project | Signed release verified | 1–2 d |
| **P2 Writer, reference build only** (`v0.7.0-beta`) | C++ writer with golden transcripts against the Python mock, interlocks (5.2–5.3), patch definitions (generated by `patch_genlock.py`), patch + restore, recovery page marked untested | **FW4.4 passed** on the reference card (all FW4 gates); `flash_write.py` review findings fixed; **restore proven on the reference card** (stock backup written back over a patched image, verified, re-measured); the Python writer used for all FW4 writes without an incident | A **second card of the same build** goes through patch → measure → restore with the app; 1 h soak; one week of the owner using it daily | 8–12 d |
| **P2.1 Recovery tested** | ROM-mode recovery tested on purpose | An SPI programmer available as a safety net (strongly recommended before P3) | Recovery works on a card forced into ROM mode | 2–4 d |
| **P3 Public beta** | Release notes with the risk statement, README section, a "known good builds" table | P2 shipped and P2.1 done (or the owner accepts shipping with recovery untested, stated in the app) | A few volunteers with the same build report success; no bricked card in the reports | 2–3 d + waiting |
| **P4 More builds** | Per build: analysis, patch definition, FW4.1 → 4.4 on a card of that build | A card or a volunteer with that build | Same gates as FW4 | 3–6 d per build |

What ships first: **P1** can start now, in parallel with FW4.1–FW4.4, because it does not depend on
the patch: check, measure, backup and the report flow are useful on their own (the report flow
also collects which builds exist in the community, which decides where P4 is worth the effort).

---

## 11. Risks and open questions

### Risks

| Risk | Impact | Mitigation |
|---|---|---|
| A public user bricks a card | Lost card; reputation of the project | Phased release, whitelist + `result_sha256`, interlocks, honest warning, second test card, SPI programmer before P3 |
| The genlock gain is small (FW3 suggested ~3–6 ms mean) and users risk a card for little | Bad trade for users | State the measured gain before the patch page; make the patch optional and clearly "advanced"; P1 is useful without it |
| ROM recovery does not work on MS2131 | A failed write is final | Test it in P2.1 with an SPI programmer as a net; say "untested" until then |
| Same listing, different build (vendors change firmware silently) | Most users land in "unsupported" | Expected; the report flow turns this into data. Whitelist by SHA-256 refuses safely |
| Two flash-protocol implementations (Python, C++) drift | A bug in only one | Golden HID transcripts in CI; the app's writer is the one that ships, Python stays for research |
| Antivirus flags the app | Users cannot run it, or distrust it | Native signed exe, no packer, false-positive submissions |
| SignPath does not accept the project, or takes long | Unsigned releases | Checksums + attestations + clear README; apply early |
| Vendor or rights holder objects | Takedown | No vendor bytes anywhere; patch definitions are our own code + hashes |
| GitHub prefill URL limit | Issue form opens empty or fails | Small fields in the URL, full report via clipboard and `.txt` |
| The loopback needs a second GPU output, cable and an extended desktop | Non-experts get stuck in "measure" | Guided cabling, auto-detection, "capture only" fallback |
| USB selective suspend or a hub resets the card during a write | Interrupted write | Direct port warning; keep the HID handle busy; test whether selective suspend can hit the HID interface while it is open |
| Maintainer load: issues from many builds | Burnout | Labels, a clear "no promise of support" line, prioritise builds by report count |

### Open questions for the owner

1. App name (suggestion: "lowlat-capture Assistente" / "lowlat-capture Assistant") and whether
   it lives in this repository (recommended: yes, `src/app/`).
2. Confirm the stack (native C++ Win32) and that P1 may start while FW4 is in progress.
3. Buy a **second card of the same listing** (needed for the P2 ship gate) and an **SPI programmer
   (CH341A + SOIC-8 clip)** before P3 (the FW4 decision to work without one covers the owner's own
   card, not the public).
4. Gate for P3 when ROM recovery is still untested: wait for P2.1, or ship with "untested" stated?
5. Whether the patch page should exist at all for builds other than the reference one, or only the
   report flow until a build is fully tested (recommended: only the report flow).
6. Wording of the disclaimer (section 8): approve or edit.
7. Change to the writer: write page 0 last (section 5.3), for the FW session to evaluate.
8. Whether to accept a private copy of a firmware image from a volunteer to support a build
   (recommended: no; ask the volunteer to do the analysis locally, section 6.5).
