"""Final allocation-versus-actual comparison and display-unit conversion."""
import pandas as pd
from .core import graph_name_from_project
from .config import HOURS_PER_DAY


def build_comparison_outputs(alloc_clean, tp_final, working_days, tolerance):
    hours_per_fte = working_days * HOURS_PER_DAY if working_days else 0

    alloc = alloc_clean.copy()
    alloc["Hours"] = pd.to_numeric(alloc["Hours"], errors="coerce").fillna(0)
    alloc["FTE"] = pd.to_numeric(alloc["FTE"], errors="coerce").fillna(0)
    ag = alloc.groupby(["Month", "Resource", "Cleaned Project Names", "Department"], as_index=False).agg({"Hours": "sum", "FTE": "sum"})
    ag = ag.rename(columns={"Hours": "Allocated hours", "FTE": "Allocated FTE"})
    ag["Resource"] = ag["Resource"].astype(str).str.lower().str.strip()
    ag["Cleaned Project Names"] = ag["Cleaned Project Names"].astype(str).str.lower().str.strip()
    ag["Department"] = ag["Department"].astype(str).str.strip()

    tp = tp_final.copy()
    tp["Time spent"] = pd.to_numeric(tp["Time spent"], errors="coerce").fillna(0)
    tg = tp.groupby(["Month", "Member", "Cleaned Project Names", "Department"], as_index=False).agg({"Time spent": "sum"})
    tg = tg.rename(columns={"Member": "Resource", "Time spent": "Filled Hours"})
    tg["Resource"] = tg["Resource"].astype(str).str.lower().str.strip()
    tg["Cleaned Project Names"] = tg["Cleaned Project Names"].astype(str).str.lower().str.strip()
    tg["Department"] = tg["Department"].astype(str).str.strip()

    comp = pd.merge(ag, tg, on=["Month", "Resource", "Cleaned Project Names", "Department"], how="outer")
    for c in ["Allocated hours", "Allocated FTE", "Filled Hours"]:
        comp[c] = pd.to_numeric(comp.get(c, 0), errors="coerce").fillna(0)
    comp["Actual FTE"] = comp["Filled Hours"] / hours_per_fte if hours_per_fte else 0
    comp["Variance FTE"] = comp["Actual FTE"] - comp["Allocated FTE"]
    comp["Variance Hours"] = comp["Filled Hours"] - comp["Allocated hours"]
    comp["Graph Name"] = comp["Cleaned Project Names"].apply(graph_name_from_project)
    comp["Key"] = comp["Resource"].astype(str).str.upper() + "|" + comp["Cleaned Project Names"].astype(str).str.upper() + "|" + comp["Department"].astype(str).str.upper()

    def comp_status(r):
        if r["Allocated hours"] == 0 and r["Filled Hours"] != 0:
            return "TP Hours but No Allocation"
        if r["Allocated hours"] != 0 and r["Filled Hours"] == 0:
            return "Allocated but No TP Hours"
        if abs(r["Variance Hours"]) <= tolerance:
            return "OK"
        return "Over Booked" if r["Variance Hours"] > 0 else "Under Booked"

    comp["Status"] = comp.apply(comp_status, axis=1)
    comp = comp[["Key", "Month", "Resource", "Cleaned Project Names", "Department", "Graph Name", "Allocated hours", "Allocated FTE", "Filled Hours", "Actual FTE", "Variance FTE", "Variance Hours", "Status"]]
    comp = comp.sort_values(["Department", "Resource", "Graph Name"])

    project_var = comp.groupby("Graph Name", as_index=False).agg(**{
        "Allocated Hours": ("Allocated hours", "sum"),
        "Filled Hours": ("Filled Hours", "sum"),
        "Variance Hours": ("Variance Hours", "sum"),
    }).sort_values("Variance Hours")

    dept_project = comp.groupby(["Department", "Graph Name"], as_index=False).agg(**{
        "Allocated Hours": ("Allocated hours", "sum"),
        "Filled Hours": ("Filled Hours", "sum"),
        "Variance Hours": ("Variance Hours", "sum"),
    }).sort_values(["Department", "Graph Name"])

    exceptions = comp[comp["Status"] != "OK"].copy()
    exceptions["Exception Type"] = exceptions["Status"]
    exceptions["Suggested Action"] = exceptions["Status"].map({
        "Allocated but No TP Hours": "Check missed booking or allocation reduction.",
        "TP Hours but No Allocation": "Check project mapping or unallocated work.",
        "Under Booked": "Review project-wise booking against allocation.",
        "Over Booked": "Review excess booking or allocation update.",
    }).fillna("Review data.")

    dashboard = pd.DataFrame([
        {"Metric": "Total Allocation Hours", "Value": round(comp["Allocated hours"].sum(), 2)},
        {"Metric": "Total Filled Hours", "Value": round(comp["Filled Hours"].sum(), 2)},
        {"Metric": "Total Variance Hours", "Value": round(comp["Variance Hours"].sum(), 2)},
        {"Metric": "OK Rows", "Value": int((comp["Status"] == "OK").sum())},
        {"Metric": "Exception Rows", "Value": len(exceptions)},
        {"Metric": "TP Only Rows", "Value": int((comp["Status"] == "TP Hours but No Allocation").sum())},
        {"Metric": "Allocation Only Rows", "Value": int((comp["Status"] == "Allocated but No TP Hours").sum())},
    ])
    return comp, project_var, dept_project, exceptions, dashboard


def _unit_divisor(display_unit, working_days):
    return max(float(working_days or 0) * HOURS_PER_DAY, 1) if str(display_unit).upper() == "FTE" else 1.0


def _unit_label(display_unit):
    return "FTE" if str(display_unit).upper() == "FTE" else "Hours"


def make_viz_comparison_data(comparison_data, display_unit="Hours", working_days=0):
    if comparison_data is None or comparison_data.empty:
        return pd.DataFrame()
    out = comparison_data.copy()
    if _unit_label(display_unit) == "FTE":
        divisor = _unit_divisor(display_unit, working_days)
        for c in ["Allocated hours", "Filled Hours", "Variance Hours"]:
            if c in out.columns:
                out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0) / divisor
    return out


def make_comparison_display_view(comparison_data, display_unit="Hours", working_days=0):
    if comparison_data is None or comparison_data.empty:
        return pd.DataFrame()
    df = comparison_data.copy()
    if _unit_label(display_unit) == "FTE":
        divisor = _unit_divisor(display_unit, working_days)
        df["Allocated (FTE)"] = pd.to_numeric(df.get("Allocated hours", 0), errors="coerce").fillna(0) / divisor
        df["Filled (FTE)"] = pd.to_numeric(df.get("Filled Hours", 0), errors="coerce").fillna(0) / divisor
        df["Variance (FTE)"] = pd.to_numeric(df.get("Variance Hours", 0), errors="coerce").fillna(0) / divisor
        cols = [c for c in ["Month", "Resource", "Department", "Graph Name", "Cleaned Project Names", "Allocated (FTE)", "Filled (FTE)", "Variance (FTE)", "Allocated FTE", "Actual FTE", "Variance FTE", "Status"] if c in df.columns]
    else:
        cols = [c for c in ["Month", "Resource", "Department", "Graph Name", "Cleaned Project Names", "Allocated hours", "Filled Hours", "Variance Hours", "Allocated FTE", "Actual FTE", "Variance FTE", "Status"] if c in df.columns]
    rest = [c for c in df.columns if c not in cols]
    return df[cols + rest]


def _rename_unit_columns_for_display(df, display_unit="Hours"):
    if df is None or df.empty:
        return df
    out = df.copy()
    if _unit_label(display_unit) == "FTE":
        rename_map = {
            "Allocated Hours": "Allocated FTE",
            "Filled Hours": "Filled FTE",
            "Variance Hours": "Variance FTE",
            "Allocated hours": "Allocated FTE",
        }
        out = out.rename(columns={k: v for k, v in rename_map.items() if k in out.columns})
    return out


def _convert_project_pivot_for_unit(pivot_df, display_unit="Hours", working_days=0):
    if pivot_df is None or pivot_df.empty:
        return pd.DataFrame()
    out = pivot_df.copy()
    if _unit_label(display_unit) == "FTE":
        divisor = _unit_divisor(display_unit, working_days)
        for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
            if c in out.columns:
                out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0) / divisor
        out = out.rename(columns={
            "Allocated Hours": "Allocated FTE",
            "Filled Hours": "Filled FTE",
            "Variance Hours": "Variance FTE",
        })
    return out


def _dashboard_for_display(comp_dashboard, display_unit="Hours", working_days=0, comparison_data=None):
    if comp_dashboard is None or comp_dashboard.empty:
        return pd.DataFrame()
    out = comp_dashboard.copy()
    if _unit_label(display_unit) != "FTE":
        return out
    if "Metric" not in out.columns or "Value" not in out.columns:
        return out

    if comparison_data is not None and not comparison_data.empty:
        metric_values = {
            "Total Allocation FTE": round(float(pd.to_numeric(comparison_data.get("Allocated FTE", 0), errors="coerce").fillna(0).sum()), 3),
            "Total Filled FTE": round(float(pd.to_numeric(comparison_data.get("Actual FTE", 0), errors="coerce").fillna(0).sum()), 3),
            "Total Variance FTE": round(float(pd.to_numeric(comparison_data.get("Variance FTE", 0), errors="coerce").fillna(0).sum()), 3),
        }
    else:
        divisor = _unit_divisor(display_unit, working_days)
        metric_values = {}
        for old_metric, new_metric in [("Total Allocation Hours", "Total Allocation FTE"), ("Total Filled Hours", "Total Filled FTE"), ("Total Variance Hours", "Total Variance FTE")]:
            mask = out["Metric"].astype(str).eq(old_metric)
            if mask.any():
                val = pd.to_numeric(out.loc[mask, "Value"].iloc[0], errors="coerce")
                metric_values[new_metric] = round((0 if pd.isna(val) else float(val)) / divisor, 3)

    for old_metric, new_metric in [("Total Allocation Hours", "Total Allocation FTE"), ("Total Filled Hours", "Total Filled FTE"), ("Total Variance Hours", "Total Variance FTE")]:
        mask = out["Metric"].astype(str).eq(old_metric)
        if mask.any():
            out.loc[mask, "Metric"] = new_metric
            out.loc[mask, "Value"] = metric_values.get(new_metric, out.loc[mask, "Value"])
    return out


def _is_management_resource_series(df):
    if df is None or df.empty or "Resource" not in df.columns:
        return pd.Series([False] * (0 if df is None else len(df)))
    return df["Resource"].astype(str).str.lower().str.strip().eq("management")


def _filter_department_scope_with_management(df, selected_department="All"):
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()
    out = df.copy()
    if "Department" in out.columns:
        out["Department"] = out["Department"].astype(str).str.upper().str.strip()
    dept = str(selected_department or "All").upper().strip()
    if dept and dept != "ALL":
        return out[out["Department"].eq(dept)].copy()
    # "All" must include every department present in the processed data,
    # including newly added departments such as MI DE and CF/management.
    return out.copy()


def _format_unit_value(value, display_unit="Hours"):
    try:
        v = float(value)
    except Exception:
        v = 0.0
    return f"{v:,.2f}"

__all__ = ['build_comparison_outputs', '_unit_divisor', '_unit_label', 'make_viz_comparison_data', 'make_comparison_display_view', '_rename_unit_columns_for_display', '_convert_project_pivot_for_unit', '_dashboard_for_display', '_is_management_resource_series', '_filter_department_scope_with_management', '_format_unit_value']
