"""Excel input utilities, including Jira export sanitization."""
from io import BytesIO
import re
import zipfile
import xml.etree.ElementTree as ET
import pandas as pd
import streamlit as st
from .core import norm


def _is_openpyxl_fill_error(err):
    msg = str(err)
    return "openpyxl.styles.fills.Fill" in msg or "expected <class 'openpyxl.styles.fills.Fill'>" in msg


def _excel_bytes_from_source(source):
    """Return bytes from a file path or Streamlit UploadedFile without changing caller state."""
    if hasattr(source, "getvalue"):
        return source.getvalue()
    if hasattr(source, "read"):
        try:
            pos = source.tell()
        except Exception:
            pos = None
        data = source.read()
        try:
            if pos is not None:
                source.seek(pos)
            else:
                source.seek(0)
        except Exception:
            pass
        return data
    with open(source, "rb") as f:
        return f.read()


def sanitize_excel_bytes(source):
    """
    Rebuild an xlsx workbook by reading worksheet XML directly and writing only values.
    This bypasses broken Excel style/fill XML frequently seen in Jira exports.
    """
    import zipfile
    import xml.etree.ElementTree as ET

    data = _excel_bytes_from_source(source)
    ns = {
        "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }

    def col_to_idx(cell_ref):
        import re
        m = re.match(r"([A-Z]+)", str(cell_ref))
        if not m:
            return None
        idx = 0
        for ch in m.group(1):
            idx = idx * 26 + ord(ch) - 64
        return idx - 1

    def si_text(si):
        return "".join((t.text or "") for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))

    bio = BytesIO(data)
    output = BytesIO()

    with zipfile.ZipFile(bio) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = [si_text(si) for si in root.findall("main:si", ns)]

        wb_root = ET.fromstring(z.read("xl/workbook.xml"))
        rels_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_lookup = {rel.attrib.get("Id"): rel.attrib.get("Target") for rel in rels_root}

        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            sheet_count = 0
            for sh in wb_root.findall("main:sheets/main:sheet", ns):
                sheet_name = sh.attrib.get("name", f"Sheet{sheet_count+1}")
                rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                target = rel_lookup.get(rid)
                if not target:
                    continue
                sheet_path = "xl/" + target.lstrip("/") if not target.startswith("xl/") else target
                if sheet_path not in names:
                    continue

                sheet_root = ET.fromstring(z.read(sheet_path))
                rows = []
                max_col = 0
                for row in sheet_root.findall(".//main:sheetData/main:row", ns):
                    vals = {}
                    for c in row.findall("main:c", ns):
                        idx = col_to_idx(c.attrib.get("r", ""))
                        if idx is None:
                            continue
                        max_col = max(max_col, idx)
                        typ = c.attrib.get("t")
                        val = ""
                        if typ == "inlineStr":
                            node = c.find("main:is", ns)
                            if node is not None:
                                val = "".join((t.text or "") for t in node.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                        else:
                            v = c.find("main:v", ns)
                            if v is not None:
                                raw = v.text or ""
                                if typ == "s":
                                    try:
                                        val = shared[int(raw)]
                                    except Exception:
                                        val = raw
                                else:
                                    val = raw
                        vals[idx] = val
                    if vals:
                        rows.append([vals.get(i, "") for i in range(max_col + 1)])

                if not rows:
                    continue
                max_len = max(len(r) for r in rows)
                rows = [r + [""] * (max_len - len(r)) for r in rows]
                df = pd.DataFrame(rows[1:], columns=rows[0])
                df = df.dropna(how="all")
                safe_name = str(sheet_name)[:31] or f"Sheet{sheet_count+1}"
                df.to_excel(writer, index=False, sheet_name=safe_name)
                sheet_count += 1

    output.seek(0)
    return output


def safe_excel_file(source, *args, **kwargs):
    """pd.ExcelFile wrapper. If Jira/export style XML is broken, sanitize and retry."""
    try:
        return pd.ExcelFile(source, *args, **kwargs)
    except Exception as e:
        if not _is_openpyxl_fill_error(e):
            raise
        st.warning("The uploaded Excel file has broken style/fill formatting. The app automatically sanitized the workbook and continued.")
        sanitized = sanitize_excel_bytes(source)
        return pd.ExcelFile(sanitized, *args, **kwargs)


def safe_read_excel(source, *args, **kwargs):
    """pd.read_excel wrapper. If Jira/export style XML is broken, sanitize and retry."""
    try:
        return pd.read_excel(source, *args, **kwargs)
    except Exception as e:
        if not _is_openpyxl_fill_error(e):
            raise
        st.warning("The uploaded Excel file has broken style/fill formatting. The app automatically sanitized the workbook and continued.")
        sanitized = sanitize_excel_bytes(source)
        return pd.read_excel(sanitized, *args, **kwargs)


def read_sheet(file, names):
    xls = safe_excel_file(file)
    lookup = {norm(s): s for s in xls.sheet_names}
    for n in names:
        if norm(n) in lookup:
            return safe_read_excel(file, sheet_name=lookup[norm(n)]).dropna(how="all"), lookup[norm(n)]
    raise ValueError(f"Missing required sheet. Tried {names}. Available sheets: {xls.sheet_names}")

__all__ = ['_is_openpyxl_fill_error', '_excel_bytes_from_source', 'sanitize_excel_bytes', 'safe_excel_file', 'safe_read_excel', 'read_sheet']
