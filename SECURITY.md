# Security

FIT keeps a list of firearms – makes, models, serial numbers, where they are stored, what they cost – so it
is built to keep that information private. This page says what FIT protects, how to use it safely, and how
to report a security problem.

## Reporting a vulnerability

**Please don't open a public issue for a security problem.** Report it privately instead:

- on GitHub: the repository's **Security** tab → **Report a vulnerability** (private vulnerability reporting), or
- if that isn't available, open an issue that says only *"I'd like to report a security problem – please
  contact me"*, without details, and you'll be contacted.

Please include the FIT version (Admin → About), the edition (Docker, Windows, Mac, Linux, Android) and the
steps to reproduce. You should hear back within a week. FIT is a hobby project maintained by one person, so
there is no bug bounty – but every real report is fixed as quickly as possible and credited in the
changelog if you wish.

## Supported versions

Only the **latest release** gets security fixes. FIT checks for new versions once a day (Admin → Updates)
and updating keeps all your data, so please stay current.

| Version | Security fixes |
|---|---|
| 4.x (latest) | ✅ |
| older | ❌ – please update |

## Using FIT safely

- **Docker: home network or VPN only.** Use the Docker version on your own network. To reach it from
  outside, connect to your home network with a VPN first (WireGuard, Tailscale, OpenVPN, your router's or
  NAS's VPN). **Never forward FIT's ports (8443, 8081) on your router, and don't publish FIT through a public
  reverse proxy or tunnel.** FIT has a sign-in, lockouts and encryption, but it isn't built or tested to
  face the whole internet.
- **The Windows, Mac, Linux and Android apps** run FIT's server on `127.0.0.1` inside the app. Nothing is
  reachable from the network, and only the app's own window (or, on Linux, the browser tab it opened with a
  one-time link) can use it.
- **Keep the keys safe, off the device.** Docker: save `.env` (`FIT_DB_KEY`, `FIT_BACKUP_PASSWORD`,
  `FIT_ENCRYPTION_KEY`) in a password manager. Apps: write down the backup password (Admin → Show backup
  password). None of them can be recovered.
- **Use sign-in** with a long password, and set up password recovery by email (Admin → Password recovery)
  with an email account that has two-factor sign-in.
- **Excel / CSV exports and saved PDFs are not encrypted.** Keep them on an encrypted drive (BitLocker,
  FileVault, LUKS) and delete them when you no longer need them.
- **Install FIT only from this repository's Releases page** (or the Docker image `ghcr.io/darkshadow-1/fit`).
  The apps aren't code-signed with paid certificates, so Windows and macOS show a warning the first time –
  that's expected for these files, and a reason not to run copies from anywhere else.

## What FIT protects

| Item | Protection |
|---|---|
| The database – every firearm, accessory, ammo entry, list, cost, note, login, setting and the audit log | Encrypted as a whole with **SQLCipher 4 (AES-256)**. The key is kept in Windows Credential Manager, the macOS Keychain, the Linux keyring, the Android Keystore, or `.env` (Docker). |
| Serial numbers | Encrypted a second time, on their own (Fernet: AES-128-CBC + HMAC-SHA256) |
| Photos and documents | Encrypted (AES-256-GCM); GPS location is removed from photos |
| Backups and Transfer files (`.fit`) | Encrypted (AES-256-GCM, key from the password via scrypt); every backup is read back and checked |
| Passwords | Stored as Argon2id hashes |
| Sign-in | Lockout after repeated wrong passwords (per username and per IP address), a log of failed sign-ins, idle sign-out, *Sign out everywhere*, password recovery codes that work once for 15 minutes |
| Web pages | CSRF token on every form, strict Content-Security-Policy (only FIT's own scripts), no framing, HTTPS (Docker, via Caddy) |
| Docker container | Runs as an ordinary user, not root; image versions pinned; dependencies watched by Dependabot |
| Update check | Asks GitHub for the latest release once a day; sends nothing about your inventory. Can be turned off. |
| Install now (apps) | Only when you click it: a backup first, then only a file from FIT's own Releases page, and only if its SHA-256 matches the digest GitHub publishes for it |

## Not covered

- Someone who can use your unlocked computer, tablet or account while FIT is open, or who knows your
  passwords.
- Malware on the device that runs FIT.
- Exports, PDFs and printouts you make yourself.
- A Docker setup exposed to the internet against the advice above.

## For developers

The Android **test** builds (`FIT (test)`, from GitHub Actions) are signed with a test key that is in the
repository on purpose (`android/fit-test.keystore`), so test builds can update each other. It is not the
key used for the released app, and test builds install as a separate app with their own data. The release
key is kept only in the repository's Actions secrets.
