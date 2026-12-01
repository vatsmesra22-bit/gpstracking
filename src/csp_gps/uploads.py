"""Files added from the dashboard's upload box (on when CSP_UPLOADS=1).

A WhatsApp export (.zip / .txt) goes to input/, an SBI CSP Visit App report (.xlsx / .xls / .csv) to
input/visit_reports/. Each file is checked first, and a file whose content is already there is skipped, so
uploading the same export twice changes nothing. After saving, `run_report()` rebuilds everything exactly like
`process.py` from the command line.
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from .locations import is_location_list
from .visits import COLUMN_ALIASES, EKO_BC_CODES, keep_bc_codes, read_visit_sheet

log = logging.getLogger(__name__)

EXPORT_SUFFIXES = (".zip", ".txt")
REPORT_SUFFIXES = (".xlsx", ".xls", ".csv")
VISIT_REPORT_COLUMNS = {"CSP Code", "Visit Date", "Visit Score"}   # SBI CSP Visit App report
REMOVED_DIR = "removed_uploads"   # files taken out from the dashboard go here, never deleted
MAX_BYTES = 10 * 1024 * 1024   # the indev nginx route accepts up to 10 MB per request
WHATSAPP_LINE = re.compile(r"\[?\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}")


@dataclass
class UploadResult:
    name: str
    ok: bool          # saved as a new file
    message: str      # short line shown in the dashboard
    known: bool = False   # valid file that is already in input/ (still worth a report rebuild)


def uploads_enabled(env: dict) -> bool:
    return str(env.get("CSP_UPLOADS", "")).strip().lower() in ("1", "true", "yes", "on")


def _safe_name(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    base = re.sub(r"[^\w .()\-]", "_", base).strip(" .")
    return base or "upload"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _looks_like_export(name: str, data: bytes) -> bool:
    if name.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for member in z.namelist():
                    if member.lower().endswith(".txt"):
                        head = z.read(member)[:20000].decode("utf-8", "ignore")
                        if WHATSAPP_LINE.search(head):
                            return True
        except zipfile.BadZipFile:
            return False
        return False
    return bool(WHATSAPP_LINE.search(data[:20000].decode("utf-8", "ignore")))


def _looks_like_visit_report(name: str, data: bytes) -> bool:
    try:
        frame = (pd.read_csv(io.BytesIO(data), nrows=5, dtype=str) if name.lower().endswith(".csv")
                 else read_visit_sheet(io.BytesIO(data), nrows=5))
    except Exception:
        return False
    cols = {COLUMN_ALIASES.get(str(c).strip().lower(), str(c).strip()) for c in frame.columns}
    return VISIT_REPORT_COLUMNS <= cols


def _looks_like_location_list(name: str, data: bytes) -> bool:
    try:
        frame = (pd.read_csv(io.BytesIO(data), nrows=5, dtype=str) if name.lower().endswith(".csv")
                 else pd.read_excel(io.BytesIO(data), nrows=5, dtype=str))
    except Exception:
        return False
    return is_location_list(frame)


def save_upload(name: str, data: bytes, input_dir: Path) -> UploadResult:
    """Check one uploaded file and store it where the pipeline reads it."""
    safe = _safe_name(name)
    suffix = Path(safe).suffix.lower()
    if len(data) > MAX_BYTES:
        return UploadResult(safe, False, "File is bigger than 10 MB. Export WhatsApp with 'Without media'.")
    if suffix in EXPORT_SUFFIXES:
        if not _looks_like_export(safe, data):
            return UploadResult(safe, False, "This doesn't look like a WhatsApp chat export (chat .txt not found).")
        dest_dir, kind = input_dir, "WhatsApp export"
    elif suffix in REPORT_SUFFIXES and _looks_like_location_list(safe, data):
        dest_dir, kind = input_dir / "csp_locations", "CSP location list"
    elif suffix in REPORT_SUFFIXES:
        if not _looks_like_visit_report(safe, data):
            return UploadResult(safe, False, "This doesn't look like an SBI visit report ('CSP Code', 'Visit Date' and 'Visit Score' columns not found).")
        dest_dir, kind = input_dir / "visit_reports", "Visit report"
        # SBI's export covers every BC: store only Eko's rows, so big files stay small and never mix in others
        frame = (pd.read_csv(io.BytesIO(data), dtype=str) if suffix == ".csv"
                 else read_visit_sheet(io.BytesIO(data)))
        eko, other = keep_bc_codes(frame)
        if eko.empty:
            return UploadResult(safe, False, f"No Eko rows (BC code {', '.join(EKO_BC_CODES)}) in this visit report.")
        if other:
            data = eko.to_csv(index=False).encode("utf-8-sig")
            safe, suffix = f"{Path(safe).stem}.csv", ".csv"
            kind = f"Visit report ({len(eko):,} Eko rows kept, {other:,} other-BC rows skipped)"
    else:
        return UploadResult(safe, False, "Only .zip / .txt (WhatsApp) or .xlsx / .xls / .csv (visit report / CSP location list) are accepted.")

    dest_dir.mkdir(parents=True, exist_ok=True)
    sha = _sha(data)
    for existing in dest_dir.iterdir():
        if existing.is_file() and existing.suffix.lower() == suffix and _sha(existing.read_bytes()) == sha:
            return UploadResult(safe, False, f"This file is already here ({existing.name}); the report will be rebuilt from it.",
                                known=True)
    dest = dest_dir / safe
    if dest.exists():
        dest = dest_dir / f"{Path(safe).stem}__{sha[:8]}{suffix}"
    dest.write_bytes(data)
    log.info("Upload saved: %s (%d bytes) -> %s", safe, len(data), dest)
    return UploadResult(dest.name, True, f"{kind} added.")


def uploaded_reports(input_dir: Path) -> list[str]:
    """Visit report files currently used for the App Visits tab."""
    folder = input_dir / "visit_reports"
    return sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.exists() else []


def remove_report(name: str, input_dir: Path) -> UploadResult:
    """Take a wrongly uploaded visit report out of use. It is moved to input/removed_uploads/, not deleted."""
    src = input_dir / "visit_reports" / Path(name).name
    if not src.is_file():
        return UploadResult(name, False, "File not found.")
    dest_dir = input_dir / REMOVED_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{datetime.now():%Y%m%d_%H%M%S}__{src.name}"
    src.rename(dest)
    log.info("Visit report removed from use: %s -> %s", src.name, dest)
    return UploadResult(src.name, True, "File removed (kept in removed_uploads).")


def log_upload(log_dir: Path, results: list[UploadResult]) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    with open(log_dir / "uploads.log", "a", encoding="utf-8") as f:
        for r in results:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\t{'saved' if r.ok else 'skipped'}\t{r.name}\t{r.message}\n")


def run_report(project_dir: Path, timeout: int = 600) -> tuple[bool, str]:
    """Rebuild the report from input/ (same as `python process.py`). Returns (ok, last lines of output)."""
    proc = subprocess.run([sys.executable, str(project_dir / "process.py")], cwd=project_dir,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
    return proc.returncode == 0, tail
