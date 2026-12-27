# Upgrading a FIT 1.x or 2.x Docker setup

FIT 1.x and 2.x kept their data in a **PostgreSQL** database (a `fit-db` container). Since FIT 3 the whole
database is one encrypted file, and **FIT 4 no longer reads the old PostgreSQL database**.

So the upgrade has two steps:

1. **Upgrade to FIT 3.3.0.** When FIT 3.3.0 starts, it copies everything from PostgreSQL into the encrypted
   database, checks every table, and leaves PostgreSQL unchanged.
2. **Then upgrade to FIT 4** (or newer) in the usual way.

The files in this folder are FIT 3.3.0's own installer and compose files, kept here for step 1:

| File | What it is |
|---|---|
| `install.sh` | FIT 3.3.0's installer. For installer setups and command-line setups: it does the whole move by itself. |
| `docker-compose.upgrade.yml` | For Dockhand or Portainer: FIT 3.3.0 plus your old `fit-db` container, so FIT can copy your data. |
| `docker-compose.yml` | FIT 3.3.0's normal compose file, without `fit-db`, used after the move. |

Before you start, in your old FIT: **Admin → Back up now**, and **Admin → Transfer → Export** to a file.
Also save a copy of the stack's `.env`.

## With the installer (command line)

Run these in the folder that holds your FIT's `docker-compose.yml` and `.env` (for installer setups that's
`/opt/fit`):

```sh
cd /opt/fit
curl -fsSL -o install-3.3.0.sh \
  https://raw.githubusercontent.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/main/upgrade/from-2.x/install.sh
bash install-3.3.0.sh --dir "$PWD" --version 3.3.0
```

It adds `FIT_DB_KEY` and `FIT_BACKUP_PASSWORD` to `.env` (the old file is kept as `.env.before-3.0`), moves
the data, says *"Your data is now in the encrypted database: N firearms, N photos – every row checked"*, and
switches to the normal compose file. Then upgrade to FIT 4 with the current installer:

```sh
curl -fsSL -o install.sh \
  https://raw.githubusercontent.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/main/install.sh
bash install.sh --dir "$PWD"
```

## With Dockhand or Portainer

1. In the stack's environment: add `FIT_DB_KEY=` followed by the output of `openssl rand -hex 32`, add
   `FIT_BACKUP_PASSWORD=` followed by a password of 12+ characters, set `FIT_VERSION=3.3.0`, and remove
   `FIT_BACKUP_AGE_RECIPIENT`. Keep `POSTGRES_PASSWORD`, `FIT_ENCRYPTION_KEY` and `FIT_SESSION_SECRET`
   exactly as they are.
2. Replace the stack's compose file with `docker-compose.upgrade.yml` from this folder, keeping the same
   stack name, and deploy. **Admin → About** should show *Encrypted file – SQLCipher…* and *Moved from
   PostgreSQL … all rows checked*.
3. Replace the compose file with the **current** `docker-compose.yml` from the top of the repository, set
   `FIT_VERSION=latest`, remove `POSTGRES_PASSWORD`, and redeploy. Tick *remove orphaned containers* if
   asked, so `fit-db` goes away.
4. **Save the new `.env` in your password manager.** It now holds `FIT_DB_KEY` and `FIT_BACKUP_PASSWORD`.
5. When you're happy, delete the old database volume: `docker volume rm fit_pgdata`.

## If something goes wrong

If the move fails, FIT 3.3.0 doesn't start and says why in its log (`docker compose logs fit-app`).
PostgreSQL is never changed by the move, but FIT 3.3.0 does bring the old database's *structure* up to date
first. So the way back is **FIT 2.6.0**, not 1.x: put your old compose file and `.env` back, set
`FIT_VERSION=2.6.0`, and redeploy.

Backups made by FIT 1.x/2.x (`.tar.gz`, `.tar.gz.age`) can't be restored by FIT 3 or 4. See *Old backups*
in [INSTALL-DOCKER.md](../../INSTALL-DOCKER.md#old-backups-from-fit-1x-and-2x).
