"""Excel (XLSX, XLS) and CSV parsers with cell-level provenance and safe handling."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import openpyxl
import xlrd
from openpyxl.utils import get_column_letter

from app.core.config import get_settings
from app.services.ingestion.models import (
    CorruptDocumentError,
    EvidenceItem,
    ParsedDocument,
    ParsedSheet,
)

HEADER_HINT_TOKENS = {
    "invoice",
    "inv",
    "date",
    "supplier",
    "vendor",
    "provider",
    "customer",
    "client",
    "bill",
    "subtotal",
    "tax",
    "total",
    "amount",
    "currency",
    "description",
    "qty",
    "quantity",
    "unit",
    "price",
}


def _normalize_cell_value(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        # Avoid binary float artifacts like 120.50000000000001
        if value.is_integer():
            return str(int(value))
        return format(Decimal(str(round(value, 6))).normalize(), "f")
    if isinstance(value, (int, Decimal)):
        return str(value)
    text = str(value).strip()
    return text if text else None


def _detect_header_row(rows_matrix: list[list[Optional[str]]]) -> tuple[Optional[int], list[str]]:
    """Conservatively pick the candidate header row from the first 15 non-empty rows."""
    best_idx: Optional[int] = None
    best_score = -1.0

    for idx, row in enumerate(rows_matrix[:15]):
        non_empty = [c for c in row if c is not None and str(c).strip() != ""]
        if len(non_empty) < 2:
            continue
        text_cells = 0
        hint_hits = 0
        for cell in non_empty:
            s = str(cell).strip()
            # Prefer non-numeric strings as headers
            cleaned_num = s.replace(",", "").replace(".", "").replace("-", "").replace("$", "")
            if not cleaned_num.isdigit():
                text_cells += 1
            low = s.lower()
            if any(tok in low for tok in HEADER_HINT_TOKENS):
                hint_hits += 1
        score = hint_hits * 3.0 + text_cells * 0.5 + (0.2 if idx == 0 else 0.0)
        if score > best_score and text_cells >= 2:
            best_score = score
            best_idx = idx

    if best_idx is None:
        # Fallback to first non-empty row
        for idx, row in enumerate(rows_matrix):
            if any(c is not None for c in row):
                best_idx = idx
                break

    if best_idx is None:
        return None, []

    raw_headers = rows_matrix[best_idx]
    headers: list[str] = []
    seen: dict[str, int] = {}
    for col_i, h in enumerate(raw_headers):
        base = (str(h).strip() if h is not None and str(h).strip() else f"column_{col_i + 1}")
        count = seen.get(base, 0)
        seen[base] = count + 1
        headers.append(base if count == 0 else f"{base}_{count + 1}")
    return best_idx, headers


def _row_to_evidence_text(sheet_name: str, row_num: int, record: dict[str, Any]) -> str:
    pairs = [f"{k}: {v}" for k, v in record.items() if not k.startswith("_") and v is not None]
    return f"[{sheet_name} Row {row_num}] " + " | ".join(pairs)


def parse_xlsx(file_path: Path) -> ParsedDocument:
    """Parse every worksheet in an .xlsx workbook without executing macros or formulas."""
    settings = get_settings()
    try:
        wb_values = openpyxl.load_workbook(str(file_path), data_only=True, read_only=False)
        wb_formulas = openpyxl.load_workbook(str(file_path), data_only=False, read_only=False)
    except Exception as exc:
        raise CorruptDocumentError("CORRUPT_XLSX", "Unable to open XLSX workbook; file may be corrupt.") from exc

    try:
        sheet_names = wb_values.sheetnames
        if len(sheet_names) > settings.max_excel_sheets:
            raise CorruptDocumentError(
                "SHEET_LIMIT_EXCEEDED",
                f"Workbook has {len(sheet_names)} sheets, exceeding limit of {settings.max_excel_sheets}.",
            )

        parsed = ParsedDocument(
            source_type="excel",
            metadata={"sheet_count": len(sheet_names), "format": "xlsx"},
        )

        for s_idx, sheet_name in enumerate(sheet_names):
            ws_val = wb_values[sheet_name]
            ws_frm = wb_formulas[sheet_name]
            warnings: list[str] = []

            if ws_val.merged_cells.ranges:
                warnings.append(
                    f"Worksheet '{sheet_name}' contains {len(ws_val.merged_cells.ranges)} merged cell range(s); top-left values preserved."
                )

            formula_count = 0
            raw_matrix: list[list[Optional[str]]] = []
            excel_row_nums: list[int] = []
            max_cols = 0

            effective_max_row = min(ws_val.max_row or 0, settings.max_excel_rows_per_sheet)
            if (ws_val.max_row or 0) > settings.max_excel_rows_per_sheet:
                warnings.append(
                    f"Worksheet '{sheet_name}' truncated at {settings.max_excel_rows_per_sheet} rows."
                )

            val_rows = ws_val.iter_rows(min_row=1, max_row=effective_max_row) if effective_max_row > 0 else []
            frm_rows = ws_frm.iter_rows(min_row=1, max_row=effective_max_row) if effective_max_row > 0 else []

            for r_idx, (row_cells, frm_row) in enumerate(zip(val_rows, frm_rows), start=1):
                row_vals: list[Optional[str]] = []
                for c_idx, cell in enumerate(row_cells):
                    val = _normalize_cell_value(cell.value)
                    frm_val = frm_row[c_idx].value if c_idx < len(frm_row) else None
                    if isinstance(frm_val, str) and frm_val.startswith("="):
                        formula_count += 1
                        if val is None:
                            # Cached value absent — keep raw formula string tagged safely without evaluating
                            val = f"[formula_uncached:{frm_val}]"
                    row_vals.append(val)
                if any(v is not None for v in row_vals):
                    max_cols = max(max_cols, len(row_vals))
                    raw_matrix.append(row_vals)
                    excel_row_nums.append(r_idx)

            if formula_count > 0:
                warnings.append(
                    f"Worksheet '{sheet_name}' contains {formula_count} formula cell(s); read cached values only without executing formulas."
                )

            header_matrix_idx, headers = _detect_header_row(raw_matrix)
            header_excel_row = excel_row_nums[header_matrix_idx] if header_matrix_idx is not None else None

            records: list[dict[str, Any]] = []
            if header_matrix_idx is not None:
                for m_idx in range(header_matrix_idx + 1, len(raw_matrix)):
                    row_vals = raw_matrix[m_idx]
                    excel_r = excel_row_nums[m_idx]
                    rec: dict[str, Any] = {"_row_number": excel_r, "_cell_refs": {}}
                    non_empty_fields = 0
                    for c_i, h in enumerate(headers):
                        v = row_vals[c_i] if c_i < len(row_vals) else None
                        rec[h] = v
                        rec["_cell_refs"][h] = f"{get_column_letter(c_i + 1)}{excel_r}"
                        if v is not None:
                            non_empty_fields += 1
                    if non_empty_fields > 0:
                        records.append(rec)
                        parsed.evidence.append(
                            EvidenceItem(
                                source_type="excel",
                                extraction_method="openpyxl_xlsx",
                                text=_row_to_evidence_text(sheet_name, excel_r, rec),
                                sheet_name=sheet_name,
                                row_number=excel_r,
                                cell_ref=f"A{excel_r}:{get_column_letter(max(len(headers), 1))}{excel_r}",
                                structured_row=rec,
                            )
                        )

            parsed.sheets.append(
                ParsedSheet(
                    sheet_name=sheet_name,
                    sheet_index=s_idx,
                    row_count=len(records),
                    column_count=len(headers) or max_cols,
                    header_row_index=header_excel_row,
                    headers=headers,
                    rows=records,
                    warnings=warnings,
                )
            )
            parsed.warnings.extend(warnings)

        return parsed
    finally:
        wb_values.close()
        wb_formulas.close()


def parse_xls(file_path: Path) -> ParsedDocument:
    """Parse legacy BIFF .xls workbooks across all worksheets using xlrd."""
    settings = get_settings()
    try:
        wb = xlrd.open_workbook(str(file_path))
    except Exception as exc:
        raise CorruptDocumentError("CORRUPT_XLS", "Unable to open legacy XLS workbook; file may be corrupt.") from exc

    if wb.nsheets > settings.max_excel_sheets:
        raise CorruptDocumentError("SHEET_LIMIT_EXCEEDED", "Legacy workbook exceeds maximum sheet limit.")

    parsed = ParsedDocument(
        source_type="excel",
        metadata={"sheet_count": wb.nsheets, "format": "xls"},
    )

    for s_idx in range(wb.nsheets):
        sh = wb.sheet_by_index(s_idx)
        warnings: list[str] = []
        raw_matrix: list[list[Optional[str]]] = []
        excel_row_nums: list[int] = []
        max_rows = min(sh.nrows, settings.max_excel_rows_per_sheet)

        for r in range(max_rows):
            row_vals: list[Optional[str]] = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        dt = xlrd.xldate_as_datetime(cell.value, wb.datemode)
                        row_vals.append(dt.date().isoformat())
                    except Exception:
                        row_vals.append(str(cell.value))
                elif cell.ctype == xlrd.XL_CELL_EMPTY:
                    row_vals.append(None)
                else:
                    row_vals.append(_normalize_cell_value(cell.value))
            if any(v is not None for v in row_vals):
                raw_matrix.append(row_vals)
                excel_row_nums.append(r + 1)

        header_matrix_idx, headers = _detect_header_row(raw_matrix)
        header_excel_row = excel_row_nums[header_matrix_idx] if header_matrix_idx is not None else None

        records: list[dict[str, Any]] = []
        if header_matrix_idx is not None:
            for m_idx in range(header_matrix_idx + 1, len(raw_matrix)):
                row_vals = raw_matrix[m_idx]
                excel_r = excel_row_nums[m_idx]
                rec: dict[str, Any] = {"_row_number": excel_r, "_cell_refs": {}}
                non_empty_fields = 0
                for c_i, h in enumerate(headers):
                    v = row_vals[c_i] if c_i < len(row_vals) else None
                    rec[h] = v
                    rec["_cell_refs"][h] = f"{get_column_letter(c_i + 1)}{excel_r}"
                    if v is not None:
                        non_empty_fields += 1
                if non_empty_fields > 0:
                    records.append(rec)
                    parsed.evidence.append(
                        EvidenceItem(
                            source_type="excel",
                            extraction_method="xlrd_xls",
                            text=_row_to_evidence_text(sh.name, excel_r, rec),
                            sheet_name=sh.name,
                            row_number=excel_r,
                            cell_ref=f"A{excel_r}:{get_column_letter(max(len(headers), 1))}{excel_r}",
                            structured_row=rec,
                        )
                    )

        parsed.sheets.append(
            ParsedSheet(
                sheet_name=sh.name,
                sheet_index=s_idx,
                row_count=len(records),
                column_count=len(headers) or sh.ncols,
                header_row_index=header_excel_row,
                headers=headers,
                rows=records,
                warnings=warnings,
            )
        )

    return parsed


def parse_csv(file_path: Path) -> ParsedDocument:
    """Parse CSV files with safe encoding/delimiter detection and malformed-row preservation."""
    raw_bytes = file_path.read_bytes()
    decoded_text: Optional[str] = None
    detected_encoding = "utf-8"

    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded_text = raw_bytes.decode(enc)
            detected_encoding = enc
            break
        except UnicodeDecodeError:
            continue

    if decoded_text is None or not decoded_text.strip():
        raise CorruptDocumentError("EMPTY_CSV", "CSV file is empty or unreadable.")

    # Detect delimiter conservatively
    sample = decoded_text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        # Fallback count heuristic
        first_line = sample.splitlines()[0] if sample.splitlines() else ""
        counts = {d: first_line.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=counts.get)
        if counts[best] > 0:
            delimiter = best

    warnings: list[str] = []
    reader = csv.reader(io.StringIO(decoded_text), delimiter=delimiter)
    all_rows: list[tuple[int, list[str]]] = []
    for line_no, row in enumerate(reader, start=1):
        if any(cell.strip() for cell in row):
            all_rows.append((line_no, [c.strip() if c.strip() else None for c in row]))

    if not all_rows:
        raise CorruptDocumentError("EMPTY_CSV", "CSV contains no non-empty rows.")

    matrix = [r for _, r in all_rows]
    header_idx, headers = _detect_header_row(matrix)
    header_line = all_rows[header_idx][0] if header_idx is not None else 1

    records: list[dict[str, Any]] = []
    parsed = ParsedDocument(
        source_type="csv",
        metadata={"encoding": detected_encoding, "delimiter": delimiter, "sheet_count": 1},
    )

    if header_idx is not None:
        expected_cols = len(headers)
        for m_idx in range(header_idx + 1, len(all_rows)):
            line_no, row_vals = all_rows[m_idx]
            if len(row_vals) != expected_cols:
                warnings.append(
                    f"CSV row {line_no} has {len(row_vals)} column(s), expected {expected_cols}; preserved with warning."
                )
            rec: dict[str, Any] = {"_row_number": line_no, "_cell_refs": {}}
            for c_i, h in enumerate(headers):
                v = row_vals[c_i] if c_i < len(row_vals) else None
                rec[h] = v
                rec["_cell_refs"][h] = f"col{c_i + 1}:row{line_no}"
            if len(row_vals) > expected_cols:
                rec["_extra_columns"] = row_vals[expected_cols:]
            records.append(rec)
            parsed.evidence.append(
                EvidenceItem(
                    source_type="csv",
                    extraction_method="csv_parser",
                    text=_row_to_evidence_text("CSV", line_no, rec),
                    sheet_name="CSV",
                    row_number=line_no,
                    cell_ref=f"row:{line_no}",
                    structured_row=rec,
                )
            )

    parsed.sheets.append(
        ParsedSheet(
            sheet_name="CSV",
            sheet_index=0,
            row_count=len(records),
            column_count=len(headers),
            header_row_index=header_line,
            headers=headers,
            rows=records,
            warnings=warnings,
        )
    )
    parsed.warnings.extend(warnings)
    return parsed
