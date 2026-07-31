"""Streamlit entry point for Resource Data Visualization."""
import re
from datetime import datetime
from io import BytesIO

import pandas as pd
import streamlit as st

from pmo_app.config import APP_TITLE, APP_VERSION, MONTHS, DEFAULT_WD, HOURS_PER_DAY, REMOVE_REASON_OPTIONS
from pmo_app.core import norm
from pmo_app.excel_io import safe_excel_file, safe_read_excel
from pmo_app.mappings import load_maps
from pmo_app.cleaners import clean_allocation, clean_leave, clean_tp
from pmo_app.issues import (create_initial_issues, recalc_issue_table, split_open_resolved, build_manual_project_adjustments, finalize_team_planner, final_leave_summary_from_issues, build_zero_hours_review, split_zero_hours, add_kept_zero_hours_to_issue_table, filter_comparison_inputs_by_zero_hours, _issue_filled_projects_for_resource, _issue_label, _apply_guided_issue_update, _actual_leave_days_from_source, _ensure_undo_columns, apply_issue_undo_changes, build_removed_from_comparison_audit, filter_comparison_inputs_by_removed_issue)
from pmo_app.comparison import (build_comparison_outputs, _unit_label, make_viz_comparison_data, make_comparison_display_view, _convert_project_pivot_for_unit, _dashboard_for_display, _filter_department_scope_with_management, _rename_unit_columns_for_display, _format_unit_value)
from pmo_app.visuals import (prepare_project_graph_data, render_project_variance_plotly, render_allocation_actual_project_bifurcation_plotly, prepare_project_drilldown_table, prepare_resource_drilldown_table, get_resource_leave_summary, render_dd_allocation_actual_chart, _dd_display_name)
from pmo_app.reporting import create_excel_output
from pmo_app.schema import detect_workbook_schema, load_recognized_dataframe, recognition_table, validate_mapping_coverage
from pmo_app.mapping_intelligence import (build_candidates, apply_approved_overlays, render_mapping_review, review_fingerprint, review_status, extract_relevant_values, enrich_candidates, validate_suggestion_provenance, build_updated_mapping_copy)

st.set_page_config(page_title=APP_TITLE, page_icon="📊", layout="wide", initial_sidebar_state="collapsed")

@st.cache_data(show_spinner=False, max_entries=16)
def _cached_schema_detection(file_bytes, dataset, reporting_month, mapping_bytes):
    """Cache workbook recognition across Streamlit reruns and UI interactions."""
    return detect_workbook_schema(
        BytesIO(file_bytes),
        dataset,
        month=reporting_month,
        mapping_file=BytesIO(mapping_bytes),
    )

# =========================================================
# Streamlit UI
# =========================================================
@st.cache_data(show_spinner=False, max_entries=8)
def _cached_load_maps(mapping_bytes):
    """Cache validated mapping dictionaries for unchanged mapping workbooks."""
    return load_maps(BytesIO(mapping_bytes))

from pmo_app.ui.presentation import apply_bright_presentation

_ui = apply_bright_presentation()

header_left, header_right = st.columns([8, 1])
with header_left:
    st.title("Resource Data Visualization")
    st.caption("Prepare, review and visualize monthly resource data.")
with header_right:
    st.caption(f"v{APP_VERSION}")

tab_upload, tab_workbench = st.tabs(["Data Setup", "Analysis Workspace"])

with tab_upload:
    top_a, top_b, top_c = st.columns([3, 1, 1])
    with top_a:
        st.subheader("Source files")
        st.caption("Upload the four monthly workbooks, choose the month and start processing.")
    with top_b:
        month = st.selectbox("Reporting month", MONTHS, index=1)
    with top_c:
        reporting_year = st.number_input("Reporting year", min_value=2020, max_value=2100, value=datetime.now().year, step=1)

    if "holiday_dates" not in st.session_state:
        st.session_state.holiday_dates = []

    settings_col, status_col = st.columns([1, 3])
    with settings_col:
        with st.popover("⚙ Settings", use_container_width=True):
            working_days = st.number_input("Working days", min_value=0, max_value=31, value=DEFAULT_WD[month], step=1)
            leave_hours_day = HOURS_PER_DAY
            st.caption(f"Standard hours per day: {HOURS_PER_DAY}")
            recalc_tp = st.checkbox("Remove weekends and holidays from actual hours", value=True)
            tolerance = st.number_input("Variance tolerance (hours)", min_value=0.0, max_value=8.0, value=0.01, step=0.25)
            st.divider()
            st.markdown("**Holiday calendar**")
            picked = st.date_input("Holiday date", value=None, format="DD/MM/YYYY")
            hs1, hs2 = st.columns(2)
            with hs1:
                add_h = st.button("Add", use_container_width=True)
            with hs2:
                clear_h = st.button("Clear", use_container_width=True)
            if add_h and picked:
                label = picked.strftime("%d/%m/%Y")
                if label not in st.session_state.holiday_dates:
                    st.session_state.holiday_dates.append(label)
            if clear_h:
                st.session_state.holiday_dates = []
            st.session_state.holiday_dates = sorted(st.session_state.holiday_dates, key=lambda x: datetime.strptime(x, "%d/%m/%Y"))
            if st.session_state.holiday_dates:
                st.caption("Selected: " + ", ".join(st.session_state.holiday_dates))
            else:
                st.caption("No holidays selected")
    with status_col:
        st.caption("Advanced processing rules and holidays are available under Settings.")

    col1, col2 = st.columns(2)
    with col1:
        alloc_file = st.file_uploader("Resource allocation", type=["xlsx", "xls"], key="alloc")
        leave_file = st.file_uploader("Leave data", type=["xlsx", "xls"], key="leave")
    with col2:
        tp_file = st.file_uploader("Team planner", type=["xlsx", "xls"], key="tp")
        map_file = st.file_uploader("Master mapping", type=["xlsx", "xls"], key="map")

    ready = alloc_file and tp_file and leave_file and map_file
    recognition_results = []
    recognition_error = None
    mapping_review = pd.DataFrame()
    mapping_review_ready = False
    preflight = {}

    if ready:
        try:
            recognition_results = [
                _cached_schema_detection(alloc_file.getvalue(), "Allocation", month, map_file.getvalue()),
                _cached_schema_detection(tp_file.getvalue(), "Team Planner", month, map_file.getvalue()),
                _cached_schema_detection(leave_file.getvalue(), "Leave", month, map_file.getvalue()),
            ]
            invalid = [r for r in recognition_results if not r.valid]
            if invalid:
                recognition_error = " | ".join(f"{r.dataset}: {', '.join(r.missing_required)}" for r in invalid)
                st.error("Some input fields could not be identified. Open Input details below.")
            else:
                res_map_base, dept_map_base, alloc_prj_map_base, tp_prj_map_base, processing_rules_base, map_used, res_df, dept_df, alloc_prj_df, tp_prj_df, processing_rules_df = _cached_load_maps(map_file.getvalue())
                recognition_by_dataset = {r.dataset: r for r in recognition_results}
                raw_alloc_pre = load_recognized_dataframe(alloc_file, recognition_by_dataset["Allocation"])
                raw_tp_pre = load_recognized_dataframe(tp_file, recognition_by_dataset["Team Planner"])
                raw_leave_pre = load_recognized_dataframe(leave_file, recognition_by_dataset["Leave"])

                evidence = extract_relevant_values(
                    raw_alloc_pre, raw_tp_pre, raw_leave_pre, month, int(reporting_year),
                    int(working_days), set(st.session_state.holiday_dates), recalc_tp,
                )
                resource_values = evidence.loc[evidence["Mapping Type"].eq("Resource Alias"), "Raw Value"].tolist()
                allocation_projects = evidence.loc[evidence["Mapping Type"].eq("Allocation Project"), "Raw Value"].tolist()
                tp_projects = evidence.loc[evidence["Mapping Type"].eq("Team Planner Project"), "Raw Value"].tolist()
                candidates = enrich_candidates(build_candidates(
                    resource_values, allocation_projects, tp_projects,
                    res_map_base, dept_map_base, alloc_prj_map_base, tp_prj_map_base,
                ), evidence)
                validate_suggestion_provenance(candidates, res_map_base, alloc_prj_map_base, tp_prj_map_base)
                fingerprint = review_fingerprint(
                    alloc_file.getvalue(), tp_file.getvalue(), leave_file.getvalue(), map_file.getvalue(),
                    f"{month}|{int(reporting_year)}".encode("utf-8"),
                )
                with st.expander("Mapping review", expanded=not candidates.empty):
                    mapping_review = render_mapping_review(candidates, fingerprint)
                mapping_review_ready, mapping_message = review_status(mapping_review)
                if mapping_review_ready:
                    st.success("Files and mapping review ready")
                    approved_count = int(mapping_review["Decision"].astype(str).eq("Approved").sum()) if not mapping_review.empty else 0
                    if approved_count:
                        updated_mapping, mapping_copy_audit = build_updated_mapping_copy(map_file.getvalue(), mapping_review)
                        st.download_button(
                            "Download updated master mapping copy",
                            data=updated_mapping,
                            file_name=f"mapping_master_updated_{month.lower()}_{int(reporting_year)}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True,
                            key="download_updated_mapping_copy",
                        )
                    else:
                        mapping_copy_audit = pd.DataFrame()
                else:
                    mapping_copy_audit = pd.DataFrame()
                    st.warning(mapping_message)
                preflight = {
                    "res_map": res_map_base, "dept_map": dept_map_base,
                    "alloc_prj_map": alloc_prj_map_base, "tp_prj_map": tp_prj_map_base,
                    "processing_rules": processing_rules_base,
                    "map_used": map_used, "processing_rules_df": preflight.get("processing_rules_df", pd.DataFrame()), "res_df": res_df, "dept_df": dept_df,
                    "alloc_prj_df": alloc_prj_df, "tp_prj_df": tp_prj_df, "processing_rules_df": processing_rules_df,
                    "raw_alloc": raw_alloc_pre, "raw_tp": raw_tp_pre, "raw_leave": raw_leave_pre,
                    "mapping_copy_audit": mapping_copy_audit,
                }
            with st.expander("Input details", expanded=bool(invalid)):
                st.dataframe(recognition_table(recognition_results), use_container_width=True, hide_index=True)
                if invalid:
                    st.error(recognition_error)
        except (ValueError, KeyError, TypeError) as e:
            recognition_error = str(e)
            st.error("The uploaded workbooks could not be validated. Open Input details below.")
            with st.expander("Input details", expanded=True):
                st.code(recognition_error)
    else:
        uploaded_count = sum(bool(x) for x in [alloc_file, tp_file, leave_file, map_file])
        st.caption(f"{uploaded_count} of 4 files uploaded")

    proceed = st.button(
        "Process data", type="primary",
        disabled=not ready or bool(recognition_error) or not mapping_review_ready,
        use_container_width=True,
    )

    if proceed:
        try:
            res_map, dept_map, alloc_prj_map, tp_prj_map, mapping_overlay_audit = apply_approved_overlays(
                mapping_review, preflight["res_map"], preflight["dept_map"],
                preflight["alloc_prj_map"], preflight["tp_prj_map"],
            )
            map_used, res_df, dept_df = preflight["map_used"], preflight["res_df"], preflight["dept_df"]
            alloc_prj_df, tp_prj_df = preflight["alloc_prj_df"], preflight["tp_prj_df"]
            raw_alloc, raw_tp, raw_leave = preflight["raw_alloc"], preflight["raw_tp"], preflight["raw_leave"]

            alloc_clean, alloc_detail, alloc_issues, alloc_excl, alloc_summary = clean_allocation(raw_alloc, month, int(working_days), res_map, dept_map, alloc_prj_map)
            leave_clean, leave_summary, mgmt_leave, leave_pivot, leave_issues, leave_excl, leave_validation = clean_leave(raw_leave, month, int(reporting_year), res_map, dept_map, HOURS_PER_DAY)
            processing_rules = preflight.get("processing_rules", {})
            tp_clean, tp_detail, tp_issues, tp_excl, tp_summary, tp_validation, mgmt_adjustment, removed_dates = clean_tp(raw_tp, month, int(reporting_year), alloc_clean, leave_summary, res_map, dept_map, tp_prj_map, set(st.session_state.holiday_dates), recalc_tp, processing_rules=processing_rules)

            safety_validation, critical_failures = validate_mapping_coverage(alloc_clean, alloc_detail, tp_clean, int(working_days))
            if critical_failures:
                st.error("Critical validation failed. Cleaning was stopped to prevent an incorrect comparison report.")
                st.dataframe(safety_validation, use_container_width=True, hide_index=True)
                for failure in critical_failures:
                    st.error(failure)
                st.stop()

            project_options = sorted(set(alloc_clean["Cleaned Project Names"].dropna().astype(str).str.lower().tolist()) | set([v["clean"] for v in tp_prj_map.values()]))
            project_options = [p for p in project_options if p and p != "unmapped project"]
            if "manual verification adjustment" not in project_options:
                project_options.append("manual verification adjustment")
            issue_df = create_initial_issues(tp_clean, leave_summary, month, int(working_days), float(tolerance), project_options)
            zero_hours_df = build_zero_hours_review(raw_tp, month, res_map, dept_map, alloc_clean, leave_summary, int(working_days), processing_rules=processing_rules)

            st.session_state.processed = {
                "res_df": res_df, "dept_df": dept_df, "alloc_prj_df": alloc_prj_df, "tp_prj_df": tp_prj_df,
                "map_used": map_used, "processing_rules_df": preflight.get("processing_rules_df", pd.DataFrame()),
                "alloc_clean": alloc_clean, "alloc_detail": alloc_detail, "alloc_issues": alloc_issues, "alloc_excl": alloc_excl, "alloc_summary": alloc_summary,
                "leave_clean": leave_clean, "leave_summary": leave_summary, "mgmt_leave": mgmt_leave, "leave_pivot": leave_pivot, "leave_issues": leave_issues, "leave_excl": leave_excl, "leave_validation": leave_validation,
                "tp_clean": tp_clean, "tp_detail": tp_detail, "tp_issues": tp_issues, "tp_excl": tp_excl, "tp_summary": tp_summary, "tp_validation": tp_validation, "mgmt_adjustment": mgmt_adjustment, "removed_dates": removed_dates,
                "project_options": project_options,
                "zero_hours_df": zero_hours_df,
                "schema_recognition": recognition_table(recognition_results),
                "safety_validation": safety_validation,
                "mapping_review": mapping_review.copy(),
                "mapping_overlay_audit": mapping_overlay_audit.copy(),
                "mapping_copy_audit": preflight.get("mapping_copy_audit", pd.DataFrame()).copy(),
            }
            st.session_state.issue_df_base = issue_df.copy()
            st.session_state.issue_df = issue_df
            st.session_state.zero_hours_df = zero_hours_df
            st.session_state.zero_hours_confirmed = False
            st.session_state.final_submitted = False
            st.success("Data preparation complete. Continue in Analysis Workspace.")
        except Exception as e:
            st.error(str(e))



with tab_workbench:
    st.subheader("Analysis workspace")
    st.caption("Review exceptions, finalize the comparison and explore the results.")
    if "processed" in st.session_state:
        data = st.session_state.processed


        with st.expander("Input recognition and safety validation", expanded=False):
            st.markdown("##### File recognition")
            st.dataframe(data.get("schema_recognition", pd.DataFrame()), use_container_width=True, hide_index=True)
            st.markdown("##### Mapping coverage and safety checks")
            st.dataframe(data.get("safety_validation", pd.DataFrame()), use_container_width=True, hide_index=True)

        st.subheader("Zero Hours Team Planner Review")
        st.caption("Confirm this section first. Kept zero-hour allocated resources will move into Hours Adjustment. Removed zero-hour resources will be excluded from comparison. Special-rule generated rows are handled automatically and do not appear in this review.")
        zero_current = st.session_state.get("zero_hours_df", data.get("zero_hours_df", pd.DataFrame())).copy()
        zero_confirmed = st.session_state.get("zero_hours_confirmed", False)
        zero_kept, zero_removed = split_zero_hours(zero_current)
        zh1, zh2, zh3, zh4 = st.columns(4)
        zh1.metric("Zero-hour members", len(zero_current))
        zh2.metric("Removed", len(zero_removed))
        zh3.metric("Kept for hours adjustment", len(zero_kept))
        zh4.metric("Allocated zero TP", int((zero_current.get("System Category", pd.Series(dtype=str)).astype(str) == "Allocated but zero TP hours").sum()) if not zero_current.empty else 0)

        if zero_confirmed:
            st.success("Zero-hours review confirmed. Kept rows have been added to Hours Adjustment; removed rows are excluded from comparison.")
            with st.expander("View confirmed zero-hours decisions", expanded=False):
                st.dataframe(zero_current, use_container_width=True)
            if st.button("Reopen zero-hours review"):
                st.session_state.zero_hours_confirmed = False
                st.session_state.issue_df = st.session_state.get("issue_df_base", st.session_state.issue_df).copy()
                st.rerun()
        else:
            if not zero_current.empty:
                zero_disabled = [c for c in zero_current.columns if c not in ["Action", "Why / Reason", "Remarks"]]
                edited_zero = st.data_editor(
                    zero_current,
                    use_container_width=True,
                    num_rows="fixed",
                    disabled=zero_disabled,
                    column_config={
                        "Action": st.column_config.SelectboxColumn("Action", options=["Keep for comparison", "Remove from comparison"]),
                        "Why / Reason": st.column_config.SelectboxColumn("Why / Reason", options=["Management member", "No resource allocation", "Left organisation", "Not using Team Planner", "Not applicable for this month", "Valid zero hours", "Needs follow-up", "Mapping issue", "Other"]),
                        "Remarks": st.column_config.TextColumn("Remarks"),
                    },
                    key="zero_hours_editor"
                )
                if st.button("Confirm zero-hours decisions and continue to Hours Adjustment", type="primary"):
                    st.session_state.zero_hours_df = edited_zero
                    st.session_state.issue_df = add_kept_zero_hours_to_issue_table(st.session_state.get("issue_df_base", st.session_state.issue_df).copy(), edited_zero, month, int(working_days), float(tolerance))
                    st.session_state.zero_hours_confirmed = True
                    st.rerun()
            else:
                st.info("No member-level zero-hour rows were found in raw Team Planner.")
                if st.button("Confirm zero-hours decisions and continue to Hours Adjustment", type="primary"):
                    st.session_state.zero_hours_confirmed = True
                    st.rerun()
            st.info("Hours Adjustment is locked until zero-hours review is confirmed.")
            st.stop()

        issue_current = recalc_issue_table(st.session_state.issue_df, float(tolerance))
        open_df, resolved_df = split_open_resolved(issue_current)

        st.subheader("Cleaning summary")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Allocation hours", round(data["alloc_clean"]["Hours"].sum(), 2) if not data["alloc_clean"].empty else 0)
        m2.metric("Clean TP hours", round(data["tp_clean"]["Time spent"].sum(), 2) if not data["tp_clean"].empty else 0)
        m3.metric("Open issues", len(open_df))
        m4.metric("Resolved / Accepted", len(resolved_df))

        st.subheader("Open Issues - editable")
        st.info("Use the guided adjustment panel first. Leave Hours are calculated automatically from Leave Days × 8. Project choices are restricted to projects where the selected resource has already filled Team Planner hours. The editable grid remains below for bulk review.")
        editable_cols = ["Undo Changes", "Leave_Days", "Accept Without Adjustment", "Remove From Comparison", "Remove Reason", "Adj Project 1", "Adj Hours 1", "Adj Project 2", "Adj Hours 2", "Adj Project 3", "Adj Hours 3", "Remarks"]
        open_df = _ensure_undo_columns(open_df)
        resolved_df = _ensure_undo_columns(resolved_df)


        if not open_df.empty:
            with st.expander("Guided Open Issue Adjustment - recommended", expanded=True):
                st.caption("Select one open issue. Enter Leave Days in 0.5 increments. Adjustment projects below are only projects where the selected resource has already filled hours.")
                guided_options = list(range(len(open_df)))
                guided_issue_idx = st.selectbox("Select open issue", guided_options, format_func=lambda i: _issue_label(open_df.iloc[i]), key="guided_issue_selector")
                guided_row = open_df.iloc[guided_issue_idx]
                guided_resource = str(guided_row.get("Resource", "")).lower().strip()
                guided_department = str(guided_row.get("Department", "")).strip()
                source_leave_days = _actual_leave_days_from_source(data, guided_resource, guided_department, month)
                required_hours = pd.to_numeric(guided_row.get("Required Hours", 0), errors="coerce")
                actual_hours = pd.to_numeric(guided_row.get("Actual Filled Hours", 0), errors="coerce")
                # Default should be actual leave from cleaned leave data for selected resource.
                # This prevents the panel from carrying over another resource's edited value.
                current_leave_days = pd.to_numeric(source_leave_days, errors="coerce")
                required_hours = 0 if pd.isna(required_hours) else float(required_hours)
                actual_hours = 0 if pd.isna(actual_hours) else float(actual_hours)
                current_leave_days = 0 if pd.isna(current_leave_days) else float(current_leave_days)
                g1, g2, g3, g4 = st.columns(4)
                g1.metric("Resource", guided_resource.title())
                g2.metric("Department", guided_department)
                g3.metric("Required Hours", f"{required_hours:.1f}")
                g4.metric("Actual Filled", f"{actual_hours:.1f}")
                l1, l2, l3, l4 = st.columns(4)
                with l1:
                    guided_leave_days = st.number_input(
                        "Leave Days",
                        min_value=0.0,
                        step=0.5,
                        value=float(current_leave_days),
                        key=f"guided_leave_days_{guided_resource}_{guided_department}_{guided_issue_idx}",
                        help="Default comes from this selected resource's actual leave. You can increase or decrease it before applying."
                    )
                guided_leave_hours = float(guided_leave_days) * HOURS_PER_DAY
                guided_expected = max(required_hours - guided_leave_hours, 0)
                guided_difference = actual_hours - guided_expected
                guided_required_adjustment = -guided_difference
                l2.metric("Auto Leave Hours", f"{guided_leave_hours:.1f}")
                l3.metric("Expected / Applicable", f"{guided_expected:.1f}")
                l4.metric("Required Adjustment", f"{guided_required_adjustment:.1f}")
                st.caption(f"Actual leave from source for selected resource: {source_leave_days:.1f} day(s). Current editable leave in this panel: {guided_leave_days:.1f} day(s).")
                filled_projects_df = _issue_filled_projects_for_resource(data.get("tp_clean", pd.DataFrame()), guided_resource, month)
                project_label_map = {"": ""}
                if filled_projects_df.empty:
                    st.warning("No filled-hour projects found for this resource. Project adjustment dropdowns are empty by design.")
                else:
                    st.markdown("##### Projects already filled by this resource")
                    filled_project_view = filled_projects_df.copy()
                    filled_project_view["Filled Hours"] = filled_project_view["Filled Hours"].round(2)
                    st.dataframe(filled_project_view, use_container_width=True)
                    for _, pr in filled_projects_df.iterrows():
                        label = f"{pr['Project']} | filled {float(pr['Filled Hours']):.1f} hrs"
                        project_label_map[label] = pr["Project"]
                project_labels = list(project_label_map.keys())
                adj_cols = st.columns(3)
                adjustment_inputs = {}
                existing_projects = [str(guided_row.get(f"Adj Project {n}", "")).strip() for n in [1, 2, 3]]
                existing_hours = []
                for n in [1, 2, 3]:
                    _h = pd.to_numeric(guided_row.get(f"Adj Hours {n}", 0), errors="coerce")
                    existing_hours.append(0.0 if pd.isna(_h) else float(_h))
                for n, col in zip([1, 2, 3], adj_cols):
                    with col:
                        default_label = ""
                        for label, project in project_label_map.items():
                            if project == existing_projects[n-1]:
                                default_label = label
                                break
                        selected_label = st.selectbox(f"Project {n}", project_labels, index=project_labels.index(default_label) if default_label in project_labels else 0, key=f"guided_adjustment_project_{n}")
                        selected_hours = st.number_input(f"Hours {n}", step=0.5, value=0.0, key=f"guided_adjustment_hours_{n}_{guided_resource}_{guided_department}_{guided_issue_idx}")
                        adjustment_inputs[n] = (project_label_map.get(selected_label, ""), selected_hours)
                adjustment_total = sum(float(v[1] or 0) for v in adjustment_inputs.values())
                remaining_after = guided_difference + adjustment_total
                r1, r2, r3 = st.columns(3)
                r1.metric("Adjustment Total", f"{adjustment_total:.1f}")
                r2.metric("Remaining After Adjustment", f"{remaining_after:.1f}")
                r3.metric("Status Preview", "Resolved" if abs(remaining_after) <= float(tolerance) else "Open")
                guided_accept = st.checkbox("Accept this issue without project adjustment", value=bool(guided_row.get("Accept Without Adjustment", False)), key="guided_accept")
                guided_remove = st.checkbox(
                    "Remove this Resource + Department from final comparison",
                    value=bool(guided_row.get("Remove From Comparison", False)),
                    key=f"guided_remove_from_comparison_{guided_resource}_{guided_department}_{guided_issue_idx}",
                    help="Use this for leave-data-only / non-project resources. The row will be excluded from final comparison and retained in an audit sheet."
                )
                if guided_remove:
                    st.warning("This Resource + Department will be excluded from final comparison. It will remain visible in Removed_From_Comparison audit output.")
                guided_reason_default = str(guided_row.get("Remove Reason", ""))
                guided_reason_index = REMOVE_REASON_OPTIONS.index(guided_reason_default) if guided_reason_default in REMOVE_REASON_OPTIONS else 0
                guided_remove_reason = st.selectbox(
                    "Remove reason",
                    REMOVE_REASON_OPTIONS,
                    index=guided_reason_index,
                    key=f"guided_remove_reason_{guided_resource}_{guided_department}_{guided_issue_idx}",
                    disabled=not guided_remove,
                )
                guided_remarks = st.text_input("Remarks", value=str(guided_row.get("Remarks", "")), key="guided_remarks")
                if st.button("Apply guided adjustment / removal", type="primary", key="apply_guided_adjustment"):
                    invalid_entries = [n for n, (p, h) in adjustment_inputs.items() if abs(float(h or 0)) > 1e-9 and not str(p).strip()]
                    if guided_remove and not str(guided_remove_reason).strip():
                        st.error("Please select a remove reason before removing this resource from comparison.")
                    elif invalid_entries and not guided_accept and not guided_remove:
                        st.error("Please select a project for every non-zero adjustment hour entry.")
                    elif filled_projects_df.empty and abs(adjustment_total) > 1e-9 and not guided_accept and not guided_remove:
                        st.error("No filled-hour projects are available for this resource, so project adjustment cannot be applied.")
                    else:
                        st.session_state.issue_df = _apply_guided_issue_update(
                            st.session_state.issue_df,
                            guided_resource,
                            guided_department,
                            guided_leave_days,
                            guided_accept,
                            adjustment_inputs,
                            guided_remarks,
                            remove_from_comparison=guided_remove,
                            remove_reason=guided_remove_reason,
                        )
                        st.success("Guided adjustment / removal applied. Refreshing...")
                        st.rerun()

        if not open_df.empty:
            bulk_accept_all_open = st.checkbox(
                "Select all open hour issues as Accept Without Adjustment",
                value=False,
                help="Use this when you only want to proceed and check the output without entering project-wise adjustments. After selecting this, click Apply edits / refresh open issues."
            )
            if bulk_accept_all_open:
                open_df = open_df.copy()
                open_df["Accept Without Adjustment"] = True
                if "Remarks" in open_df.columns:
                    open_df["Remarks"] = open_df["Remarks"].where(open_df["Remarks"].astype(str).str.strip().ne(""), "Bulk accepted for output check")

        disabled_cols = [c for c in open_df.columns if c not in editable_cols]
        edited_open = st.data_editor(
            open_df,
            use_container_width=True,
            num_rows="fixed",
            disabled=disabled_cols,
            column_config={
                "Leave_Days": st.column_config.NumberColumn("Leave Days", step=0.5),
                "Leave_Hours": st.column_config.NumberColumn("Leave Hours (auto from Leave Days)", step=0.5),
                "Undo Changes": st.column_config.CheckboxColumn("Undo Changes"),
                "Accept Without Adjustment": st.column_config.CheckboxColumn("Accept Without Adjustment"),
                "Remove From Comparison": st.column_config.CheckboxColumn("Remove From Comparison"),
                "Remove Reason": st.column_config.SelectboxColumn("Remove Reason", options=REMOVE_REASON_OPTIONS),
                "Adj Project 1": st.column_config.SelectboxColumn("Adj Project 1", options=[""] + data["project_options"]),
                "Adj Hours 1": st.column_config.NumberColumn("Adj Hours 1", step=0.5),
                "Adj Project 2": st.column_config.SelectboxColumn("Adj Project 2", options=[""] + data["project_options"]),
                "Adj Hours 2": st.column_config.NumberColumn("Adj Hours 2", step=0.5),
                "Adj Project 3": st.column_config.SelectboxColumn("Adj Project 3", options=[""] + data["project_options"]),
                "Adj Hours 3": st.column_config.NumberColumn("Adj Hours 3", step=0.5),
                "Remarks": st.column_config.TextColumn("Remarks"),
            },
            key="open_issue_editor_final"
        )

        if not edited_open.empty:
            edited_open = edited_open.copy()
            edited_open["Leave_Days"] = pd.to_numeric(edited_open.get("Leave_Days", 0), errors="coerce").fillna(0)
            edited_open["Leave_Hours"] = edited_open["Leave_Days"] * HOURS_PER_DAY
            for _adj_col in ["Adj Hours 1", "Adj Hours 2", "Adj Hours 3"]:
                edited_open[_adj_col] = pd.to_numeric(edited_open.get(_adj_col, 0), errors="coerce").fillna(0)
        edited_live = recalc_issue_table(edited_open, float(tolerance)) if not edited_open.empty else edited_open
        open_live, resolved_live_from_open = split_open_resolved(edited_live)
        combined_live = pd.concat([open_live, resolved_live_from_open, resolved_df], ignore_index=True)

        l1, l2, l3 = st.columns(3)
        l1.metric("Still open after current edits", len(open_live))
        l2.metric("Will be resolved after refresh", len(resolved_live_from_open))
        adj_total = float(combined_live[["Adj Hours 1", "Adj Hours 2", "Adj Hours 3"]].sum().sum()) if not combined_live.empty else 0
        l3.metric("Manual adjustment hours", round(adj_total, 2))

        if st.button("Apply edits / refresh open issues"):
            st.session_state.issue_df = combined_live
            st.rerun()

        with st.expander("Resolved / Accepted Issues", expanded=False):
            st.dataframe(resolved_df, use_container_width=True)
        with st.expander("Special Rule Adjustment", expanded=False):
            st.dataframe(data["mgmt_adjustment"], use_container_width=True)
        with st.expander("Raw special-rule rows excluded from Team Planner", expanded=False):
            if not data["tp_excl"].empty and "Reason" in data["tp_excl"].columns:
                st.dataframe(data["tp_excl"][data["tp_excl"]["Reason"].astype(str).str.contains("special|allocation after individual leave", case=False, na=False, regex=True)], use_container_width=True)
            else:
                st.dataframe(pd.DataFrame(), use_container_width=True)

        final_issue_table = recalc_issue_table(st.session_state.issue_df, float(tolerance))
        final_open, final_resolved = split_open_resolved(final_issue_table)
        manual_adj = build_manual_project_adjustments(final_issue_table, month)
        tp_final = finalize_team_planner(data["tp_clean"], manual_adj)
        leave_summary_final = final_leave_summary_from_issues(final_issue_table, data["leave_summary"])
        removed_from_comparison = build_removed_from_comparison_audit(final_issue_table)
        alloc_zero_filtered, tp_zero_filtered = filter_comparison_inputs_by_zero_hours(data["alloc_clean"], tp_final, st.session_state.get("zero_hours_df", data.get("zero_hours_df", pd.DataFrame())))
        alloc_for_compare, tp_for_compare = filter_comparison_inputs_by_removed_issue(alloc_zero_filtered, tp_zero_filtered, final_issue_table)
        comparison_data, project_variance, dept_project_pivot, exceptions, comp_dashboard = build_comparison_outputs(alloc_for_compare, tp_for_compare, int(working_days), float(tolerance))

        if st.button("Submit Verification and Generate Final Comparison", type="primary"):
            st.session_state.final_submitted = True
            st.success("Analysis is ready.")

        if st.session_state.get("final_submitted", False):
            st.subheader("Final comparison dashboard")
            selected_display_unit = st.radio("Display data as", ["Hours", "FTE"], horizontal=True, key="final_display_unit")
            unit_label = _unit_label(selected_display_unit)
            viz_comparison_data = make_viz_comparison_data(comparison_data, selected_display_unit, int(working_days))
            st.caption(f"Current view: {unit_label}. FTE is calculated as Hours / (Working Days × 8). For this month: 1 FTE = {int(working_days) * HOURS_PER_DAY} hours.")
            dashboard_display = _dashboard_for_display(comp_dashboard, selected_display_unit, int(working_days), comparison_data)
            st.dataframe(dashboard_display, use_container_width=True)
            with st.expander(f"Final comparison data - {unit_label} view", expanded=False):
                st.dataframe(make_comparison_display_view(comparison_data, selected_display_unit, int(working_days)), use_container_width=True)
            c1, c2, c3 = st.columns(3)
            if selected_display_unit == "FTE":
                c1.metric("Allocated FTE", f"{comparison_data["Allocated FTE"].sum():.2f}" if not comparison_data.empty else 0)
                c2.metric("Actual FTE", f"{comparison_data["Actual FTE"].sum():.2f}" if not comparison_data.empty else 0)
                c3.metric("Variance FTE", f"{comparison_data["Variance FTE"].sum():.2f}" if not comparison_data.empty else 0)
            else:
                c1.metric("Allocation Hours", round(comparison_data["Allocated hours"].sum(), 2) if not comparison_data.empty else 0)
                c2.metric("Filled Hours", round(comparison_data["Filled Hours"].sum(), 2) if not comparison_data.empty else 0)
                c3.metric("Variance Hours", round(comparison_data["Variance Hours"].sum(), 2) if not comparison_data.empty else 0)
            st.metric("Removed from comparison", len(removed_from_comparison) if removed_from_comparison is not None else 0)
            with st.expander("Removed from comparison audit", expanded=False):
                st.dataframe(removed_from_comparison, use_container_width=True)
            st.subheader("Interactive Graph Dashboard")
            st.caption(f"V20 unit toggle applied. Charts and drill-down tables below are shown in {unit_label}.")

            visual_base = viz_comparison_data.copy() if comparison_data is not None else pd.DataFrame()
            if not visual_base.empty:
                visual_base["Department"] = visual_base["Department"].astype(str).str.upper().str.strip()
                visual_base = _filter_department_scope_with_management(visual_base, "All")

            available_departments = sorted(
                visual_base["Department"].dropna().astype(str).str.upper().str.strip().loc[lambda x: x.ne("")].unique().tolist()
            ) if not visual_base.empty else []
            department_options = ["All"] + available_departments

            f1, f2, f3 = st.columns([1, 2, 2])
            with f1:
                selected_dept_graph = st.selectbox("Department", department_options, key="graph_department_filter")

            dept_filtered_for_options = visual_base.copy()
            if selected_dept_graph != "All" and not dept_filtered_for_options.empty:
                dept_filtered_for_options = dept_filtered_for_options[dept_filtered_for_options["Department"].eq(selected_dept_graph)].copy()

            project_options_graph = sorted(dept_filtered_for_options["Graph Name"].dropna().astype(str).unique().tolist()) if not dept_filtered_for_options.empty else []
            status_options_graph = sorted(dept_filtered_for_options["Status"].dropna().astype(str).unique().tolist()) if not dept_filtered_for_options.empty else []

            with f2:
                selected_projects_graph = st.multiselect("Project filter", project_options_graph, default=[], key="graph_project_filter")
            with f3:
                selected_status_graph = st.multiselect("Status filter", status_options_graph, default=[], key="graph_status_filter")

            project_graph_df = prepare_project_graph_data(
                viz_comparison_data,
                selected_department=selected_dept_graph,
                selected_projects=selected_projects_graph,
                selected_statuses=selected_status_graph,
            )

            dept_label = "All Departments" if selected_dept_graph == "All" else selected_dept_graph
            st.markdown(f"### 1. Project Variance - {dept_label}")
            render_project_variance_plotly(project_graph_df, selected_department=selected_dept_graph, display_unit=selected_display_unit)

            st.markdown(f"### 2. Allocation vs Actual - Project Bifurcation ({dept_label})")
            render_allocation_actual_project_bifurcation_plotly(project_graph_df, selected_department=selected_dept_graph, display_unit=selected_display_unit)

            with st.expander("Project graph data", expanded=False):
                project_graph_display_df = _rename_unit_columns_for_display(project_graph_df, selected_display_unit)
                st.dataframe(project_graph_display_df, use_container_width=True)

            with st.expander("Detailed department / project pivot", expanded=False):
                pivot_view = dept_project_pivot.copy() if dept_project_pivot is not None else pd.DataFrame()
                if not pivot_view.empty and "Department" in pivot_view.columns:
                    pivot_view["Department"] = pivot_view["Department"].astype(str).str.upper().str.strip()
                    pivot_view = _filter_department_scope_with_management(pivot_view, selected_dept_graph)
                pivot_view = _convert_project_pivot_for_unit(pivot_view, selected_display_unit, int(working_days))
                st.dataframe(pivot_view, use_container_width=True)

            st.divider()
            st.subheader("Project Drill-Down")
            st.caption("Select a project first to see which resources filled or were allocated hours for that project. Then use Resource Drill-Down for person-level investigation.")

            pd_base = viz_comparison_data.copy() if comparison_data is not None else pd.DataFrame()
            if not pd_base.empty:
                pd_base["Department"] = pd_base["Department"].astype(str).str.upper().str.strip()
                pd_base = _filter_department_scope_with_management(pd_base, "All")

            p1, p2, p3 = st.columns([1, 2, 2])
            with p1:
                pd_department = st.selectbox("Project Drill-down Department", department_options, key="project_drilldown_department")
            project_base = pd_base.copy()
            if pd_department != "All" and not project_base.empty:
                project_base = project_base[project_base["Department"].eq(pd_department)].copy()
            project_options_dd = sorted(project_base["Graph Name"].dropna().astype(str).unique().tolist()) if not project_base.empty else []
            with p2:
                selected_project_dd = st.selectbox("Project", project_options_dd, key="project_drilldown_project") if project_options_dd else None
            status_options_pd = sorted(project_base["Status"].dropna().astype(str).unique().tolist()) if not project_base.empty and "Status" in project_base.columns else []
            with p3:
                pd_status_filter = st.multiselect("Project status filter", status_options_pd, default=[], key="project_drilldown_status_filter")

            if selected_project_dd:
                resource_options_pd = sorted(project_base[project_base["Graph Name"].astype(str).eq(selected_project_dd)]["Resource"].dropna().astype(str).str.lower().str.strip().unique().tolist())
                pd_resource_filter = st.multiselect("Optional resource filter for selected project", resource_options_pd, default=[], key="project_drilldown_resource_filter", format_func=_dd_display_name)
                project_resource_df = prepare_project_drilldown_table(
                    viz_comparison_data,
                    selected_project=selected_project_dd,
                    selected_department=pd_department,
                    selected_resources=pd_resource_filter,
                    selected_statuses=pd_status_filter,
                    tolerance=float(tolerance),
                )
                pr_alloc = float(project_resource_df["Allocated Hours"].sum()) if not project_resource_df.empty else 0.0
                pr_fill = float(project_resource_df["Filled Hours"].sum()) if not project_resource_df.empty else 0.0
                pr_var = float(project_resource_df["Variance Hours"].sum()) if not project_resource_df.empty else 0.0
                pr_alloc_resources = int((project_resource_df["Allocated Hours"] > 0).sum()) if not project_resource_df.empty else 0
                pr_filled_resources = int((project_resource_df["Filled Hours"] > 0).sum()) if not project_resource_df.empty else 0
                pr_exceptions = int((project_resource_df["Status"].astype(str) != "OK").sum()) if not project_resource_df.empty else 0
                q1, q2, q3, q4, q5, q6 = st.columns(6)
                q1.metric("Project", selected_project_dd)
                q2.metric(f"Allocated {unit_label}", _format_unit_value(pr_alloc, selected_display_unit))
                q3.metric(f"Filled {unit_label}", _format_unit_value(pr_fill, selected_display_unit))
                q4.metric(f"Variance {unit_label}", _format_unit_value(pr_var, selected_display_unit))
                q5.metric("Resources Filled", pr_filled_resources)
                q6.metric("Exceptions", pr_exceptions)
                q7, q8 = st.columns(2)
                q7.metric("Resources Allocated", pr_alloc_resources)
                q8.metric("Department Filter", pd_department)

                st.markdown(f"##### Project Resource-wise Allocation vs Actual ({unit_label})")
                render_dd_allocation_actual_chart(project_resource_df, "Resource Display", f"{selected_project_dd} - Resource Bifurcation ({unit_label})", "project_resource_drilldown", display_unit=selected_display_unit)
                st.markdown("##### Project Resource-wise Detail")
                st.dataframe(_rename_unit_columns_for_display(project_resource_df, selected_display_unit), use_container_width=True)
                with st.expander("Exception-only view for selected project", expanded=True):
                    ex_project = project_resource_df[project_resource_df["Status"].astype(str) != "OK"].copy() if not project_resource_df.empty else pd.DataFrame()
                    if ex_project.empty:
                        st.success("No project-level resource exceptions found for the selected filters.")
                    else:
                        st.dataframe(_rename_unit_columns_for_display(ex_project, selected_display_unit), use_container_width=True)
            else:
                st.info("Select a project to view project drill-down details.")

            st.divider()
            st.subheader("Resource Drill-Down")
            st.caption("Select a resource to review applicable hours after leave, allocation, actual filled hours, project-level variance, and exceptions.")

            rd_base = viz_comparison_data.copy() if comparison_data is not None else pd.DataFrame()
            if not rd_base.empty:
                rd_base["Department"] = rd_base["Department"].astype(str).str.upper().str.strip()
                rd_base = _filter_department_scope_with_management(rd_base, "All")

            rd1, rd2, rd3 = st.columns([1, 2, 2])
            with rd1:
                rd_department = st.selectbox("Drill-down Department", department_options, key="resource_drilldown_department")
            rd_filtered = rd_base.copy()
            if rd_department != "All" and not rd_filtered.empty:
                rd_filtered = rd_filtered[rd_filtered["Department"].eq(rd_department)].copy()
            resource_options = sorted(rd_filtered["Resource"].dropna().astype(str).str.lower().str.strip().unique().tolist()) if not rd_filtered.empty else []
            resource_display_map = {_dd_display_name(r): r for r in resource_options}
            display_options = sorted(resource_display_map.keys())
            with rd2:
                selected_resource_display = st.selectbox("Resource", display_options, key="resource_drilldown_resource") if display_options else None
            selected_resource = resource_display_map.get(selected_resource_display) if selected_resource_display else None
            rd_status_options = sorted(rd_filtered["Status"].dropna().astype(str).unique().tolist()) if not rd_filtered.empty and "Status" in rd_filtered.columns else []
            with rd3:
                rd_status_filter = st.multiselect("Status filter", rd_status_options, default=[], key="resource_drilldown_status_filter")

            if selected_resource:
                rd_project_options = sorted(rd_filtered[rd_filtered["Resource"].astype(str).str.lower().str.strip().eq(selected_resource)]["Graph Name"].dropna().astype(str).unique().tolist()) if not rd_filtered.empty else []
                rd_projects_filter = st.multiselect("Project filter for selected resource", rd_project_options, default=[], key="resource_drilldown_project_filter")
                resource_project_df = prepare_resource_drilldown_table(viz_comparison_data, selected_resource, rd_department, rd_projects_filter, rd_status_filter, float(tolerance))
                leave_info = get_resource_leave_summary(selected_resource, final_issue_table=final_issue_table, leave_summary_final=leave_summary_final, working_days=int(working_days))
                total_allocated = float(resource_project_df["Allocated Hours"].sum()) if not resource_project_df.empty else 0.0
                total_filled = float(resource_project_df["Filled Hours"].sum()) if not resource_project_df.empty else 0.0
                total_variance = float(resource_project_df["Variance Hours"].sum()) if not resource_project_df.empty else 0.0
                applicable_gap = total_filled - float(leave_info.get("Applicable Hours", 0))
                allocated_projects = int((resource_project_df["Allocated Hours"] > 0).sum()) if not resource_project_df.empty else 0
                filled_projects = int((resource_project_df["Filled Hours"] > 0).sum()) if not resource_project_df.empty else 0
                exception_count = int((resource_project_df["Status"].astype(str) != "OK").sum()) if not resource_project_df.empty else 0
                st.markdown(f"#### {_dd_display_name(selected_resource)}")
                m1, m2, m3, m4, m5 = st.columns(5)
                m1.metric("Working Days", f"{leave_info.get('Working Days', 0):.0f}")
                m2.metric("Required Hours", f"{leave_info.get('Required Hours', 0):.1f}")
                m3.metric("Leave Days", f"{leave_info.get('Leave Days', 0):.1f}")
                m4.metric("Leave Hours", f"{leave_info.get('Leave Hours', 0):.1f}")
                m5.metric("Applicable Hours", f"{leave_info.get('Applicable Hours', 0):.1f}")
                m6, m7, m8, m9, m10 = st.columns(5)
                m6.metric("Allocated Hours", f"{total_allocated:.1f}")
                m7.metric("Filled Hours", f"{total_filled:.1f}")
                m8.metric("Project Variance", f"{total_variance:.1f}")
                m9.metric("Gap vs Applicable", f"{applicable_gap:.1f}")
                m10.metric("Exceptions", exception_count)
                m11, m12, m13 = st.columns(3)
                m11.metric("Allocated Projects", allocated_projects)
                m12.metric("Filled Projects", filled_projects)
                m13.metric("Resource Department", rd_department if rd_department != "All" else "All / Multi")
                st.markdown(f"##### Resource Project-wise Allocation vs Actual ({unit_label})")
                render_dd_allocation_actual_chart(resource_project_df, "Project", f"{_dd_display_name(selected_resource)} - Project Bifurcation ({unit_label})", "resource_project_drilldown", display_unit=selected_display_unit)
                st.markdown("##### Resource Project-wise Detail")
                st.dataframe(_rename_unit_columns_for_display(resource_project_df, selected_display_unit), use_container_width=True)
                with st.expander("Exception-only view for selected resource", expanded=True):
                    ex_resource = resource_project_df[resource_project_df["Status"].astype(str) != "OK"].copy() if not resource_project_df.empty else pd.DataFrame()
                    if ex_resource.empty:
                        st.success("No resource-level project exceptions found for the selected filters.")
                    else:
                        st.dataframe(_rename_unit_columns_for_display(ex_resource, selected_display_unit), use_container_width=True)
            else:
                st.info("Select a resource to view drill-down details.")

        output_sheets = {
            "Dashboard": comp_dashboard,
            "Pivot_Data": comparison_data,
            "Project_Variance": project_variance,
            "Department_Project_Pivot": dept_project_pivot,
            "Exceptions": exceptions,
            "Alloc_Cleaned_Month": data["alloc_clean"],
            "TP_Cleaned_Before_Verification": data["tp_clean"],
            "TP_Final_Verified": tp_final,
            "Open_Issues_Final": final_open,
            "Resolved_Issues": final_resolved,
            "Manual_Project_Adjustments": manual_adj,
            "Removed_From_Comparison": removed_from_comparison,
            "Alloc_Final_For_Comparison": alloc_for_compare,
            "TP_Final_For_Comparison": tp_for_compare,
            "Zero_Hours_All": st.session_state.get("zero_hours_df", data.get("zero_hours_df", pd.DataFrame())),
            "Zero_Hours_Kept": split_zero_hours(st.session_state.get("zero_hours_df", data.get("zero_hours_df", pd.DataFrame())))[0],
            "Zero_Hours_Removed": split_zero_hours(st.session_state.get("zero_hours_df", data.get("zero_hours_df", pd.DataFrame())))[1],
            "Leave_Summary_Final": leave_summary_final,
            "Special_Rule_Adjustment": data["mgmt_adjustment"],
            "Resource_Processing_Rules": data.get("processing_rules_df", pd.DataFrame()),
            "TP_Removed_Date_Columns": data["removed_dates"],
            "Mapping_Validation": data["map_used"],
            "Mapping_Review_Decisions": data.get("mapping_review", pd.DataFrame()),
            "Mapping_Overlay_Audit": data.get("mapping_overlay_audit", pd.DataFrame()),
            "Mapping_Copy_Audit": data.get("mapping_copy_audit", pd.DataFrame()),
        }
        final_book = create_excel_output(output_sheets, dept_project_pivot)
        st.download_button(
            "Download final report",
            data=final_book,
            file_name=f"resource_data_report_{month.lower()}_{int(reporting_year)}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        st.info("Upload all files, select settings, then click Proceed. Cleaning will not start until Proceed is clicked.")
