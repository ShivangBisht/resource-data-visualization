import unittest
from io import BytesIO
import pandas as pd
from openpyxl import Workbook

from pmo_app.cleaners import clean_tp
from pmo_app.issues import create_initial_issues, build_zero_hours_review
from pmo_app.mappings import load_maps, _load_processing_rules


class ResourceProcessingRuleTests(unittest.TestCase):
    def _mapping_book(self):
        wb = Workbook()
        ws = wb.active; ws.title = "common_resource_map"
        ws.append(["Names", "Cleaned names"]); ws.append(["Vividh Avasthi", "vividh avasthi"])
        ws = wb.create_sheet("common_department_map")
        ws.append(["Name", "Department"]); ws.append(["vividh avasthi", "PM"])
        ws = wb.create_sheet("allocation_project_map")
        ws.append(["Project", "Cleaned Project Names"]); ws.append(["Project A", "mi000001 project a"])
        ws = wb.create_sheet("team_planner_project_map")
        ws.append(["Project", "Cleaned project name", "BU"]); ws.append(["TP A", "mi000001 project a", "PM"])
        ws = wb.create_sheet("resource_processing_rules")
        ws.append(["Clean Resource", "Processing Rule", "Active"]); ws.append(["vividh avasthi", "MANAGEMENT", "Yes"])
        b = BytesIO(); wb.save(b); b.seek(0); return b

    def test_mapping_loads_rule_and_preserves_identity_department(self):
        mapping = self._mapping_book()
        result = load_maps(mapping)
        res_map, dept_map, _, _, rules = result[:5]
        self.assertEqual(res_map["vividh avasthi"], "vividh avasthi")
        self.assertEqual(dept_map["vividh avasthi"], "PM")
        self.assertEqual(rules["vividh avasthi"], "MANAGEMENT")

    def test_special_rule_generates_individual_actual_less_individual_leave(self):
        raw_tp = pd.DataFrame({
            "Member": ["Vividh Avasthi"], "Project": ["TP A"], "Time spent": ["40h"],
            "01/07/2026": [8], "02/07/2026": [8],
        })
        alloc = pd.DataFrame([
            {"Month":"Jul","Resource":"vividh avasthi","Project":"project a","Cleaned Project Names":"mi000001 project a","Department":"PM","Hours":176.0,"FTE":1.0}
        ])
        leave = pd.DataFrame([{"Month":"Jul","name":"vividh avasthi","department":"PM","Leave_Days":2,"Leave_Hours":16}])
        grouped, _, _, excluded, _, _, audit, _ = clean_tp(
            raw_tp, "Jul", 2026, alloc, leave,
            {"vividh avasthi":"vividh avasthi"}, {"vividh avasthi":"PM"},
            {"tp a":{"project":"tp a","clean":"mi000001 project a","bu":"PM"}},
            set(), True, processing_rules={"vividh avasthi":"MANAGEMENT"},
        )
        self.assertEqual(len(grouped), 1)
        row = grouped.iloc[0]
        self.assertEqual(row["Member"], "vividh avasthi")
        self.assertEqual(row["Department"], "PM")
        self.assertEqual(row["Processing Rule"], "MANAGEMENT")
        self.assertAlmostEqual(float(row["Time spent"]), 160.0)
        self.assertIn("individual allocation", excluded.iloc[0]["Reason"])
        self.assertAlmostEqual(float(audit["Generated Actual Hours"].sum()), 160.0)

    def test_special_rules_are_independent_by_resource_and_department(self):
        raw_tp = pd.DataFrame(columns=["Member","Project","Time spent"])
        alloc = pd.DataFrame([
            {"Month":"Jul","Resource":"person one","Project":"a","Cleaned Project Names":"a","Department":"PM","Hours":100.0,"FTE":1},
            {"Month":"Jul","Resource":"person two","Project":"b","Cleaned Project Names":"b","Department":"MI DE","Hours":80.0,"FTE":1},
        ])
        leave = pd.DataFrame([
            {"Month":"Jul","name":"person one","department":"PM","Leave_Hours":8},
            {"Month":"Jul","name":"person two","department":"MI DE","Leave_Hours":16},
        ])
        grouped, *rest = clean_tp(raw_tp, "Jul", 2026, alloc, leave, {}, {"person one":"PM","person two":"MI DE"}, {}, set(), False,
                                  processing_rules={"person one":"MANAGEMENT","person two":"MANAGEMENT"})
        actual = grouped.set_index("Member")["Time spent"].to_dict()
        self.assertAlmostEqual(actual["person one"], 92.0)
        self.assertAlmostEqual(actual["person two"], 64.0)
        self.assertEqual(set(grouped["Department"]), {"PM", "MI DE"})

    def test_generated_special_rule_issue_is_resolved_and_keeps_name(self):
        tp = pd.DataFrame([{"Month":"Jul","Member":"vividh avasthi","Department":"PM","Time spent":160,"Processing Rule":"MANAGEMENT"}])
        leave = pd.DataFrame([{"Month":"Jul","name":"vividh avasthi","department":"PM","Leave_Days":2,"Leave_Hours":16}])
        issues = create_initial_issues(tp, leave, "Jul", 22, 0.01, ["a"])
        self.assertEqual(issues.iloc[0]["Resource"], "vividh avasthi")
        self.assertEqual(issues.iloc[0]["Status"], "Special Rule Allocation Adjusted")
        self.assertFalse(bool(issues.iloc[0]["Open"]))

    def test_special_rule_resource_is_not_sent_to_zero_hours_review(self):
        raw_tp = pd.DataFrame([{"Member":"Vividh Avasthi","Project":"","Time spent":0}])
        alloc = pd.DataFrame([{"Resource":"vividh avasthi","Hours":176}])
        result = build_zero_hours_review(raw_tp, "Jul", {"vividh avasthi":"vividh avasthi"}, {"vividh avasthi":"PM"}, alloc, pd.DataFrame(), 22,
                                         processing_rules={"vividh avasthi":"MANAGEMENT"})
        self.assertTrue(result.empty)

    def test_inactive_rule_defaults_to_standard(self):
        book = self._mapping_book()
        from openpyxl import load_workbook
        wb = load_workbook(book); wb["resource_processing_rules"]["C2"] = "No"
        b=BytesIO(); wb.save(b); b.seek(0)
        rules, _, _ = _load_processing_rules(b)
        self.assertEqual(rules, {})


if __name__ == "__main__":
    unittest.main()
