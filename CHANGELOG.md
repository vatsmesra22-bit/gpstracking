# Changelog

## 1.25.1 – 2026-12-01

### Changed
- Calling Sheet cards re-read the Google Sheet every minute (was every 15 minutes), show the time of the last read,
  and have a 🔄 Refresh button that reads the sheet again at once.

## 1.25.0 – 2026-12-01 – Eko rows only

### Changed
- SBI visit reports keep only **Eko's BC code (1A85)**. SBI's full export lists every BC (e.g. November: 48,489 rows
  from 68 BCs, of which 306 are Eko's). The upload box now stores only the Eko rows, says how many other-BC rows it
  skipped, and rejects a file with no Eko rows. The loader applies the same filter. Reports without a BC Code column
  are kept whole. The code list is `EKO_BC_CODES` in `visits.py`.

## 1.24.1 – 2026-11-30

### Changed
- "Total CSPs (Target)" now shows every CSP in the Calling Sheet (assigned to a DC or not), not just the ones currently assigned — an unassigned CSP still needs a visit, same denominator Overall % already used.

## 1.24.0 – 2026-11-30

### Changed
- Calling Sheet snapshot (Total/Not assigned/Active/Inactive) and the SBI guideline's total-CSP denominator are now read live from the actual Google Sheet (CSV export, refreshes every 15 min) instead of a manually-updated one-time snapshot — found to disagree with the server's own daily Calling Sheet.xlsx copy by a meaningful margin (523 vs 567 total CSPs).

## 1.23.4 – 2026-11-27

### Changed
- In the DC-wise Target vs Done visit-detail list, a CSP whose DC couldn't be matched now shows as "DC Unknown" instead of the generic "Not Available" label — numbers unchanged.

## 1.23.3 – 2026-11-27

### Changed
- "Total Visited (Done)" on DC-wise Target vs Done now matches Visit Done's own total (every visit this month, whether or not the CSP is currently matched to a known DC) instead of only counting visits that could be attributed to a DC.

## 1.23.2 – 2026-11-27

### Fixed
- Overall % in DC-wise Target vs Done now divides by the Calling Sheet's full CSP count (567), not just the CSPs currently assigned to a DC — an unassigned CSP shouldn't get a free pass on the SBI 85% guideline.

## 1.23.1 – 2026-11-27

### Changed
- Calling Sheet snapshot is now a proper titled card row (Total CSPs, Not assigned, Active, Inactive), matching the look of the Target/Done/Overall% cards, instead of a small text note.

## 1.23.0 – 2026-11-27

### Added
- DC-wise Target vs Done shows a Calling Sheet snapshot note (total CSPs, assigned/unassigned, active/inactive). Manually updated, not live yet — a live version needs a small DC Visit App API change that hasn't been approved.

## 1.22.1 – 2026-11-27

### Changed
- Removed the "Active CSPs" card from the Visit Done row — it had no breakdown right next to it there, which looked out of place. Total CSPs + its per-DC breakdown now live only in DC-wise Target vs Done, where the total sits directly above the leaderboard.

## 1.22.0 – 2026-11-27

### Added
- DC-wise Target vs Done leaderboard now shows each DC's change vs last month (▲/▼ visits done), next to this month's Done/Target.

## 1.21.1 – 2026-11-27

### Added
- "Active CSPs" (live total across all DCs) now also shows as its own card on the Visit Done stat row, not only inside the DC-wise Target vs Done tab.

## 1.21.0 – 2026-11-27

### Added
- DC-wise Target vs Done now opens with a "Total CSPs (Target)", "Total Visited (Done)" and "Overall %" summary row above the leaderboard — the total, then its per-DC breakdown.

## 1.20.1 – 2026-11-27

### Changed
- DC-wise Target vs Done: the leaderboard and the per-DC visit-detail list now sit in their own titled, bordered cards (matching the rest of the dashboard), instead of a plain list that looked out of place below the ranked rows.

## 1.20.0 – 2026-11-27

### Changed
- Embedded slim title bar (shown inside the DC Visit dashboard) is now plain white, matching the DC Visit App's own clean look, instead of a blue gradient banner that repeated branding the outer app already shows.

## 1.19.1 – 2026-11-27

### Changed
- Removed the "report file(s): ..." list from the App Visits month banner (too technical / cluttered). Kept the date range and the counting-rule note.

## 1.19.0 – 2026-11-27

### Fixed
- "Done" in DC-wise Target vs Done was always 0%: every visit's DC name was coming from `config/dc_users.csv`, a username->name mapping file that was never set up on the server, so it always showed "name not found". Now each visit's CSP Code is matched to whichever DC it's actually assigned to right now in the DC Visit App (`/dashboard/csps`, same authoritative source as Target) — no file needed.

### Changed
- DC-wise Target vs Done is now a ranked leaderboard: numbered, with a DC initial avatar and an "On target" / "Behind" status pill, sorted by % of target completed.

## 1.18.0 – 2026-11-27

### Changed
- Entire dashboard UI translated from Hinglish to English, and copy polished/standardized throughout (labels, tab names, captions, buttons, info/success/error messages, column headers). Also translated the Daily Update Excel sheet's labels and the upload-box messages. Outbound WhatsApp draft message bodies in the Agent tab are left as-is (sent to field staff), only their on-screen "why" captions were translated.

## 1.17.0 – 2026-11-27

### Changed
- "DC-wise Target vs Done" Target now comes live from the DC Visit dashboard's own `/dashboard/overview` API (assignments_by_dc), using the same admin token embedded mode already gets -- no file, no volume, no separate sync job to keep in sync. 1.16.1's `data/dc_targets.csv` approach never worked in production: eko-deploy's own managed volume for `data/` is not the docker-compose.yml bind mount, so the file the sync job wrote was invisible to the running container.

## 1.16.1 – 2026-11-27

### Fixed
- Target was never showing: the app's container has no access to the real Calling Sheet's path (outside the container). Now reads a small derived `data/dc_targets.csv` (dc_name,csp_count) instead, written daily by the same server-side sync job into this app's own `data/` volume, which the container can actually see.

## 1.16.0 – 2026-11-27

### Added
- **DC-wise Target vs Done** now shows a real Target: CSP count per DC, read fresh (cached 1h) from the shared Calling Sheet (`calling_sheet_path` in settings.yaml / `CALLING_SHEET_PATH` env, same server). Shows a done/target bar with the SBI 85% guideline marker and a status %. Falls back to Done-only if the sheet isn't reachable — never shows a made-up Target.

## 1.15.0 – 2026-11-25

### Added
- App Visits split into 3 sub-tabs: **Visit Done** (completed visits, as before), **Lat/Long se nahi hua** (score-0 visits pulled out into their own view), and **DC-wise Target vs Done** (per-DC visit counts; shows 'Done' only for now — Target needs a DC-phone-to-SBI-username mapping that does not exist yet).

## 1.14.3 – 2026-11-25

### Changed
- Inside the DC Visit dashboard, App Visits opens first (was Overview). Opening the link directly is unchanged.

## 1.14.2 – 2026-11-25

### Changed
- Inside the DC Visit dashboard the slim title bar no longer shows the date range and the "Updated" line on the right.

## 1.14.1 – 2026-11-25

### Changed
- Opened from the DC Visit dashboard (single sign-on): only the Overview, Complaints and App Visits tabs are shown, and the big header is replaced by a slim blue title bar (the dashboard already shows the Eko header and login). Opening the link directly is unchanged.

## 1.14.0 – 2026-11-25

### Added
- Single sign-on from the DC Visit dashboard: an Admin or National Head who opens this report through its **SBI Visit App** switch is signed in without the password. The login is checked with the DC Visit API; anyone opening the link directly still gets the password form. Setting: `dc_visits_sso_api` (`DC_VISITS_SSO_API`), empty = off.

## 1.13.3 – 2026-11-17

### Added
- Upload box: **🗑 Galat file hatao** takes a wrongly uploaded visit report out of use and rebuilds the report. The file is moved to `input/removed_uploads/`, never deleted.

### Fixed
- A file is taken as a visit report only if it has "CSP Code", "Visit Date" and "Visit Score". Another system's export with just CSP code and date (a `dashboard-report.csv`) was counted as visits and pushed November to 7,908.

## 1.13.2 – 2026-11-11

### Fixed
- Visit reports with dates typed in another format (09/11/2026, 10-11-2026, 2026-11-05) lost those visits, so a new upload did not raise the visit count. All formats are now read, with the day first.
- The upload box accepts the SBI portal's .xls visit reports.
- A visit report whose first sheet is a pivot or summary (the data on another sheet) was refused with "CSP Code aur Visit Date column nahi mile". Every sheet is now checked and the one with the visits is used.
- The sidebar with the upload box stays open.

### Changed
- App Visits: the "Visits done" card counts every completed visit and shows the number of separate CSPs under it. The month table has a new "Alag CSP" column.

## 1.13.1 – 2026-11-05

### Fixed
- When a new month's visit report arrives, App Visits jumps to that month. Before, a page that was already open kept showing the old month at the top.
- A visit report row without a valid Visit Date (for example a blank or "Total" row) crashed the report rebuild with "Cannot compare NaT with datetime.date", so new uploads (the November report) never showed. These rows are now skipped and listed under failed files.

## 1.13.0 – 2026-11-04

### Added
- App Visits is month-wise. A month picker at the top (newest month first) shows the cards, date-wise box and lists for that month only.
- New **📅 Har mahine ki visits** box: one row per month (newest on top, older months below) with visits, score 0, DCs, average score, low-score count and a plain "Pichhle mahine se" line (▲/▼ zyada/kam). There are no graphs. A running month is marked as partial.
- `visits.monthly_summary()` counts each CSP once per month, the same way as the cards, and has a test.

## 1.12.4 – 2026-10-30

### Changed
- `config/csp_locations.csv` now has 42 CSPs: the 27 from 23–24 Oct plus 15 TBA-list CSPs (Himachal Pradesh) whose lat/long came from the RM's coordinates file. As before, it holds CSP code and lat/long only. CSPs whose RM value is wrong or far from other sources are left out until confirmed.

## 1.12.3 – 2026-10-30

### Changed
- App Visits lists (date, circle, DC, score band) no longer show percentages.
- DC-wise visits counts each DC's own completed visits, so a CSP visited by two DCs counts for both. The label shows the username plus the name from `config/dc_users.csv`, or "naam nahi mila" when the name is missing.
- Cleaner look: an open list row gets a soft background, tables have rounded borders, box titles have a saffron bar, the upload box has a dashed drop area (the wrong "200MB per file" hint is hidden) and the main buttons are solid Eko blue.
- Date-wise app visits is one box: a day table on the left and, on the right, the visits of the day you click (newest day by default). The long list of date rows is gone.
- Inside any visits list, clicking a CSP row opens that CSP's full history: all its app visits (score 0 too) and its WhatsApp complaints.

## 1.12.2 – 2026-10-30

### Fixed
- Uploading a file that is already on the server now still rebuilds the report. Before, a file saved by an earlier upload whose report run had failed stayed out of the numbers.
- Added a **🔄 Report dobara banao** button in the upload box.

## 1.12.1 – 2026-10-29

### Changed
- `config/csp_locations.csv` ships the 27 CSP locations from 23–24 Oct, with CSP code and lat/long only (no names or
  numbers), so the 📍 CSP Locations tab works right after deploy without an upload. Uploaded lists still add to it or
  override it.
- The dashboard builds the locations list itself, and hides columns that are empty for every CSP.

## 1.12.0 – 2026-10-29 – CSP Locations tab

### Added
- **📍 CSP Locations** tab. It shows the lat/long each CSP sent, with:
  - a Google Maps link
  - the CSP's complaints (total / pending)
  - its latest completed SBI app visit
  - a check flag for points outside India or missing
  Phone numbers are masked, and each CSP is shown once (latest row).
- Location lists (.csv / .xlsx with CSP Code + Latitude/Longitude, or one "Lat, Long" column) can be added with the
  upload box. They are saved in `input/csp_locations/`. Code is in `src/csp_gps/locations.py`, and the merged list is
  written to `output/csp_locations.csv`.

## 1.11.1 – 2026-10-29

### Changed
- Overview shows Total, Pending and Solved cards (total = pending + solved); the list below is still only the pending complaints.

## 1.11.0 – 2026-10-29 – low score 85, numbers reconciled

### Changed
- **Low score is now below 85** (it was 80). The cutoff is one constant, `LOW_SCORE` in `visits.py`, used by the
  dashboard cards, the date-wise table, the score bands and the Excel App Visits sheet.
- Executive Summary: the first figure is now "Complaints (repeats removed)", the same number the dashboard shows. The
  old total including repeats / forwards is kept as a separate row.
- A blank or "-" circle in the visit report is shown as `Not Available`.

### Checked
- Pending, solved, total and CSP counts match across the dashboard, the Daily Update sheet, `run_summary.json` and
  `agent_brief.json`. Visit totals by date, circle and DC each add up to "Visits done".

## 1.10.0 – 2026-10-29 – each CSP counted once

### Changed
- App visit totals count **each CSP once**, as the manager counts them. A CSP visited on two days is one visit done.
  Score 0 now lists only CSPs that have no completed visit at all. The dashboard, Excel and `run_summary.json`
  (`visits_done`, `visits_score_zero`) all use the same rule.
- App Visits tab: removed the "Compliance done" and "CSPs visited" cards (the second was the same number as
  "Visits done").

## 1.9.0 – 2026-10-29 – upload box

### Added
- **📤 Naya data daalo** box in the dashboard sidebar (on when `CSP_UPLOADS=1`, as set in `eko-deploy.toml`). It
  takes WhatsApp exports (.zip / .txt) and SBI visit reports (.xlsx / .csv), checks each file, skips one that is
  already there, and rebuilds the report at once. Uploads are logged in `logs/uploads.log`
  (`src/csp_gps/uploads.py`).
- The upload limit is 10 MB, matching the indev nginx route.

## 1.8.0 – 2026-10-29 – pending-only overview, more privacy

### Changed
- **Overview tab** now shows only the pending complaints: one count card plus the full list, most urgent first. The
  other overview cards and lists were removed. The full detail stays in the Complaints tab.
- **Masking** now also hides Aadhaar, PAN, bank account numbers and e-mail addresses, not only phone numbers.
- **CSP onboarding / replacement forms** pasted in the group (Aadhaar, PAN, Gram Panchayat …) are no longer counted as
  complaints.

## 1.7.0 – 2026-10-26 – score 0 visits

### Changed
- A visit with **score 0** was recorded in the app but not completed. It is no longer counted as a done visit, and
  it never auto-closes a complaint. Example: the 1–25 Oct report has 201 visits; 2 have score 0, so 199 are done.
- When the same visit is repeated with different scores, the best-score row is the one counted.

### Added
- `visits.csv` has a new `Visit Done` column (Yes / No). `run_summary.json` has new `visits_done` and
  `visits_score_zero` keys.
- Dashboard App Visits tab: the card now reads "Visits done", and a new "Score 0 (not done)" card opens the list.
- Excel App Visits sheet: a "Score 0 (not done)" count, a list of the score-0 visits, and a `Visit Done` column.

## 1.6.0 – 2026-10-21 – Docker + nginx

### Added
- `Dockerfile`, `docker-compose.yml` and `deploy/docker/nginx.conf`. Three containers:
  - dashboard
  - report (10:00 and 15:00 IST)
  - nginx on port 80, with WebSockets
- `scripts/scheduler.py`: runs `process.py --auto-import` at `CSP_REPORT_TIMES` (default `10:00,15:00`), or once with `--once`.
- The Docker image includes Tesseract, so screenshots are read by OCR on the server (`OCR_ENABLED` in `.env`).

## 1.5.0 – 2026-10-21 – branded login, v2 ready

### Added
- New **login page**: official Eko logo + KIOSK, "Eko Bharat Ventures · Since 2007", gold "Complaints" title,
  styled password box and button.
- **Sign out** button under the header (shown when a password is set). It clears the session and goes back to login.
- `CLAUDE.md`: project notes and rules for AI agents, including the version 2 plan.
- `docs/ROADMAP.md`: version 2 ideas (more agentic) and how to add a feature.
- GitHub Actions CI (`.github/workflows/tests.yml`): lint + tests on Windows and Linux, Python 3.11 and 3.12.

### Changed
- `pyproject.toml` version is now 1.5.0, matching this changelog.
- Removed `plotly` (graphs were removed from the dashboard). Streamlit 1.60 or newer is now required.
- The synthetic data generator creates its own folders, so tests run on a fresh clone.

## 1.4.0 – 2026-10-21 – server deployment

### Added
- Dashboard **password login**: `DASHBOARD_PASSWORD` or `DASHBOARD_PASSWORD_SHA256` in `.env`. No password means
  open, for local use only.
- `deploy/windows/`:
  - `install_tasks.ps1` (dashboard at boot, report at 10:00/15:00, firewall rule)
  - `start_dashboard.bat`
  - `uninstall_tasks.ps1`
- `deploy/linux/`:
  - `setup.sh`, `install_services.sh`
  - systemd units `csp-dashboard.service`, `csp-report.service`, `csp-report.timer`
- `docs/DEPLOYMENT.md`: install, daily use, updates via `git pull`, backup and a security checklist.

## 1.3.0 – 2026-10-21 – agentic

### Added
- **Auto-close.** When the SBI CSP Visit App report shows a visit for the complaint's CSP on or after the
  complaint date, the agent marks the complaint Resolved and records the visit date and score as evidence.
  Statuses set by hand still win.
- **Agent brief** (`output/agent_brief.json` / `.md`) after every run:
  - what changed since the last run (new, closed, auto-closed, newly needing escalation)
  - **ready-to-send WhatsApp drafts**: a daily summary for the manager, CSP lists for tech support and the
    SBI coordinator (one line per CSP), and requests to DCs for missing CSP IDs
  - the agent never sends anything itself
- Dashboard **🤖 Agent** tab with these changes and the drafts, each with a copy button.
- The scheduled agent reads WhatsApp screenshots itself (error text, distance, lat/long) and adds them as
  `[Screenshot] …` lines, so Tesseract is no longer needed for WhatsApp Web captures. Its summary now
  reports the agent brief.
- `agent_contacts` in `config/settings.yaml` (who the drafts are addressed to).
- The dashboard refreshes itself within a minute when new data is written.
- App Visits shows the period, a visit-date filter and a date-wise table with a per-day drill-down (also in Excel).

## 1.2.0 – 2026-10-20

### Added
- **SBI CSP Visit App reports** (`Visit report*.xlsx`):
  - auto-imported to `input/visit_reports/`, written to `output/visits.csv`
  - new Excel sheet **App Visits**
  - repeated rows counted once
- Each complaint shows whether the same CSP was later visited in the app (*App Visit After Complaint*,
  *App Visit Score*). Pending complaints with such a visit get "App visit recorded – confirm and close".
- Dashboard **🗓 App Visits** tab:
  - visits, CSPs, DC users, average and low scores, compliance
  - "complaint CSPs – visited in the app or not"
  - circle, DC and score lists
  - searchable visit table
- Priority on every complaint (🔴 Escalate · 🟣 Confirm & close · 🟠 Follow up · 🔵 New · 🟢 Solved); lists are sorted by it.
- Optional `config/dc_users.csv` (`username,dc_name`) to show DC names for app usernames.

### Changed
- Dashboard: tabs moved to a top navigation bar, one font everywhere (Plus Jakarta Sans), charts replaced by
  simple ranked lists.

## 1.1.0 – 2026-10-20

### Added
- DC one-to-one chats as a source (e.g. "Anil Sharma DC.zip"); auto-import pattern `* DC.zip`.
- New category **Location Error in Visit App** ("visit location error", "location issue").
- Daily-report items marked `(Offline)` count as visits not done in the app.
- Mapping problems count as complaints: "location map", "mapping issue", "remapping".
- Several CSP codes listed above one shared request become one record per CSP.
- Dashboard:
  - 5 cards, including **Escalate now**
  - "Who reported?" chart
  - Chat and Reported-by filters
  - compact "new today" box with a full-list expander
  - district chart only for districts that were actually written
- Excel opens on a simple **Daily Update** sheet.

### Fixed
- Forwarded copies of earlier complaints (e.g. 23 messages re-forwarded on 12 Oct) are flagged as duplicates.
- "Visit done offline" no longer marks a complaint as solved.
- The exporter's own questions without a CSP code ("You: Location me aapne kya update kiya hai") are not complaints.
- An empty export is reported as "empty export – export the chat again".

### Data
- Group export up to 20 Oct and Anil Sharma DC chat. Totals:
  - 66 unique complaints (40 group, 26 Anil Sharma DC), 57 CSPs, 26 possible duplicates flagged
  - 59 pending, 52 to escalate, 7 solved
- "Vijay Maharashtra DC.zip" was empty.

## 1.0.0 – 2026-10-16

### Added
- Pipeline for WhatsApp exports:
  - Android, iOS and Web-copy formats, `.jsonl` web captures, loose images
  - reply quotes linked from `chat.md`
  - safe zip extraction
- Complaint rules tuned on the real "Kiosk Team Eko" export:
  - unlabelled CSP codes (`1A85xxxx`) and misspelt distances ("Miter")
  - multi-CSP lists split into one record per CSP
  - check-ins, notices, form fields and resolution replies excluded
  - "app visit failed" cases included
- Status from quoted replies: "Issue resolved" → Resolved, "Ok" → In Progress, plus escalation requests.
- Suggested Action, Next Step (follow up after 2 days, escalate after 5), Days Pending and Added On.
- 7-sheet Excel workbook with formulas, dropdowns, conditional formatting and charts. Team edits are kept across runs.
- Streamlit dashboard: simple language, Eko Kiosk colours, "Aaj ki nayi complaints", "What to do now", photo viewer, Excel/CSV export.
- Auto-import of new exports from Downloads; `Update Report.bat`; `scripts/daily_update.bat`.
- Scheduled agent (`agent/DAILY_AGENT_TASK.md`) at 10:00 and 15:00. It reads WhatsApp Web via Claude in Chrome, read-only, behind an account lock.
- Standard layout:
  - `config/settings.yaml` and `.env` / `.env.example`
  - `pyproject.toml`, `requirements-dev.txt`, ruff lint
  - `docs/`, `Setup.bat`
- 20 tests (parser formats, extraction rules, reply linking, end-to-end on synthetic data, workbook structure, re-run stability).

### Data
- First real run: 5,541 messages, 1,471 of them from 22 Sep–15 Oct 2026, giving 22 complaints.
