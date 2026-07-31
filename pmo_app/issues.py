"""Zero-hours review and open-issue verification workflow."""
import pandas as pd
from .config import REMOVE_REASON_OPTIONS, HOURS_PER_DAY
from .core import norm, clean_member_text, parse_hours


def create_initial_issues(tp_clean, leave_summary, month, working_days, tolerance, project_options):
    tp = tp_clean.copy()
    if not tp.empty and "Month" in tp.columns:
        tp = tp[tp["Month"].astype(str).str.lower() == month.lower()]
    if tp.empty:
        tp_sum = pd.DataFrame(columns=["Resource", "Department", "Actual Filled Hours"])
    else:
        tp["Time spent"] = pd.to_numeric(tp["Time spent"], errors="coerce").fillna(0)
        if "Processing Rule" not in tp.columns:
            tp["Processing Rule"] = "STANDARD"
        tp_sum = tp.groupby(["Member", "Department"], as_index=False).agg(
            Actual_Filled_Hours=("Time spent", "sum"),
            Processing_Rule=("Processing Rule", lambda values: "MANAGEMENT" if any(str(v).upper() == "MANAGEMENT" for v in values) else "STANDARD"),
        )
        tp_sum = tp_sum.rename(columns={"Member": "Resource", "Actual_Filled_Hours": "Actual Filled Hours", "Processing_Rule": "Processing Rule"})
        tp_sum["Resource"] = tp_sum["Resource"].astype(str).str.strip().str.lower()
        tp_sum["Department"] = tp_sum["Department"].astype(str).str.strip()

    lv = leave_summary.copy()
    if not lv.empty:
        if "Month" in lv.columns:
            lv = lv[lv["Month"].astype(str).str.lower() == month.lower()]
        lv = lv.rename(columns={"name": "Resource", "department": "Department"})
        lv["Resource"] = lv["Resource"].astype(str).str.strip().str.lower()
        lv["Department"] = lv["Department"].astype(str).str.strip()
        lv = lv.groupby(["Resource", "Department"], as_index=False).agg(Leave_Days=("Leave_Days", "sum"), Leave_Hours=("Leave_Hours", "sum"))
    else:
        lv = pd.DataFrame(columns=["Resource", "Department", "Leave_Days", "Leave_Hours"])

    base = pd.merge(tp_sum, lv, on=["Resource", "Department"], how="outer")
    for c in ["Actual Filled Hours", "Leave_Days", "Leave_Hours"]:
        if c not in base.columns:
            base[c] = 0
    base[["Actual Filled Hours", "Leave_Days", "Leave_Hours"]] = base[["Actual Filled Hours", "Leave_Days", "Leave_Hours"]].fillna(0)
    base["Month"] = month
    base["Working Days"] = working_days
    base["Required Hours"] = working_days * HOURS_PER_DAY
    base["Expected Hours"] = (base["Required Hours"] - base["Leave_Hours"]).clip(lower=0)

    # Special-rule resources are generated from allocation less leave and are already verified.
    if "Processing Rule" not in base.columns:
        base["Processing Rule"] = "STANDARD"
    special_mask = base["Processing Rule"].astype(str).str.upper().eq("MANAGEMENT")
    base.loc[special_mask, "Expected Hours"] = base.loc[special_mask, "Actual Filled Hours"]

    base["Difference"] = base["Actual Filled Hours"] - base["Expected Hours"]
    base["Accept Without Adjustment"] = False
    base["Adj Project 1"] = project_options[0] if project_options else "manual verification adjustment"
    base["Adj Hours 1"] = 0.0
    base["Adj Project 2"] = ""
    base["Adj Hours 2"] = 0.0
    base["Adj Project 3"] = ""
    base["Adj Hours 3"] = 0.0
    base["Remarks"] = ""
    return recalc_issue_table(base, tolerance)


def recalc_issue_table(df, tolerance):
    out = _ensure_undo_columns(df.copy())
    num_cols = ["Leave_Days", "Leave_Hours", "Actual Filled Hours", "Adj Hours 1", "Adj Hours 2", "Adj Hours 3"]
    for c in num_cols:
        out[c] = pd.to_numeric(out.get(c, 0), errors="coerce").fillna(0)
    out["Expected Hours"] = (out["Required Hours"] - out["Leave_Hours"]).clip(lower=0)
    if "Processing Rule" not in out.columns:
        out["Processing Rule"] = "STANDARD"
    special_mask = out["Processing Rule"].astype(str).str.upper().eq("MANAGEMENT")
    out.loc[special_mask, "Expected Hours"] = out.loc[special_mask, "Actual Filled Hours"]
    out["Difference"] = out["Actual Filled Hours"] - out["Expected Hours"]
    out["Adjustment Total"] = out["Adj Hours 1"] + out["Adj Hours 2"] + out["Adj Hours 3"]
    out["Remaining Difference"] = out["Difference"] + out["Adjustment Total"]

    def status(row):
        if bool(row.get("Remove From Comparison", False)):
            return "Removed From Comparison"
        if str(row.get("Processing Rule", "STANDARD")).upper() == "MANAGEMENT":
            return "Special Rule Allocation Adjusted"
        if bool(row.get("Accept Without Adjustment", False)):
            return "Accepted Without Adjustment"
        if abs(row["Remaining Difference"]) <= tolerance:
            return "Resolved"
        if row["Actual Filled Hours"] == 0 and row["Expected Hours"] > 0:
            return "Missing Filled Hours"
        return "Open - Short" if row["Remaining Difference"] < 0 else "Open - Excess"

    out["Status"] = out.apply(status, axis=1)
    out["Open"] = ~out["Status"].isin(["Resolved", "Accepted Without Adjustment", "Special Rule Allocation Adjusted", "Removed From Comparison"])
    return out


def split_open_resolved(issue_df):
    if issue_df.empty:
        return issue_df, issue_df
    return issue_df[issue_df["Open"]].copy(), issue_df[~issue_df["Open"]].copy()


def build_manual_project_adjustments(issue_df, month):
    rows = []
    resolved = issue_df[~issue_df["Open"]].copy() if not issue_df.empty else pd.DataFrame()
    for _, r in resolved.iterrows():
        if str(r.get("Processing Rule", "STANDARD")).upper() == "MANAGEMENT" or bool(r.get("Accept Without Adjustment", False)) or bool(r.get("Remove From Comparison", False)):
            continue
        for idx in [1, 2, 3]:
            project = str(r.get(f"Adj Project {idx}", "")).strip()
            hours = pd.to_numeric(r.get(f"Adj Hours {idx}", 0), errors="coerce")
            hours = 0 if pd.isna(hours) else float(hours)
            if project and abs(hours) > 1e-9:
                rows.append({
                    "Month": month,
                    "Member": r["Resource"],
                    "Project": project.lower(),
                    "Cleaned Project Names": project.lower(),
                    "Department": r["Department"],
                    "BU": "Manual",
                    "Time spent": hours,
                    "Original Time spent": 0,
                    "Removed Nonworking Hours": 0,
                    "Key": f"{str(r['Resource']).upper()}|{project.upper()}|{str(r['Department']).upper()}",
                    "Source": "Manual Project Adjustment",
                    "Remarks": r.get("Remarks", ""),
                })
    return pd.DataFrame(rows)


def finalize_team_planner(tp_clean, manual_adj):
    final_tp = tp_clean.copy()
    if manual_adj is not None and not manual_adj.empty:
        for c in manual_adj.columns:
            if c not in final_tp.columns:
                final_tp[c] = ""
        for c in final_tp.columns:
            if c not in manual_adj.columns:
                manual_adj[c] = ""
        final_tp = pd.concat([final_tp, manual_adj[final_tp.columns]], ignore_index=True)
    return final_tp


def final_leave_summary_from_issues(issue_df, original_leave_summary):
    if issue_df is None or issue_df.empty:
        return original_leave_summary
    out = issue_df[["Month", "Resource", "Department", "Leave_Days", "Leave_Hours"]].rename(columns={"Resource": "name", "Department": "department"}).copy()
    out["Key"] = out["name"].astype(str).str.upper() + "|" + out["department"].astype(str).str.upper()
    return out


def build_zero_hours_review(raw_tp, month, res_map, dept_map, alloc_clean, leave_summary, working_days, processing_rules=None):
    processing_rules = processing_rules or {}
    special_resources = {r for r, rule in processing_rules.items() if str(rule).upper() == "MANAGEMENT"}
    cols = ["Month", "Raw Member", "Clean Member", "Department", "TP Hours", "Allocation Hours", "Leave Hours", "Expected Hours", "System Category", "Action", "Why / Reason", "Remarks", "Source Excel Row"]
    rows = []
    if raw_tp is None or raw_tp.empty:
        return pd.DataFrame(columns=cols)

    alloc = pd.DataFrame(columns=["Resource", "Allocation Hours"])
    if alloc_clean is not None and not alloc_clean.empty:
        a = alloc_clean.copy()
        a["Resource"] = a["Resource"].astype(str).str.lower().str.strip()
        a["Hours"] = pd.to_numeric(a["Hours"], errors="coerce").fillna(0)
        alloc = a.groupby("Resource", as_index=False).agg(**{"Allocation Hours": ("Hours", "sum")})

    lvsum = pd.DataFrame(columns=["Resource", "Leave Hours"])
    if leave_summary is not None and not leave_summary.empty:
        lv = leave_summary.copy().rename(columns={"name": "Resource", "Leave_Hours": "Leave Hours"})
        lv["Resource"] = lv["Resource"].astype(str).str.lower().str.strip()
        lv["Leave Hours"] = pd.to_numeric(lv.get("Leave Hours", 0), errors="coerce").fillna(0)
        lvsum = lv.groupby("Resource", as_index=False).agg(**{"Leave Hours": ("Leave Hours", "sum")})

    tmp = raw_tp.copy()
    tmp["__raw"] = tmp.get("Member", "").astype(str).str.strip()
    tmp["__clean_raw"] = tmp.get("Member", "").apply(clean_member_text)
    tmp["__clean"] = tmp["__clean_raw"].map(lambda x: res_map.get(x, x))
    tmp["__hrs"] = tmp.get("Time spent", 0).map(parse_hours)
    ps = tmp.get("Project", pd.Series([""] * len(tmp)))
    tmp["__blank_project"] = ps.isna() | (ps.astype(str).str.strip() == "")
    zero = tmp[(tmp["__blank_project"]) & (tmp["__hrs"] == 0) & (tmp["__clean_raw"] != "") & (~tmp["__clean_raw"].eq("total"))].copy()

    for idx, r in zero.iterrows():
        cm = str(r["__clean"]).lower().strip()
        raw = r["__raw"]
        if cm in special_resources:
            continue
        dept = dept_map.get(cm, "UNMAPPED DEPARTMENT")
        ah = float(alloc[alloc["Resource"].eq(cm)]["Allocation Hours"].sum()) if not alloc.empty else 0.0
        lh = float(lvsum[lvsum["Resource"].eq(cm)]["Leave Hours"].sum()) if not lvsum.empty else 0.0
        exp = max(float(working_days) * HOURS_PER_DAY - lh, 0)
        if ah <= 0:
            cat, action, reason = "Not Applicable - No allocation", "Remove from comparison", "No resource allocation"
        else:
            cat, action, reason = "Allocated but zero TP hours", "Keep for comparison", "Needs follow-up"
        rows.append({"Month": month, "Raw Member": raw, "Clean Member": cm, "Department": dept, "TP Hours": 0.0, "Allocation Hours": round(ah, 2), "Leave Hours": round(lh, 2), "Expected Hours": round(exp, 2), "System Category": cat, "Action": action, "Why / Reason": reason, "Remarks": "", "Source Excel Row": int(idx) + 2})
    return pd.DataFrame(rows, columns=cols).sort_values(["Action", "System Category", "Raw Member"]) if rows else pd.DataFrame(columns=cols)


def split_zero_hours(zero_df):
    if zero_df is None or zero_df.empty:
        return pd.DataFrame(), pd.DataFrame()
    kept = zero_df[zero_df["Action"].astype(str).eq("Keep for comparison")].copy()
    removed = zero_df[zero_df["Action"].astype(str).eq("Remove from comparison")].copy()
    return kept, removed


def add_kept_zero_hours_to_issue_table(issue_df, zero_df, month, working_days, tolerance):
    base = issue_df.copy() if issue_df is not None else pd.DataFrame()
    if zero_df is None or zero_df.empty:
        return recalc_issue_table(base, tolerance) if not base.empty else base
    kept, _ = split_zero_hours(zero_df)
    if kept.empty:
        return recalc_issue_table(base, tolerance) if not base.empty else base

    existing = set()
    if not base.empty and {"Resource", "Department"}.issubset(base.columns):
        existing = set((base["Resource"].astype(str).str.lower().str.strip() + "|" + base["Department"].astype(str).str.upper().str.strip()).tolist())

    rows = []
    for _, r in kept.iterrows():
        resource = str(r.get("Clean Member", "")).lower().strip()
        dept = str(r.get("Department", "UNMAPPED DEPARTMENT")).strip()
        key = resource + "|" + dept.upper()
        if not resource or key in existing:
            continue
        leave_hours = pd.to_numeric(r.get("Leave Hours", 0), errors="coerce")
        leave_hours = 0 if pd.isna(leave_hours) else float(leave_hours)
        leave_days = round(leave_hours / HOURS_PER_DAY, 2) if leave_hours else 0
        required = float(working_days) * HOURS_PER_DAY
        rows.append({
            "Month": month,
            "Resource": resource,
            "Department": dept,
            "Actual Filled Hours": 0.0,
            "Leave_Days": leave_days,
            "Leave_Hours": leave_hours,
            "Working Days": working_days,
            "Required Hours": required,
            "Expected Hours": max(required - leave_hours, 0),
            "Difference": 0.0,
            "Accept Without Adjustment": False,
            "Adj Project 1": "manual verification adjustment",
            "Adj Hours 1": 0.0,
            "Adj Project 2": "",
            "Adj Hours 2": 0.0,
            "Adj Project 3": "",
            "Adj Hours 3": 0.0,
            "Remarks": "Added from Zero Hours Review - kept for comparison",
            "Zero Hours Review": "Kept for comparison",
        })
    if rows:
        base = pd.concat([base, pd.DataFrame(rows)], ignore_index=True)
    return recalc_issue_table(base, tolerance) if not base.empty else base


def filter_comparison_inputs_by_zero_hours(alloc_clean, tp_final, zero_df):
    # Remove resources explicitly marked Remove from comparison.
    if zero_df is None or zero_df.empty:
        return alloc_clean, tp_final
    _, removed = split_zero_hours(zero_df)
    if removed.empty:
        return alloc_clean, tp_final
    remove_resources = set(removed["Clean Member"].astype(str).str.lower().str.strip())
    if not remove_resources:
        return alloc_clean, tp_final
    alloc_out = alloc_clean.copy()
    tp_out = tp_final.copy()
    if not alloc_out.empty and "Resource" in alloc_out.columns:
        alloc_out = alloc_out[~alloc_out["Resource"].astype(str).str.lower().str.strip().isin(remove_resources)].copy()
    if not tp_out.empty and "Member" in tp_out.columns:
        tp_out = tp_out[~tp_out["Member"].astype(str).str.lower().str.strip().isin(remove_resources)].copy()
    return alloc_out, tp_out


def _issue_filled_projects_for_resource(tp_clean, resource, month):
    cols = ["Project", "Filled Hours"]
    if tp_clean is None or tp_clean.empty:
        return pd.DataFrame(columns=cols)
    tp = tp_clean.copy()
    if not {"Member", "Cleaned Project Names", "Time spent"}.issubset(set(tp.columns)):
        return pd.DataFrame(columns=cols)
    tp["__member"] = tp["Member"].astype(str).str.lower().str.strip()
    tp = tp[tp["__member"].eq(str(resource).lower().strip())].copy()
    if "Month" in tp.columns:
        tp = tp[tp["Month"].astype(str).str.lower().eq(str(month).lower())].copy()
    if tp.empty:
        return pd.DataFrame(columns=cols)
    tp["Time spent"] = pd.to_numeric(tp["Time spent"], errors="coerce").fillna(0)
    tp = tp[tp["Time spent"].abs() > 1e-9].copy()
    if tp.empty:
        return pd.DataFrame(columns=cols)
    out = tp.groupby("Cleaned Project Names", as_index=False).agg(**{"Filled Hours": ("Time spent", "sum")})
    out = out.rename(columns={"Cleaned Project Names": "Project"})
    out["Project"] = out["Project"].astype(str).str.lower().str.strip()
    out["Filled Hours"] = pd.to_numeric(out["Filled Hours"], errors="coerce").fillna(0)
    return out.sort_values("Filled Hours", ascending=False).reset_index(drop=True)


def _issue_label(row):
    resource = str(row.get("Resource", "")).title()
    dept = str(row.get("Department", ""))
    remaining = pd.to_numeric(row.get("Remaining Difference", 0), errors="coerce")
    actual = pd.to_numeric(row.get("Actual Filled Hours", 0), errors="coerce")
    expected = pd.to_numeric(row.get("Expected Hours", 0), errors="coerce")
    remaining = 0 if pd.isna(remaining) else float(remaining)
    actual = 0 if pd.isna(actual) else float(actual)
    expected = 0 if pd.isna(expected) else float(expected)
    return f"{resource} | {dept} | Remaining {remaining:.1f} hrs | Actual {actual:.1f} / Expected {expected:.1f}"


def _apply_guided_issue_update(issue_df, target_resource, target_department, leave_days, accept_without_adjustment, adjustments, remarks, remove_from_comparison=False, remove_reason=""):
    out = _ensure_remove_columns(issue_df.copy())
    if out.empty:
        return out
    mask = (
        out["Resource"].astype(str).str.lower().str.strip().eq(str(target_resource).lower().strip())
        & out["Department"].astype(str).str.upper().str.strip().eq(str(target_department).upper().strip())
    )
    if not mask.any():
        return out
    idx = out[mask].index[0]
    leave_days = float(leave_days or 0)
    out.loc[idx, "Leave_Days"] = leave_days
    out.loc[idx, "Leave_Hours"] = leave_days * HOURS_PER_DAY
    out.loc[idx, "Accept Without Adjustment"] = bool(accept_without_adjustment) if not bool(remove_from_comparison) else False
    out.loc[idx, "Remove From Comparison"] = bool(remove_from_comparison)
    out.loc[idx, "Remove Reason"] = str(remove_reason or "")
    for n in [1, 2, 3]:
        project, hours = adjustments.get(n, ("", 0.0))
        if accept_without_adjustment or bool(remove_from_comparison):
            project, hours = "", 0.0
        out.loc[idx, f"Adj Project {n}"] = str(project or "").strip()
        out.loc[idx, f"Adj Hours {n}"] = float(hours or 0)
    out.loc[idx, "Remarks"] = str(remarks or "")
    return out


def _actual_leave_days_from_source(data, resource, department=None, month=None):
    """Return actual leave days for a resource from cleaned leave summary.

    Used only to set/show the default value in Guided Open Issue Adjustment.
    Backend calculations remain unchanged.
    """
    try:
        leave_df = data.get("leave_summary", pd.DataFrame()) if isinstance(data, dict) else pd.DataFrame()
    except Exception:
        leave_df = pd.DataFrame()

    if leave_df is None or leave_df.empty:
        return 0.0

    leave = leave_df.copy()
    name_col = "name" if "name" in leave.columns else "Resource" if "Resource" in leave.columns else None
    dept_col = "department" if "department" in leave.columns else "Department" if "Department" in leave.columns else None
    days_col = "Leave_Days" if "Leave_Days" in leave.columns else "Leave Days" if "Leave Days" in leave.columns else None

    if name_col is None or days_col is None:
        return 0.0

    leave["__resource"] = leave[name_col].astype(str).str.lower().str.strip()
    leave = leave[leave["__resource"].eq(str(resource).lower().strip())].copy()

    if dept_col is not None and department not in [None, "", "All"]:
        leave["__department"] = leave[dept_col].astype(str).str.upper().str.strip()
        leave = leave[leave["__department"].eq(str(department).upper().strip())].copy()

    if "Month" in leave.columns and month not in [None, ""]:
        leave = leave[leave["Month"].astype(str).str.lower().eq(str(month).lower())].copy()

    if leave.empty:
        return 0.0

    return float(pd.to_numeric(leave[days_col], errors="coerce").fillna(0).sum())


def _ensure_remove_columns(df):
    out = df.copy() if df is not None else pd.DataFrame()
    if out.empty:
        for c in ["Remove From Comparison", "Remove Reason"]:
            if c not in out.columns:
                out[c] = []
        return out
    if "Remove From Comparison" not in out.columns:
        out["Remove From Comparison"] = False
    out["Remove From Comparison"] = out["Remove From Comparison"].fillna(False).astype(bool)
    if "Remove Reason" not in out.columns:
        out["Remove Reason"] = ""
    out["Remove Reason"] = out["Remove Reason"].fillna("").astype(str)
    if "Remarks" not in out.columns:
        out["Remarks"] = ""
    out["Remarks"] = out["Remarks"].fillna("").astype(str)
    return out


def _ensure_undo_columns(df):
    out = _ensure_remove_columns(df.copy() if df is not None else pd.DataFrame())
    if out.empty:
        if "Undo Changes" not in out.columns:
            out["Undo Changes"] = []
        return out
    if "Undo Changes" not in out.columns:
        out["Undo Changes"] = False
    out["Undo Changes"] = out["Undo Changes"].fillna(False).astype(bool)
    return out


def _issue_match_mask(df, resource, department):
    if df is None or df.empty or not {"Resource", "Department"}.issubset(df.columns):
        return pd.Series([False] * (0 if df is None else len(df)))
    return (
        df["Resource"].astype(str).str.lower().str.strip().eq(str(resource).lower().strip())
        & df["Department"].astype(str).str.upper().str.strip().eq(str(department).upper().strip())
    )


def apply_issue_undo_changes(edited_df, base_df, tolerance):
    out = _ensure_undo_columns(edited_df.copy() if edited_df is not None else pd.DataFrame())
    base = _ensure_undo_columns(base_df.copy() if base_df is not None else pd.DataFrame())
    if out.empty or base.empty or "Undo Changes" not in out.columns:
        return recalc_issue_table(out, tolerance) if not out.empty else out
    undo_mask = out["Undo Changes"].fillna(False).astype(bool)
    if not undo_mask.any():
        return recalc_issue_table(out, tolerance)
    restored_count = 0
    for idx, row in out[undo_mask].copy().iterrows():
        resource = row.get("Resource", "")
        department = row.get("Department", "")
        base_match = base[_issue_match_mask(base, resource, department)]
        if not base_match.empty:
            restore_row = base_match.iloc[0].copy()
            for col in out.columns:
                if col in restore_row.index:
                    out.at[idx, col] = restore_row[col]
                elif col == "Undo Changes":
                    out.at[idx, col] = False
            restored_count += 1
        else:
            out.at[idx, "Undo Changes"] = False
    out = recalc_issue_table(out, tolerance)
    out.attrs["undo_restored_count"] = restored_count
    return out


def build_removed_from_comparison_audit(issue_df):
    cols = [
        "Month", "Resource", "Department", "Remove Reason", "Remarks",
        "Required Hours", "Leave_Days", "Leave_Hours", "Expected Hours",
        "Actual Filled Hours", "Difference", "Adjustment Total", "Remaining Difference", "Status"
    ]
    if issue_df is None or issue_df.empty:
        return pd.DataFrame(columns=cols)
    df = _ensure_remove_columns(issue_df)
    removed = df[df["Remove From Comparison"]].copy()
    if removed.empty:
        return pd.DataFrame(columns=cols)
    for c in cols:
        if c not in removed.columns:
            removed[c] = ""
    return removed[cols].reset_index(drop=True)


def filter_comparison_inputs_by_removed_issue(alloc_clean, tp_final, issue_df):
    """Remove Resource + Department combinations marked in Open Issue Adjustment."""
    if issue_df is None or issue_df.empty:
        return alloc_clean, tp_final
    df = _ensure_remove_columns(issue_df)
    removed = df[df["Remove From Comparison"]].copy()
    if removed.empty:
        return alloc_clean, tp_final

    removed["__resource"] = removed["Resource"].astype(str).str.lower().str.strip()
    removed["__department"] = removed["Department"].astype(str).str.upper().str.strip()
    remove_pairs = set(zip(removed["__resource"], removed["__department"]))
    remove_resources = set(removed["__resource"])

    alloc_out = alloc_clean.copy()
    tp_out = tp_final.copy()

    if not alloc_out.empty and {"Resource", "Department"}.issubset(alloc_out.columns):
        alloc_out["__resource"] = alloc_out["Resource"].astype(str).str.lower().str.strip()
        alloc_out["__department"] = alloc_out["Department"].astype(str).str.upper().str.strip()
        alloc_out = alloc_out[~alloc_out.apply(lambda r: (r["__resource"], r["__department"]) in remove_pairs, axis=1)].copy()
        alloc_out = alloc_out.drop(columns=["__resource", "__department"], errors="ignore")
    elif not alloc_out.empty and "Resource" in alloc_out.columns:
        alloc_out = alloc_out[~alloc_out["Resource"].astype(str).str.lower().str.strip().isin(remove_resources)].copy()

    if not tp_out.empty and {"Member", "Department"}.issubset(tp_out.columns):
        tp_out["__resource"] = tp_out["Member"].astype(str).str.lower().str.strip()
        tp_out["__department"] = tp_out["Department"].astype(str).str.upper().str.strip()
        tp_out = tp_out[~tp_out.apply(lambda r: (r["__resource"], r["__department"]) in remove_pairs, axis=1)].copy()
        tp_out = tp_out.drop(columns=["__resource", "__department"], errors="ignore")
    elif not tp_out.empty and "Member" in tp_out.columns:
        tp_out = tp_out[~tp_out["Member"].astype(str).str.lower().str.strip().isin(remove_resources)].copy()

    return alloc_out, tp_out

__all__ = ['create_initial_issues', 'recalc_issue_table', 'split_open_resolved', 'build_manual_project_adjustments', 'finalize_team_planner', 'final_leave_summary_from_issues', 'build_zero_hours_review', 'split_zero_hours', 'add_kept_zero_hours_to_issue_table', 'filter_comparison_inputs_by_zero_hours', '_issue_filled_projects_for_resource', '_issue_label', '_apply_guided_issue_update', '_actual_leave_days_from_source', '_ensure_remove_columns', '_ensure_undo_columns', '_issue_match_mask', 'apply_issue_undo_changes', 'build_removed_from_comparison_audit', 'filter_comparison_inputs_by_removed_issue']
