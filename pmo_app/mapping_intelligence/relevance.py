"""Selected-period relevance extraction for mapping review."""
from datetime import datetime
import pandas as pd

from pmo_app.core import clean_member_text, date_label, find_col, norm, parse_hours


def _add(store, kind, raw, dataset, hours=0.0, occurrences=1):
    raw = clean_member_text(raw) if kind == "Resource Alias" else norm(raw)
    if not raw:
        return
    key = (kind, raw)
    item = store.setdefault(key, {
        "Mapping Type": kind, "Raw Value": raw, "Sources": set(),
        "Allocation Hours": 0.0, "Team Planner Hours": 0.0,
        "Leave Hours": 0.0, "Occurrence Count": 0,
    })
    item["Sources"].add(dataset)
    item[f"{dataset} Hours"] += float(hours)
    item["Occurrence Count"] += int(occurrences)


def extract_relevant_values(raw_alloc, raw_tp, raw_leave, month, reporting_year,
                            working_days, holidays=(), recalc_tp=True):
    """Return only active values that can affect selected-period outputs."""
    evidence = {}
    target_month = datetime.strptime(month, "%b").month
    target_year = int(reporting_year)

    # Allocation: selected month FTE must be non-zero, mirroring clean_allocation.
    if isinstance(raw_alloc, pd.DataFrame) and month in raw_alloc.columns:
        resource_col = find_col(raw_alloc, ["Resource", "Member", "Employee Name"])
        project_col = find_col(raw_alloc, ["Project Name", "Project", "Old Project Name"])
        for _, row in raw_alloc.iterrows():
            fte = pd.to_numeric(row.get(month), errors="coerce")
            resource = clean_member_text(row.get(resource_col))
            project = norm(row.get(project_col))
            if pd.isna(fte) or abs(float(fte)) < 1e-12 or resource == "cf":
                continue
            hours = float(fte) * int(working_days) * 8
            _add(evidence, "Resource Alias", resource, "Allocation", hours)
            _add(evidence, "Allocation Project", project, "Allocation", hours)

    # Team Planner: selected period working-date hours must be non-zero when recalculating.
    if isinstance(raw_tp, pd.DataFrame) and not raw_tp.empty:
        kept = []
        holiday_set = set(holidays or ())
        for col in raw_tp.columns:
            label = date_label(col)
            if not label:
                continue
            dt = datetime.strptime(label, "%d/%m/%Y")
            if dt.month == target_month and dt.year == target_year and dt.weekday() < 5 and label not in holiday_set:
                kept.append(col)
        for _, row in raw_tp.iterrows():
            resource = clean_member_text(row.get("Member"))
            project = norm(row.get("Project"))
            original = parse_hours(row.get("Time spent"))
            hours = sum(parse_hours(row.get(col)) for col in kept) if recalc_tp else original
            if not resource or not project or project == "no project" or abs(hours) < 1e-12:
                continue
            _add(evidence, "Resource Alias", resource, "Team Planner", hours)
            _add(evidence, "Team Planner Project", project, "Team Planner", hours)

    # Leave: only selected-period rows, each full leave row contributes 8 hours.
    if isinstance(raw_leave, pd.DataFrame) and not raw_leave.empty:
        date_col = find_col(raw_leave, ["ENTRY DATE", "Entry Date", "Leave Date", "Date"])
        name_col = find_col(raw_leave, ["EMPLOYEE NAME", "Employee Name", "Name", "Resource"])
        status_col = find_col(raw_leave, ["STATUS", "Status", "Approval Status"])
        dates = pd.to_datetime(raw_leave[date_col], errors="coerce", dayfirst=True)
        for idx, row in raw_leave.iterrows():
            dt = dates.loc[idx]
            if pd.isna(dt) or dt.month != target_month or dt.year != target_year:
                continue
            status = str(row.get(status_col, "")).strip().upper()
            if status in {"OD", "ON DUTY"} or "HALF" in status or "0.5" in status:
                continue
            _add(evidence, "Resource Alias", row.get(name_col), "Leave", 8)

    rows = []
    for item in evidence.values():
        row = dict(item)
        row["Source Evidence"] = ", ".join(sorted(row.pop("Sources")))
        row["Candidate Reason"] = "Active selected-period value with non-zero contribution"
        for col in ["Allocation Hours", "Team Planner Hours", "Leave Hours"]:
            row[col] = round(float(row[col]), 2)
        rows.append(row)
    columns = ["Mapping Type", "Raw Value", "Source Evidence", "Allocation Hours",
               "Team Planner Hours", "Leave Hours", "Occurrence Count", "Candidate Reason"]
    return pd.DataFrame(rows, columns=columns)


def enrich_candidates(candidates, evidence):
    """Attach selected-period evidence and drop candidates without relevant activity."""
    if candidates is None or candidates.empty or evidence is None or evidence.empty:
        return candidates.iloc[0:0].copy() if isinstance(candidates, pd.DataFrame) else pd.DataFrame()
    merged = candidates.merge(evidence, on=["Mapping Type", "Raw Value"], how="inner")
    return merged
