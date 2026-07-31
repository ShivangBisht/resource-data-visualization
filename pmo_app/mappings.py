"""Mapping workbook loading and normalization."""
import pandas as pd
from .core import norm, find_col, clean_member_text
from .excel_io import read_sheet, safe_excel_file, safe_read_excel


def _build_unique_mapping(df, key_col, value_col, mapping_name, normalize_key=norm, normalize_value=norm):
    """Build a mapping and block conflicting duplicate keys."""
    by_key = {}
    for idx, row in df.iterrows():
        key = normalize_key(row.get(key_col)); value = normalize_value(row.get(value_col))
        if key: by_key.setdefault(key, []).append((value, idx + 2))
    conflicts = []
    for key, values in by_key.items():
        distinct = sorted({v for v, _ in values})
        if len(distinct) > 1:
            conflicts.append(f"{mapping_name}: '{key}' maps to {distinct} at rows {[r for _, r in values]}")
    if conflicts:
        raise ValueError("Conflicting duplicate mappings found:\n" + "\n".join(conflicts))
    return {key: values[-1][0] for key, values in by_key.items()}


def _load_processing_rules(mapping_file):
    """Load optional special processing rules. Unlisted resources default to STANDARD."""
    xls = safe_excel_file(mapping_file)
    lookup = {norm(s): s for s in xls.sheet_names}
    sheet = lookup.get("resource_processing_rules")
    if not sheet:
        return {}, pd.DataFrame(columns=["Clean Resource", "Processing Rule", "Active"]), "Not provided"
    preview = safe_read_excel(mapping_file, sheet_name=sheet, header=None)
    header_row = None
    for idx in range(min(30, len(preview))):
        values = {norm(value) for value in preview.iloc[idx].tolist()}
        if "clean resource" in values and "processing rule" in values and "active" in values:
            header_row = idx
            break
    if header_row is None:
        raise ValueError("resource_processing_rules must contain Clean Resource, Processing Rule, and Active headers.")
    df = safe_read_excel(mapping_file, sheet_name=sheet, header=header_row).dropna(how="all")
    resource_col = find_col(df, ["Clean Resource", "Resource", "Cleaned Resource"])
    rule_col = find_col(df, ["Processing Rule", "Rule"])
    active_col = find_col(df, ["Active", "Enabled"])
    rules = {}
    conflicts = []
    valid_rules = {"STANDARD", "MANAGEMENT"}
    grouped = {}
    for idx, row in df.iterrows():
        resource = norm(row.get(resource_col))
        rule = str(row.get(rule_col) or "").strip().upper()
        active_text = norm(row.get(active_col))
        active = active_text in {"yes", "y", "true", "1", "active"}
        if not resource:
            continue
        if rule not in valid_rules:
            raise ValueError(f"resource_processing_rules row {idx + 2}: unsupported Processing Rule '{rule}'. Allowed: {sorted(valid_rules)}")
        grouped.setdefault(resource, []).append((rule, active, idx + 2))
    for resource, entries in grouped.items():
        distinct = {(rule, active) for rule, active, _ in entries}
        if len(distinct) > 1:
            conflicts.append(f"'{resource}' has conflicting rules at rows {[r for _, _, r in entries]}")
        rule, active, _ = entries[-1]
        if active:
            rules[resource] = rule
    if conflicts:
        raise ValueError("Conflicting resource processing rules found:\n" + "\n".join(conflicts))
    return rules, df, sheet


def load_maps(mapping_file):
    res_df, rs = read_sheet(mapping_file, ["common_resource_map", "resource_map"])
    dept_df, ds = read_sheet(mapping_file, ["common_department_map", "department_map", "department"])
    alloc_prj_df, aps = read_sheet(mapping_file, ["allocation_project_map", "project_map"])
    tp_prj_df, tps = read_sheet(mapping_file, ["team_planner_project_map", "BU_info", "team_project_map"])

    rr = find_col(res_df, ["Names", "Resource", "Name"])
    rc = find_col(res_df, ["Cleaned names", "Clean Resource Name", "Cleaned Name"])
    dn = find_col(dept_df, ["Name", "Name ", "Resource"])
    dd = find_col(dept_df, ["Department"])
    ap = find_col(alloc_prj_df, ["Project"])
    ac = find_col(alloc_prj_df, ["Cleaned Project Names", "Cleaned project name", "Clean Project Name"])
    tp = find_col(tp_prj_df, ["Project"])
    tc = find_col(tp_prj_df, ["Cleaned project name", "Cleaned Project Names", "Clean Project Name"])
    tb = find_col(tp_prj_df, ["BU"])

    resource_map = _build_unique_mapping(res_df, rr, rc, "Resource", clean_member_text, norm)
    dept_map = _build_unique_mapping(dept_df, dn, dd, "Department", norm, lambda x: str(x).strip())
    alloc_project_map = _build_unique_mapping(alloc_prj_df, ap, ac, "Allocation project", norm, norm)
    tp_clean_map = _build_unique_mapping(tp_prj_df, tp, tc, "Team Planner project", norm, norm)
    tp_project_map = {}
    for _, row in tp_prj_df.iterrows():
        key = norm(row.get(tp))
        if key: tp_project_map[key] = {"project": key, "clean": tp_clean_map[key], "bu": str(row.get(tb, "")).strip()}

    processing_rules, processing_rules_df, processing_rules_sheet = _load_processing_rules(mapping_file)
    missing_department = sorted(resource for resource in processing_rules if resource not in dept_map)
    if missing_department:
        raise ValueError("Active processing-rule resources require department mappings: " + ", ".join(missing_department))

    map_validation = pd.DataFrame([
        {"Mapping": "Resource", "Sheet": rs, "Rows": len(resource_map)},
        {"Mapping": "Department", "Sheet": ds, "Rows": len(dept_map)},
        {"Mapping": "Allocation Project", "Sheet": aps, "Rows": len(alloc_project_map)},
        {"Mapping": "Team Planner Project", "Sheet": tps, "Rows": len(tp_project_map)},
        {"Mapping": "Resource Processing Rules", "Sheet": processing_rules_sheet, "Rows": len(processing_rules)},
    ])
    return (resource_map, dept_map, alloc_project_map, tp_project_map, processing_rules,
            map_validation, res_df, dept_df, alloc_prj_df, tp_prj_df, processing_rules_df)

__all__ = ['load_maps', '_build_unique_mapping', '_load_processing_rules']
