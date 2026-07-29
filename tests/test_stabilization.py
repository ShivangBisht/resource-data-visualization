import unittest
import pandas as pd
from pmo_app.cleaners import clean_leave, clean_tp, map_leave_name
from pmo_app.mappings import _build_unique_mapping
from pmo_app.schema import validate_mapping_coverage
from pmo_app.issues import _ensure_undo_columns

class StabilizationTests(unittest.TestCase):
    def test_leave_period_filter(self):
        raw = pd.DataFrame({
            "ENTRY DATE": ["01/07/2026", "02/06/2026", "03/07/2025"],
            "EMPLOYEE NAME": ["Test Person"] * 3,
            "STATUS": ["Approved"] * 3,
        })
        clean, *_ = clean_leave(raw, "Jul", 2026, {"test person": "test person"}, {"test person": "SW"})
        self.assertEqual(len(clean), 1)
        self.assertEqual(float(clean["Leave Hours"].sum()), 8.0)

    def test_fuzzy_name_is_suggestion_only(self):
        name, status, suggestion = map_leave_name("Test Persn", {"test person": "test person"}, {"test person": "SW"})
        self.assertEqual(name, "test persn")
        self.assertEqual(status, "review_required")
        self.assertEqual(suggestion, "test person")

    def test_tp_period_filter(self):
        raw = pd.DataFrame({"Member":["Test Person"], "Project":["raw project"], "Time spent":[16], "01/07/2026":[8], "01/06/2026":[8]})
        alloc = pd.DataFrame(columns=["Resource","Department","Project","Cleaned Project Names","Hours","FTE"])
        grouped, *_ = clean_tp(raw, "Jul", 2026, alloc, pd.DataFrame(), {"test person":"test person"}, {"test person":"SW"}, {"raw project":{"project":"raw project","clean":"clean project","bu":"SW"}}, set(), True)
        self.assertEqual(float(grouped["Time spent"].sum()), 8.0)

    def test_conflicting_mapping_blocks(self):
        df = pd.DataFrame({"raw":["x","x"], "clean":["a","b"]})
        with self.assertRaises(ValueError):
            _build_unique_mapping(df, "raw", "clean", "Test")

    def test_zero_tp_blocks(self):
        alloc = pd.DataFrame({"Resource":["x"],"Department":["SW"],"Cleaned Project Names":["p"],"FTE":[1.0]})
        tp = pd.DataFrame(columns=["Member","Department","Cleaned Project Names","Time spent"])
        _, critical = validate_mapping_coverage(alloc, alloc, tp, 20)
        self.assertTrue(any("no usable rows" in x for x in critical))

    def test_open_issue_undo_columns(self):
        source = pd.DataFrame({"Resource": ["x"], "Department": ["SW"]})
        result = _ensure_undo_columns(source)
        self.assertIn("Undo Changes", result.columns)
        self.assertFalse(bool(result.iloc[0]["Undo Changes"]))

    def test_department_conflict_blocks(self):
        alloc = pd.DataFrame({"Resource":["x"],"Department":["SW"],"Cleaned Project Names":["p"],"FTE":[1.0]})
        tp = pd.DataFrame({"Member":["x"],"Department":["MI DE"],"Cleaned Project Names":["p"],"Time spent":[8.0]})
        _, critical = validate_mapping_coverage(alloc, alloc, tp, 20)
        self.assertTrue(any("Department conflicts" in x for x in critical))


class ExplicitImportTests(unittest.TestCase):
    def test_private_helpers_used_by_app_are_imported(self):
        import ast
        from pathlib import Path
        source = Path("pmo_app/app.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = set()
        module_defined = set()
        local_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imported.update(alias.asname or alias.name for alias in node.names)
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node in tree.body:
                module_defined.add(node.name)
            elif isinstance(node, (ast.Store,)):
                pass
        required = {
            "_ensure_undo_columns",
            "_rename_unit_columns_for_display",
            "_format_unit_value",
            "_dd_display_name",
            "_dashboard_for_display",
            "_convert_project_pivot_for_unit",
            "_filter_department_scope_with_management",
        }
        self.assertTrue(required.issubset(imported | module_defined), required - (imported | module_defined))

    def test_project_graph_display_helpers_execute(self):
        from pmo_app.comparison import _rename_unit_columns_for_display, _format_unit_value
        from pmo_app.visuals import _dd_display_name
        frame = pd.DataFrame({"Allocated Hours": [8.0], "Filled Hours": [7.0], "Variance Hours": [-1.0]})
        result = _rename_unit_columns_for_display(frame, "FTE")
        self.assertIn("Allocated FTE", result.columns)
        self.assertEqual(_format_unit_value(1.25, "FTE"), "1.25")
        self.assertTrue(isinstance(_dd_display_name("abc"), str))


if __name__ == "__main__":
    unittest.main()

class ProductionHardeningTests(unittest.TestCase):
    def test_excel_report_generation(self):
        from pmo_app.reporting import create_excel_output
        from openpyxl import load_workbook
        from io import BytesIO
        sample = pd.DataFrame({"Graph Name":["PROJECT A"],"Allocated Hours":[8.0],"Filled Hours":[7.0],"Variance Hours":[-1.0]})
        output = create_excel_output({"Project_Variance": sample})
        workbook = load_workbook(BytesIO(output.getvalue()), read_only=False)
        self.assertIn("Project_Variance", workbook.sheetnames)
        self.assertGreater(len(workbook["Project_Variance"]._charts), 0)

    def test_no_versioned_widget_keys_or_star_imports(self):
        import re
        from pathlib import Path
        source = Path("pmo_app/app.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"key=.*_v\\d+")
        self.assertNotIn("import *", source)

    def test_presentation_is_isolated(self):
        from pathlib import Path
        app_source = Path("pmo_app/app.py").read_text(encoding="utf-8")
        presentation = Path("pmo_app/ui/presentation.py")
        self.assertTrue(presentation.exists())
        self.assertIn("apply_bright_presentation", app_source)
        self.assertNotIn("LIGHT_THEME = {", app_source)

    def test_dependencies_are_exactly_pinned(self):
        from pathlib import Path
        lines = [x.strip() for x in Path("requirements.txt").read_text().splitlines() if x.strip()]
        self.assertTrue(lines)
        self.assertTrue(all("==" in line for line in lines))
