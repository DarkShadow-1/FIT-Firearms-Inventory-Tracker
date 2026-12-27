# Installing FIT on Docker

These steps install **FIT – Firearms Inventory Tracker** on a computer that runs Docker: a Linux server, a
mini PC, a NAS with Docker (Synology, QNAP, Unraid…) or a Mac with Docker Desktop. FIT runs as two
containers, **fit-app** (FIT itself) and **fit-caddy** (HTTPS), and you use it in a web browser from any
computer, tablet or phone on your network.

> **Only need FIT on one computer or tablet?** The stand-alone apps need no Docker: Windows, Mac, Linux
> and Android – see *Which download?* in the [README](README.md). Data moves between any of them and Docker
> with a Transfer file.

> ⚠️ **Home network or VPN only.** FIT is made to be used on your own network. To use it away from home,
> connect to your home network with a VPN first (WireGuard, Tailscale, OpenVPN, or your router's or NAS's
> VPN). **Never forward FIT's ports (8443, 8081) on your router, and don't publish FIT through a public
> reverse proxy or tunnel** (Cloudflare Tunnel, ngrok, a Synology "QuickConnect"/reverse-proxy rule…). FIT
> has a sign-in, lockouts and encryption, but it isn't built or tested to face the whole internet. See
> [SECURITY.md](SECURITY.md).

There are two ways to install:

- **The installer** (`install.sh`, below) – one command on the Docker computer. It checks Docker, asks a few
  questions, makes the encryption keys and the backup password, writes `docker-compose.yml` and `.env`,
  starts FIT and waits until it's ready. Run it again later to update FIT; it never replaces your keys.
- **Dockhand, Portainer or another Docker manager** – see [Using Dockhand or Portainer](#using-dockhand-or-portainer).

Upgrading an old **FIT 1.x or 2.x** setup (with a `fit-db` PostgreSQL container)? See
[Upgrading from FIT 1.x or 2.x](#upgrading-from-fit-1x-or-2x) first.

---

## What you need

| | |
|---|---|
| **Computer** | Linux (Ubuntu, Debian, Raspberry Pi OS 64-bit…) or macOS, with an Intel/AMD (x86-64) or ARM64 processor |
| **Docker** | Docker Engine 24 or newer with **Docker Compose 2.23.1** or newer – check with `docker compose version`. Install: <https://docs.docker.com/engine/install/> |
| **Ports** | **8443** (FIT) and **8081** (certificate download) free on that computer – the installer lets you choose others |
| **Backup folder** | A folder for the backups – ideally a share on a NAS, mounted on the Docker computer |

---

## Step 1 – Download the installer

Open a terminal on the Docker computer (or `ssh` into it):

```sh
curl -fsSL -o install.sh \
  https://raw.githubusercontent.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/main/install.sh
```

(Or open the repository on GitHub → **install.sh** → **Download raw file**, and copy it to the Docker
computer, e.g. `scp install.sh user@192.168.1.50:~`.)

## Step 2 – Run it

```sh
bash install.sh
```

If you get *permission denied* talking to Docker, either run `sudo bash install.sh`, or add yourself to the
docker group (`sudo usermod -aG docker $USER`, then log out and back in).

Answer the questions. Press **Enter** to accept the suggestion in [brackets]:

| Question | What to enter |
|---|---|
| **Install FIT in** | The folder for FIT's files. Default `/opt/fit` (the installer uses `sudo` if needed). |
| **IP address or name you'll type in the browser** | This computer's IP address on your network (suggested automatically), e.g. `192.168.1.50`, or a name such as `fit.lan` if you have local DNS. |
| **Folder for backups** | A **full path** on this computer, e.g. your NAS share mounted at `/mnt/synology/backups/fit`. It's created if it doesn't exist. |
| **Time zone** | Used for the backup time and dates, e.g. `America/New_York`. |
| **HTTPS port / certificate port** | Keep `8443` and `8081` unless something else uses them. |

At the end it prints the address to open, e.g. `https://192.168.1.50:8443`.

### Keep `.env` safe – off this computer

The installer writes the keys into `.env` in the install folder. **Copy it into a password manager** (or onto
a USB stick kept somewhere safe). None of the keys can be recovered:

| In `.env` | Opens |
|---|---|
| **`FIT_DB_KEY`** | The database (`/data/fit.db`, encrypted with SQLCipher). Without it, it can't be opened at all. |
| **`FIT_BACKUP_PASSWORD`** | The backups (`.fit` files). Admin → **Show backup password** shows it too. |
| **`FIT_ENCRYPTION_KEY`** | Serial numbers, photos and documents. |
| `FIT_SESSION_SECRET` | Signs the sign-in cookie. Can be replaced (everyone is signed out). |

## Step 3 – First visit

1. **Trust FIT's certificate (once per computer).** FIT's HTTPS certificate comes from its own small
   certificate authority, so browsers warn until you trust it. Browse to `http://YOUR_IP:8081` – this
   downloads `FIT-root-ca.crt`. Then:
   - **Windows (Chrome / Edge):** double-click the file → *Install Certificate…* → *Local Machine* →
     *Place all certificates in the following store* → **Trusted Root Certification Authorities** → Finish.
     Restart the browser.
   - **macOS:** double-click → add to the *System* keychain → open it in Keychain Access → *Trust* →
     *Always Trust*.
   - **Firefox:** Settings → Privacy & Security → Certificates → View Certificates → Authorities → Import.
   - **iPhone / iPad:** open the address in Safari, install the profile (Settings → *Profile Downloaded*),
     then Settings → General → About → Certificate Trust Settings → turn it on.
   - **Android:** Settings → Security → *Encryption & credentials* → *Install a certificate* → *CA certificate*.
2. Open `https://YOUR_IP:8443`. On the setup page, create your login (or untick *Require sign-in*; FIT
   still asks for a password for the protected actions).
3. **Admin → Show backup password**: check it matches `FIT_BACKUP_PASSWORD` in your saved `.env`.
4. To bring in data: **Import** (if you keep your inventory in a spreadsheet – see the README), or
   **Admin → Transfer** (a `.fit` file from another copy of FIT).

**Help** in FIT's top menu explains every screen, and the button at the top of Help saves the complete
**FIT Instructions Guide** (PDF).

---

## Using Dockhand or Portainer

1. **Make the secrets.** On any machine with OpenSSL, run this four times and keep the results:
   ```sh
   openssl rand -hex 32
   ```
   Use them for `FIT_DB_KEY`, `FIT_BACKUP_PASSWORD`, `FIT_SESSION_SECRET` and `FIT_ENCRYPTION_KEY`.
   **Save all four in a password manager** – see the table above.
2. **Create the stack.** Paste [`docker-compose.yml`](docker-compose.yml) (or point the stack at this Git
   repository), and add the environment variables from [`.env.example`](.env.example):

   | Variable | Example | Notes |
   |---|---|---|
   | `FIT_HOST` | `192.168.1.50` | IP or hostname you'll type in the browser |
   | `FIT_DB_KEY` | *(64 hex characters)* | The database's key – **keep a copy** |
   | `FIT_BACKUP_PASSWORD` | *(random)* | Backups are encrypted with it – **keep a copy** |
   | `FIT_SESSION_SECRET` | *(random)* | |
   | `FIT_ENCRYPTION_KEY` | *(random)* | **Keep a copy** |
   | `FIT_BACKUP_PATH` | `/volume1/backups/fit` | **Full path to a folder that already exists** on the Docker host |
   | `TZ` | `America/New_York` | Used for backup time and dates |
   | `FIT_VERSION` | `latest` | Or a fixed version such as `4.0.0` |

3. **Deploy**, then do [Step 3 – First visit](#step-3--first-visit). Admin → About shows *Database:
   Encrypted file – SQLCipher …*.

On a **Synology**, keep the backup folder under `/volume1/…` (not the small system partition). FIT runs as
an ordinary user (uid 10001); if it can't write to the backup folder, Admin says so – put `PUID=` and `PGID=`
in the environment with the uid and gid of a DSM user who can write there (`id <your DSM user>` over SSH)
and redeploy.

---

## Updating

FIT checks once a day whether a newer version is out: the dashboard shows a note, and **Admin → Updates**
shows what's new (turn the check off there if you prefer). Make a backup first (**Admin → Back up now**),
then:

- **Installer setups:** `cd /opt/fit && bash install.sh`
- **Dockhand / Portainer:** with `FIT_VERSION=latest` (or the new version number), pull the image and
  redeploy.

The database is brought up to date when the container starts. Your keys, data and settings stay as they
are. To stay on a particular version, set `FIT_VERSION` (installer: `bash install.sh --version 4.0.0`;
back to the newest with `--version latest`).

---

## Everyday commands

Run these in the install folder (`cd /opt/fit`):

| To… | Run |
|---|---|
| **Update FIT** | `bash install.sh` |
| See if it's running | `docker compose ps` |
| See FIT's log | `docker compose logs -f fit-app` (Ctrl+C to stop watching) |
| Stop / start | `docker compose stop` / `docker compose start` |
| Back up now | `docker exec -it fit-app ./entrypoint.sh backup` (or **Admin → Back up now**) |
| List backups | `docker exec -it fit-app ./entrypoint.sh list-backups` |
| Forgotten password | **Forgot password?** on the sign-in page, if Admin → Password recovery is on (it emails a one-time code). Otherwise: `docker exec -it fit-app ./entrypoint.sh set-password <username>` |
| Locked out after wrong passwords | `docker exec -it fit-app ./entrypoint.sh unlock` (or wait; see **Admin → Sign-in protection**) |
| Export a Transfer file | `docker exec -it fit-app ./entrypoint.sh export` (into the backup folder) |
| Import a Transfer file | `docker exec -it fit-app ./entrypoint.sh import /backups/FIT-transfer-….fit` |
| Change a setting | Edit `.env` (e.g. `FIT_BACKUP_TIME`, ports, `PUID`/`PGID`), then `docker compose up -d`. **Never change `FIT_DB_KEY`, `FIT_BACKUP_PASSWORD` or `FIT_ENCRYPTION_KEY`.** |

How often FIT backs up and how many it keeps are set in **Admin → Backups** (no restart needed).

### Restore a backup (replaces everything in FIT)
Easiest: **Admin → Backups → Restore…** next to the backup – FIT shows what's in it before replacing
anything. From the command line:
```sh
docker exec -it fit-app ./entrypoint.sh list-backups
docker exec -it fit-app ./entrypoint.sh restore /backups/fit-backup-YYYYMMDD-HHMMSS.fit
```
A restore uses `FIT_BACKUP_PASSWORD` and needs the same `FIT_ENCRYPTION_KEY` the backup was made with.

### Move FIT to another computer
In FIT, **Admin → Transfer → Export to file…**, install FIT on the new computer with these steps, then
**Admin → Transfer → Open file** there. (Or copy the whole install folder *and* the `fit_media` volume – but
a Transfer file is simpler.)

### Remove FIT
```sh
cd /opt/fit
docker compose down          # stops and removes the containers – your data (volumes) is kept
docker compose down -v       # ALSO DELETES ALL DATA: firearms, photos, documents. Make a Transfer export first!
```
Backups in the backup folder are not touched by either command.

---

## What is encrypted in the Docker version

| Item | Protection |
|---|---|
| **The whole database** – every firearm, accessory, ammo entry, list, cost, note, login, setting and the audit log (`/data/fit.db`) | **Encrypted** (SQLCipher 4, AES-256) with `FIT_DB_KEY` |
| Serial numbers (firearms, sights, lights, accessories) | **Encrypted** a second time, on their own, with `FIT_ENCRYPTION_KEY` |
| Photos and documents (originals, display copies, thumbnails) | **Encrypted** (AES-256-GCM) in the `media` volume, with a key derived from `FIT_ENCRYPTION_KEY` |
| Backups – `fit-backup-YYYYMMDD-HHMMSS.fit` | **Encrypted** (AES-256-GCM) with `FIT_BACKUP_PASSWORD`; every backup is read back and checked after it's written |
| Transfer files – `.fit` (**Admin → Transfer**) | **Encrypted** (AES-256-GCM, key from the password you type, via scrypt) |
| The connection to FIT | HTTPS (Caddy), strict browser security headers, a CSRF token on every form |
| Excel / CSV exports, saved PDFs | **Not encrypted** – keep them somewhere safe |

The keys live in `.env`, outside FIT's data volume, so a copy of the volume or of a backup is useless without
them. FIT runs as an ordinary user (`fit`, uid 10001) inside its container. **Admin → Sign-in protection**
locks sign-in after too many wrong passwords, and **Admin → Failed sign-ins** lists every failed attempt.

---

## Upgrading from FIT 1.x or 2.x

FIT 1.x and 2.x stored their data in PostgreSQL (a `fit-db` container). **FIT 4 can't read that database
directly**: first upgrade to **FIT 3.3.0**, which moves everything into the encrypted database by itself and
checks every table, then upgrade to FIT 4 as usual. FIT 3.3.0's installer and compose files, and the exact
steps for the installer and for Dockhand/Portainer, are in [`upgrade/from-2.x`](upgrade/from-2.x/README.md).

If you run the FIT 4 installer on a 1.x/2.x folder, it stops and explains this; nothing is changed.

### Old backups (from FIT 1.x and 2.x)
Backups made before 3.0 are `fit-backup-….tar.gz` or `….tar.gz.age` files: a PostgreSQL dump (the `.age`
ones encrypted with your age key, `fit-backup-key.txt`). FIT 3 and 4 can't restore them directly. To open one
if you ever need it, run FIT 2.6 in a separate, temporary folder, restore the old backup there, and bring the
data across with a Transfer file:

```sh
mkdir -p /tmp/fit-old && cd /tmp/fit-old
curl -fsSL -o docker-compose.yml \
  https://raw.githubusercontent.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/main/upgrade/from-2.x/docker-compose.upgrade.yml
cp /opt/fit/.env .env && sed -i 's/^FIT_VERSION=.*/FIT_VERSION=2.6.0/' .env
sed -i '/^FIT_DB_KEY=/d; /^FIT_BACKUP_PASSWORD=/d' .env          # FIT 2.6 runs on PostgreSQL
grep -q '^POSTGRES_PASSWORD=' .env || echo "POSTGRES_PASSWORD=$(openssl rand -hex 32)" >> .env
sed -i 's/^FIT_HTTPS_PORT=.*/FIT_HTTPS_PORT=9443/; s/^FIT_CERT_PORT=.*/FIT_CERT_PORT=9081/' .env
sed -i 's/container_name: fit-/container_name: fitold-/; s/^name: fit$/name: fitold/' docker-compose.yml
sed -i '/FIT_DB_KEY:/d; /FIT_BACKUP_PASSWORD:/d' docker-compose.yml
docker compose up -d
docker exec -it fitold-app ./entrypoint.sh restore /backups/fit-backup-YYYYMMDD-HHMMSS.tar.gz
#   for a .tar.gz.age backup: copy your age key into the backup folder as key.txt first, add
#   --identity /backups/key.txt to the line above, and delete key.txt afterwards
```

Then open `https://YOUR_IP:9443`, **Admin → Transfer → Export**, import that file into your real FIT, and
remove the temporary copy with `docker compose down -v` in `/tmp/fit-old`.

---

## Troubleshooting

| Message | What to do |
|---|---|
| `FIT cannot start: this setup still uses the PostgreSQL database of FIT 2.x` | Upgrade to FIT 3.3.0 first – see [Upgrading from FIT 1.x or 2.x](#upgrading-from-fit-1x-or-2x). |
| `FIT cannot start: FIT_DB_KEY is missing from .env` | A new install: add `FIT_DB_KEY=` and the output of `openssl rand -hex 32`. An old 2.x setup: see the line above. |
| `FIT_DB_KEY in .env is not the key this database was made with` | `FIT_DB_KEY` was changed or mistyped. Put the original back (from your saved copy of `.env`) and `docker compose up -d`. Nothing was deleted. |
| `set FIT_BACKUP_PASSWORD` / `FIT_DB_KEY must be 64 hex characters` | Add or fix the line in `.env` (`openssl rand -hex 32`) and `docker compose up -d`. |
| `A container named 'fit-app' already exists from another FIT install` | FIT is already running on this computer from Dockhand or Portainer. Keep using that one, or make a Transfer export, remove that stack, and run the installer again. |
| `port is already allocated` | Something else uses 8443 or 8081. Edit `FIT_HTTPS_PORT` / `FIT_CERT_PORT` in `.env`, then `docker compose up -d`. |
| `Docker Compose … is too old` | Update Docker Engine / the Compose plugin (FIT needs 2.23.1+). |
| Browser says the connection isn't private | Do the certificate step (Step 3.1) on that computer, then restart the browser. Open the same address as `FIT_HOST`. |
| FIT doesn't open | `docker compose ps` (both should be *running*), and `docker compose logs fit-app`. |
| Admin says **FIT is running as root** | FIT couldn't write to the backup folder as its own user, so it kept running as root to keep backups working. Put `PUID=` and `PGID=` in `.env` with the uid and gid of a user who can write there, then `docker compose up -d`. |
| `Too many failed sign-ins. Try again in …` | The sign-in lockout. Wait the time shown, or run `docker exec -it fit-app ./entrypoint.sh unlock`. **Admin → Failed sign-ins** shows where the attempts came from. |
| `The backup folder is full` | Free space there, move `FIT_BACKUP_PATH` to a bigger drive, or lower *Keep this many* in **Admin → Backups**. |
| Admin → Updates: *Last check failed* | The Docker computer couldn't reach `api.github.com`. Nothing else is affected; check again later or turn the check off. |
| `denied` / `unauthorized` when downloading the image | Only for a private copy (a fork): sign in with `docker login ghcr.io -u <your-username>` and a classic token with `read:packages`. |

## Credits and license
FIT was created by **DarkShadow-1 & Claude** – shown in **Admin → About**, under the version. It is released
under the MIT License (`LICENSE`); the software it includes is listed in `THIRD_PARTY_LICENSES.txt`. Both
are in the repository and in the image at `/srv/fit`.
