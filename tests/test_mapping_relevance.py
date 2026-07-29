import unittest
import pandas as pd
from pmo_app.mapping_intelligence.relevance import extract_relevant_values, enrich_candidates
from pmo_app.mapping_intelligence import build_candidates

class MappingRelevanceTests(unittest.TestCase):
    def test_zero_allocation_resources_are_excluded(self):
        allocation = pd.DataFrame({"Resource":["Active Person","Inactive Person"],"Project Name":["P1","P2"],"Department":["SW","SW"],"Jul":[1.0,0.0]})
        evidence = extract_relevant_values(allocation, pd.DataFrame(), pd.DataFrame(), "Jul", 2026, 20)
        self.assertIn("active person", evidence["Raw Value"].tolist())
        self.assertNotIn("inactive person", evidence["Raw Value"].tolist())

    def test_tp_outside_period_and_zero_hours_are_excluded(self):
        tp = pd.DataFrame({"Member":["July Person","June Person","Zero Person"],"Project":["P1","P2","P3"],"Time spent":[8,8,0],"01/07/2026":[8,0,0],"01/06/2026":[0,8,0]})
        evidence = extract_relevant_values(pd.DataFrame(), tp, pd.DataFrame(), "Jul", 2026, 20)
        values=evidence["Raw Value"].tolist()
        self.assertIn("july person", values)
        self.assertNotIn("june person", values)
        self.assertNotIn("zero person", values)

    def test_leave_outside_period_is_excluded(self):
        leave=pd.DataFrame({"ENTRY DATE":["01/07/2026","01/06/2026"],"EMPLOYEE NAME":["July Leave","June Leave"],"STATUS":["Approved","Approved"]})
        evidence=extract_relevant_values(pd.DataFrame(),pd.DataFrame(),leave,"Jul",2026,20)
        self.assertEqual(evidence["Raw Value"].tolist(),["july leave"])
        self.assertEqual(float(evidence.iloc[0]["Leave Hours"]),8.0)

    def test_evidence_is_attached_to_candidate(self):
        allocation=pd.DataFrame({"Resource":["New Person"],"Project Name":["New Project"],"Department":["SW"],"Jul":[0.5]})
        evidence=extract_relevant_values(allocation,pd.DataFrame(),pd.DataFrame(),"Jul",2026,20)
        candidates=build_candidates(["New Person"],["New Project"],[],{"known":"known"},{"known":"SW"},{}, {})
        result=enrich_candidates(candidates,evidence)
        self.assertTrue((result["Allocation Hours"]==80.0).all())
        self.assertTrue((result["Source Evidence"]=="Allocation").all())

if __name__ == '__main__': unittest.main()
