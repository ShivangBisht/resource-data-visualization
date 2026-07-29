"""Schema-aware workbook detection, column standardization, and safety validation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from .core import norm
from .excel_io import safe_excel_file, safe_read_excel


DEFAULT_ALIASES = {
    "Allocation": {
        "Resource": ["resource", "member", "employee name", "name"],
        "Project": ["project name", "project", "old project name"],
        "Project Code": ["project code", "project id", "project number"],
        "Department": ["department", "dept", "function"],
    },
    "Team Planner": {
        "Member": ["member", "resource", "employee name", "name"],
        "Project": ["project", "project name", "jira project"],
        "Time spent": ["time spent", "time spent hours", "logged hours", "hours"],
    },
    "Leave": {
        "Employee Name": ["employee name", "resource", "member", "name"],
        "Entry Date": ["entry date", "leave date", "date"],
        "Status": ["status", "approval status", "leave status"],
        "Employee Code": ["employee code", "employee id", "resource id"],
        "Department": ["department", "dept", "function"],
    },
}

REQUIRED_FIELDS = {
    "Allocation": ["Resource", "Project", "Department"],
    "Team Planner": ["Member", "Project", "Time spent"],
    "Leave": ["Employee Name", "Entry Date", "Status"],
}

STANDARD_OUTPUT_NAMES = {
    "Allocation": {"Resource": "Resource", "Project": "Project Name", "Project Code": "Project Code", "Department": "Department"},
    "Team Planner": {"Member": "Member", "Project": "Project", "Time spent": "Time spent"},
    "Leave": {"Employee Name": "EMPLOYEE NAME", "Entry Date": "ENTRY DATE", "Status": "STATUS", "Employee Code": "EMPLOYEE CODE", "Department": "DEPARTMENT"},
}


@dataclass
class RecognitionResult:
    dataset: str
    sheet: str
    header_row: int
    score: float
    required_found: int
    required_total: int
    columns: dict[str, str]
    missing_required: list[str]
    month_column: str | None = None

    @property
    def confidence(self) -> str:
        if not self.missing_required and self.score >= 95:
            return "High"
        if not self.missing_required:
            return "Medium"
        return "Low"

    @property
    def valid(self) -> bool:
        return not self.missing_required

    def record(self) -> dict[str, Any]:
        return {
            "Dataset": self.dataset,
            "Detected Sheet": self.sheet,
            "Header Row": self.header_row + 1,
            "Confidence": self.confidence,
            "Score": round(self.score, 1),
            "Detected Columns": "; ".join(f"{k} = {v}" for k, v in self.columns.items()),
            "Month Column": self.month_column or "",
            "Missing Required": ", ".join(self.missing_required),
        }


def _normalized_aliases(mapping_file=None) -> dict[str, dict[str, list[str]]]:
    aliases = {d: {f: list(v) for f, v in fields.items()} for d, fields in DEFAULT_ALIASES.items()}
    if mapping_file is None:
        return aliases
    try:
        xls = safe_excel_file(mapping_file)
        sheet_lookup = {norm(s): s for s in xls.sheet_names}
        schema_sheet = sheet_lookup.get("schema_config")
        if not schema_sheet:
            return aliases
        cfg = safe_read_excel(mapping_file, sheet_name=schema_sheet).dropna(how="all")
        lookup = {norm(c): c for c in cfg.columns}
        dataset_col = lookup.get("dataset")
        field_col = lookup.get("standard field")
        alias_col = lookup.get("accepted column name") or lookup.get("accepted column names")
        if not all([dataset_col, field_col, alias_col]):
            return aliases
        for _, row in cfg.iterrows():
            dataset = str(row.get(dataset_col, "")).strip()
            field = str(row.get(field_col, "")).strip()
            if dataset not in aliases or not field:
                continue
            values = [norm(x) for x in str(row.get(alias_col, "")).replace(";", ",").split(",") if norm(x)]
            aliases[dataset].setdefault(field, [])
            aliases[dataset][field] = list(dict.fromkeys(values + aliases[dataset][field]))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid schema_config sheet: {exc}") from exc
    return aliases


def _match_columns(values, dataset: str, aliases) -> dict[str, str]:
    original = ["" if pd.isna(v) else str(v).strip() for v in values]
    normalized = [norm(v) for v in original]
    matches = {}
    for field, options in aliases[dataset].items():
        option_set = {norm(x) for x in options}
        for raw, n in zip(original, normalized):
            if n in option_set:
                matches[field] = raw
                break
    return matches


def _candidate_score(matches: dict[str, str], dataset: str, month: str | None, values) -> tuple[float, str | None]:
    required = REQUIRED_FIELDS[dataset]
    found = sum(field in matches for field in required)
    optional = max(len(matches) - found, 0)
    score = (found / len(required)) * 90 + min(optional * 3, 9)
    month_column = None
    if dataset == "Allocation" and month:
        for value in values:
            if norm(value) in {norm(month), norm(month[:3])}:
                month_column = str(value).strip()
                score += 10
                break
    return min(score, 100), month_column


def detect_workbook_schema(source, dataset: str, month: str | None = None, mapping_file=None, max_header_rows: int = 30) -> RecognitionResult:
    if dataset not in DEFAULT_ALIASES:
        raise ValueError(f"Unsupported dataset type: {dataset}")
    aliases = _normalized_aliases(mapping_file)
    xls = safe_excel_file(source)
    best = None
    for sheet in xls.sheet_names:
        preview = safe_read_excel(source, sheet_name=sheet, header=None, nrows=max_header_rows)
        for idx in range(len(preview)):
            values = preview.iloc[idx].tolist()
            matches = _match_columns(values, dataset, aliases)
            score, month_column = _candidate_score(matches, dataset, month, values)
            candidate = (score, len(matches), sheet, idx, matches, month_column)
            if best is None or candidate[:2] > best[:2]:
                best = candidate
    if best is None:
        raise ValueError(f"Could not inspect any sheet in the {dataset} workbook.")
    score, _, sheet, header_row, matches, month_column = best
    missing = [f for f in REQUIRED_FIELDS[dataset] if f not in matches]
    if dataset == "Allocation" and month and not month_column:
        missing.append(f"Month column ({month})")
    return RecognitionResult(dataset, sheet, header_row, score, len(REQUIRED_FIELDS[dataset]) - len([x for x in missing if not x.startswith("Month column")]), len(REQUIRED_FIELDS[dataset]), matches, missing, month_column)


def load_recognized_dataframe(source, recognition: RecognitionResult) -> pd.DataFrame:
    if not recognition.valid:
        raise ValueError(
            f"{recognition.dataset} schema recognition failed. Missing: {', '.join(recognition.missing_required)}. "
            f"Detected sheet '{recognition.sheet}', header row {recognition.header_row + 1}."
        )
    df = safe_read_excel(source, sheet_name=recognition.sheet, header=recognition.header_row).dropna(how="all")
    rename_map = {}
    for standard_field, actual_column in recognition.columns.items():
        target = STANDARD_OUTPUT_NAMES[recognition.dataset].get(standard_field)
        if target and actual_column in df.columns and actual_column != target:
            rename_map[actual_column] = target
    if recognition.dataset == "Allocation" and recognition.month_column and recognition.month_column in df.columns:
        rename_map[recognition.month_column] = recognition.month_column.strip()
    return df.rename(columns=rename_map)


def recognition_table(results: list[RecognitionResult]) -> pd.DataFrame:
    return pd.DataFrame([r.record() for r in results])


def validate_mapping_coverage(alloc_clean, alloc_detail, tp_clean, working_days: int, alloc_threshold=0.10, tp_threshold=0.25):
    """Return validation table and critical failures before the issue workbench is opened."""
    checks = []
    critical = []

    alloc_total_fte = float(pd.to_numeric(alloc_detail.get("FTE", 0), errors="coerce").fillna(0).sum()) if alloc_detail is not None and not alloc_detail.empty else 0.0
    alloc_unmapped_fte = float(pd.to_numeric(alloc_detail.loc[alloc_detail["Cleaned Project Names"].astype(str).str.upper().eq("UNMAPPED PROJECT"), "FTE"], errors="coerce").fillna(0).sum()) if alloc_detail is not None and not alloc_detail.empty else 0.0
    alloc_ratio = alloc_unmapped_fte / alloc_total_fte if alloc_total_fte else 0.0
    alloc_status = "PASS" if alloc_ratio <= alloc_threshold else "BLOCK"
    checks.append({"Check": "Allocation project mapping coverage", "Value": f"{(1-alloc_ratio)*100:.1f}%", "Threshold": f">= {(1-alloc_threshold)*100:.0f}%", "Status": alloc_status})
    if alloc_status == "BLOCK":
        critical.append(f"Allocation unmapped FTE is {alloc_ratio*100:.1f}% (maximum allowed {alloc_threshold*100:.0f}%).")

    tp_total = float(pd.to_numeric(tp_clean.get("Time spent", 0), errors="coerce").fillna(0).sum()) if tp_clean is not None and not tp_clean.empty else 0.0
    tp_unmapped = float(pd.to_numeric(tp_clean.loc[tp_clean["Cleaned Project Names"].astype(str).str.upper().eq("UNMAPPED PROJECT"), "Time spent"], errors="coerce").fillna(0).sum()) if tp_clean is not None and not tp_clean.empty else 0.0
    tp_ratio = tp_unmapped / tp_total if tp_total else 0.0
    tp_status = "PASS" if tp_ratio <= tp_threshold else "BLOCK"
    checks.append({"Check": "Team Planner project mapping coverage", "Value": f"{(1-tp_ratio)*100:.1f}%", "Threshold": f">= {(1-tp_threshold)*100:.0f}%", "Status": tp_status})
    if tp_status == "BLOCK":
        critical.append(f"Team Planner unmapped hours are {tp_ratio*100:.1f}% (maximum allowed {tp_threshold*100:.0f}%).")

    alloc_dept_unmapped = int(alloc_clean["Department"].astype(str).str.upper().eq("UNMAPPED DEPARTMENT").sum()) if alloc_clean is not None and not alloc_clean.empty else 0
    tp_dept_unmapped = int(tp_clean["Department"].astype(str).str.upper().eq("UNMAPPED DEPARTMENT").sum()) if tp_clean is not None and not tp_clean.empty else 0
    checks.append({"Check": "Unmapped department rows", "Value": alloc_dept_unmapped + tp_dept_unmapped, "Threshold": "Review", "Status": "WARN" if alloc_dept_unmapped + tp_dept_unmapped else "PASS"})

    checks.append({"Check": "Allocation rows produced", "Value": len(alloc_clean) if alloc_clean is not None else 0, "Threshold": "> 0", "Status": "PASS" if alloc_clean is not None and not alloc_clean.empty else "BLOCK"})
    if alloc_clean is None or alloc_clean.empty:
        critical.append("Allocation cleaning produced no rows for the selected month.")
    tp_rows = len(tp_clean) if tp_clean is not None else 0
    tp_hours = float(pd.to_numeric(tp_clean.get("Time spent", 0), errors="coerce").fillna(0).sum()) if tp_clean is not None and not tp_clean.empty else 0.0
    ok_tp = tp_rows > 0 and abs(tp_hours) > 1e-9
    checks.append({"Check":"Team Planner output","Value":f"{tp_rows} rows / {tp_hours:.2f} hours","Threshold":"> 0 rows and hours","Status":"PASS" if ok_tp else "BLOCK"})
    if not ok_tp: critical.append("Team Planner cleaning produced no usable rows or zero total hours.")
    conflicts=[]
    if alloc_clean is not None and not alloc_clean.empty and tp_clean is not None and not tp_clean.empty:
        a=alloc_clean[["Resource","Department"]].drop_duplicates().rename(columns={"Resource":"ResourceKey","Department":"Allocation Department"})
        t=tp_clean[["Member","Department"]].drop_duplicates().rename(columns={"Member":"ResourceKey","Department":"Team Planner Department"})
        a["ResourceKey"]=a["ResourceKey"].astype(str).str.lower().str.strip(); t["ResourceKey"]=t["ResourceKey"].astype(str).str.lower().str.strip()
        m=a.merge(t,on="ResourceKey",how="inner"); conflicts=m[m["Allocation Department"].astype(str).str.upper().str.strip()!=m["Team Planner Department"].astype(str).str.upper().str.strip()].to_dict("records")
    checks.append({"Check":"Department conflicts","Value":len(conflicts),"Threshold":"0","Status":"BLOCK" if conflicts else "PASS"})
    if conflicts:
        critical.append("Department conflicts found: "+"; ".join(f"{x['ResourceKey']}: {x['Allocation Department']} vs {x['Team Planner Department']}" for x in conflicts[:5]))
    return pd.DataFrame(checks), critical


__all__ = [
    "RecognitionResult", "detect_workbook_schema", "load_recognized_dataframe",
    "recognition_table", "validate_mapping_coverage", "DEFAULT_ALIASES",
]
