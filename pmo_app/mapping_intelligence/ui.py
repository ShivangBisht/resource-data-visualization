"""Streamlit review interface for Phase 30 mapping candidates."""
from __future__ import annotations

from hashlib import sha256
import pandas as pd
import streamlit as st

from .engine import proposal_workbook

REVIEW_COLUMNS = [
    "Mapping Type", "Dataset", "Raw Value", "Suggested Value", "Confidence %",
    "Reason", "Suggestion Source", "Source Evidence", "Allocation Hours", "Team Planner Hours",
    "Leave Hours", "Occurrence Count", "Candidate Reason",
    "Decision", "Approved Value", "Reviewer Note",
]


def review_fingerprint(*payloads: bytes) -> str:
    digest = sha256()
    for payload in payloads:
        digest.update(payload or b"")
    return digest.hexdigest()


def initialize_review(candidates: pd.DataFrame, fingerprint: str) -> pd.DataFrame:
    """Preserve user decisions across reruns and reset only when input files change."""
    if st.session_state.get("mapping_review_fingerprint") != fingerprint:
        st.session_state.mapping_review_fingerprint = fingerprint
        st.session_state.mapping_review = candidates.copy()
    elif "mapping_review" not in st.session_state:
        st.session_state.mapping_review = candidates.copy()
    return st.session_state.mapping_review


def render_mapping_review(candidates: pd.DataFrame, fingerprint: str):
    """Render controlled decisions and return the current review dataframe."""
    review = initialize_review(candidates, fingerprint)
    if review.empty:
        st.success("No new resource or project mappings detected.")
        return review

    pending = int(review["Decision"].astype(str).eq("Pending").sum())
    approved = int(review["Decision"].astype(str).eq("Approved").sum())
    rejected = int(review["Decision"].astype(str).eq("Rejected").sum())
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("New values", len(review))
    m2.metric("Pending", pending)
    m3.metric("Approved", approved)
    m4.metric("Rejected", rejected)

    st.caption(
        "Suggestions are advisory. Nothing is applied until Decision is Approved. "
        "Approved Value may be used to replace the suggestion. The master workbook is never overwritten."
    )
    edited = st.data_editor(
        review[[column for column in REVIEW_COLUMNS if column in review.columns]],
        use_container_width=True,
        hide_index=True,
        num_rows="fixed",
        key="mapping_review_editor",
        disabled=["Mapping Type", "Dataset", "Raw Value", "Suggested Value", "Confidence %", "Reason",
                  "Source Evidence", "Allocation Hours", "Team Planner Hours", "Leave Hours",
                  "Occurrence Count", "Candidate Reason", "Suggestion Source"],
        column_config={
            "Decision": st.column_config.SelectboxColumn(
                "Decision", options=["Pending", "Approved", "Rejected"], required=True
            ),
            "Confidence %": st.column_config.ProgressColumn(
                "Confidence %", min_value=0, max_value=100, format="%.1f%%"
            ),
            "Approved Value": st.column_config.TextColumn(
                "Approved Value", help="Optional. If blank, the Suggested Value is used when approved."
            ),
            "Reviewer Note": st.column_config.TextColumn("Reviewer Note"),
        },
    )
    st.session_state.mapping_review = edited.copy()

    unresolved_approved = edited[
        edited["Decision"].astype(str).eq("Approved")
        & edited["Approved Value"].fillna("").astype(str).str.strip().eq("")
        & edited["Suggested Value"].fillna("").astype(str).str.strip().eq("")
    ]
    if not unresolved_approved.empty:
        st.error("One or more approved rows have neither a suggestion nor an Approved Value.")

    st.download_button(
        "Download mapping proposal",
        data=proposal_workbook(edited),
        file_name="mapping_update_proposal.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
        key="download_mapping_proposal",
    )
    return edited


def review_status(review: pd.DataFrame):
    """Return readiness and a concise user-facing message."""
    if review is None or review.empty:
        return True, "No new mappings require review."
    pending = int(review["Decision"].astype(str).eq("Pending").sum())
    invalid_approved = review[
        review["Decision"].astype(str).eq("Approved")
        & review["Approved Value"].fillna("").astype(str).str.strip().eq("")
        & review["Suggested Value"].fillna("").astype(str).str.strip().eq("")
    ]
    if len(invalid_approved):
        return False, "Approved rows require a Suggested Value or Approved Value."
    if pending:
        return False, f"Review {pending} pending mapping candidate(s) before processing."
    return True, "Mapping review complete."
