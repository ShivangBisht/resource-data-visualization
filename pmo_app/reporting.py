"""Excel workbook generation, formatting, filters, and charts."""
from io import BytesIO
import logging

logger = logging.getLogger(__name__)
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, LineChart, Reference


def add_table_style_and_filter(ws):
    ws.freeze_panes = "A2"

    try:
        ws.auto_filter.ref = ws.dimensions
    except (TypeError, ValueError, AttributeError) as exc:
        logger.warning("Could not apply worksheet filter: %s", exc)

    header_font = Font(color="FFFFFF", bold=True)
    header_alignment = Alignment(horizontal="center")

    for cell in ws[1]:
        try:
            cell.fill = PatternFill(fill_type="solid", fgColor="FF1F4E78")
            cell.font = header_font
            cell.alignment = header_alignment
        except (TypeError, ValueError, AttributeError) as exc:
            logger.warning("Could not style header cell %s: %s", cell.coordinate, exc)

    for col in ws.columns:
        try:
            letter = get_column_letter(col[0].column)
            width = max(
                12,
                min(
                    max(
                        [
                            len(str(c.value)) if c.value is not None else 0
                            for c in list(col)[:500]
                        ]
                        + [8]
                    )
                    + 2,
                    45,
                ),
            )
            ws.column_dimensions[letter].width = width
        except (TypeError, ValueError, AttributeError) as exc:
            logger.warning("Could not size worksheet column: %s", exc)


def add_combo_chart(ws, title, anchor="F2"):
    if ws.max_row <= 1:
        return
    bar = BarChart()
    bar.type = "col"
    bar.title = title
    bar.y_axis.title = "Hours"
    bar.x_axis.title = "Project"
    data = Reference(ws, min_col=2, max_col=3, min_row=1, max_row=ws.max_row)
    cats = Reference(ws, min_col=1, min_row=2, max_row=ws.max_row)
    bar.add_data(data, titles_from_data=True)
    bar.set_categories(cats)
    bar.height = 11
    bar.width = 28

    line = LineChart()
    line_data = Reference(ws, min_col=4, max_col=4, min_row=1, max_row=ws.max_row)
    line.add_data(line_data, titles_from_data=True)
    line.y_axis.axId = 200
    line.y_axis.title = "Variance Hours"
    line.y_axis.crosses = "max"
    bar += line
    ws.add_chart(bar, anchor)


def add_dept_chart_sheet(wb, dept, dept_df):
    safe = str(dept).upper().replace("/", "_")[:25] or "UNKNOWN"
    ws = wb.create_sheet(f"{safe}_Chart")
    ws.append(["Graph Name", "Allocated Hours", "Filled Hours", "Variance Hours"])
    for _, r in dept_df.iterrows():
        ws.append([r["Graph Name"], float(r["Allocated Hours"]), float(r["Filled Hours"]), float(r["Variance Hours"])])
    add_table_style_and_filter(ws)
    add_combo_chart(ws, f"{safe} Department - Allocated vs Filled with Variance", "F2")


def create_excel_output(sheets, dept_project=None):
    bio = BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as writer:
        for sheet, df in sheets.items():
            if df is None:
                df = pd.DataFrame()
            df.to_excel(writer, index=False, sheet_name=sheet[:31])
    bio.seek(0)
    wb = load_workbook(bio)
    for ws in wb.worksheets:
        add_table_style_and_filter(ws)
    if "Project_Variance" in wb.sheetnames:
        add_combo_chart(wb["Project_Variance"], "All Projects - Allocated vs Filled with Variance", "F2")
    if dept_project is not None and not dept_project.empty:
        for dept in sorted(dept_project["Department"].dropna().astype(str).unique()):
            dept_df = dept_project[dept_project["Department"].astype(str).str.upper() == dept.upper()].copy()
            add_dept_chart_sheet(wb, dept, dept_df)
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out

__all__ = ['add_table_style_and_filter', 'add_combo_chart', 'add_dept_chart_sheet', 'create_excel_output']
