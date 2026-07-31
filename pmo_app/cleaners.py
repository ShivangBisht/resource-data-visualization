"""Allocation, leave, and Team Planner cleaning pipelines."""
from datetime import datetime
from difflib import get_close_matches
import pandas as pd
from .config import HOURS_PER_DAY, UNMAPPED_PROJECT, UNMAPPED_DEPARTMENT
from .core import norm, clean_member_text, parse_hours, find_col, date_label, graph_name_from_project
from .excel_io import safe_read_excel


def clean_allocation(raw, month, wd, res_map, dept_map, alloc_project_map):
    """Clean allocation data while supporting both legacy and current project columns.

    Legacy allocation workbooks used ``Project``; the July workbook uses
    ``Project Name``. Column lookup is case/space insensitive and fails with a
    clear message when neither is present.
    """
    rows, issues, excluded = [], [], []
    if month not in raw.columns:
        raise ValueError(f"Allocation file does not contain selected month column: {month}")

    resource_col = find_col(raw, ["Resource", "Member", "Employee Name"])
    project_col = find_col(raw, ["Project Name", "Project", "Old Project Name"])
    department_col = find_col(raw, ["Department", "Dept"])

    for i, r in raw.iterrows():
        raw_resource = clean_member_text(r.get(resource_col))
        raw_project = norm(r.get(project_col))
        if not raw_resource and not raw_project:
            continue
        if raw_resource == "cf":
            excluded.append({"Excel Row": i + 2, "Raw Resource": r.get(resource_col), "Raw Project": r.get(project_col), "Reason": "Raw Resource = CF"})
            continue
        fte = pd.to_numeric(r.get(month), errors="coerce")
        if pd.isna(fte) or float(fte) == 0:
            continue
        resource = res_map.get(raw_resource, raw_resource)
        department = dept_map.get(resource, str(r.get(department_col) or "").strip())
        clean_project = alloc_project_map.get(raw_project, "UNMAPPED PROJECT")
        rows.append({
            "Month": month,
            "Resource": resource,
            "Project": raw_project,
            "Cleaned Project Names": clean_project,
            "Department": department or "UNMAPPED DEPARTMENT",
            "FTE": round(float(fte), 4),
            "Hours": round(float(fte) * wd * HOURS_PER_DAY, 2),
            "Working Days": wd,
        })
        if clean_project == "UNMAPPED PROJECT" or not department or raw_resource not in res_map:
            issues.append({"Excel Row": i + 2, "Raw Resource": r.get(resource_col), "Clean Resource": resource, "Raw Project": r.get(project_col), "Cleaned Project Names": clean_project, "Department": department})

    detail = pd.DataFrame(rows)
    issues = pd.DataFrame(issues)
    excluded = pd.DataFrame(excluded)
    if detail.empty:
        grouped = pd.DataFrame(columns=["Month", "Resource", "Project", "Cleaned Project Names", "Department", "FTE", "Hours", "Working Days", "Key"])
    else:
        grouped = detail.groupby(["Month", "Resource", "Project", "Cleaned Project Names", "Department"], as_index=False).agg({"FTE": "sum", "Hours": "sum", "Working Days": "first"})
        grouped["Key"] = grouped["Resource"].str.upper() + "|" + grouped["Cleaned Project Names"].str.upper() + "|" + grouped["Department"].astype(str).str.upper()
    summary = grouped.groupby("Month", as_index=False).agg(Total_FTE=("FTE", "sum"), Total_Hours=("Hours", "sum"), Unique_Resources=("Resource", "nunique")) if not grouped.empty else pd.DataFrame()
    return grouped, detail, issues, excluded, summary


def find_leave_header(raw0):
    for i in range(min(30, len(raw0))):
        vals = [norm(v) for v in raw0.iloc[i].tolist()]
        if "entry date" in vals and "employee name" in vals and "status" in vals:
            return i
    raise ValueError("Could not find leave header row containing ENTRY DATE / EMPLOYEE NAME / STATUS")


def map_leave_name(raw_name, res_map, dept_map):
    """Map exact aliases only; fuzzy candidates require review."""
    name = clean_member_text(raw_name)
    if name in res_map: return res_map[name], "resource_map", ""
    if name in dept_map: return name, "department_exact", ""
    match = get_close_matches(name, sorted(set(dept_map) | set(res_map.values())), n=1, cutoff=0.88)
    return name, "review_required", (match[0] if match else "")


def clean_leave(raw, month, reporting_year, res_map, dept_map, leave_hours_per_day=HOURS_PER_DAY):
    """Clean the schema-recognized Leave dataframe for the selected month and year."""
    if not isinstance(raw, pd.DataFrame):
        raw0 = safe_read_excel(raw, sheet_name=0, header=None); header = find_leave_header(raw0)
        raw = safe_read_excel(raw, sheet_name=0, header=header).dropna(how="all")
    else:
        raw = raw.copy().dropna(how="all")
    entry_col = find_col(raw, ["ENTRY DATE", "Entry Date", "Leave Date", "Date"])
    name_col = find_col(raw, ["EMPLOYEE NAME", "Employee Name", "Name", "Resource"])
    status_col = find_col(raw, ["STATUS", "Status", "Approval Status"])
    try: code_col = find_col(raw, ["EMPLOYEE CODE", "Employee Code", "Employee ID"])
    except (KeyError, ValueError): code_col = None
    raw["__date"] = pd.to_datetime(raw[entry_col], errors="coerce", dayfirst=True)
    target_month = datetime.strptime(month, "%b").month
    raw = raw[pd.notna(raw["__date"]) & (raw["__date"].dt.month == target_month) & (raw["__date"].dt.year == int(reporting_year))].copy()
    rows, issues, excluded = [], [], []
    for i, r in raw.iterrows():
        status = str(r.get(status_col)).strip().upper() if not pd.isna(r.get(status_col)) else ""
        raw_name = r.get(name_col); resource, name_status, suggestion = map_leave_name(raw_name, res_map, dept_map)
        if status in {"OD", "ON DUTY"}:
            excluded.append({"Excel Row": i + 2, "Raw Name": raw_name, "Status": status, "Reason": "OD excluded / manual"}); continue
        if "HALF" in status or "0.5" in status:
            excluded.append({"Excel Row": i + 2, "Raw Name": raw_name, "Status": status, "Reason": "Half-day excluded / manual"}); continue
        department = dept_map.get(resource, "")
        rows.append({"Month": month, "Reporting Year": int(reporting_year), "ENTRY DATE": pd.to_datetime(r["__date"]).strftime("%d-%b-%Y"),
                     "Employee Code": r.get(code_col) if code_col else "", "name": resource, "Raw Employee Name": norm(raw_name),
                     "department": department or UNMAPPED_DEPARTMENT, "STATUS": status, "Leave Days": 1, "Leave Hours": HOURS_PER_DAY,
                     "Name Mapping Status": name_status, "Suggested Resource": suggestion,
                     "Department Mapping Status": "mapped" if department else "unmapped", "Source Excel Row": i + 2})
        if name_status == "review_required" or not department:
            issues.append({"Excel Row": i + 2, "Raw Name": raw_name, "Clean Name": resource, "Suggested Resource": suggestion, "Status": status, "Department": department})
    clean=pd.DataFrame(rows); issues=pd.DataFrame(issues); excluded=pd.DataFrame(excluded)
    summary=clean.groupby(["Month","name","department"],as_index=False).agg(Leave_Days=("Leave Days","sum"),Leave_Hours=("Leave Hours","sum")) if not clean.empty else pd.DataFrame()
    if not summary.empty: summary["Key"]=summary["name"].str.upper()+"|"+summary["department"].str.upper()
    pivot=summary[["name","Leave_Days"]].rename(columns={"name":"Row Labels","Leave_Days":"Count of STATUS"}) if not summary.empty else pd.DataFrame()
    if not pivot.empty:
        pivot=pivot.sort_values("Row Labels"); pivot=pd.concat([pivot,pd.DataFrame([{"Row Labels":"Grand Total","Count of STATUS":pivot["Count of STATUS"].sum()}])],ignore_index=True)
    mgmt=pd.DataFrame()
    validation=pd.DataFrame([{"Check":"Reporting period","Value":f"{month}-{reporting_year}"},{"Check":"Cleaned leave rows","Value":len(clean)},
      {"Check":"Total leave days","Value":int(clean["Leave Days"].sum()) if not clean.empty else 0},{"Check":"Total leave hours","Value":int(clean["Leave Hours"].sum()) if not clean.empty else 0},
      {"Check":"Management leave days","Value":int(mgmt["Leave_Days"].sum()) if not mgmt.empty else 0},{"Check":"Leave rule","Value":f"1 full leave row = {HOURS_PER_DAY} hours; OD and half-day excluded/manual"}])
    return clean,summary,mgmt,pivot,issues,excluded,validation


def clean_tp(raw, month, reporting_year, alloc_clean, leave_summary, res_map, dept_map, tp_project_map, holidays, recalc, processing_rules=None):
    processing_rules = processing_rules or {}
    special_resources = {resource for resource, rule in processing_rules.items() if str(rule).upper() == "MANAGEMENT"}
    kept, rem_weekend, rem_holiday, all_dates = [], [], [], []
    for c in raw.columns:
        dl = date_label(c)
        if not dl:
            continue
        all_dates.append(c)
        dt = datetime.strptime(dl, "%d/%m/%Y")
        if dt.month != datetime.strptime(month, "%b").month or dt.year != int(reporting_year): continue
        if dt.weekday() >= 5:
            rem_weekend.append(c)
        elif dl in holidays:
            rem_holiday.append(c)
        else:
            kept.append(c)

    bu_lookup = {v["clean"]: v["bu"] for v in tp_project_map.values()}
    rows, issues, excluded = [], [], []
    for i, r in raw.iterrows():
        raw_member = clean_member_text(r.get("Member"))
        raw_project = norm(r.get("Project"))
        original_hours = parse_hours(r.get("Time spent"))
        kept_total = sum(parse_hours(r.get(c)) for c in kept)
        hours = kept_total if recalc else original_hours
        member = res_map.get(raw_member, raw_member)

        if member in special_resources:
            excluded.append({"Excel Row": i + 2, "Raw Member": r.get("Member"), "Clean Member": member, "Department": dept_map.get(member, "UNMAPPED DEPARTMENT"), "Raw Project": r.get("Project"), "Original Time spent": original_hours, "Adjusted Time spent": hours, "Processing Rule": "MANAGEMENT", "Reason": "Raw Team Planner excluded; actual generated from individual allocation after individual leave adjustment"})
            continue
        if not raw_member or not raw_project or raw_project == "no project" or abs(hours) < 1e-12:
            excluded.append({"Excel Row": i + 2, "Raw Member": r.get("Member"), "Raw Project": r.get("Project"), "Original Time spent": original_hours, "Adjusted Time spent": hours, "Reason": "Blank/member total/no project/zero adjusted hours"})
            continue

        p = tp_project_map.get(raw_project)
        clean_project = p["clean"] if p else "UNMAPPED PROJECT"
        out_project = p["project"] if p else raw_project
        bu = p["bu"] if p else ""
        department = dept_map.get(member, "")
        row = {
            "Month": month,
            "Member": member,
            "Project": out_project,
            "Cleaned Project Names": clean_project,
            "Department": department or "UNMAPPED DEPARTMENT",
            "BU": bu,
            "Time spent": round(hours, 2),
            "Original Time spent": round(original_hours, 2),
            "Removed Nonworking Hours": round(original_hours - kept_total, 2),
            "Key": member.upper() + "|" + clean_project.upper() + "|" + (department or "UNMAPPED DEPARTMENT").upper(),
            "Source": "Raw Team Planner",
            "Processing Rule": "STANDARD",
        }
        for c in kept:
            row[c] = parse_hours(r.get(c))
        rows.append(row)
        if clean_project == "UNMAPPED PROJECT" or not department:
            issues.append({"Excel Row": i + 2, "Raw Member": r.get("Member"), "Clean Member": member, "Raw Project": r.get("Project"), "Cleaned Project Names": clean_project, "Department": department})

    # Generate actual hours separately for every resource with MANAGEMENT processing rule.
    special_adjustment_rows = []
    total_special_leave_hours = 0.0
    for special_resource in sorted(special_resources):
        resource_alloc = alloc_clean[alloc_clean["Resource"].astype(str).str.lower().str.strip().eq(special_resource)].copy()
        resource_department = dept_map.get(special_resource, "UNMAPPED DEPARTMENT")
        resource_leave_hours = 0.0
        if leave_summary is not None and not leave_summary.empty:
            leave_mask = leave_summary["name"].astype(str).str.lower().str.strip().eq(special_resource)
            if "department" in leave_summary.columns:
                leave_mask &= leave_summary["department"].astype(str).str.upper().str.strip().eq(str(resource_department).upper().strip())
            resource_leave_hours = float(pd.to_numeric(leave_summary.loc[leave_mask, "Leave_Hours"], errors="coerce").fillna(0).sum())
        total_special_leave_hours += resource_leave_hours
        if resource_alloc.empty:
            special_adjustment_rows.append({
                "Resource": special_resource, "Department": resource_department,
                "Processing Rule": "MANAGEMENT", "Project": "", "Cleaned Project Names": "",
                "Allocation Hours": 0.0, "Leave Hours": round(resource_leave_hours, 2),
                "Generated Actual Hours": 0.0, "Adjustment Factor": 0.0,
                "Status": "No allocation available"
            })
            continue
        resource_group = resource_alloc.groupby(["Project", "Cleaned Project Names", "Department"], as_index=False).agg({"Hours": "sum", "FTE": "sum"})
        total_alloc_hours = float(resource_group["Hours"].sum())
        adjusted_total = max(total_alloc_hours - resource_leave_hours, 0.0)
        factor = adjusted_total / total_alloc_hours if total_alloc_hours else 0.0
        resource_group["Adjusted Hours"] = resource_group["Hours"] * factor
        for _, alloc_row in resource_group.iterrows():
            clean_project = norm(alloc_row["Cleaned Project Names"])
            generated_hours = round(float(alloc_row["Adjusted Hours"]), 2)
            department = str(alloc_row["Department"] or resource_department)
            special_adjustment_rows.append({
                "Resource": special_resource, "Department": department,
                "Processing Rule": "MANAGEMENT", "Project": norm(alloc_row["Project"]),
                "Cleaned Project Names": clean_project,
                "Allocation Hours": round(float(alloc_row["Hours"]), 2),
                "Leave Hours": round(resource_leave_hours, 2),
                "Generated Actual Hours": generated_hours,
                "Adjustment Factor": factor,
                "Status": "Generated from allocation less leave"
            })
            if abs(generated_hours) < 1e-12:
                continue
            row = {
                "Month": month,
                "Member": special_resource,
                "Project": norm(alloc_row["Project"]),
                "Cleaned Project Names": clean_project,
                "Department": department,
                "BU": bu_lookup.get(clean_project, ""),
                "Time spent": generated_hours,
                "Original Time spent": round(float(alloc_row["Hours"]), 2),
                "Removed Nonworking Hours": round(float(alloc_row["Hours"]) - generated_hours, 2),
                "Key": special_resource.upper() + "|" + clean_project.upper() + "|" + department.upper(),
                "Source": "Special Rule: Allocation - Leave Adjusted",
                "Processing Rule": "MANAGEMENT",
            }
            for c in kept:
                row[c] = 0.0
            rows.append(row)
    mgmt_adjustment = pd.DataFrame(special_adjustment_rows)
    detail = pd.DataFrame(rows)
    issues = pd.DataFrame(issues)
    excluded = pd.DataFrame(excluded)
    if detail.empty:
        grouped = pd.DataFrame()
    else:
        group_cols = ["Month", "Member", "Project", "Cleaned Project Names", "Department", "BU", "Key", "Source", "Processing Rule"]
        agg = {"Time spent": "sum", "Original Time spent": "sum", "Removed Nonworking Hours": "sum"}
        agg.update({c: "sum" for c in kept})
        grouped = detail.groupby(group_cols, as_index=False).agg(agg)
    removed = pd.DataFrame([{"Date Column": c, "Reason": "Weekend"} for c in rem_weekend] + [{"Date Column": c, "Reason": "Holiday"} for c in rem_holiday])
    summary = grouped.groupby(["Month", "Source"], as_index=False).agg(Total_Hours=("Time spent", "sum"), Original_Hours=("Original Time spent", "sum"), Removed_Hours=("Removed Nonworking Hours", "sum"), Rows=("Member", "count"), Unique_Resources=("Member", "nunique")) if not grouped.empty else pd.DataFrame()
    validation = pd.DataFrame([
        {"Check": "Date columns found", "Value": len(all_dates)},
        {"Check": "Working date columns kept", "Value": len(kept)},
        {"Check": "Weekend columns removed", "Value": len(rem_weekend)},
        {"Check": "Holiday columns removed", "Value": len(rem_holiday)},
        {"Check": "Holiday dates", "Value": ", ".join(sorted(holidays)) if holidays else "None"},
        {"Check": "Recalculate Time spent", "Value": recalc},
        {"Check": "Special-rule leave hours deducted", "Value": round(total_special_leave_hours, 2)},
    ])
    return grouped, detail, issues, excluded, summary, validation, mgmt_adjustment, removed

__all__ = ['clean_allocation', 'find_leave_header', 'map_leave_name', 'clean_leave', 'clean_tp']
