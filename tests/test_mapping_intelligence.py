import unittest
import pandas as pd
from pmo_app.mapping_intelligence import build_candidates, apply_approved_overlays, proposal_workbook

class MappingIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.resources={"john smith":"john smith"}; self.departments={"john smith":"SW"}
        self.alloc={"old project":"clean project"}
        self.tp={"old tp":{"project":"old tp","clean":"clean project","bu":"SW"}}

    def test_suggestions_never_auto_apply(self):
        review=build_candidates(["Jon Smith"],[],[],self.resources,self.departments,self.alloc,self.tp)
        res,_,_,_,audit=apply_approved_overlays(review,self.resources,self.departments,self.alloc,self.tp)
        self.assertNotIn("jon smith",res); self.assertTrue(audit.empty)

    def test_only_approved_rows_apply(self):
        review=build_candidates(["Jon Smith"],[],[],self.resources,self.departments,self.alloc,self.tp)
        review.loc[0,"Decision"]="Approved"
        res,_,_,_,audit=apply_approved_overlays(review,self.resources,self.departments,self.alloc,self.tp)
        self.assertEqual(res["jon smith"],"john smith"); self.assertEqual(len(audit),1)

    def test_manual_approved_value_wins(self):
        review=pd.DataFrame([{"Mapping Type":"Allocation Project","Raw Value":"x","Suggested Value":"a","Approved Value":"b","Decision":"Approved"}])
        _,_,alloc,_,_=apply_approved_overlays(review,self.resources,self.departments,self.alloc,self.tp)
        self.assertEqual(alloc["x"],"b")

    def test_proposal_export(self):
        review=pd.DataFrame([{"Decision":"Approved","Raw Value":"x"}])
        self.assertGreater(len(proposal_workbook(review).getvalue()),1000)

if __name__ == '__main__': unittest.main()

class MappingReviewStatusTests(unittest.TestCase):
    def test_pending_blocks_processing(self):
        from pmo_app.mapping_intelligence.ui import review_status
        frame = pd.DataFrame([{"Decision":"Pending","Suggested Value":"x","Approved Value":""}])
        ready, message = review_status(frame)
        self.assertFalse(ready); self.assertIn("pending", message.lower())

    def test_rejected_is_resolved(self):
        from pmo_app.mapping_intelligence.ui import review_status
        frame = pd.DataFrame([{"Decision":"Rejected","Suggested Value":"x","Approved Value":""}])
        ready, _ = review_status(frame)
        self.assertTrue(ready)
