# FIT – Firearms Inventory Tracker

**FIT keeps track of a private firearms collection** – every firearm with its details, serial numbers,
photos and documents, the sights, lights and accessories on it, your ammo, work done by gunsmiths, what
everything cost, and what you've sold. It prints datasheets and inventory lists for insurance, and it keeps
all of it **encrypted** and **backed up**.

FIT is free and open source (MIT License). It runs on **Windows, Mac, Linux and Android** as a stand-alone
app, or on a home server or NAS with **Docker** so every device in the house can use it from a web browser.
Every edition has the same features and the same encryption, and data moves between them with one file.

| | |
|---|---|
| 📦 **Download** | [Latest release](https://github.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/releases/latest) – see [Which download?](#which-download) |
| 📘 **Manual** | **FIT Instructions Guide** – [PDF](docs/FIT%20Instructions%20Guide.pdf), also in every app: Help → *Download the FIT Instructions Guide* |
| 🐳 **Docker** | [INSTALL-DOCKER.md](INSTALL-DOCKER.md) |
| 🔒 **Security** | [SECURITY.md](SECURITY.md) |
| 📝 **What's new** | [CHANGELOG.md](CHANGELOG.md) |

---

## What FIT does

- **Firearms** – manufacturer, model, serial number, style, caliber, action, finish, barrel and thread size,
  condition, where it's stored, where and when you bought it and for how much, notes, unique marks, prior
  owners, Curio & Relic eligibility. Duplicate a similar firearm in one click; change many at once (bulk edit).
- **Photos and documents** – any number of photos per firearm (iPhone HEIC photos too; GPS location is
  removed), three chosen for the datasheet; receipts, manuals and certificates attached to each firearm.
- **Sights / scopes, lights / lasers and accessories** – on a firearm or kept separately, with quantities,
  costs, locations and a history of what was moved where. Each accessory has its own page with photos (its
  own, or a firearm's photos it uses too), 3 datasheet photos and a datasheet of its own.
- **Ammo** by caliber, brand, load and location, and **work performed** (gunsmithing, coatings…) with costs.
- **Reports** – a datasheet per firearm and per accessory (with or without prices), the complete inventory,
  a summary list, an accessories list; print them or save PDFs. Export everything to Excel or CSV.
- **Search** across everything, a **dashboard** with totals by type, caliber and cost, editable
  **drop-down lists**, and an **audit log** of every change.
- **Encryption** of the whole database, the serial numbers, photos, documents and backups.
- **Automatic backups** on a schedule you choose, each one checked after it's written, with alerts by
  Home Assistant, ntfy, webhook or email if a backup fails.
- **Sign-in** with lockout after wrong passwords, idle sign-out, and password recovery by email.
- **Updates in one click** – FIT tells you when a new version is out and shows what changed; the apps
  install it with **Install now** (a backup is made first).
- Light and dark mode, and screens that fit a phone.

## Which download?

All downloads are on the [Releases page](https://github.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/releases/latest).

| Device | Download |
|---|---|
| Windows 10 / 11 PC (Intel or AMD) | `FIT-Setup-<version>.exe` |
| Windows 11 on ARM (Copilot+ PCs, Surface Pro X / 11, Windows in a VM on an Apple Silicon Mac) | `FIT-Setup-<version>-arm64.exe` |
| Mac with Apple Silicon (M1 and newer), macOS 12+ | `FIT-<version>-mac-arm64.dmg` |
| Mac with an Intel processor, macOS 12+ | `FIT-<version>-mac-intel.dmg` |
| Linux PC (Intel or AMD) | `FIT-<version>-linux-x64.AppImage` |
| Linux on ARM (Raspberry Pi 4/5 with 64-bit Raspberry Pi OS, ARM laptops) | `FIT-<version>-linux-arm64.AppImage` |
| Android tablet or phone (Android 7 or newer, 64-bit) | `FIT-<version>-android.apk` |
| A home server or NAS with Docker | image `ghcr.io/darkshadow-1/fit` – see [INSTALL-DOCKER.md](INSTALL-DOCKER.md) |

**Not sure which?** Windows: *Settings → System → About → System type* says "x64-based" or "ARM-based".
Mac: *Apple menu → About This Mac* shows "Chip: Apple M…" or "Processor: … Intel". Linux: `uname -m`
prints `x86_64` (x64) or `aarch64` (ARM64).

**One device, or many?** The apps keep everything on that one computer or tablet – nothing to set up, no
internet needed. The Docker version runs on a server at home and every computer, tablet and phone on your
network uses it in a browser. You can start with an app and move to Docker later (or the other way) with a
Transfer file.

> ⚠️ **Docker: home network or VPN only.** Use FIT on your own network, or from outside through a VPN
> (WireGuard, Tailscale, your router's VPN). **Never forward FIT's ports to the internet** or publish it
> through a public reverse proxy or tunnel. See [SECURITY.md](SECURITY.md).

---

## Getting started

### Windows
1. Download and run `FIT-Setup-<version>.exe` (or `…-arm64.exe`). The installer isn't code-signed, so
   SmartScreen may say *"Windows protected your PC"*: click **More info → Run anyway**. It installs for your
   user only – no administrator needed.
2. Start **FIT** from the Start menu.

### Mac
1. Open the `.dmg` and drag **FIT** onto **Applications**.
2. The app isn't signed with a paid Apple certificate, so the first time macOS blocks it: open FIT once,
   then **System Settings → Privacy & Security → "FIT" was blocked… → Open Anyway**. (Or in Terminal:
   `xattr -dr com.apple.quarantine /Applications/FIT.app`.)
3. When macOS asks whether FIT may use its Keychain item, click **Always Allow**.

### Linux
1. Make the AppImage executable (right-click → *Properties → Permissions → Allow executing*, or
   `chmod +x FIT-*.AppImage`) and start it. FIT adds itself to your applications menu.
2. FIT opens in your web browser; it runs on this computer only. Use **Quit** on FIT's menu bar to close
   it. Needs glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36, Raspberry Pi OS Bookworm or newer); on
   Ubuntu 22.04 also `sudo apt install libfuse2`.

### Android
1. On the tablet or phone, download `FIT-<version>-android.apk` and open it. Android asks to allow
   installing apps from your browser or Files app the first time – allow it, then tap **Install**.
2. Open **FIT**. Its data stays in the app's private storage; **uninstalling the app deletes it**, so keep
   backups (they go to `Documents/FIT Backups`).

### Docker
Follow [INSTALL-DOCKER.md](INSTALL-DOCKER.md) – one installer command, or Dockhand/Portainer.

### Then, in every edition
1. **Create your login** (or switch sign-in off for a device only you use).
2. **Write down the backup password**: *Admin → Show backup password*. Keep it somewhere safe, off this
   device – it opens your backups on a new device. (Docker: save your `.env` instead.)
3. **Bring in your data:**
   - Already keep your inventory in a **spreadsheet**? Use **Import** – see below.
   - Moving from another copy of FIT? **Admin → Transfer** – see below.
   - Otherwise just use **+ Add** to enter firearms one at a time.
4. Optional: set up **backup alerts** and **password recovery** in Admin.

**Help** in FIT's top menu explains every screen and setting.

---

## Importing your spreadsheet

If you already keep your collection in a spreadsheet, you don't have to type it all in again.
**FIT Example Spreadsheet.xlsx** (Import → *Download FIT Example Spreadsheet.xlsx*) is the layout FIT reads
automatically:

- **Instructions** – what each column means.
- **Firearms_List** – one row per firearm; copy your own data in here.
- **Index_Lists** – the values for the drop-down fields (styles, calibers, locations, sellers…), which you
  can change.

Upload it on the **Import** page: FIT shows a preview – with warnings for unknown list values, likely typos
and duplicate serial numbers – before anything is saved. Into an empty FIT the spreadsheet's record numbers are kept. If FIT already has
firearms, the spreadsheet's firearms are **added** to them with the next free record numbers (the
spreadsheet's numbers are dropped); nothing already in FIT – firearms, ammo, accessories – is changed.

## Backup files and Transfer files

Both are `.fit` files holding *everything* (firearms, accessories, ammo, work, lists, photos, documents),
encrypted with AES-256, and either can be opened by any edition of FIT. The difference:

| | **Backup file** | **Transfer file** |
|---|---|---|
| Made | Automatically, on the schedule in Admin → Backups (and *Back up now*) | By you: Admin → Transfer → Export |
| Name | `fit-backup-YYYYMMDD-HHMMSS.fit`, in the backup folder | `FIT-transfer-….fit`, wherever you save it |
| Password | The device's **backup password** – the same for every backup | A password **you choose** for that one file |
| Kept | The newest 30 (you can change it); older ones are deleted | Until you delete it |
| Use it to | **Go back** to how things were (a mistake, a broken or lost device): *Restore…* in Admin → Backups | **Move or copy** your inventory to **another** FIT – a new computer, the tablet, Docker: *Admin → Transfer → Open file* |

Restoring or importing either kind **replaces** everything in that copy of FIT (it doesn't merge, and a
backup is made first). Logins and settings stay with each copy. Write the passwords down – nobody, FIT
included, can open the files without them.

## Updates

FIT checks once a day whether a newer version is out (it sends nothing about your inventory). The dashboard
then shows a note, and **Admin → Updates** shows what's new. In the apps, **Install now** does the rest: it
makes a backup, downloads the right file for that device, checks it against GitHub's SHA-256 fingerprint and
installs it (Android shows its own *Update* screen). Updating keeps your data, keys and settings. To update by
hand instead:

| Edition | To update |
|---|---|
| Windows | Run the new installer |
| Mac | Drag the new FIT to Applications (Replace); repeat *Open Anyway* and *Always Allow* |
| Linux | Make the new AppImage executable, start it, delete the old one |
| Android | Open the new `.apk` and tap **Update** – don't uninstall first |
| Docker | `cd /opt/fit && bash install.sh`, or pull and redeploy in Dockhand/Portainer |

The check can be turned off in Admin → Updates.

**Coming from an older FIT?** The apps update from any earlier version directly. A Docker setup from FIT
**1.x or 2.x** (with a PostgreSQL `fit-db` container) must go through FIT 3.3.0 first – see
[upgrade/from-2.x](upgrade/from-2.x/README.md).

---

## Where FIT keeps your data

| Edition | Data folder | Keys kept in |
|---|---|---|
| Windows | `%LOCALAPPDATA%\FIT` | Windows Credential Manager (“FIT - Firearms Inventory Tracker”) |
| Mac | `~/Library/Application Support/FIT` | macOS Keychain |
| Linux | `~/.local/share/FIT` | GNOME Keyring or KDE Wallet (or `secrets.json` if no keyring is running – Admin says so) |
| Android | The app's private storage | Android Keystore |
| Docker | The `fit_media` volume (`/data`) | `.env` in the install folder |

Removing the Windows, Mac or Linux app doesn't delete the data; uninstalling the Android app does. Backups
go to *Documents/FIT Backups* by default (Docker: `FIT_BACKUP_PATH`); choose another folder in Admin →
Backups – a NAS or cloud-synced folder keeps copies off the device. Problems are logged in `fit.log` in the
data folder (Docker: `docker compose logs fit-app`).

**Never delete FIT's key** (the Credential Manager / Keychain / keyring item, or `.env`). If a device's key
is ever lost – for example after reinstalling the operating system – FIT offers **Start fresh**, and you
restore your latest backup with the backup password you wrote down.

## Tested on

- **Windows 11** (x64), and Windows 11 on ARM in a virtual machine on an Apple Silicon Mac
- **macOS 26** on Apple Silicon (the Intel Mac app is built and tested on GitHub's Intel Mac machines)
- **Debian 13** (x64) and **Ubuntu 26.04** (ARM64)
- **Android 17 tablets** – Transfer, photos from the camera and gallery (and iPhone HEIC photos), PDFs,
  printing, *Save all datasheets*, spreadsheet import, backups and restore, sign-in and password recovery,
  portrait and landscape
- **Docker** on a Synology NAS and on Linux servers (x64 and ARM64)

Every release is also tested automatically on GitHub before it's published: the full feature tests, each
app built and started, and the Android app run in an emulator.

---

## For developers

```sh
pip install -r requirements.txt
export FIT_DB_KEY=$(openssl rand -hex 32) FIT_BACKUP_PASSWORD=dev-backup-password \
       FIT_SESSION_SECRET=dev-session-secret-123 FIT_ENCRYPTION_KEY=dev-encryption-key-123 \
       FIT_DATA_DIR=./data FIT_BACKUP_DIR=./backups FIT_SECURE_COOKIES=false
python -m app.cli prepare-db        # creates ./data/fit.db (encrypted)
uvicorn app.main:app --reload       # http://127.0.0.1:8000
python tests/smoke_test.py "app/assets/FIT Example Spreadsheet.xlsx"   # end-to-end test (wipes the database!)
```

- **Stack:** Python 3.13 · FastAPI · SQLAlchemy 2 / Alembic · SQLite + SQLCipher · Jinja2 templates with plain
  JavaScript · WeasyPrint (Docker) or a Chrome PDF engine (apps) for PDFs · Pillow / pi-heif for photos.
- **Apps:** `python desktop/fit_desktop.py` runs the desktop app from source (`--browser` for browser mode,
  `--selftest` for the self-test). `.github/workflows/desktop.yml` builds and tests all six desktop downloads
  (PyInstaller + Inno Setup on Windows, a `.dmg` on Mac, AppImages on Linux) and calls
  `.github/workflows/android.yml` for the Android app (Chaquopy; the compiled libraries are built by
  `android/build-wheels.sh` – see [android/README.md](android/README.md)).
- **Docker:** `.github/workflows/docker.yml` runs the tests, then `tests/container_test.sh` against the
  built image, then publishes `ghcr.io/darkshadow-1/fit:<version>` and `:latest`.
- **Releases:** bump `__version__` in `app/__init__.py`, add a CHANGELOG entry, merge to `main`: the builds
  create the GitHub release with all downloads.
- **Tests** post forms through `tests/csrf_client.py`, which sends the CSRF token the way `fit.js` does.
  When Dependabot proposes a new Caddy version in `docker-compose.yml`, update the copy in `install.sh` in the
  same pull request (`tests/install_script_test.sh` checks they match).
- **Versioning:** MAJOR.MINOR.PATCH – major for big or breaking changes, minor for new features, patch for
  fixes.

The original specification is in [docs/FIT-spec.md](docs/FIT-spec.md). The Instructions Guide is built from
`docs/guide/` (`python docs/guide/build.py`).

## Credits

Created by **DarkShadow-1 & Claude** (shown in Admin → About, under the version).

## License

FIT is released under the [MIT License](LICENSE). Copyright (c) 2026 DarkShadow-1.

The Docker image and the apps also include third-party software under its own licenses.
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) lists each component, says which edition includes it,
and reproduces the license texts.
