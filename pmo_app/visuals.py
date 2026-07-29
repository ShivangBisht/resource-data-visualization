"""Interactive Plotly charts and project/resource drill-downs."""
import pandas as pd
import streamlit as st
from .comparison import _unit_label, _filter_department_scope_with_management
from .config import HOURS_PER_DAY


def _graph_filtered_base(comparison_data, selected_department="All", selected_projects=None, selected_statuses=None):
    if comparison_data is None or comparison_data.empty:
        return pd.DataFrame()
    df = comparison_data.copy()
    df["Department"] = df["Department"].astype(str).str.upper().str.strip()
    df = _filter_department_scope_with_management(df, selected_department)
    if selected_statuses:
        df = df[df["Status"].astype(str).isin(selected_statuses)].copy()
    if selected_projects:
        df = df[df["Graph Name"].astype(str).isin(selected_projects)].copy()
    return df


def prepare_project_graph_data(comparison_data, selected_department="All", selected_projects=None, selected_statuses=None):
    df = _graph_filtered_base(comparison_data, selected_department, selected_projects, selected_statuses)
    if df.empty:
        return pd.DataFrame(columns=["Graph Name", "Allocated Hours", "Filled Hours", "Variance Hours"])
    out = df.groupby("Graph Name", as_index=False).agg(**{
        "Allocated Hours": ("Allocated hours", "sum"),
        "Filled Hours": ("Filled Hours", "sum"),
        "Variance Hours": ("Variance Hours", "sum"),
    })
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0)
    return out


def _plotly_config(filename):
    return {
        "displaylogo": False,
        "responsive": True,
        "scrollZoom": True,
        "toImageButtonOptions": {
            "format": "png",
            "filename": filename,
            "height": 1400,
            "width": 2400,
            "scale": 3,
        },
    }


def _clean_project_label(label, max_len=28):
    s = str(label).strip()
    if len(s) <= max_len:
        return s
    return s[:max_len - 1] + "…"


def render_project_variance_plotly(chart_df, selected_department="All", display_unit="Hours"):
    """Project variance chart with dynamic Hours/FTE labels and clean variance label placement."""
    import plotly.graph_objects as go

    unit_label = _unit_label(display_unit)
    allocated_label = f"Allocated {unit_label}"
    filled_label = f"Filled {unit_label}"
    variance_label = f"Variance {unit_label}"

    if chart_df is None or chart_df.empty:
        st.info("No project variance data available for the selected filters.")
        return

    df = chart_df.copy()
    df["Graph Name"] = df["Graph Name"].astype(str)
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    df = df.sort_values("Variance Hours", ascending=True).reset_index(drop=True)
    df["Display Project"] = df["Graph Name"].apply(_clean_project_label)
    x = df["Display Project"].tolist()
    hover_project = df["Graph Name"].tolist()

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=x,
        y=df["Allocated Hours"],
        name=allocated_label,
        marker=dict(color="#F0762B", line=dict(color="#C95112", width=1)),
        text=[f"{v:,.2f}" for v in df["Allocated Hours"]],
        textposition="outside",
        textfont=dict(size=11, color="#111827", family="Segoe UI Semibold"),
        cliponaxis=False,
        customdata=list(zip(hover_project, df["Filled Hours"], df["Variance Hours"])),
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            + allocated_label + ": %{y:,.2f}<br>"
            + filled_label + ": %{customdata[1]:,.2f}<br>"
            + variance_label + ": %{customdata[2]:,.2f}<extra></extra>"
        ),
    ))

    fig.add_trace(go.Bar(
        x=x,
        y=df["Filled Hours"],
        name=filled_label,
        marker=dict(color="#1CA3D1", line=dict(color="#087CA7", width=1)),
        text=[f"{v:,.2f}" for v in df["Filled Hours"]],
        textposition="outside",
        textfont=dict(size=11, color="#111827", family="Segoe UI Semibold"),
        cliponaxis=False,
        customdata=list(zip(hover_project, df["Allocated Hours"], df["Variance Hours"])),
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            + allocated_label + ": %{customdata[1]:,.2f}<br>"
            + filled_label + ": %{y:,.2f}<br>"
            + variance_label + ": %{customdata[2]:,.2f}<extra></extra>"
        ),
    ))

    red = "#D71920"
    fig.add_trace(go.Scatter(
        x=x,
        y=df["Variance Hours"],
        name=variance_label,
        mode="lines+markers",
        line=dict(color=red, width=4.0),
        marker=dict(size=11, color=red, line=dict(color="white", width=2)),
        customdata=list(zip(hover_project, df["Allocated Hours"], df["Filled Hours"])),
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            + allocated_label + ": %{customdata[1]:,.2f}<br>"
            + filled_label + ": %{customdata[2]:,.2f}<br>"
            + variance_label + ": %{y:,.2f}<extra></extra>"
        ),
    ))

    max_y = max(float(df["Allocated Hours"].max()), float(df["Filled Hours"].max()), float(df["Variance Hours"].max()), 1.0)
    min_y = min(float(df["Variance Hours"].min()), 0.0)
    axis_abs = max(abs(max_y), abs(min_y), 1.0)
    span = max(max_y - min_y, 1.0)

    # Keep variance labels close to the variance marker.
    # The previous fixed offset pushed FTE variance labels far above the chart.
    label_offset = max(span * 0.045, 0.06 if axis_abs <= 25 else 2.5)
    pad = max(span * 0.24, label_offset * 4)

    for annotation_index, (display_project, variance) in enumerate(zip(x, df["Variance Hours"].tolist())):
        variance_float = float(variance)
        fig.add_shape(
            type="line",
            xref="x",
            yref="y",
            x0=display_project,
            x1=display_project,
            y0=0,
            y1=variance_float,
            line=dict(color="rgba(215,25,32,0.35)", width=1.2),
            layer="below",
        )
        text_y = variance_float + (label_offset if variance_float >= 0 else -label_offset)
        fig.add_annotation(
            x=display_project,
            y=text_y,
            text=f"{variance_float:,.2f}",
            showarrow=False,
            font=dict(size=12, color=red, family="Segoe UI Semibold"),
            bgcolor="rgba(255,255,255,0.98)",
            bordercolor="rgba(215,25,32,0.35)",
            borderwidth=1,
            borderpad=3,
            align="center",
            xshift=(-6 if annotation_index % 2 == 0 else 6),
        )

    fig.update_layout(
        barmode="group",
        height=max(700, min(980, 620 + 14 * len(df))),
        margin=dict(l=90, r=90, t=115, b=245),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(size=13, color="#111827", family="Segoe UI Semibold"),
        legend=dict(
            orientation="h",
            y=1.08,
            x=0.5,
            xanchor="center",
            yanchor="bottom",
            font=dict(size=14, color="#111827"),
            bgcolor="rgba(255,255,255,0.98)",
        ),
        xaxis=dict(
            title=dict(text="Project", font=dict(size=15, color="#111827")),
            tickangle=-45,
            tickfont=dict(size=11, color="#111827", family="Segoe UI Semibold"),
            showgrid=True,
            gridcolor="#E5E7EB",
            showline=True,
            linecolor="#9CA3AF",
            automargin=True,
        ),
        yaxis=dict(
            title=dict(text=f"Total {unit_label}", font=dict(size=15, color="#111827")),
            range=[min_y - pad, max_y + pad],
            zeroline=True,
            zerolinewidth=2,
            zerolinecolor="#6B7280",
            gridcolor="#E5E7EB",
            tickfont=dict(size=12, color="#111827"),
            showline=True,
            linecolor="#9CA3AF",
            automargin=True,
        ),
        uniformtext_minsize=10,
        uniformtext_mode="show",
        hovermode="closest",
        hoverlabel=dict(bgcolor="#FFFFFF", font_size=14, font_color="#111827", bordercolor="#D1D5DB"),
    )

    st.plotly_chart(fig, use_container_width=True, config=_plotly_config("project_variance"))


def render_allocation_actual_project_bifurcation_plotly(chart_df, selected_department="All", display_unit="Hours"):
    """Project-wise allocation vs actual chart with dynamic Hours/FTE labels."""
    import plotly.graph_objects as go

    unit_label = _unit_label(display_unit)
    allocated_label = f"Allocated {unit_label}"
    filled_label = f"Filled {unit_label}"
    variance_label = f"Variance {unit_label}"

    if chart_df is None or chart_df.empty:
        st.info("No allocation vs actual data available for the selected filters.")
        return

    df = chart_df.copy()
    df["Graph Name"] = df["Graph Name"].astype(str)
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        df[c] = pd.to_numeric(df.get(c, 0), errors="coerce").fillna(0)
    df["Max Hours"] = df[["Allocated Hours", "Filled Hours"]].max(axis=1)
    df = df.sort_values("Max Hours", ascending=True).reset_index(drop=True)
    df["Display Project"] = df["Graph Name"].apply(lambda x: _clean_project_label(x, max_len=34))

    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=df["Display Project"],
        x=df["Filled Hours"],
        name=filled_label,
        orientation="h",
        marker=dict(color="#1CA3D1", line=dict(color="#087CA7", width=1)),
        text=[f"{v:,.2f}" for v in df["Filled Hours"]],
        textposition="outside",
        textfont=dict(size=12, color="#111827", family="Segoe UI Semibold"),
        cliponaxis=False,
        customdata=list(zip(df["Graph Name"], df["Allocated Hours"], df["Variance Hours"])),
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            + allocated_label + ": %{customdata[1]:,.2f}<br>"
            + filled_label + ": %{x:,.2f}<br>"
            + variance_label + ": %{customdata[2]:,.2f}<extra></extra>"
        ),
    ))
    fig.add_trace(go.Bar(
        y=df["Display Project"],
        x=df["Allocated Hours"],
        name=allocated_label,
        orientation="h",
        marker=dict(color="#F0762B", line=dict(color="#C95112", width=1)),
        text=[f"{v:,.2f}" for v in df["Allocated Hours"]],
        textposition="outside",
        textfont=dict(size=12, color="#111827", family="Segoe UI Semibold"),
        cliponaxis=False,
        customdata=list(zip(df["Graph Name"], df["Filled Hours"], df["Variance Hours"])),
        hovertemplate=(
            "<b>%{customdata[0]}</b><br>"
            + allocated_label + ": %{x:,.2f}<br>"
            + filled_label + ": %{customdata[1]:,.2f}<br>"
            + variance_label + ": %{customdata[2]:,.2f}<extra></extra>"
        ),
    ))

    max_x = max(float(df["Allocated Hours"].max()), float(df["Filled Hours"].max()), 1.0)
    fig.update_layout(
        barmode="group",
        height=max(620, 44 * len(df) + 220),
        margin=dict(l=280, r=130, t=80, b=80),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(size=13, color="#111827", family="Segoe UI Semibold"),
        legend=dict(
            orientation="h",
            y=1.08,
            x=0.5,
            xanchor="center",
            yanchor="bottom",
            font=dict(size=14, color="#111827"),
            bgcolor="rgba(255,255,255,0.98)",
        ),
        xaxis=dict(
            title=dict(text=unit_label, font=dict(size=15, color="#111827")),
            range=[0, max_x * 1.20],
            gridcolor="#E5E7EB",
            tickfont=dict(size=12, color="#111827"),
            showline=True,
            linecolor="#9CA3AF",
        ),
        yaxis=dict(
            title=dict(text="Project", font=dict(size=15, color="#111827")),
            tickfont=dict(size=12, color="#111827"),
            showline=True,
            linecolor="#9CA3AF",
            automargin=True,
        ),
        uniformtext_minsize=10,
        uniformtext_mode="hide",
        hovermode="closest",
        hoverlabel=dict(bgcolor="#FFFFFF", font_size=14, font_color="#111827", bordercolor="#D1D5DB"),
    )

    st.plotly_chart(fig, use_container_width=True, config=_plotly_config("allocation_actual_project_bifurcation"))


def _dd_status_from_hours(allocated, filled, tolerance=0.01):
    allocated = float(allocated or 0)
    filled = float(filled or 0)
    variance = filled - allocated
    if abs(variance) <= float(tolerance or 0):
        return "OK"
    if allocated <= 0 and filled > 0:
        return "TP Hours but No Allocation"
    if allocated > 0 and filled <= 0:
        return "Allocated but No TP Hours"
    return "Over Booked" if variance > 0 else "Under Booked"


def _dd_display_name(value):
    s = str(value).strip()
    return " ".join([p.capitalize() for p in s.split()]) if s else ""


def _dd_plotly_config(filename):
    return {
        "displaylogo": False,
        "responsive": True,
        "scrollZoom": True,
        "toImageButtonOptions": {"format": "png", "filename": filename, "height": 1400, "width": 2400, "scale": 3},
    }


def prepare_project_drilldown_table(comparison_data, selected_project, selected_department="All", selected_resources=None, selected_statuses=None, tolerance=0.01):
    if comparison_data is None or comparison_data.empty or not selected_project:
        return pd.DataFrame(columns=["Resource", "Department", "Allocated Hours", "Filled Hours", "Variance Hours", "Status"])
    df = comparison_data.copy()
    df["Department"] = df["Department"].astype(str).str.upper().str.strip()
    df["__resource_norm"] = df["Resource"].astype(str).str.lower().str.strip()
    df = df[df["Graph Name"].astype(str).eq(str(selected_project))].copy()
    if selected_department and str(selected_department).upper() != "ALL":
        df = df[df["Department"].eq(str(selected_department).upper())].copy()
    else:
        # All view retains every department present in the comparison data.
        df = df.copy()
    if selected_resources:
        wanted = [str(r).lower().strip() for r in selected_resources]
        df = df[df["__resource_norm"].isin(wanted)].copy()
    if selected_statuses:
        df = df[df["Status"].astype(str).isin(selected_statuses)].copy()
    if df.empty:
        return pd.DataFrame(columns=["Resource", "Department", "Allocated Hours", "Filled Hours", "Variance Hours", "Status"])
    out = df.groupby(["Resource", "Department"], as_index=False).agg(**{
        "Allocated Hours": ("Allocated hours", "sum"),
        "Filled Hours": ("Filled Hours", "sum"),
        "Variance Hours": ("Variance Hours", "sum"),
    })
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0)
    out["Status"] = out.apply(lambda r: _dd_status_from_hours(r["Allocated Hours"], r["Filled Hours"], tolerance), axis=1)
    out["Resource Display"] = out["Resource"].apply(_dd_display_name)
    return out.sort_values(["Status", "Resource Display"]).reset_index(drop=True)


def prepare_resource_drilldown_table(comparison_data, selected_resource, selected_department="All", selected_projects=None, selected_statuses=None, tolerance=0.01):
    if comparison_data is None or comparison_data.empty or not selected_resource:
        return pd.DataFrame(columns=["Project", "Allocated Hours", "Filled Hours", "Variance Hours", "Status"])
    df = comparison_data.copy()
    df["Department"] = df["Department"].astype(str).str.upper().str.strip()
    df["__resource_norm"] = df["Resource"].astype(str).str.lower().str.strip()
    df = df[df["__resource_norm"].eq(str(selected_resource).lower().strip())].copy()
    if selected_department and str(selected_department).upper() != "ALL":
        df = df[df["Department"].eq(str(selected_department).upper())].copy()
    else:
        # All view retains every department present in the comparison data.
        df = df.copy()
    if selected_projects:
        df = df[df["Graph Name"].astype(str).isin(selected_projects)].copy()
    if selected_statuses:
        df = df[df["Status"].astype(str).isin(selected_statuses)].copy()
    if df.empty:
        return pd.DataFrame(columns=["Project", "Allocated Hours", "Filled Hours", "Variance Hours", "Status"])
    out = df.groupby("Graph Name", as_index=False).agg(**{
        "Allocated Hours": ("Allocated hours", "sum"),
        "Filled Hours": ("Filled Hours", "sum"),
        "Variance Hours": ("Variance Hours", "sum"),
    }).rename(columns={"Graph Name": "Project"})
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0)
    out["Status"] = out.apply(lambda r: _dd_status_from_hours(r["Allocated Hours"], r["Filled Hours"], tolerance), axis=1)
    return out.sort_values(["Status", "Project"]).reset_index(drop=True)


def get_resource_leave_summary(selected_resource, final_issue_table=None, leave_summary_final=None, working_days=0):
    resource = str(selected_resource).lower().strip()
    required_hours = float(working_days or 0) * HOURS_PER_DAY
    leave_days = 0.0
    leave_hours = 0.0
    applicable_hours = required_hours
    if final_issue_table is not None and not final_issue_table.empty and "Resource" in final_issue_table.columns:
        issue = final_issue_table.copy()
        issue["__resource"] = issue["Resource"].astype(str).str.lower().str.strip()
        issue = issue[issue["__resource"].eq(resource)].copy()
        if not issue.empty:
            leave_days = float(pd.to_numeric(issue.get("Leave_Days", 0), errors="coerce").fillna(0).sum())
            leave_hours = float(pd.to_numeric(issue.get("Leave_Hours", 0), errors="coerce").fillna(0).sum())
            if "Expected Hours" in issue.columns:
                applicable_hours = float(pd.to_numeric(issue["Expected Hours"], errors="coerce").fillna(0).max())
            else:
                applicable_hours = max(required_hours - leave_hours, 0)
            return {"Working Days": float(working_days or 0), "Required Hours": required_hours, "Leave Days": leave_days, "Leave Hours": leave_hours, "Applicable Hours": applicable_hours}
    if leave_summary_final is not None and not leave_summary_final.empty:
        leave = leave_summary_final.copy()
        name_col = "name" if "name" in leave.columns else "Resource" if "Resource" in leave.columns else None
        if name_col:
            leave["__resource"] = leave[name_col].astype(str).str.lower().str.strip()
            leave = leave[leave["__resource"].eq(resource)].copy()
            if not leave.empty:
                leave_days = float(pd.to_numeric(leave.get("Leave_Days", 0), errors="coerce").fillna(0).sum())
                leave_hours = float(pd.to_numeric(leave.get("Leave_Hours", 0), errors="coerce").fillna(0).sum())
    applicable_hours = max(required_hours - leave_hours, 0)
    return {"Working Days": float(working_days or 0), "Required Hours": required_hours, "Leave Days": leave_days, "Leave Hours": leave_hours, "Applicable Hours": applicable_hours}


def render_dd_allocation_actual_chart(df, label_col, title, filename, display_unit="Hours"):
    import plotly.graph_objects as go
    unit_label = _unit_label(display_unit)
    allocated_label = f"Allocated {unit_label}"
    filled_label = f"Filled {unit_label}"
    variance_label = f"Variance {unit_label}"

    if df is None or df.empty:
        st.info("No drill-down chart data available for the selected filters.")
        return
    chart = df.copy()
    chart[label_col] = chart[label_col].astype(str)
    for c in ["Allocated Hours", "Filled Hours", "Variance Hours"]:
        chart[c] = pd.to_numeric(chart.get(c, 0), errors="coerce").fillna(0)
    chart["Max Hours"] = chart[["Allocated Hours", "Filled Hours"]].max(axis=1)
    chart = chart.sort_values("Max Hours", ascending=True).reset_index(drop=True)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=chart[label_col], x=chart["Allocated Hours"], name=allocated_label, orientation="h",
        marker=dict(color="#F47C3C", line=dict(color="#B84E1A", width=1.2)),
        text=[f"{v:,.2f}" for v in chart["Allocated Hours"]], textposition="outside", textfont=dict(size=13, color="#111827", family="Segoe UI Semibold"), cliponaxis=False,
        customdata=list(zip(chart["Filled Hours"], chart["Variance Hours"], chart["Status"])),
        hovertemplate=allocated_label + ": %{x:,.2f}<br>" + filled_label + ": %{customdata[0]:,.2f}<br>" + variance_label + ": %{customdata[1]:,.2f}<br>Status: %{customdata[2]}<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        y=chart[label_col], x=chart["Filled Hours"], name=filled_label, orientation="h",
        marker=dict(color="#1CA3D1", line=dict(color="#087CA7", width=1.2)),
        text=[f"{v:,.2f}" for v in chart["Filled Hours"]], textposition="outside", textfont=dict(size=13, color="#111827", family="Segoe UI Semibold"), cliponaxis=False,
        customdata=list(zip(chart["Allocated Hours"], chart["Variance Hours"], chart["Status"])),
        hovertemplate=allocated_label + ": %{customdata[0]:,.2f}<br>" + filled_label + ": %{x:,.2f}<br>" + variance_label + ": %{customdata[1]:,.2f}<br>Status: %{customdata[2]}<extra></extra>",
    ))
    max_x = max(chart["Allocated Hours"].max(), chart["Filled Hours"].max(), 1)
    fig.update_layout(
        title=dict(text=title, x=0.5, font=dict(size=22, color="#111827", family="Segoe UI Semibold")),
        barmode="group", height=max(560, 48 * len(chart) + 280), margin=dict(l=300, r=160, t=120, b=85),
        plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF", font=dict(size=15, color="#111827", family="Segoe UI Semibold"),
        legend=dict(orientation="h", y=1.07, x=0.5, xanchor="center", yanchor="bottom", font=dict(size=15, color="#111827"), bgcolor="rgba(255,255,255,0.98)"),
        xaxis=dict(title=dict(text=unit_label, font=dict(size=17, color="#111827")), range=[0, max_x * 1.25], gridcolor="#E5E7EB", tickfont=dict(size=14, color="#111827"), showline=True, linecolor="#9CA3AF"),
        yaxis=dict(title=dict(text=""), tickfont=dict(size=14, color="#111827"), automargin=True, showline=True, linecolor="#9CA3AF"),
        hovermode="closest", hoverlabel=dict(bgcolor="#FFFFFF", font_size=14, font_color="#111827", bordercolor="#D1D5DB"),
    )
    st.plotly_chart(fig, use_container_width=True, config=_dd_plotly_config(filename))

__all__ = ['_graph_filtered_base', 'prepare_project_graph_data', '_plotly_config', '_clean_project_label', 'render_project_variance_plotly', 'render_allocation_actual_project_bifurcation_plotly', '_dd_status_from_hours', '_dd_display_name', '_dd_plotly_config', 'prepare_project_drilldown_table', 'prepare_resource_drilldown_table', 'get_resource_leave_summary', 'render_dd_allocation_actual_chart']
