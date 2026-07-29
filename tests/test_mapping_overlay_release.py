import unittest
from io import BytesIO
import pandas as pd
from openpyxl import Workbook, load_workbook
from pmo_app.mapping_intelligence import build_candidates, validate_suggestion_provenance, build_updated_mapping_copy

class MappingOverlayReleaseTests(unittest.TestCase):
    def _master(self):
        wb=Workbook(); ws=wb.active; ws.title='common_resource_map'; ws.append(['Names','Cleaned names']); ws.append(['John','john smith'])
        ws=wb.create_sheet('common_department_map'); ws.append(['Name','Department']); ws.append(['john smith','SW'])
        ws=wb.create_sheet('allocation_project_map'); ws.append(['Project','Cleaned Project Names']); ws.append(['Old','mi000001 known project'])
        ws=wb.create_sheet('team_planner_project_map'); ws.append(['Project','Cleaned project name','BU']); ws.append(['TP Old','mi000001 known project','SW'])
        b=BytesIO();wb.save(b);b.seek(0);return b

    def test_suggestion_provenance_accepts_only_current_master_values(self):
        review=build_candidates(['Jon Smith'],['Known Project'],[],{'john':'john smith'},{'john smith':'SW'},{'old':'mi000001 known project'}, {})
        self.assertTrue(validate_suggestion_provenance(review,{'john':'john smith'},{'old':'mi000001 known project'},{}))
        review.loc[0,'Suggested Value']='future person'
        with self.assertRaises(ValueError): validate_suggestion_provenance(review,{'john':'john smith'},{'old':'mi000001 known project'}, {})

    def test_updated_copy_preserves_source_and_appends_approved(self):
        source=self._master(); original=source.getvalue()
        review=pd.DataFrame([{'Mapping Type':'Resource Alias','Raw Value':'Jon','Suggested Value':'john smith','Approved Value':'','Decision':'Approved'}])
        updated,audit=build_updated_mapping_copy(source,review)
        self.assertEqual(source.getvalue(),original)
        wb=load_workbook(updated); ws=wb['common_resource_map']
        self.assertEqual(ws.cell(ws.max_row,1).value,'jon'); self.assertEqual(ws.cell(ws.max_row,2).value,'john smith')
        self.assertIn('Phase30_Audit',wb.sheetnames); self.assertEqual(len(audit),1)

    def test_rejected_rows_do_not_enter_updated_copy(self):
        source=self._master(); review=pd.DataFrame([{'Mapping Type':'Resource Alias','Raw Value':'X','Suggested Value':'john smith','Decision':'Rejected'}])
        updated,audit=build_updated_mapping_copy(source,review)
        wb=load_workbook(updated); self.assertEqual(wb['common_resource_map'].max_row,2); self.assertTrue(audit.empty)

if __name__=='__main__':unittest.main()
