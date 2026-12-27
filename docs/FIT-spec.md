# FIT – Firearms Inventory Tracker — Specification v1.3 (as built in FIT 1.0.0)

**FIT** is a self-hosted, single-user web app that replaces the workbook `Firearms_List – Version 3.xlsm`. It catalogs firearms, ammunition, and accessories; produces the same datasheets and summary the workbook prints; and runs in Docker on the home LAN. It is deployed with Dockhand and kept in a GitHub repo.

## 1. Goals
- Replace every working part of the workbook with a real database and web screens.
- Produce the same PDFs and printouts: datasheets with and without prices, and the summary list.
- Serve as insurance and theft records: serial numbers, costs, photos, receipts.
- Track ammo and accessories simply.

**Out of scope for v1:** multiple users, remote access, range/usage logging, valuation history, Home Assistant integration.

## 2. How the Workbook Maps to the App
| Worksheet | Replaced by |
|---|---|
| Main_Page (menu) | Home page with navigation, a "jump to firearm" picker, and the Reports menu |
| Firearms_List | `firearms` table plus the searchable List screen |
| Index_Lists | Lookup tables plus the Lists admin screen |
| New_Entry | Add Firearm form, which can add new drop-down entries without leaving the form |
| View (planned) | Firearm Detail screen with a photo gallery, Prev/Next, and a Manufacturer + Model jump list |
| Datasheet | Datasheet template, with prices |
| Datasheet_NP | Datasheet template, without prices |
| Sum_List | Firearms Inventory Summary template |
| Summary | Not a separate report; the counts by type appear on the Dashboard |
| Print / PDF macros | Reports menu (Section 6) |

## 3. Core Features
| Area | Features |
|---|---|
| Firearms | Add, edit, view, and search; Prev/Next navigation; jump list; default sort is Manufacturer → Model → Serial; sold flag |
| Inline list entry | Every drop-down on the Add/Edit form ends with **"+ Add new…"**. It opens a small pop-up that saves the new entry to the lookup table and selects it, without losing what you've typed in the form. Adding a seller also asks for its City/State. Adding an optic model uses the optic manufacturer already selected. |
| Lookup lists | Edit, reorder, and deactivate entries on every drop-down list; merge duplicates (every record that uses them is updated) |
| Photos | Upload many photos at once (drag and drop or file picker; JPG, PNG, HEIC); thumbnail gallery with a full-size viewer; captions; delete. Choose **Datasheet Photo 1, 2, and 3** from the gallery for each firearm. |
| Optics | Manufacturer → Model cascading drop-down; serial number and cost per firearm |
| Accessories | Catalog items and link them to a firearm, or leave them unassigned |
| Ammo | Stock counts by caliber, brand, load, quantity, and location |
| Dashboard | Total firearms; counts by style (Pistol, Revolver, Rifle, Shotgun, PCC) and caliber; total cost of active firearms; sold totals (cost vs. sale price); ammo on hand |
| Reports | The seven reports in Section 6; CSV and Excel export of all data |
| Import | One-time import of the workbook (Section 7) |
| Maintenance | **Reset database**: wipes all firearms, photos, and lists so you can import fresh. Requires typing `RESET` to confirm, and takes a backup first. Also available from the command line. |
| Security | Login, encryption at rest, audit log, automatic encrypted backups |
| About | "FIT – Firearms Inventory Tracker", app version (MAJOR.MINOR.PATCH, starting at 1.0.0), database schema version, last backup time |

## 4. User Flows
1. **First run:** set the admin password → import the workbook and its photos → review the import report.
2. **Add a firearm:** Add → fill in the drop-downs. If a value is missing, choose "+ Add new…", type it, and save; it's selected in the form. Pick the seller and its City/State fills in. Pick the optic manufacturer, then a filtered optic model; Total Cost is calculated. Drop in photos → Save. The next free record number is assigned.
3. **Manage photos:** open a firearm → Photos tab → upload more → click any thumbnail to view full size → mark three photos as Datasheet Photo 1, 2, and 3.
4. **View or edit:** use Prev/Next in record-number order, or pick "Manufacturer Model" from the jump list → Edit.
5. **Run a report:** Reports → choose one of the seven → for a single datasheet, pick "Manufacturer Model" from the drop-down → choose **Print** or **Save as PDF** (Section 6.2).
6. **Sell a firearm:** set Sold = Yes and enter the buyer, sale date, and sale price. The firearm moves to the archive and is left out of reports and active totals.
7. **Reset and re-import:** Maintenance → Reset database → type `RESET` → import the workbook again.

## 5. Data Structure (SQLite + SQLCipher)

### firearms
| Field | Type | Notes / workbook column |
|---|---|---|
| id | serial PK | |
| record_number | text, unique | A. Zero-padded, starting at `001`. Permanent: kept from the workbook on import and never renumbered |
| style_id | FK → styles | B. Pistol, Revolver, Rifle, Shotgun, PCC |
| manufacturer_id | FK → manufacturers | C |
| model | text | D |
| serial_number | text (encrypted) | E. Stored as text |
| finish_id | FK → finishes | F |
| caliber_id | FK → calibers | G |
| action_id | FK → actions | H |
| grip_material_id | FK → grip_materials | I |
| barrel_length | text | J. Stored as entered, e.g. `5.25"` |
| capacity | text | K. Stored as entered, e.g. `20+1` |
| location_id | FK → locations | L |
| seller_id | FK → sellers | M |
| city_state | text | N. Filled from the seller when one is picked; can be changed for this firearm (e.g. "Private Purchase" in Biloxi Ms) |
| date_purchased | date | O |
| price_paid | numeric(10,2) | P |
| sight_type_id | FK → sight_types | Q |
| optic_model_id | FK → optic_models | R + S |
| optic_serial | text (encrypted) | T |
| optic_cost | numeric(10,2) | U |
| total_cost | generated | AD: `price_paid + optic_cost` |
| accessories_text | text | V |
| notes | text | W |
| unique_marks | text | X |
| year_of_manufacture, condition_grade, cr_eligible, prior_owners | int / text / bool / text | Provenance |
| is_sold, sold_to, sold_date, sold_price | bool / text / date / numeric | The last three are required when is_sold is true |
| created_at / updated_at | timestamptz | |

### Lookup tables
Each has `id`, `name`, `active`, and `sort_order`:
`styles`, `manufacturers`, `finishes`, `calibers`, `actions`, `grip_materials`, `locations`, `sight_types`, `optic_manufacturers`
- `sellers` (id, name, city_state, active). Purchased From and City/State are kept on the same row, as in the updated workbook.
- `optic_models` (id, optic_manufacturer_id FK, name, active)

### Related tables
- **photos:** id, firearm_id FK, filename, path, thumbnail_path, caption, uploaded_at, `datasheet_slot` (1, 2, 3, or null; each slot is unique per firearm)
- **documents:** id, firearm_id FK, kind (receipt / manual / certificate), filename, path
- **accessories:** id, name, category, manufacturer, cost, location_id FK, firearm_id FK (nullable), notes
- **ammo:** id, caliber_id FK, brand, load, quantity, location_id FK, notes
- **audit_log:** id, timestamp, action, table_name, record_id, before (jsonb), after (jsonb)
- **app_meta:** schema version, last backup timestamp

## 6. Reports

### 6.1 Report menu
Every report covers only firearms that have not been sold, sorted by record number.

| # | Report | Template | Output |
|---|---|---|---|
| 1 | All Individual PDF Datasheets | Datasheet | **Print:** one datasheet per page. **PDF:** one file per firearm, `<Manufacturer> <Model>.pdf` |
| 2 | All Individual PDF Datasheets w/No Price | Datasheet_NP | **Print:** one datasheet per page. **PDF:** one file per firearm, `<Manufacturer> <Model> - NP.pdf` |
| 3 | Complete Inventory PDF Datasheet | Datasheet | One PDF, one page per firearm: `Firearms Inventory - All.pdf` |
| 4 | Complete Inventory PDF Datasheet w/No Price | Datasheet_NP | One PDF: `Firearms Inventory - All - NP.pdf` |
| 5 | Single Individual Datasheet | Datasheet | Pick "Manufacturer Model" from a drop-down → `<Manufacturer> <Model>.pdf` |
| 6 | Single Individual Datasheet w/No Price | Datasheet_NP | Pick from a drop-down → `<Manufacturer> <Model> - NP.pdf` |
| 7 | Firearms Inventory Summary | Sum_List | Table of Rec Num, Firearm, Caliber, Sight, Price, with a grand total: `Firearms Inventory Summary.pdf` |

Every report offers **Print** and **Save as PDF**.

### 6.2 Print and save behavior
- **Print:** the app opens the PDF in the browser and shows the computer's normal print dialog, where you choose any printer installed on that computer, plus copies and duplex.
- **Save as PDF (single file):** the browser's "Save As" dialog lets you choose the folder and file name.
- **Save as PDF (individual files, reports 1–2):** a folder picker lets you choose a folder, and the app writes each firearm's PDF directly into it. This works in Chrome and Edge. Other browsers get one ZIP containing the individual PDFs.
- The folder picker only works over HTTPS, so the app is served through a small **Caddy** container with a local certificate (Section 8).

### 6.3 Templates
- **Datasheet:** title "Manufacturer Model"; "Record Number: 001"; the three datasheet photos (Slot 1, 2, 3; empty slots are left blank); a 3-column label/value grid in workbook order (Manufacturer, Model, Serial / Type, Caliber, Finish / Action, Grip/Stock, Barrel / Capacity, Location, Purch. From / City/State, Purch. Date, Purch. Price / Sight, Sight Manuf., Sight Model / Sight Serial, Sight Price, Total Price); then Accessories, Notes, Unique Marks.
- **Datasheet_NP:** the same, without Purch. Price, Sight Price, and Total Price.
- **Sum_List:** Rec Num | Firearm (Manufacturer + Model) | Caliber | Sight (Manufacturer + Model) | Price (total cost). Grand total at the bottom.
- **All PDFs:** footer shows "FIT – Firearms Inventory Tracker", page number, and print date.

## 7. Workbook Import
Upload the `.xlsm` file plus a ZIP of the Photos folder.
- Reads the **Firearms_List** and **Index_Lists** worksheets; ignores the rest.
- Keeps the current record numbers (001–025); the next new firearm gets 026.
- Loads Index_Lists into the lookup tables, with each seller's City/State taken from the same row.
- Each firearm keeps the City/State shown on its own row. Where that differs from the seller's value in Index_Lists, the preview flags it so you can keep the row's value or use the seller's.
- **Values not found in the lists:** the preview shows every Firearms_List value that doesn't match a list entry. You can map it to an existing entry or add it as new.
- Builds `optic_models` from Sight/Scope Manufacturer and Model.
- Imports serial numbers as text and dates as dates.
- Matches Photo1–Photo3 by file name, ignoring the `C:\Users\…\Photos\` path, and assigns them to Datasheet slots 1–3. Missing files are listed in the report.
- Shows a preview, then a report of what was imported, created, and flagged.

## 8. Tech Stack
| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic migrations |
| Front end | Server-rendered Jinja2 templates with a small plain-JavaScript file (cascading drop-downs, "+ Add new…" pop-ups, photo viewer, print/save) and its own CSS; no external libraries or CDNs |
| Database | FIT 3: one SQLite file encrypted with SQLCipher 4 (AES-256), `/data/fit.db`, key `FIT_DB_KEY` in `.env` – same as the desktop apps. FIT 2.x used PostgreSQL 17; 3.x copied it into the encrypted file once; FIT 4 no longer reads PostgreSQL |
| PDF | WeasyPrint, using HTML/CSS templates that copy the workbook layouts |
| Photos | Pillow (thumbnails, EXIF rotation) and pi-heif for iPhone photos |
| Import / export | openpyxl and pandas |
| Authentication | Single admin account, password hashed with argon2, signed session cookie, auto-logout when idle |
| Encryption | Serial-number columns encrypted in the app (Fernet, key `FIT_ENCRYPTION_KEY` in `.env`, never stored in the database); Docker volumes on an encrypted volume on the host or NAS |
| Backups | Nightly `.fit` file (whole database, photos and documents, AES-256 with `FIT_BACKUP_PASSWORD`; same format as the desktop apps), written to a Synology NAS share, checked after writing; keep the last 30. (2.x: `pg_dump` + media archive encrypted with `age`.) |
| Deployment | Repo `fit`; compose project `fit` with containers `fit-app` and `fit-caddy` (HTTPS); volumes `media` (database, photos, documents) and `backups`; deployed through Dockhand (2.x also had `fit-db` and `pgdata`; `docker-compose.upgrade.yml` keeps them for the one-time move) from GitHub |
| Network | LAN only, at `https://<host>:8443`. Install Caddy's local certificate once per computer so the browser trusts it |
| Desktop editions | Stand-alone apps from the same code (SQLite + SQLCipher, photos and documents AES-256-GCM, keys in the system's credential store): Windows x64 and ARM64 (app window: Edge WebView2), Mac Apple Silicon and Intel (WebKit), Linux x64 and ARM64 AppImage (opens in the default browser; only the tab FIT opened can use it). Built and tested on GitHub Actions (`desktop.yml`). |

## 9. Non-functional Requirements
- Fast page loads for up to about 1,000 firearms; a 100-page combined PDF renders in under 30 seconds.
- Photos are resized for the gallery; originals are kept for full-size viewing.
- Every write is recorded in the audit log.
- Secrets live only in `.env`, which is git-ignored.
- Semantic versioning: major for breaking or schema changes, minor for features, patch for fixes.

## 10. Decisions
- App name: **FIT – Firearms Inventory Tracker**. It appears in the page header, browser tab, About screen, and PDF footers.
- Record numbers are permanent, start at `001`, and are kept from the workbook on import.
- A sale records the buyer, sale date, and sale price; reports and PDFs leave out sold firearms, and CSV and Excel exports include them.
- PCC is a fifth style alongside the workbook's four types.
- City/State is stored on the seller and copied to each firearm, where it can be changed.
- Before testing, the database is reset so the workbook can be imported fresh.
