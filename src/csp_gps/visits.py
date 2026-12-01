"""SBI CSP Visit App reports (Excel exports of visits that were recorded in the app).

Expected columns (as in "Visit report 1st Oct to 19th Oct.xlsx"):
CSP Code, BC code, Circle Name, Link Branch Code, Visit Date, Visit Score,
Compliance Completed, Closures Completed, username

Rows are never dropped. Exact repeats are kept and marked `Duplicate Row = Yes` so totals can count
each visit once (one CSP, one date, one app user). When repeats differ, the row with the best score is the one
counted.

`Visit Done = No` marks a visit whose score is 0: the app recorded it, but it was not completed, so it is not
counted as a done visit and never closes a complaint. A missing score is treated as done.
"""
from __future__ import annotations

import csv
import logging
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from . import NOT_AVAILABLE

log = logging.getLogger(__name__)

COLUMN_ALIASES = {
    "csp code": "CSP Code", "bc code": "BC Code", "circle name": "Circle", "link branch code": "Branch Code",
    "visit date": "Visit Date", "visit score": "Visit Score", "compliance completed": "Compliance Completed",
    "closures completed": "Closures Completed", "username": "DC User",
}
LOW_SCORE = 85   # a completed visit scoring below this needs a look (manager's rule)
VISIT_COLUMNS = ["CSP Code", "Visit Date", "Circle", "Branch Code", "DC User", "DC Name", "Visit Score",
                 "Visit Done", "Compliance Completed", "Closures Completed", "BC Code", "Duplicate Row", "Source File"]


def read_visit_sheet(source, nrows: int | None = None) -> pd.DataFrame:
    """The sheet of an SBI visit report that holds the visits. Reports often carry a pivot or summary sheet first,
    so every sheet is checked and the first one with "CSP Code" and "Visit Date" columns is used."""
    sheets = pd.read_excel(source, sheet_name=None, nrows=nrows, dtype=str)
    for frame in sheets.values():
        cols = {COLUMN_ALIASES.get(str(c).strip().lower(), str(c).strip()) for c in frame.columns}
        if {"CSP Code", "Visit Date"} <= cols:
            return frame
    return next(iter(sheets.values()), pd.DataFrame())


def _load_users(path: Path | None) -> dict[str, str]:
    if not path or not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["username"].strip(): r.get("dc_name", "").strip() for r in csv.DictReader(f) if r.get("username")}


def load_target_alias_map(path: Path | None) -> dict[str, str]:
    """DC Name (as used in config/dc_users.csv, i.e. the SBI report's own name) -> the name the DC Visit
    App's live /dashboard/overview API uses for the same person's Target, when it's spelled differently
    (optional `target_alias` column). Falls back to the DC Name itself when blank or the column is absent
    -- used only to look up Target without changing who a visit is credited to."""
    if not path or not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        out = {}
        for r in csv.DictReader(f):
            name = r.get("dc_name", "").strip()
            if not name:
                continue
            out[name] = r.get("target_alias", "").strip() or name
        return out


EKO_BC_CODES = ("1A85",)   # Eko's BC code: SBI's report lists every BC; only these rows are ours


def keep_bc_codes(frame: pd.DataFrame, bc_codes=EKO_BC_CODES) -> tuple[pd.DataFrame, int]:
    """Rows whose BC Code is one of `bc_codes`, and how many other rows were dropped.
    A report without a BC Code column is kept whole (older Eko-only exports)."""
    col = next((c for c in frame.columns if str(c).strip().lower() == "bc code"), None)
    if col is None or not bc_codes:
        return frame, 0
    wanted = {str(b).strip().upper() for b in bc_codes}
    keep = frame[col].astype(str).str.strip().str.upper().isin(wanted)
    return frame[keep], int((~keep).sum())


def load_visit_reports(folder: Path, project_dir: Path, users_csv: Path | None = None,
                       bc_codes=EKO_BC_CODES) -> tuple[pd.DataFrame, list[dict]]:
    """Read every .xlsx/.csv in `folder`, keeping only rows of `bc_codes`. Returns (visits, failures)."""
    frames, failed = [], []
    if not folder.exists():
        return pd.DataFrame(columns=VISIT_COLUMNS), failed
    users = _load_users(users_csv)
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in {".xlsx", ".xls", ".csv"} or path.name.startswith("~$"):
            continue
        rel = path.relative_to(project_dir).as_posix() if path.is_relative_to(project_dir) else path.name
        try:
            raw = (pd.read_csv(path, dtype=str) if path.suffix.lower() == ".csv"
                   else read_visit_sheet(path))
        except Exception as exc:
            log.warning("Could not read visit report %s: %s", rel, exc)
            failed.append({"file": rel, "error": str(exc)})
            continue
        raw = raw.rename(columns={c: COLUMN_ALIASES.get(str(c).strip().lower(), str(c).strip()) for c in raw.columns})
        missing = {"CSP Code", "Visit Date"} - set(raw.columns)
        if missing:
            failed.append({"file": rel, "error": f"missing columns: {', '.join(sorted(missing))}"})
            continue
        raw, other = keep_bc_codes(raw, bc_codes)
        if other:
            log.info("Visit report %s: %d row(s) of other BC codes skipped (keeping %s)", rel, other, ", ".join(bc_codes))
        if raw.empty:
            failed.append({"file": rel, "error": f"no rows for BC code {', '.join(bc_codes)}"})
            continue
        raw["Source File"] = rel
        frames.append(raw)
        log.info("Visit report %s: %d rows", rel, len(raw))
    if not frames:
        return pd.DataFrame(columns=VISIT_COLUMNS), failed

    v = pd.concat(frames, ignore_index=True)
    for col in VISIT_COLUMNS:
        if col not in v.columns:
            v[col] = NOT_AVAILABLE
    v["CSP Code"] = v["CSP Code"].astype(str).str.strip().str.upper()
    v["Circle"] = v["Circle"].fillna(NOT_AVAILABLE).astype(str).str.strip().str.title()
    v.loc[v["Circle"].isin(["", "-", "Nan", "None"]), "Circle"] = NOT_AVAILABLE
    v["DC User"] = v["DC User"].fillna(NOT_AVAILABLE).astype(str).str.strip()
    v["DC Name"] = v["DC User"].map(users).fillna("").replace("", NOT_AVAILABLE)
    # SBI sheets mix real Excel dates with typed ones (09/11/2026, 10-11-2026): read each on its own, day first
    v["Visit Date"] = pd.to_datetime(v["Visit Date"], format="mixed", dayfirst=True, errors="coerce").dt.date
    no_date = v["Visit Date"].isna()  # e.g. a blank or "Total" row at the bottom of the SBI sheet
    for rel, n in v.loc[no_date, "Source File"].value_counts().items():
        log.warning("Visit report %s: %d row(s) without a valid Visit Date skipped", rel, n)
        failed.append({"file": rel, "error": f"{n} row(s) without a valid Visit Date skipped"})
    v = v[~no_date]
    if v.empty:
        return pd.DataFrame(columns=VISIT_COLUMNS), failed
    v["Visit Score"] = pd.to_numeric(v["Visit Score"], errors="coerce")
    for col in ("Compliance Completed", "Closures Completed"):
        v[col] = v[col].fillna(NOT_AVAILABLE).astype(str).str.strip().str.upper()
    v["Visit Done"] = (v["Visit Score"].isna() | (v["Visit Score"] > 0)).map({True: "Yes", False: "No"})
    # best score first, so that of repeated rows the completed one is the one counted
    v = v.sort_values("Visit Score", ascending=False, na_position="last", kind="stable")
    v["Duplicate Row"] = v.duplicated(["CSP Code", "Visit Date", "DC User"], keep="first").map({True: "Yes", False: "No"})
    v = v[VISIT_COLUMNS].sort_values(["Visit Date", "CSP Code"]).reset_index(drop=True)
    return v, failed


def done_visits(visits: pd.DataFrame) -> pd.DataFrame:
    """Each visit once, only the completed ones (score above 0)."""
    if visits.empty:
        return visits
    done = visits["Visit Done"] != "No" if "Visit Done" in visits.columns else True
    return visits[(visits["Duplicate Row"] == "No") & done]


def score_zero_visits(visits: pd.DataFrame) -> pd.DataFrame:
    """Each visit once, only those recorded with score 0 (not completed)."""
    if visits.empty or "Visit Done" not in visits.columns:
        return visits.iloc[0:0]
    return visits[(visits["Duplicate Row"] == "No") & (visits["Visit Done"] == "No")]


def done_csps(visits: pd.DataFrame) -> pd.DataFrame:
    """One row per CSP that has a completed visit (its latest one). This is the headline "visits done" count:
    a CSP visited on two days is counted once, as the manager counts it."""
    d = done_visits(visits)
    if d.empty:
        return d
    return d.sort_values("Visit Date").drop_duplicates("CSP Code", keep="last")


def score_zero_csps(visits: pd.DataFrame) -> pd.DataFrame:
    """One row per CSP whose visits all have score 0, i.e. no completed visit yet."""
    z = score_zero_visits(visits)
    if z.empty:
        return z
    z = z[~z["CSP Code"].isin(set(done_visits(visits)["CSP Code"]))]
    return z.sort_values("Visit Date").drop_duplicates("CSP Code", keep="last")


def visit_month(visits: pd.DataFrame) -> pd.Series:
    """'YYYY-MM' of each visit, used to show and compare the App Visits tab one month at a time."""
    return pd.to_datetime(visits["Visit Date"]).dt.strftime("%Y-%m")


def monthly_summary(visits: pd.DataFrame) -> pd.DataFrame:
    """One row per month, newest first, counted like the App Visits cards: Visits = every completed visit,
    CSPs = each CSP once (its latest completed visit); score 0 only for CSPs with no completed visit that month."""
    cols = ["Month", "From", "To", "Visits", "CSPs", "Score 0", "DCs", "Avg Score", "Low Score"]
    if visits.empty:
        return pd.DataFrame(columns=cols)
    rows = []
    for month, part in visits.groupby(visit_month(visits)):
        done, zero = done_csps(part), score_zero_csps(part)
        dates = part.loc[part["Duplicate Row"] == "No", "Visit Date"]
        if dates.empty:
            continue
        rows.append([month, min(dates), max(dates), len(done_visits(part)), len(done), len(zero),
                     done["DC User"].nunique() if len(done) else 0,
                     round(done["Visit Score"].mean()) if len(done) else None,
                     int((done["Visit Score"] < LOW_SCORE).sum()) if len(done) else 0])
    return pd.DataFrame(rows, columns=cols).sort_values("Month", ascending=False).reset_index(drop=True)


def link_visits(issues: pd.DataFrame, visits: pd.DataFrame) -> pd.DataFrame:
    """For each complaint, the first app visit recorded for the same CSP on or after the complaint date."""
    out = issues.copy()
    out["App Visit After Complaint"] = None
    out["App Visit Score"] = None
    if visits.empty or out.empty:
        return out
    uniq = done_visits(visits)
    by_csp = {k: g.sort_values("Visit Date") for k, g in uniq.groupby("CSP Code")}
    for i, r in out.iterrows():
        g = by_csp.get(str(r["CSP ID"]).upper())
        if g is None:
            continue
        d = r["Message Date"]
        d = d if isinstance(d, date) else datetime.fromisoformat(str(d)).date()
        later = g[g["Visit Date"] >= d]
        if len(later):
            out.at[i, "App Visit After Complaint"] = later.iloc[0]["Visit Date"]
            out.at[i, "App Visit Score"] = later.iloc[0]["Visit Score"]
    return out
