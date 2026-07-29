"""Mapping workbook loading and normalization."""
import pandas as pd
from .config import MANAGEMENT_ALIASES, MANAGEMENT_RESOURCE, MANAGEMENT_DEPARTMENT
from .core import norm, find_col, clean_member_text
from .excel_io import read_sheet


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
    for alias in MANAGEMENT_ALIASES:
        resource_map.setdefault(alias, MANAGEMENT_RESOURCE)
    dept_map[MANAGEMENT_RESOURCE] = MANAGEMENT_DEPARTMENT

    map_validation = pd.DataFrame([
        {"Mapping": "Resource", "Sheet": rs, "Rows": len(resource_map)},
        {"Mapping": "Department", "Sheet": ds, "Rows": len(dept_map)},
        {"Mapping": "Allocation Project", "Sheet": aps, "Rows": len(alloc_project_map)},
        {"Mapping": "Team Planner Project", "Sheet": tps, "Rows": len(tp_project_map)},
    ])
    return resource_map, dept_map, alloc_project_map, tp_project_map, map_validation, res_df, dept_df, alloc_prj_df, tp_prj_df

__all__ = ['load_maps', '_build_unique_mapping']
