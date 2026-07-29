"""Candidate generation and approved in-memory mapping overlays.

This module never changes the uploaded master workbook and never applies fuzzy
suggestions automatically. Only rows explicitly marked Approved are overlaid.
"""
from difflib import SequenceMatcher
from io import BytesIO
import re
import unicodedata
import pandas as pd

from pmo_app.core import norm, clean_member_text

DECISIONS = ("Pending", "Approved", "Rejected")
RESOURCE_SUGGESTION_MIN = 85.0
PROJECT_SUGGESTION_MIN = 82.0
RESOURCE_SENTINELS = {"", "cf", "total", "grand total", "new resource", "resource", "management total"}
PROJECT_SENTINELS = {"", "cf", "total", "grand total", "project", "all projects"}



def _ascii(value):
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")


def _project_text(value):
    """Normalize project labels without changing the value ultimately applied."""
    text = norm(_ascii(value))
    text = re.sub(r"\bmi\s*0*\d+\b", " ", text)
    text = re.sub(r"\b(msbpg|project|program|programme)\b", " ", text)
    text = text.replace("functionalised", "functional").replace("functionalized", "functional")
    text = text.replace("deco print", "decoprint").replace("b pillar", "bpillar")
    text = re.sub(r"\bgen\s*(\d+)\b", r"gen\1", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _resource_text(value):
    return clean_member_text(_ascii(value))

def _tokens(value):
    return set(re.findall(r"[a-z0-9]+", norm(value)))


def _score(raw, candidate, mapping_type="Resource Alias"):
    normalizer = _project_text if "Project" in mapping_type else _resource_text
    a, b = normalizer(raw), normalizer(candidate)
    if not a or not b:
        return 0.0, "no comparable text"
    sequence = SequenceMatcher(None, a, b).ratio()
    ta, tb = sorted(_tokens(a)), sorted(_tokens(b))
    if ta and tb:
        forward = [max(SequenceMatcher(None, x, y).ratio() for y in tb) for x in ta]
        backward = [max(SequenceMatcher(None, y, x).ratio() for x in ta) for y in tb]
        token_similarity = (sum(forward) / len(forward) + sum(backward) / len(backward)) / 2
    else:
        token_similarity = 0.0
    containment = 1.0 if a in b or b in a else 0.0
    score = round((0.60 * sequence + 0.32 * token_similarity + 0.08 * containment) * 100, 1)
    reason = f"normalized text {sequence * 100:.1f}%; token similarity {token_similarity * 100:.1f}%"
    return score, reason

def _best(raw, canonical_values, minimum_score, mapping_type):
    """Return a suggestion only when it clears the mapping-type threshold."""
    ranked = []
    for candidate in sorted({norm(x) for x in canonical_values if norm(x)}):
        score, reason = _score(raw, candidate, mapping_type)
        ranked.append((score, candidate, reason))
    best = max(ranked, default=(0.0, "", "no candidates"), key=lambda x: (x[0], x[1]))
    if best[0] < minimum_score:
        return best[0], "", f"no reliable suggestion; best score {best[0]:.1f}% below {minimum_score:.0f}% threshold"
    return best


def build_candidates(resource_values=(), allocation_projects=(), tp_projects=(),
                     resource_map=None, department_map=None,
                     allocation_project_map=None, tp_project_map=None):
    """Return unmapped values with non-binding suggestions and confidence."""
    resource_map = resource_map or {}
    department_map = department_map or {}
    allocation_project_map = allocation_project_map or {}
    tp_project_map = tp_project_map or {}
    rows = []

    resource_canonicals = set(resource_map.values()) | set(department_map.keys())
    for raw in sorted({clean_member_text(x) for x in resource_values if clean_member_text(x)}):
        if raw in RESOURCE_SENTINELS or raw in resource_map or raw in department_map:
            continue
        score, suggestion, reason = _best(raw, resource_canonicals, RESOURCE_SUGGESTION_MIN, "Resource Alias")
        rows.append({"Mapping Type":"Resource Alias", "Dataset":"Cross-source", "Raw Value":raw,
                     "Suggested Value":suggestion, "Confidence %":score, "Reason":reason,
                     "Decision":"Pending", "Approved Value":"", "Reviewer Note":""})

    alloc_canonicals = set(allocation_project_map.values()) | {v.get("clean", "") for v in tp_project_map.values()}
    for raw in sorted({norm(x) for x in allocation_projects if norm(x)}):
        if raw in PROJECT_SENTINELS or raw in allocation_project_map:
            continue
        score, suggestion, reason = _best(raw, alloc_canonicals, PROJECT_SUGGESTION_MIN, "Allocation Project")
        rows.append({"Mapping Type":"Allocation Project", "Dataset":"Allocation", "Raw Value":raw,
                     "Suggested Value":suggestion, "Confidence %":score, "Reason":reason,
                     "Decision":"Pending", "Approved Value":"", "Reviewer Note":""})

    tp_canonicals = {v.get("clean", "") for v in tp_project_map.values()} | set(allocation_project_map.values())
    for raw in sorted({norm(x) for x in tp_projects if norm(x)}):
        if raw in PROJECT_SENTINELS or raw in tp_project_map:
            continue
        score, suggestion, reason = _best(raw, tp_canonicals, PROJECT_SUGGESTION_MIN, "Team Planner Project")
        rows.append({"Mapping Type":"Team Planner Project", "Dataset":"Team Planner", "Raw Value":raw,
                     "Suggested Value":suggestion, "Confidence %":score, "Reason":reason,
                     "Decision":"Pending", "Approved Value":"", "Reviewer Note":""})

    for row in rows:
        row["Suggestion Source"] = "Current uploaded master mapping" if row.get("Suggested Value") else "No reliable value in current uploaded master"
    cols = ["Mapping Type","Dataset","Raw Value","Suggested Value","Confidence %","Reason","Suggestion Source","Decision","Approved Value","Reviewer Note"]
    return pd.DataFrame(rows, columns=cols).sort_values(["Mapping Type","Confidence %","Raw Value"], ascending=[True,False,True], ignore_index=True) if rows else pd.DataFrame(columns=cols)



def validate_suggestion_provenance(review, resource_map, allocation_project_map, tp_project_map):
    """Prove every nonblank suggestion exists in the current uploaded master maps."""
    allowed_resources = {norm(v) for v in resource_map.values() if norm(v)}
    allowed_projects = {norm(v) for v in allocation_project_map.values() if norm(v)} | {
        norm(v.get("clean")) for v in tp_project_map.values() if norm(v.get("clean"))
    }
    violations = []
    for _, row in review.iterrows() if isinstance(review, pd.DataFrame) else []:
        suggestion = norm(row.get("Suggested Value"))
        if not suggestion:
            continue
        allowed = allowed_resources if row.get("Mapping Type") == "Resource Alias" else allowed_projects
        if suggestion not in allowed:
            violations.append({"Mapping Type": row.get("Mapping Type"), "Raw Value": row.get("Raw Value"), "Suggested Value": suggestion})
    if violations:
        raise ValueError(f"Suggestion provenance failed: {violations}")
    return True

def _approved_value(row):
    manual = norm(row.get("Approved Value"))
    return manual or norm(row.get("Suggested Value"))


def apply_approved_overlays(review, resource_map, department_map, allocation_project_map, tp_project_map):
    """Copy maps and apply only explicit Approved decisions in memory."""
    res, dept = dict(resource_map), dict(department_map)
    alloc, tp = dict(allocation_project_map), {k:dict(v) for k,v in tp_project_map.items()}
    audit = []
    if review is None or review.empty:
        return res, dept, alloc, tp, pd.DataFrame()
    canonical_bu = {norm(v.get("clean")): str(v.get("bu", "")).strip() for v in tp.values() if norm(v.get("clean"))}
    for _, row in review.iterrows():
        if str(row.get("Decision", "")).strip() != "Approved":
            continue
        raw, value, kind = norm(row.get("Raw Value")), _approved_value(row), str(row.get("Mapping Type", ""))
        if not raw or not value:
            continue
        if kind == "Resource Alias":
            if value not in dept:
                raise ValueError(f"Approved resource '{value}' has no department mapping.")
            res[clean_member_text(raw)] = value
        elif kind == "Allocation Project":
            alloc[raw] = value
        elif kind == "Team Planner Project":
            tp[raw] = {"project":raw, "clean":value, "bu":canonical_bu.get(value, "")}
        else:
            raise ValueError(f"Unsupported mapping type: {kind}")
        audit.append({"Mapping Type":kind,"Raw Value":raw,"Applied Value":value,
                      "Confidence %":row.get("Confidence %"),"Reviewer Note":row.get("Reviewer Note", "")})
    return res, dept, alloc, tp, pd.DataFrame(audit)


def proposal_workbook(review):
    """Export decisions as a separate proposal; never mutates the master mapping."""
    output = BytesIO()
    frame = review.copy() if isinstance(review, pd.DataFrame) else pd.DataFrame()
    approved = frame[frame.get("Decision", pd.Series(index=frame.index, dtype=str)).astype(str).eq("Approved")].copy() if not frame.empty else frame
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="All_Decisions")
        approved.to_excel(writer, index=False, sheet_name="Approved_Proposal")
    output.seek(0)
    return output
