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


class SuggestionQualityTests(unittest.TestCase):
    def test_low_quality_resource_match_has_no_suggestion(self):
        review = build_candidates(["Jitendra Kumar"], [], [], {"inder kumar":"inder kumar"}, {"inder kumar":"SW"}, {}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "")
        self.assertIn("no reliable suggestion", review.iloc[0]["Reason"])

    def test_shared_surname_is_not_enough(self):
        review = build_candidates(["Riya Sharma"], [], [], {"saurabh sharma":"saurabh sharma"}, {"saurabh sharma":"SW"}, {}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "")

    def test_close_typo_can_be_suggested(self):
        review = build_candidates(["John Smth"], [], [], {"john smith":"john smith"}, {"john smith":"SW"}, {}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "john smith")
        self.assertGreaterEqual(float(review.iloc[0]["Confidence %"]), 85.0)

    def test_summary_and_placeholder_rows_are_ignored(self):
        review = build_candidates(["CF", "Total", "New Resource"], ["CF", "Grand Total"], [], {}, {}, {}, {})
        self.assertTrue(review.empty)

    def test_low_quality_project_match_has_no_suggestion(self):
        review = build_candidates([], ["abc"], [], {}, {}, {"different project":"mi000001 different project"}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "")

class DomainNormalizationTests(unittest.TestCase):
    def test_project_code_and_punctuation_do_not_hide_match(self):
        review = build_candidates([], ["smart b pillar gen 4"], [], {}, {},
                                  {"legacy":"mi000048 smart b-pillar gen4"}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "mi000048 smart b-pillar gen4")

    def test_decoprint_wording_normalizes(self):
        review = build_candidates([], ["functionalised deco print gen 2"], [], {}, {},
                                  {"legacy":"mi000123 functional decoprint gen2"}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "mi000123 functional decoprint gen2")

    def test_value_absent_from_all_canonical_pools_stays_blank(self):
        review = build_candidates([], ["completely new initiative"], [], {}, {},
                                  {"legacy":"mi000123 unrelated project"}, {})
        self.assertEqual(review.iloc[0]["Suggested Value"], "")
