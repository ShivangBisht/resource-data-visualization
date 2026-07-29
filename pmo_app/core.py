"""General text, numeric, date, and project-name helpers."""
import re
import pandas as pd


def norm(x):
    if pd.isna(x):
        return ""
    return re.sub(r"\s+", " ", str(x).strip().lower())


def clean_member_text(x):
    s = norm(x)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"\d+$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def parse_hours(x):
    if pd.isna(x):
        return 0.0
    s = str(x).strip().lower().replace("h", "").replace(",", "")
    try:
        return float(s) if s else 0.0
    except Exception:
        return 0.0


def find_col(df, candidates):
    lookup = {str(c).strip().lower(): c for c in df.columns}
    for c in candidates:
        if c.lower() in lookup:
            return lookup[c.lower()]
    raise ValueError(f"Missing required column. Tried {candidates}. Available columns: {list(df.columns)}")


def date_label(col):
    dt = pd.to_datetime(col, dayfirst=True, errors="coerce")
    if pd.isna(dt):
        return None
    return dt.strftime("%d/%m/%Y")


def graph_name_from_project(project):
    p = norm(project)
    if not p:
        return "UNMAPPED"
    # Keep actual project identity for graph/project variance grouping.
    # Only remove the MI code prefix; do not convert Functional Decoprint/DMS Controller to Reserved for MPP.
    p = re.sub(r"^mi\d+\s*", "", p).strip()
    return p.upper() if p else str(project).upper()

__all__ = ['norm', 'clean_member_text', 'parse_hours', 'find_col', 'date_label', 'graph_name_from_project']
