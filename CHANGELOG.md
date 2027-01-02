# Changelog

All notable changes to FIT – Firearms Inventory Tracker. Versions are MAJOR.MINOR.PATCH: major for big or
breaking changes, minor for new features, patch for fixes.

## 4.8.0 – 2027-01-02

### Added
- **Accessory categories: "Is this a Sight / Scope" and "Is this a Light / Laser".** Two boxes on every
  category – in Lists → Accessory Category (when adding and on each entry) and in the **+ Add new…** dialog
  for categories.
- **The valuation uses them.** On the dashboard's *Cost of active firearms* and in report 16, accessories in a
  ticked category are counted under **Sights / scopes** or **Lights / lasers** – whether on a firearm or in
  storage – instead of under Linked / Unlinked accessories. The total doesn't change; it's only sorted into
  the right lines. (Sights and lights kept as accessories used to show $0.00 there.)
- When FIT updates, **existing categories are ticked by their name**: Optic, Sight, Scope or Red dot →
  Sight / Scope; Light or Laser → Light / Laser. Change any of them in Lists. Transfer files from older
  versions are handled the same way.
- *Install on firearm* suggests the Sight / Scope or Light / Laser place from the category's box.

## 4.7.0 – 2027-01-02

### Added
- **Report 16 – Total Valuation Report:** what was paid for the collection, by category – Firearms,
  Sights / scopes, Lights / lasers, Linked accessories, Unlinked accessories and Work performed – with the
  number of items in each and the total. Print or Save as PDF. Sold firearms (and what's on them) are left
  out; accessory costs are price each × quantity; anything without a price counts as $0.00.
- **Dashboard → Cost of active firearms** now has an **Unlinked accessories** line (accessories not on any
  firearm), included in its Total, and a link to report 16. The dashboard and the report always agree.

## 4.6.3 – 2027-01-01

### Fixed
- **Accessories: Location has "+ Add new…"** in every place you pick one – Add accessory and each row of
  the list, Edit, Split, Install on firearm (where the old item goes), a sight / light's edit screen, and
  Move to storage.
- **Clicking an accessory photo now shows it large** on the accessory page, the accessory Edit screen and a
  sight / light's edit screen (the pointer showed a "+", but nothing opened – the viewer was only on the
  firearm page).

## 4.6.2 – 2027-01-01

### Changed
- **"N/A" as a serial number means "no serial number".** Items with N/A in a serial field (any capitals or
  spaces – *n/a*, *N / A*) are no longer listed as duplicates of each other: the warning when saving,
  *Admin → Duplicate serial numbers* and the spreadsheet import preview skip them, just like a blank field.
  N/A is still saved and shown as typed, and search still finds it. A note under each serial number
  field says so.

## 4.6.1 – 2027-01-01

### Fixed
- **Ammo:** the **Caliber / Gauge** and **Location** drop-downs now have **+ Add new…** too – on the Add ammo
  form and on every row – like Brand and Load.
- **Ammo:** a caliber or location hidden in Lists stays selected on the ammo entries that use it, so
  clicking Save on such a row no longer clears it.

## 4.6.0 – 2026-12-31

### Fixed
- **Installing an accessory on a firearm lost its photos.** When an accessory became a firearm's sight /
  scope or light / laser, its photos were deleted with it, and *Move to storage* brought it back without
  any. Now the photos go with the item both ways. (Photos lost this way before 4.6 can't be brought
  back – add them again.)
- **The accessory's Edit screen had no photos.** It now has the full photo section (upload, use a
  firearm's photos, datasheet photos, turn, caption, delete), the same as the accessory's page.

### Added
- **Photos of a firearm's sight / scope and light / laser.** Add them in those sections of the firearm's
  form (when adding or editing a firearm), or on their edit screen. In the Accessories list, a sight or
  light on a firearm now shows its thumbnail, and its name opens it.
- The firearm's page shows the photos of its sight / scope and light / laser with those of its linked
  accessories.
- **Add accessory** can include photos.

## 4.5.0 – 2026-12-31

### Added
- **Three ammo reports** on the Reports page, each with **Print** and **Save as PDF…**:
  - **13 – Ammo List:** every ammo entry – caliber / gauge, brand, load, rounds, location and notes –
    grouped by caliber / gauge (in the Calibers list's order) with a subtotal for each and a total.
  - **14 – Ammo List – Specific Caliber / Gauge:** the same layout for one caliber / gauge, picked from a
    drop-down that shows how many rounds each has.
  - **15 – Ammo Summary:** one line per caliber / gauge with its total rounds, and a grand total.
- Ammo without a caliber / gauge is listed last as *(no caliber / gauge)*.

## 4.4.0 – 2026-12-31

### Added
- **Import a spreadsheet into a FIT that already has firearms.** Before, Import needed an empty database.
  Now the spreadsheet's firearms are **added** to the ones already there: the spreadsheet's record numbers
  are dropped and the new firearms get the next free numbers, in spreadsheet order. The preview shows each
  new record number next to the spreadsheet's (*Sheet #*), and warns about serial numbers already in FIT.
  Nothing already in FIT – firearms, ammo, accessories, photos, lists – is changed or removed.
- Into an empty FIT, Import works as before and keeps the spreadsheet's record numbers.

## 4.3.0 – 2026-12-30

### Added
- **Ammo: search and filters** at the top of the page, like Firearms and Accessories. Search looks at
  caliber, brand, load, location and notes (every word must match) and updates as you type; drop-downs
  filter by Caliber / Gauge, Brand, Load and Location, with *(none)* for entries left blank. The totals by
  caliber follow the filter, and "Showing n of n" tells you how many are listed.
- **Ammo: sortable columns.** Click Caliber, Brand, Load, Qty, Location or Notes to sort (again to reverse);
  FIT remembers the order on that computer.

### Changed
- On the Ammo page, Save, Apply and ✕ now bring you back to the same filtered list, at the row you changed.

### Fixed
- The Ammo page's browser tab title had extra text after "Ammo" (4.2.0).

## 4.2.1 – 2026-12-29

### Fixed
- **Android:** on the first start after installing or updating, FIT could fail to start ("FIT did not
  start") if Android restarted the screen in those first seconds – for example when the tablet was rotated –
  because two starts unpacked FIT's code at the same time. Starts now take turns; the second one uses what the
  first unpacked. (Opening FIT again always worked around it.)

## 4.2.0 – 2026-12-29

### Added
- **Ammo brands and loads are drop-down lists.** Two new lists, *Ammo Brand* and *Ammo Load (grain / type)*,
  are on the Lists page. On the Ammo page, Brand and Load are drop-downs – on the Add form and on every row –
  with **+ Add new…** to add an entry on the spot, and **Edit brands** / **Edit loads** buttons. As with the
  other lists, an entry can be renamed (every ammo entry using it follows), ordered, hidden or merged.
- **Your existing brands and loads are added to the lists automatically** when FIT updates: each different
  name becomes one entry (spelled the same apart from capitals or spaces = one entry), and every ammo entry
  keeps its brand and load. Transfer files and backups from older FIT versions are converted the same way.

### Changed
- On **Ammo → Add ammo**, the Notes box now fills the rest of its line.

## 4.1.3 – 2026-12-29

### Fixed
- **Ammo → Quick adjust:** clicking **Apply** with the ± box empty (or with something that isn't a number)
  blanked that ammo entry – its caliber, brand, load, quantity, location and notes. Apply now only ever
  changes the count; with nothing typed it changes nothing and says to type a number. FIT also confirms
  each change (e.g. "9mm Federal 124gr FMJ: 100 → 70 rounds") and keeps you at that row.
- If an entry was blanked by this, set its details again and click **Save** – or restore the last backup
  from before it happened.

## 4.1.2 – 2026-12-29

### Security
- **Admin → Restore** now opens a backup only by finding it in the backup folder's own list of `.fit` files;
  any other name sent to it is refused. (Code scanning alerts #13 and #14. The screen works as before.)

## 4.1.1 – 2026-12-28

### Updated
- FastAPI 0.168.4 and python-multipart 0.0.37 (the web framework and its form reader), from Dependabot.
- The GitHub build tools (checkout, setup-python, setup-java, cache, upload/download-artifact, Gradle,
  Docker build actions) to their current versions, from Dependabot.

### Changed
- **A version number is released only once.** If a change is merged without raising FIT's version (for
  example a Dependabot update on its own), the build now stops with a clear message instead of replacing
  the downloads and the Docker image people already have under that number.

## 4.1.0 – 2026-12-28

### Added
- **A page for every accessory.** Click an accessory's name (or thumbnail) on the Accessories list, or
  **Open** next to it on its firearm's page. Like the firearm page it has **◀ Prev / Next ▶** and a
  drop-down to jump to any accessory (A–Z, as on the list), its details, Edit, Split, Install on firearm,
  its datasheet with or without prices, and its change history.
- **Accessory photos.** Upload photos on the accessory's page (iPhone HEIC too; the location is removed and
  they're encrypted like firearm photos), turn them, add captions – or **Use a firearm's photos**: tick
  photos already on any firearm and the accessory uses them too, without making copies. *Remove* takes a
  firearm's photo off the accessory only; the firearm keeps it.
- **3 datasheet photos per accessory**, chosen by dragging photos into boxes 1–3 as for firearms. Photo 1 is
  the accessory's **thumbnail on the Accessories list**.
- **Photos of a firearm's accessories on the firearm page**, under the firearm's own photos (click one to
  see it large), and small thumbnails in its list of linked accessories.
- **Accessory datasheets**, laid out like the firearm datasheet: the 3 photos, the details, the price each
  and the total, and notes. New reports: **9** All Individual Accessory Datasheets, **10** Single Accessory
  Datasheet, **11** All Individual Accessory Datasheets w/No Price, **12** Single Accessory Datasheet w/No
  Price. Reports 9 and 11 leave out accessories on sold firearms, like the firearm reports.
- Transfer files and backups carry the accessory photos; *Reset database* clears them.

### Security (the rest of GitHub's code scanning findings)
- Redirects are checked with Python's own URL parser as well, so any address that names another site
  (`//host`, `\\host`, `https:…`, `javascript:…`) is replaced by FIT's home page.
- Messages shown for a damaged Transfer file or a missing list choice are always FIT's own wording, never
  the text of an internal error (those go to `fit.log`).
- The backup folder (apps) must be a full path, and can't be inside FIT's own data folder – a backup has to
  survive losing that folder.

### Not changed, on purpose
- Code scanning's "weak hash" note on the desktop key check is about a random 256-bit key, not a password;
  changing it would stop existing apps reading their serial numbers. The Android note about error messages
  is FIT's own message shown in FIT's own window.
- Pillow's ImageMath advisory still has no fixed version, and FIT doesn't use ImageMath.

## 4.0.1 – 2026-12-27

### Fixed (from GitHub's code scanning)
- **Redirects stay inside FIT.** A "go back to" address sent with a form could be written as `//another-site`,
  which browsers treat as another website. Every redirect in FIT now only goes to FIT's own pages.
- The *Jump to firearm* list only opens firearm pages (it checks the choice is a firearm number).
- A test checks the pages' scripts with an HTML parser instead of a regular expression.

### Checked – no change needed
- Pillow's ImageMath advisory (GHSA-rr9w-vmjp-9cg9) doesn't affect FIT: FIT never uses ImageMath.

## 4.0.0 – 2026-12-27 – first public release

**Welcome!** This is the first release of FIT published for everyone. FIT keeps track of a private
firearms collection: firearms with their details and serial numbers, photos and documents, sights, lights
and accessories, ammo, gunsmith work, costs and sales – with datasheets and inventory reports for
insurance, encryption of everything, and automatic, checked backups. It runs as a stand-alone app on
**Windows, Mac, Linux and Android**, or on a home server or NAS with **Docker**, and all editions share the
same features and move data between each other with one file.

**New to FIT?** Pick your download in the [README](README.md#which-download), and read the **FIT
Instructions Guide** ([PDF](docs/FIT%20Instructions%20Guide.pdf), also in every app under Help). The older
entries in this changelog are the project's history before it went public; you don't need them to get
started.

### Added
- **The FIT Instructions Guide** – the complete manual as a PDF, with a table of contents and page numbers
  and a glossary: installing every edition, first setup, every screen, reports, backups and Transfer,
  security, updates, troubleshooting. In the repository (`docs/FIT Instructions Guide.pdf`) and inside every
  app: **Help → Download the FIT Instructions Guide (PDF)**.
- **Update notices.** Once a day FIT asks GitHub which version is newest. When a newer one is out, the
  dashboard shows a note and **Admin → Updates** shows what's new (the release notes). *Check now* checks
  straight away; the daily check can be turned off. Nothing about your inventory is sent.
- **Install now** (Windows, Mac, Linux and Android apps): one click in Admin → Updates makes a backup,
  downloads the right file for that device (x64 or ARM, Apple Silicon or Intel), checks it against the SHA-256
  fingerprint GitHub publishes for it, and installs it – Windows runs the installer quietly and opens FIT
  again; the Mac app replaces itself in Applications and reopens; the Linux app starts the new AppImage and
  removes the old one; Android opens its own install screen (*Update*). A file that doesn't match is deleted
  and nothing is installed. *Download only* is there too. FIT installs only when you click the button.
- **Faster with big collections.** Tested with 3,000 firearms, 4,500 photos and 6,000 accessories: the
  Firearms and Accessories lists come in **pages of 100** (◀ Prev / page numbers / Next ▶ / *Show all*),
  and the pages load several times faster – firearm page 1.5 s → 0.15 s, Firearms list 0.85 s → 0.5 s
  (and 1.9 MB → 76 KB), Accessories 4.2 s → 0.7 s, Search 1.8 s → 0.7 s, Admin 1.5 s → 0.65 s, Dashboard
  1.2 s → 0.5 s. Collections of up to 100 firearms don't see pages at all.
- **SECURITY.md** – how to use FIT safely and how to report a security problem privately.
- **Help:** *Backup file or Transfer file?* (what each is for and which password opens it), *Updates*, why
  the example spreadsheet exists, and paging. The Import page explains the example spreadsheet too.

### Changed
- **Docker: home network or VPN only.** The README, INSTALL-DOCKER.md, SECURITY.md, Help and the Guide now
  say clearly: use FIT on your own network, or from outside through a VPN – never forward its ports to the
  internet or publish it through a public reverse proxy or tunnel.
- **README** rewritten for newcomers: what FIT does, which download, getting started on each edition,
  importing a spreadsheet, backups vs Transfer files, updates, where data is kept.
- **INSTALL-DOCKER.md**: the repository and image are public, so no GitHub account or token is needed any
  more; Dockhand/Portainer steps, updating and troubleshooting are in one place.
- The installer downloads without signing in to GitHub (it still offers sign-in for a private fork).
- Trusted certificates for the update check and webhooks come from `certifi` (MPL-2.0), so HTTPS works the
  same on every edition.

### Removed
- **The PostgreSQL mode of the Docker version.** Since 3.0 the Docker version keeps its database in one
  encrypted file, and every 3.x setup has already moved there. FIT 4 no longer contains PostgreSQL support,
  the automatic move from PostgreSQL, `docker-compose.upgrade.yml`, the `psycopg` library, or the
  `pg_dump`/`age` tools in the image (which is smaller as a result). Restoring FIT 2.x backups (`.tar.gz`,
  `.tar.gz.age`) and `FIT_BACKUP_AGE_RECIPIENT` are gone with it.

### Upgrading
- **Windows, Mac, Linux, Android, and Docker 3.x:** update as usual – your data, keys and settings stay.
- **Docker 1.x or 2.x** (a `fit-db` PostgreSQL container): FIT 4 won't start on it and says so, without
  changing anything. Upgrade to **FIT 3.3.0** first – its installer and compose files are kept in
  [`upgrade/from-2.x`](upgrade/from-2.x/README.md) – then to 4.0. Old 2.x backups can still be opened with
  FIT 2.6 (INSTALL-DOCKER.md, *Old backups*).

---

## 3.3.0 – 2026-12-27

### Added – phone-sized screens
- On a narrow screen (a phone held upright, under about 700 points wide) FIT rearranges the same pages
  for a phone – in every edition: the Android app on a phone, the Docker version in a phone's browser, and
  a narrow window of the desktop apps. Wider screens (tablets, computers, a phone turned sideways) are
  unchanged.
  - **☰ Menu** button: the menu, search, light/dark, Sign out and Quit open below it instead of taking
    several rows at the top.
  - **Firearms list as cards:** photo, make and model, record · style · caliber · location, serial number
    and cost (sort with *Sort by*).
  - **Dashboard:** three number tiles in a row. **Firearm page:** its buttons two per row.
  - **Forms** fit the screen, including the *Work performed* rows; Help's long names wrap.

### Fixed
- The Firearms page's browser-tab title included a stray sentence ("Click a column heading …").

## 3.2.4 – 2026-12-27

### Fixed
- **Android, sign-in on:** FIT opened without asking for the password after Quit, a restart, or even after
  Sign out followed by closing the app – Android's web view kept FIT's sign-in cookie, and saved cookies
  to storage only now and then. Every new start of the app now begins signed out, as in the desktop apps
  (switching apps and back still doesn't ask), and sign-in changes are saved as soon as FIT goes to the
  background. The emulator test now turns sign-in on, closes FIT and checks it opens on the sign-in page.

## 3.2.3 – 2026-12-27

### Changed – appearance
- **Dashboard:** all number tiles fit in one row (no single tile left on a second row); even spacing
  between rows of boxes on every page.
- **Menu bar:** *Sign out* and *Quit* are buttons matching the light/dark switch, all the same height as
  the search box. **Android:** the menu uses the whole top row; search, light/dark, Sign out and Quit sit
  on a second row at the right, and the status bar strip follows the menu bar's colour in dark mode.
- **Dark mode:** main buttons (*Add firearm*, *Back up now*, *Save* …) are a deeper green with light text,
  so they no longer look disabled.
- **Choose files** buttons (photos, documents, import, transfer, restore) look like FIT's other buttons.
- **Admin:** "The Android Keystore" capitalized; the backup schedule says "while FIT is open" once; the
  backup tip names this device (tablet, PC, Mac, computer or server); the backup folder path shows in
  full with its buttons below; Sessions' Save buttons line up with the others; "AES-256" stays on one line.

## 3.2.2 – 2026-12-27

### Changed
- **Example spreadsheet** updated: shorter sample drop-down lists (*Safe 1–6*, *Gun Store 1–5* and *Private
  Purchase*, *Location 1–5*, *Online* and *Private*); the two example firearms use values from those lists.
  No author name or saved-folder details in the file. Included in every edition.

## 3.2.1 – 2026-12-26

### Changed
- **Example spreadsheet** (`FIT Example Spreadsheet.xlsx`, also inside every app): the drop-down lists now
  hold neutral sample values – storage locations *Safe 1–6*, sellers *Gun Store 1–21* (and *Private
  Purchase*), seller places *Location 1–7* (and *Online*). The file no longer carries an author name, a
  remembered OneDrive folder, printer settings or a leftover Excel add-in pane. Its instructions, columns
  and all 17 drop-downs are unchanged, and it imports as before.

## 3.2.0 – 2026-12-24

### Added – FIT for Android tablets and phones
- **An Android app** (`FIT-3.2.0-android.apk`, Android 7 or newer, 64-bit) that runs FIT entirely on the
  tablet – no Docker, server or other computer. It is the same FIT code as the other editions, with the same
  features and encryption: FIT's own server runs inside the app on `127.0.0.1`, only FIT's own screen can
  use it (the same one-time-link protection as the Linux app), and the app shows it full screen.
  - **Database** encrypted with SQLCipher 4 (AES-256); photos and documents encrypted (AES-256-GCM).
  - **Keys** sealed by the Android Keystore (an AES-256 key in the tablet's secure hardware).
  - **Photos** from the camera or the gallery; camera photos go straight into FIT, never into the Gallery.
    iPhone HEIC and WebP photos work.
  - **PDFs** made on the tablet with Android's web engine (datasheets, inventory, summary, ZIP of datasheets);
    **Print** opens Android printing (any printer, or Save as PDF).
  - **Saving and choosing files** with Android's own Save, folder and file screens (Excel export, Transfer
    files, Save all datasheets, import, restore); tapping a firearm's document opens it in a viewer app.
  - **Backups** in `Documents/FIT Backups` on the tablet, so they stay if the app is removed; Admin's
    *Choose…* accepts folders inside Documents or Download.
  - Transfer works with every other edition. Back gesture, landscape and portrait, Quit.
  - Tested on GitHub in an Android emulator: FIT's full self-test inside the app, plus a tap-through of the
    screen in landscape (menu, file picker, Save screens, document viewer, printing); confirmed by hand on
    Android 17 tablets.
- Help, README and THIRD_PARTY_LICENSES.txt cover the Android app; `android/` holds its build
  (`android/README.md`).

### Changed (all editions – no visible difference outside Android)
- The PDF code accepts an engine supplied by the app; the Print button can hand printing to the app;
  the documents folder for backups can be set by the app; the self-test can skip checks.
- If the iPhone-photo library is missing, FIT starts without HEIC support instead of not starting
  (every edition ships it).

## 3.1.0 – 2026-12-24

### Added
- **Dashboard count boxes are links.** Click *PCCs*, *Pistols*, *Revolvers*, *Rifles*, *Shotguns* (or
  any other style, or *(no style)*) to open the firearms list showing only that type; *Total firearms*
  opens the whole active list. The boxes highlight under the mouse. The list's Style filter shows the chosen
  type, so it can be changed or cleared there, and it has a new *(no style)* choice. All editions.
- `tests/release_310_test.py`.

## 3.0.0 – 2026-12-22

### Changed – the Docker version's whole database is encrypted
- **The Docker version now keeps its database in one encrypted file**: SQLCipher 4 (AES-256), the same as
  the Windows, Mac and Linux apps. The file is `/data/fit.db`, in the `media` volume next to photos and
  documents, and its key is `FIT_DB_KEY` in `.env`. There is no PostgreSQL container any more.
  - Every firearm, accessory, ammo entry, list, cost, note, login, setting and the audit log is encrypted.
  - Searching, filtering and sorting work as before.
  - A copy of the volume or a backup can't be read without the keys in `.env`.
- **Backups are `.fit` files** encrypted with `FIT_BACKUP_PASSWORD` (AES-256), the same format as the
  desktop apps. Any FIT edition can open them.
  - Admin → Backups gains **Restore…** and **Show backup password**.
  - `entrypoint.sh restore <file>.fit` needs no key file.
  - Every backup is still checked after it's written.
- **Upgrading from 2.x moves your data by itself.** On the first start with `FIT_DB_KEY` set while
  `DATABASE_URL` still names the old database (`docker-compose.upgrade.yml`), FIT:
  - copies every table into the encrypted file and checks that each one has the same number of rows
  - then uses the new file, and writes `fit-migrated-from-postgresql.json`
  - only reads PostgreSQL, so nothing in it changes
  - stops with a clear message if anything fails, and leaves no half-made database
  - Admin → About shows *Moved from PostgreSQL*, plus a note to remove `fit-db` afterwards.
- **`install.sh` upgrades by itself:** it adds `FIT_DB_KEY` and `FIT_BACKUP_PASSWORD` to `.env` (the old
  file is saved as `.env.before-3.0`), runs the move, then switches to the normal `docker-compose.yml` and
  removes the `fit-db` container. Its volume `fit_pgdata` is kept until you delete it. New installs no
  longer make an age key.
- **Clear stops:** FIT won't start, and says why in its log, if `FIT_DB_KEY` is wrong (nothing is
  deleted), missing or malformed, or if `FIT_BACKUP_PASSWORD` is missing.
- **Not upgraded yet** (no `FIT_DB_KEY`): FIT still runs on PostgreSQL as before, with age backups, and
  Admin warns that the database isn't encrypted.
- **Old backups** (`.tar.gz.age`) can't be restored by 3.0 directly. INSTALL-DOCKER.md, *Old backups*,
  shows how to open one with a temporary FIT 2.6.

### Added
- **Busy cursor:** Back up now, Restore…, Import, Admin → Transfer (*Export to file…*, *Open file…*,
  *Replace this copy*) and Reset database take a few seconds. While they run, the mouse shows an hourglass
  and the button says *Working…* and can't be pressed twice. The pointer comes back when the work is done
  (all editions). Tested in Chrome: `tests/busy_cursor_test.py`.

### Documentation and tests
- README: new Dockhand install steps, *Backups and restore*, *Upgrading the Docker version to 3.0*, and
  development notes.
- INSTALL-DOCKER.md: *Upgrading to 3.0*, *Old backups*, troubleshooting.
- Help: Docker notes, encryption, backups. Also `.env.example`, the spec and THIRD_PARTY_LICENSES.txt
  (SQLCipher and SQLite are now in the Docker image; psycopg is only there for the move).
- New `tests/release_300_test.py`: fills PostgreSQL the way 2.x does, then checks the move (every row,
  serial numbers, photos), the encrypted file, backups, restore, a wrong key and an unreachable database.
- The Docker CI runs the full test suite on the encrypted database.
- The container test covers a new 3.0 install and the 2.x upgrade with a real PostgreSQL container.

## 2.6.0 – 2026-12-22

### Added – three new desktop apps
Same features and the same encryption as the existing apps (whole database SQLCipher AES-256, photos and
documents AES-256-GCM, encrypted backups and Transfer files):

- **Windows on ARM** – `FIT-Setup-<version>-arm64.exe`, a native ARM64 build for Windows 11 on ARM
  (Copilot+ PCs, Surface Pro X / Pro 11, Windows 11 in a VM on an Apple Silicon Mac).
  - The app window uses .NET; the ARM64 app ships its own .NET 10 (`dotnet` folder), so nothing extra is
    installed.
  - PDFs are made with Microsoft Edge, which is part of Windows 11.
  - iPhone (HEIC) photos: pi-heif has no ARM64 build, so the build compiles it from pi-heif's own source
    with the decoder only. Like every other build, it has no GPL code.
  - The x64 and ARM64 installers install to the same place and keep the same data.
- **Mac with Intel** – `FIT-<version>-mac-intel.dmg` (macOS 12+). cryptography and argon2-cffi-bindings no
  longer publish Intel Mac builds, so the build compiles the same versions (OpenSSL built in).
- **Linux** – `FIT-<version>-linux-x64.AppImage` and `-linux-arm64.AppImage`. Needs glibc 2.35+: Ubuntu
  22.04, Debian 12, Mint 21, Fedora 36, Raspberry Pi OS Bookworm 64-bit or newer.
  - FIT opens in the default web browser and runs on this computer only.
  - Only the browser tab FIT opened can use it (a one-time link sets a cookie that stops working when FIT
    quits). Other browsers, other users and other programs get "Open FIT from its menu entry".
  - **Quit** on the menu bar closes FIT. Starting FIT again opens a new tab.
  - Keys are kept in the system keyring (GNOME Keyring / KDE Wallet), or in `secrets.json` (readable
    only by you) if no keyring runs. Admin → About shows which.
  - FIT adds itself to the applications menu.
  - PDFs use the Chrome headless shell inside the AppImage. On ARM64 it's the same engine, built by the
    Playwright project.

### Changed
- Admin → About shows the app and processor (e.g. "Windows app, ARM64") and where the keys are kept.
- `FIT --browser` on Windows/Mac uses the same one-time link and Quit as the Linux app. If the app window
  can't open at all, FIT now opens in the browser that way instead of failing.
- Help, the README (new *Which download?* table and *Linux app* section), INSTALL-DOCKER.md and
  THIRD_PARTY_LICENSES.txt (new components: .NET 10, the AppImage runtime, Playwright's Chromium build,
  SecretStorage, jeepney) cover all editions.
- Quit right after the window opens now waits for the page to finish loading, so the window always closes.
- Emails (backup alerts, password recovery) no longer wait on a DNS look-up of this computer's name before
  connecting – on some networks and Macs that took over 30 seconds. FIT now introduces itself to the mail
  server with the computer's own name.
- The GitHub build makes and tests six desktop downloads. New tests: `desktop/test_browser_mode.py`, a
  real GNOME Keyring on Linux (`desktop/with_keyring.sh`), and window tests on Windows ARM64 and Intel Mac.

## 2.5.0 – 2026-12-22

### Added
- **Forgotten password recovery for the Windows and Mac apps.** It works as on Docker: set up the email
  server in Admin → Backup alerts and turn on Admin → Password recovery; *Forgot password?* on the
  sign-in page then emails a one-time code (8 characters, 15 minutes, once; at most 3 an hour; 5 wrong
  tries cancel it). Emails say "in the FIT app on the PC/Mac" in place of an IP address. Set it up before
  you need it – the apps have no other way to reset a forgotten password.
- Admin → About: **Created by DarkShadow-1 & Claude**, under the version.

### Changed
- Admin → Password recovery is shown only while **sign-in is on** (every edition). With sign-in off it's
  hidden and *Forgot password?* is unavailable; the settings are kept for when sign-in is turned back on.
- README (new *Forgotten password (Windows and Mac)* section and install steps, Credits), INSTALL-DOCKER.md
  and Help updated. New `tests/release_250_test.py` runs for Docker, Windows and Mac.

## 2.4.2 – 2026-12-22

### Changed
- iPhone (HEIC) photos are now read with **pi-heif** in place of pillow-heif. pi-heif only reads HEIC
  photos (FIT converts them to JPEG when they're added, as before), and its builds contain no GPL code:
  pillow-heif's builds included the x265 encoder, which is GPL-2.0. Nothing changes for you.

### Added
- FIT is released under the **MIT License**. `LICENSE` and `THIRD_PARTY_LICENSES.txt` (every
  third-party component, which edition includes it, and the license texts) now ship with every
  edition (as `LICENSE.txt`): in `/srv/fit` in the Docker image, in the install folder on Windows, and in the .dmg and
  `FIT.app/Contents/Resources` on the Mac. Help → Admin explains where to find them.
- Tests for HEIC photos (`tests/release_242_test.py` and the desktop self-test) and for the license files
  in the Docker image (container test).

## 2.4.1 – 2026-12-22
- The top menu bar stays at the top of the window while you scroll (all editions). Links to part of a page
  (Help topics, Admin sections) stop just below it. Printouts and PDFs are unchanged.
- Dependabot no longer proposes PostgreSQL major versions or Python minor-version jumps (they need a planned
  migration).

## 2.4.0 – 2026-12-22
- **Python 3.13** for the Docker image and the Windows and Mac apps (was 3.12).
- **Docker: FIT runs as an ordinary user** (`fit`, uid 10001), not root. On start, the entrypoint takes over
  the files an older version left (photos, documents, backups) and makes sure the backup folder is writable,
  then switches user – also for `./entrypoint.sh backup`, `restore` and the other commands (a root-only
  `--identity` key file still works). If the backup folder can't be written as `fit` (e.g. NAS permissions),
  FIT keeps running as root and Admin explains how to fix it with `PUID`/`PGID`. Admin → About shows
  *Runs as*.
- **Pinned images:** `postgres:17.12-alpine` and `caddy:2.11.9-alpine` (were `17-alpine` / `2-alpine`);
  Dependabot now proposes their updates. CI checks the pinned versions exist and runs the built image.
- **CSRF tokens** on every form and background request (all editions). FIT adds the token as the first field
  of every form on every page, and checks it without holding large uploads in memory. An old page whose
  sign-in has expired goes to the sign-in page; a forged or missing token is refused and logged.
- **Sessions** (Admin → Settings → Sessions): next to the inactivity timeout, *A sign-in lasts at most*
  (1 hour – 1 week, default 12 hours) and **Sign out everywhere**.
- **Bulk edit:** tick firearms (or accessories) in the list and *Edit selected* to change storage location,
  style, caliber, finish, action, grip material, condition or C&R (accessories: location, category) on all
  of them at once, or add a line to their notes. Each change is in the audit log.
- **Duplicate** on a firearm's page starts a new firearm with its details (not its serial numbers, purchase
  and sale details, notes, photos or documents).
- README: the opening paragraph describes the three versions (Windows and Mac stand-alone apps, Docker).

## 2.3.0 – 2026-12-22
- **Backup checks are shown:** *Back up now* says "Backup saved and checked: … (complete – …)"; Admin →
  Backups shows **Last check: ✓ Passed** (or ✗ Failed with the reason) and a ✓ next to each checked
  backup; the audit log entry says what the check found.
- **How often to back up** (Admin → Backups): daily, weekly, every 2 weeks, monthly (same day each month) or
  every N days (1–365). Docker backs up at `FIT_BACKUP_TIME` on the due day; the Windows/Mac apps when open
  and the last backup is that old. Admin shows the next backup. The dashboard's "no backup" warning and the
  overdue alert follow the schedule (the alert is now "a scheduled backup is late by …"; a 2.2 setting
  carries over).
- **Keep this many** (Admin → Backups): how many backups are kept, 1–365 (Docker: starts at
  `FIT_BACKUP_KEEP`).
- **Dashboard:** new switches in Admin → Settings → Dashboard to hide *Ammo on hand* and *Recently added*.
- **Password recovery by email** (Docker, off until turned on in Admin → Password recovery, which needs
  the current password and the email server from Backup alerts): *Forgot password?* on the sign-in page
  emails a one-time 8-character code, valid 15 minutes, to the recovery address. At most 3 codes an hour,
  5 wrong tries cancel a code, wrong codes count toward the sign-in lockout and show in Failed sign-ins,
  and the answer is the same whether or not the username exists. Only a keyed hash of the code is stored.
- **Changing the password signs out every other session** – after a recovery reset, Change password, or
  `set-password` on the server – and, with recovery on, FIT emails "Your FIT password was changed".
  (Sessions from before 2.3 sign in once more after the update.)
- **Quit** on the top menu bar of the Windows and Mac apps closes FIT (the build's window test now uses it).

## 2.2.0 – 2026-12-22
- **Every backup is checked after it's written.** Docker: the database dump must be readable by `pg_restore`,
  the archive must read from start to end, and the file in the backup folder must be complete (an age file's
  exact size is known from what was encrypted, so a cut-off file is caught); unencrypted copies are compared
  byte for byte. Windows/Mac: the whole `.fit` is read back and decrypted with the backup password. A backup
  that fails the check is deleted and reported – every file in the folder is one that opens.
- **Backup alerts** (Admin → Backup alerts): Home Assistant webhook, ntfy, any JSON webhook, and/or email
  (SMTP; the password is stored encrypted). Alerts when a backup fails (at most once per 12 hours for the same
  failure), when there's been no successful backup for 1–7 days (optional), and when backups work again.
  *Save and send a test alert* checks the setup.
- **Sign-in protection** (Docker, Admin → Sign-in protection): after too many wrong passwords, sign-in is
  refused for a while – counted separately per username and per IP address, each with its own on/off, free
  attempts, first wait, growth (multiply, or add seconds), longest wait and "forget after". While locked the
  password isn't checked. Defaults: on; 5 free attempts per username and 10 per address, then 30 s doubling to
  15 min. Current counts can be cleared on the Admin page or with `./entrypoint.sh unlock`.
- **Admin → Failed sign-ins:** every failed or refused sign-in with date, time, username, IP address and
  result; filter by username or address. Kept 90 days, then deleted (with their audit-log lines).
- **Security headers** on every page: Content-Security-Policy (only FIT's own scripts – inline scripts need a
  per-page nonce – and FIT can't be framed by other sites), X-Content-Type-Options, X-Frame-Options,
  Referrer-Policy, Permissions-Policy, Cross-Origin-Opener/Resource-Policy, and HSTS over HTTPS. Stored photos
  and documents are served with a sandboxing policy. Inline event handlers were moved into fit.js.
- Fixed: in the Windows and Mac apps, times (audit log, item history) were shown in UTC instead of local time.
- The desktop build's window test now also checks that the app's JavaScript bridge works.

## 2.1.1 – 2026-12-21
Docker backups when the backup drive is full:
- A failed backup no longer leaves a partial file behind (backups are written under a hidden temporary
  name and only renamed when complete). Empty leftovers from older versions are removed.
- Backups beyond `FIT_BACKUP_KEEP` are removed *before* the new one is written – previously only after a
  successful backup, which never happened once the drive was full. Never more than the keep rule allows.
- FIT checks the free space first and explains a full drive in plain words: how much the backup needs, how
  much is free, and how much FIT's backups use.
- Admin → Backups shows how much space the backups use and how much is free in the backup folder (all editions).

## 2.1.0 – 2026-12-20
- **Photos and documents are encrypted** in every edition (Windows, Mac and Docker): originals, display
  copies, thumbnails and uploaded documents, with AES-256-GCM. FIT decrypts a file only to show it or to put
  it in a PDF; pages tell the browser not to keep a copy.
  - Windows / Mac: the key is derived from the database key, so nothing new needs keeping safe.
  - Docker: the key is derived from `FIT_ENCRYPTION_KEY` in `.env` – which now protects the photos as well as
    the serial numbers. Keep a copy of `.env` off the server.
- **Automatic upgrade:** existing photos and documents are encrypted the first time 2.1 starts (each one is
  checked before it replaces the original). Files brought in by a Transfer import or a Docker restore are
  encrypted too.
- Transfer files still carry plain photos inside their own encryption, so they open in any FIT copy.
- PDFs: the PDF engine gets decrypted copies in a private temporary folder that is deleted straight after.
- Windows / Mac: **Start fresh** (database key missing) also keeps the locked photos, as `data/media.locked-…`.
- Help, README and INSTALL-DOCKER.md: what is and isn't encrypted, updated.

## 2.0.0 – 2026-12-20
Major change for the **Windows and Mac apps**: the whole database is now encrypted. The Docker version is unchanged.

- **Encrypted database:** `fit.db` – every firearm, accessory, ammo entry, list, cost, note, login and the audit
  log – is encrypted with SQLCipher 4 (AES-256). The file can't be opened by anything without FIT's key. Serial
  numbers stay encrypted on their own as well. Speed is the same in everyday use.
- **Automatic upgrade:** the first time 2.0 starts, an existing database is encrypted in place (a moment; it is
  checked table by table before the old file is replaced, and nothing is lost). Older safety copies
  (`fit.db.before-key-repair-…`) are encrypted too. FIT only encrypts after confirming the key is safely stored.
- **The key** is a random 256-bit key kept with FIT's other secrets in Windows Credential Manager / the macOS
  Keychain. FIT now keeps every key it has ever used in that entry, so a replaced key can always be found.
- **If the key is ever missing**, FIT asks at start-up: **Quit** (nothing changes) or **Start fresh** (the locked
  database is kept as `fit.db.locked-…` and an empty one is opened, ready to restore a backup with the backup
  password). FIT never replaces a key when it can't open the database.
- **Backups and Transfer files** are unchanged (`.fit`, AES-256, protected by the backup password / your
  password), so they still open on any computer and in Docker.
- **Admin → About** shows *Database encryption: On*; the self-test checks it.
- **Help:** new *Encryption and security* topic (what is and isn't encrypted, the keys, what to do if FIT can't
  open its database); Backups, Transfer and app notes updated. README and INSTALL-DOCKER.md have the same.
- Fixed: on a computer without a working credential store, FIT didn't save its secrets to `secrets.json`.
- Note: FIT 1.x can't open a 2.0 database – don't install 1.x over 2.0 (use a Transfer file if ever needed).

## 1.19.1 – 2026-12-17
- **Accessories page:** Print and Save as PDF now print exactly what the list is showing – the search and the
  Show, Category, Firearm and Location filters all apply. The report's title and file name say what it was
  filtered by (e.g. "Accessories – Holster · Gun Safe"). The Reports page still offers all accessories or one
  category.

## 1.19.0 – 2026-12-17
- **Accessories page: Search box** at the left of the filters. The list narrows as you type – name, category,
  manufacturer, model, serial number (with or without dashes), notes, location and firearm; several words must
  all match; Esc clears it. Works together with Show, Category, Firearm and Location; the counts and totals
  follow what's shown.

## 1.18.2 – 2026-12-16
- Firearm **Edit** form, *Work performed*: the Work performed box is wide again and the Date box narrow (a column
  width meant for the firearm's page was also applied to the form).

## 1.18.1 – 2026-12-16
- **Accessories page:** the ✕ (delete) button was partly cut off on rows with Edit, Split and ✕. The list now
  uses more of a wide window (up to 1700 px instead of 1200), and the Edit / Split / ✕ buttons stay pinned at the
  right edge – if the table is wider than the window, the rest of it scrolls sideways underneath them.

## 1.18.0 – 2026-12-16
- **Photo privacy:** the location (GPS) a phone records is removed from every stored photo – new uploads,
  all existing photos (once, at start-up) and photos brought in by Transfer/restore. Date taken and camera are
  kept; JPEG pictures themselves are not re-compressed.
- **Backup warnings:** red warning on the dashboard (and Admin) when there's been no backup for 3 days;
  desktop apps also warn when the backup folder is on the same drive as FIT (not for OneDrive / iCloud /
  Dropbox / Google Drive / Synology Drive folders).
- **Firearms list:** larger photo per row (📷 when none), **Caliber** and **Location** filters, click-to-sort
  column headings.
- **Search everything:** a search box in the top menu finds firearms (including sold), sights/scopes and
  lights/lasers, accessories, ammo, work performed and document names; serial numbers match with or without
  dashes; results grouped with the matches highlighted.
- **Photo tools:** ⟲ / ⟳ turn a photo (JPEG originals keep full quality); drag photos into the three
  **Datasheet photo** boxes, or between them to change the order – saved straight away.
- **Swap sights and lights:** *Move to storage* takes a firearm's sight/scope or light/laser off and keeps it
  as an accessory; *Install on firearm…* makes an accessory a firearm's sight/scope or light/laser, moving the
  one it replaces to storage.
- **History** on every accessory and sight/light (bottom of its Edit page): added, moved, split, installed,
  taken off – it follows the item through every move and travels with Transfer files. Earlier moves are rebuilt
  once from the audit log.
- **Components updated** to current versions (FastAPI, SQLAlchemy 2.1, Pillow 13, WeasyPrint 70, pywebview 6,
  PyInstaller 6.22 and more), and **Dependabot** now proposes updates weekly (security fixes as soon as published).
- **Docker tests on GitHub:** every change runs the full test suite against PostgreSQL 17 before the image is
  published; Dependabot's proposals are tested too.
- The long "Firearms Inventory Tracker" text beside the FIT logo is hidden to make room for the search box.
- Database update 0008 runs automatically.

## 1.17.1 – 2026-12-16
- Firearm page: **Work performed** now has its own full-width box (below Photos) instead of being squeezed
  between Documents and Linked accessories, where it ran over the edge. Boxes shown side by side can no
  longer spill into each other.

## 1.17.0 – 2026-12-16
- **Work performed** on a firearm (machining, milling, coating, porting…): any number of jobs, each with
  **Company**, **Work performed**, **Date** and **Cost**. Entered on the firearm's Edit form (+ Add another
  job / ✕), listed on the firearm's page, printed on the datasheet (without prices on the no-price
  versions), and shown on the dashboard. The cost is added to the firearm's **total cost** everywhere.
- **Exports brought up to date:** the CSV and the Excel *Firearms* sheet now include work performed
  (jobs and total cost) and the sight/scope and light/laser name, category, location and notes; the Excel
  workbook has a new *Work Performed* sheet (one row per job).
- Transfer files carry work performed. Database update 0007 runs automatically.

## 1.16.1 – 2026-12-16
- **Windows app: PDFs no longer depend on Microsoft Edge.** FIT now ships its own PDF engine (as the Mac app
  does). Some PCs – work-managed ones especially – block Edge from making PDFs in the background, which
  gave “Could not save … HTTP Error 500” on datasheets and the accessories report. If an engine fails, FIT
  tries the next (its own, then Edge, then Chrome), and fit.log records what happened.
- If no engine can make a PDF, you now see the reason instead of “HTTP Error 500”.
- **Lists** page: the drop-down lists are in A–Z order.

## 1.16.0 – 2026-12-16
- **Accessory quantity.** One row for identical items (e.g. 6 magazines). *Cost* is the price paid for
  one and is never changed; the row's cost is quantity × cost each, and that's what goes into the totals,
  the firearm's total cost, the datasheet, reports and the Excel export.
- **Split** (rows with a quantity of 2+): move some of them to a firearm or another location; they become
  their own row and the rest stay behind.
- A **serial number** means one item: Quantity locks at 1. **Add as separate items** on the Add form
  adds one row each (the serial goes on the first; add the others with Edit).
- An accessory assigned to a firearm with no location of its own is shown at **the firearm's location**
  (“Same as the firearm”), and the Location filter finds it there.
- The Accessories list is in **A–Z order** by name (column headings still sort).
- **Accessories report:** new **Qty** and **Notes** columns; cost is quantity × cost each.
- Database update 0006 runs automatically; existing accessories have quantity 1.

## 1.15.0 – 2026-12-15
- A firearm's **sight/scope** and **light/laser** now have their own **Name**, **Location** and **Notes**,
  edited from their **Edit** page on the Accessories list. Name blank = "Sight / Scope" / "Light / Laser";
  Location blank = same as the firearm. They show on the Accessories list, its filters and the accessories
  report. (Database update 0005 runs automatically.)

## 1.14.2 – 2026-12-15
- **Accessories page:** **Edit** on a firearm's sight/scope or light/laser now opens its own edit page, the
  same as for other accessories (category, type of sights, manufacturer, model, serial number, cost), instead
  of the firearm's form. Saving returns to the Accessories list. They can still be changed on the firearm's
  form too.

## 1.14.1 – 2026-12-15
- **Accessories page:** all rows now look and work exactly the same – a Category drop-down that saves as
  soon as you pick, plain text for the rest, and one **Edit** button. The shading and "From firearm" badge
  are gone; a firearm's sight/scope and light/laser are named *Sight / Scope* and *Light / Laser*, with the
  sight type in Notes, and their **Edit** opens the firearm's form.

## 1.14.0 – 2026-12-15
- **Accessories page:** every row is now shown the same way, as plain text. Accessories have an **Edit**
  button that opens an edit page (name, category, manufacturer, model, serial, cost, location, firearm,
  notes) – no more editable boxes with a per-row Save. Sight/scope and light/laser rows keep
  **Edit on firearm**.
- Firearm page → Linked accessories: each one has **Edit** too; saving returns to the firearm.
- Help updated.

## 1.13.1 – 2026-12-14
- Fixed: the total lines on the dashboard (Total, Difference, Total rounds) were smaller and grey – they're
  now the same size as the rows above, in bold. (A style meant only for the Accessories notes was applied
  to every table.)
- Setup: sign-in can only be turned off by the setup page's own switch; anything else keeps sign-in on.

## 1.13.0 – 2026-12-14
- **Admin → Settings** (new section):
  - **Sign-in on/off.** Turning it off needs the current password; FIT then opens straight to the dashboard,
    *Sign out* is hidden and audit entries are marked “(no sign-in)”. Turning it on asks for the username
    and password (or creates them). **Docker:** a clear warning is shown, and the FIT password is still
    required to reset the database, replace it from a Transfer file or backup, and turn sign-in back on.
  - **Idle sign-out:** 5 minutes to 8 hours, or never.
  - **Dashboard:** hide the cost of firearms and/or sold firearms; the Backups box widens to fill the row.
- **First-time setup** has a *Require sign-in* switch (on by default). Off on Windows/Mac: no account
  needed. Off on Docker: a password is still set for the protected actions.
- Settings belong to each copy – Reset, Restore and Transfer don't change them.
- Help updated (new *Settings* topic).

## 1.12.0 – 2026-12-13
- **Help page** (top menu, right of Admin): explains every screen, button and setting – dashboard,
  firearms, photos, documents, sold, accessories, ammo, reports, lists, import, backups, transfer,
  exports, encryption check and admin. The wording matches the edition (Docker, Windows or Mac).
- **Search** at the top of Help: type any words to show only the topics that contain them, with the
  matches highlighted; Enter jumps to the best match, Esc clears. The topic list on the left dims topics
  that don't match.

## 1.11.0 – 2026-12-13
- **Dark mode.** A sun/moon button left of *Sign out* switches between light and dark. FIT remembers
  the choice (kept in the database, so it also sticks in the Windows and Mac apps). PDFs and printouts
  stay light.
- Dashboard counts are now in the order Total firearms, PCCs, Pistols, Revolvers, Rifles, Shotguns
  (any other styles follow).

## 1.10.0 – 2026-12-12
- **Mac app** for Apple Silicon Macs: `FIT-<version>-mac-arm64.dmg` on the Releases page. Same features as
  the Windows app – data in *~/Library/Application Support/FIT*, secrets in the macOS Keychain, daily `.fit`
  backups, Transfer to/from Windows and Docker. PDFs come from a Chrome PDF engine built into the app, so
  they look the same as on Windows. **Print** opens the PDF in Preview to choose a printer.
- The desktop builds now run as one workflow (Windows + Mac) and publish one release per version. The Mac
  app is only rebuilt when the version number changes.

## 1.9.1 – 2026-12-12
- Accessories page: the cost line at the bottom now also shows **total accessories** (separate
  accessories + sights & lights on firearms) for what's shown.

## 1.9.0 – 2026-12-12
- **Duplicate serial number check.** When you save a firearm (serial, sight/scope serial, light/laser
  serial) or an accessory, FIT checks every other serial it holds. If one matches, a page shows where it's
  already recorded (with links) and offers **Save anyway** or **Go back**. Serials are compared ignoring
  capitals, spaces and dashes, and only when the manufacturers are the same or one isn't known – different
  makers can use the same number.
- Spreadsheet import preview lists serial numbers used on more than one row.
- Admin → **Duplicate serial numbers** lists any that already exist.

## 1.8.1 – 2026-12-12
- **Total firearm cost now includes the accessories linked to the firearm** (gun + sight/scope +
  light/laser + linked accessories) – on the firearm page (new *Linked accessories* line), the edit form,
  the datasheet's Total Price (new *Accessories Price*), the Summary report, the dashboard (new lines for
  lights/lasers and linked accessories) and the exports (new *Linked Accessories Cost* column).

## 1.8.0 – 2026-12-12
- Accessories page:
  - **Filters:** Show (everything / separate / sights & lights on firearms), **Category**, **Firearm**
    (or “not assigned”) and **Location** – they combine, apply as soon as you pick, and stay in place when
    you save a row. “Showing N of M” and the cost line reflect what's shown; **Clear filters** resets.
    The Print / Save as PDF bar starts on the category you filtered by.
  - **Sort by any column:** click a heading (again to reverse). Costs sort as amounts, blanks go last, and
    the sort is remembered.

## 1.7.1 – 2026-12-11
- Fix: **Reset database** failed once a firearm's sight/scope or light/laser had been given an accessory
  category (1.7.0). The reset now works out the right order from the database itself.

## 1.7.0 – 2026-12-11
- **Accessories list report** – print or save as PDF either all accessories (grouped by category with
  subtotals and a total) or just one category. On the Accessories page, and as report 8 on Reports.
  Includes separate accessories and each firearm's sight/scope and light/laser.
- **Accessory categories are easier to change:** picking a category in a row now saves straight away
  (no need to click Save). The sight/scope and light/laser rows from firearms now have a category
  drop-down too (e.g. file a red dot under *Optic*), saved with the firearm.
- Database upgrade runs automatically on start (Docker and Windows).

## 1.6.0 – 2026-12-11
- **Accessories page shows every active firearm's sight/scope and light/laser automatically** –
  manufacturer, model, serial number and cost, assigned to the firearm, marked *From firearm*. They are
  entered once (on the firearm or by import) and edited there (**Edit on firearm** opens the right section),
  so nothing is duplicated and costs are counted once. A **Show** filter switches between all, separate
  accessories, and sights & lights on firearms.
- Excel export: the Accessories sheet includes sights and lights on firearms (Source = “On firearm”).

## 1.5.0 – 2026-12-11
- **Accessories:**
  - **Category** is now a drop-down list (with “+ Add new…”), edited on Lists → Accessory Category
    or with the new **Edit categories** button. Existing categories are moved into the list automatically.
  - New **Model** and **Serial Number** fields (serial numbers are encrypted like firearm serials).
  - Shown on the Accessories page, the firearm page (linked accessories), datasheets, the Excel export
    and Transfer files. Transfer files from older versions still import (categories are carried over).
- The Encryption check (Admin) also covers accessory serial numbers.
- Database upgrade runs automatically on start (Docker and Windows).

## 1.4.3 – 2026-12-11
- Windows: **Reset database** (and Back up now) no longer fail when some serial numbers can't be read.
  The safety backup is then an exact copy of the database and photos (`fit-backup-…-raw.zip`) instead of a
  `.fit` file, so nothing is lost if the original key ever turns up.
- The “serial numbers can't be read” warning clears as soon as the database is reset or re-imported.

## 1.4.2 – 2026-12-11
- **Windows: fixes serial numbers showing “[unreadable…]”** after FIT was restarted. FIT 1.4.0 could
  pick up a different encryption key on a later start. Now:
  - All secrets are kept together in **one** Credential Manager entry
    (“FIT - Firearms Inventory Tracker/secrets”).
  - On every start FIT tries every key it can find (including the older 1.4.0–1.4.1 entries) and uses the
    one that reads the most serial numbers. If serials were saved with two different keys, they are
    re-encrypted with one key – a copy of the database is saved first (`fit.db.before-key-repair-…`).
- Admin → **Encryption check**: shows how many serial numbers can be read and lists any records that need
  attention.
- The Windows build now also tests key recovery against the real Credential Manager.

## 1.4.1 – 2026-12-11
- **Serial numbers showing “[unreadable – wrong FIT_ENCRYPTION_KEY]”** – safeguards:
  - Windows app: the encryption key is checked against the database on every start. If the key in
    Credential Manager doesn't match but a saved copy does, FIT uses the right one and repairs Credential
    Manager. A key is never silently replaced.
  - All versions: if serials can't be read, a warning appears at the top of every page; saving a firearm
    keeps the stored serial instead of overwriting it; Transfer export refuses (so the problem can't spread).
  - Spreadsheet import and Excel/CSV export never treat the “[unreadable…]” message as a serial number
    (import flags the cell and leaves it blank).
- Light/Laser serial numbers are masked in the audit log, like the other serials.

## 1.4.0 – 2026-12-11
- **Windows app** (first version): FIT runs on a Windows PC as a normal program – no Docker, server or
  certificates. Download `FIT-Setup-1.4.0.exe` from the GitHub Releases page.
  - Same screens, reports, import and Transfer as the Docker version, built from the same code.
  - Data is kept in one SQLite database in `%LOCALAPPDATA%\FIT`; secrets in Windows Credential Manager.
  - PDFs are made by Microsoft Edge (built into Windows), with the same layouts.
  - Real Windows Save / Folder dialogs for PDFs, ZIPs, exports and transfer files.
  - Backups: once a day while FIT is open, as password-protected `.fit` files in a folder you choose
    (default: Documents\FIT Backups). Restore from Admin; any backup can also be imported into the
    Docker version with Admin → Transfer using the backup password.
- Transfer files move between Docker and Windows in both directions.
- Docker: no changes in behaviour.

## 1.3.3 – 2026-12-11
- Updated **FIT Example Spreadsheet.xlsx** with the new fields and instructions.
- Spreadsheet import: accepts the **Thread Size** column name, and reads the Thread Size (with
  Common Calibers / Platforms) and Light/Laser Manufacturer lists from Index_Lists.

## 1.3.2 – 2026-12-11
- Threaded Barrel Size and Thread is locked and blank unless Threaded Barrel is **Yes** (blank or No).
  Spreadsheet import: a row with a thread size but no Threaded Barrel answer is imported as Yes.

## 1.3.1 – 2026-12-11
- Threaded Barrel = **No** clears and locks Threaded Barrel Size and Thread on the Add / Edit form; the server
  and spreadsheet import enforce it too.

## 1.3.0 – 2026-12-11
- New firearm fields (Add / Edit, View, datasheets, exports, Transfer, spreadsheet import):
  - **Barrel:** Ported, Compensated, Threaded Barrel (Yes/No), and **Threaded Barrel Size and Thread** –
    a new list preloaded from Thread_Barrel.xlsx (11 sizes). The drop-down shows the size and its common
    calibers while open, and just the size when closed.
  - **Light / Laser:** Manufacturer and Model (model list filtered by manufacturer, "+ Add new…" on both),
    Serial Number (encrypted like other serials), and Cost.
- **Total firearm cost** is now gun + sight/scope + light/laser (screens, datasheets, summary, exports).
- Datasheet and Datasheet_NP: three new rows in the same layout; still one page per firearm.
- Lists screen: Threaded Barrel Size and Thread (with Common Calibers / Platforms), Light / Laser
  Manufacturer and Light / Laser Model.
- Spreadsheet import reads the new columns when present (Ported, Compensated, Threaded Barrel,
  Threaded Barrel Size and Thread, Light/Laser Manufacturer, Light/Laser Model, Light/Laser Serial Number,
  Light/Laser Cost).
- Database upgrade runs automatically on start; existing firearms are kept.

## 1.2.1 – 2026-12-11
- Firearm page: **Datasheet PDF…** and **Datasheet (no prices) PDF…** now ask where to save (Chrome / Edge),
  and new **Print datasheet** / **Print (no prices)** buttons open the print dialog.

## 1.2.0 – 2026-12-11
- **Transfer** (Admin → Transfer): export the complete inventory – firearms, lists, ammo, accessories,
  photos and documents – to one password-protected `.fit` file, and import it into another copy of FIT
  so it matches exactly. Works between Docker and the future Windows and Mac apps.
  - Import shows what's in the file next to what's in this copy, needs REPLACE typed to confirm, and makes
    a backup of this copy first. If anything fails, nothing is changed.
  - Files are encrypted with AES-256-GCM (scrypt password key); wrong passwords, damaged or cut-off files,
    and files from a newer FIT are refused with a clear message.
  - Command line: `./entrypoint.sh export` and `./entrypoint.sh import <file>`.
- Caddy upload limit raised to 4 GB for large transfer files (redeploy the stack to apply).

## 1.1.1 – 2026-12-11
- Import instructions and FIT Example Spreadsheet.xlsx now consistently call the lists worksheet “Index_Lists”.

## 1.1.0 – 2026-12-11
- Import page: import instructions and a **Download FIT Example Spreadsheet.xlsx** button
  (asks where to save in Chrome / Edge).
- Import no longer uses Photo1–Photo3 columns or a photo upload; add photos on each firearm's page.
  Spreadsheets that still have those columns import fine (the columns are ignored).
- The lists worksheet can be named either Index_Lists or Index_List.

## 1.0.2 – 2026-12-10
- Export to Excel and Export CSV now ask where to save (Chrome / Edge), on the Reports and Admin screens.

## 1.0.1 – 2026-12-10
Bug fixes.

- Datasheet photos: portrait and camera-rotated photos were cropped to a sliver. Every photo now
  shows whole, sized to fit its box (PDFs and printing).
- Print: printing no longer goes through the browser's PDF viewer (which did nothing, or
  downloaded the file and opened Acrobat when Chrome is set to download PDFs). Print now opens the
  computer's print dialog directly for all seven reports.
- Reports 1 and 2: the ZIP button is now "Save as ZIP…" and asks where to save (Chrome / Edge).
- Firearms Inventory Summary: the total prints once, after the last item, instead of at the bottom
  of every page.

## 1.0.0 – 2026-12-10
First release.

- Firearms: add, edit, view, search, sort (Manufacturer → Model → Serial or by record number),
  Prev/Next and Manufacturer + Model jump list, mark sold / unsold, delete.
- Permanent record numbers starting at 001.
- "+ Add new…" on every drop-down in the Add / Edit form; seller fills in City/State;
  sight manufacturer filters sight models; live total cost.
- Photos: multi-upload (JPG, PNG, HEIC…), gallery with full-size viewer, captions,
  choose Datasheet Photo 1–3. Documents (receipts, manuals, certificates).
- Drop-down lists screen with edit, reorder, deactivate, delete and merge.
- Ammo stock counts and accessories (linkable to a firearm).
- Dashboard with counts by style and caliber, costs, sold totals, ammo, backup status.
- Reports 1–7 matching the workbook's Datasheet, Datasheet_NP and Sum_List layouts,
  with Print (any printer) and Save as PDF (file or folder picker, ZIP fallback).
- Excel and CSV export.
- Workbook import with preview: typo suggestions, City/State differences, photo matching by file name.
- Login (argon2), idle sign-out, serial numbers encrypted at rest, audit log.
- Nightly age-encrypted backups (database + photos), Back up now, restore and reset (web and command line).
- Docker image on GHCR; compose stack with PostgreSQL 17 and Caddy HTTPS.
