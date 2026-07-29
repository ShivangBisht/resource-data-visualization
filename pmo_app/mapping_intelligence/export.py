"""Controlled export of approved mapping decisions.

The uploaded workbook is read as bytes and a new workbook is returned. The source
file is never modified, persisted, or reused automatically.
"""
from io import BytesIO
import pandas as pd
from openpyxl import load_workbook

from pmo_app.core import norm
from pmo_app.excel_io import _excel_bytes_from_source

SHEET_CONFIG = {
    "Resource Alias": ("common_resource_map", "Names", "Cleaned names"),
    "Allocation Project": ("allocation_project_map", "Project", "Cleaned Project Names"),
    "Team Planner Project": ("team_planner_project_map", "Project", "Cleaned project name"),
}


def _resolved_value(row):
    return norm(row.get("Approved Value")) or norm(row.get("Suggested Value"))


def build_updated_mapping_copy(mapping_source, review):
    """Return a new mapping workbook with approved aliases appended.

    Existing sheets, rows, formulas, and formatting are preserved. No row is
    appended twice, and non-approved decisions are ignored.
    """
    source_bytes = _excel_bytes_from_source(mapping_source)
    workbook = load_workbook(BytesIO(source_bytes))
    approved = review[review["Decision"].astype(str).eq("Approved")].copy() if isinstance(review, pd.DataFrame) and not review.empty else pd.DataFrame()
    audit = []

    for mapping_type, items in approved.groupby("Mapping Type") if not approved.empty else []:
        if mapping_type not in SHEET_CONFIG:
            raise ValueError(f"Unsupported mapping type: {mapping_type}")
        sheet_name, raw_header, clean_header = SHEET_CONFIG[mapping_type]
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"Required mapping sheet is missing: {sheet_name}")
        ws = workbook[sheet_name]
        headers = {str(cell.value).strip().lower(): cell.column for cell in ws[1] if cell.value is not None}
        raw_col = headers.get(raw_header.lower())
        clean_col = headers.get(clean_header.lower())
        if not raw_col or not clean_col:
            raise ValueError(f"Sheet '{sheet_name}' must contain '{raw_header}' and '{clean_header}'.")
        existing = {
            (norm(ws.cell(row, raw_col).value), norm(ws.cell(row, clean_col).value))
            for row in range(2, ws.max_row + 1)
        }
        for _, item in items.iterrows():
            raw_value = norm(item.get("Raw Value"))
            clean_value = _resolved_value(item)
            if not raw_value or not clean_value:
                raise ValueError(f"Approved row requires a resolved value: {raw_value or '<blank>'}")
            pair = (raw_value, clean_value)
            if pair in existing:
                action = "Already present"
            else:
                target_row = ws.max_row + 1
                ws.cell(target_row, raw_col, raw_value)
                ws.cell(target_row, clean_col, clean_value)
                # Team Planner BU is intentionally left blank unless already supplied by the sheet.
                existing.add(pair)
                action = "Appended"
            audit.append({"Mapping Type": mapping_type, "Sheet": sheet_name,
                          "Raw Value": raw_value, "Clean Value": clean_value, "Action": action})

    if "Phase30_Audit" in workbook.sheetnames:
        del workbook["Phase30_Audit"]
    audit_ws = workbook.create_sheet("Phase30_Audit")
    audit_headers = ["Mapping Type", "Sheet", "Raw Value", "Clean Value", "Action"]
    audit_ws.append(audit_headers)
    for row in audit:
        audit_ws.append([row.get(header, "") for header in audit_headers])

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output, pd.DataFrame(audit)
