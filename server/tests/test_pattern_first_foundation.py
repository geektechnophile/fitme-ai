"""Tests of the experimental schema and validator, not garment fit or sewing."""
import copy
import math
import unittest

from fitme.pattern_first import DRAFT_STATUS, SCHEMA_ID
from fitme.pattern_first.registry import available, get
from fitme.pattern_first.validate import edge_length, validate


def sample():
    def piece(pid):
        return {'id':pid, 'name':pid, 'seamline':[
            {'id':'top','kind':'line','start':[0,0],'end':[100,0]},
            {'id':'right','kind':'line','start':[100,0],'end':[100,200]},
            {'id':'bottom','kind':'line','start':[100,200],'end':[0,200]},
            {'id':'left','kind':'line','start':[0,200],'end':[0,0]}],
            'seam_allowance_mm':10, 'grainline':[[50,20],[50,180]], 'notches':[],
            'internal_lines':[], 'fold_flag':False, 'mirror_flag':False, 'cut_qty':1, 'fabric_role':'main'}
    return {'schema':SCHEMA_ID,'status':DRAFT_STATUS,
       'metadata':{'garment_id':'synthetic','category':'test','archetype_block':'unimplemented', 'base_size':'test', 'revision_id':'example', 'unit':'mm',
                   'fabric_map':{'main':'sample','rib':None,'lining':None,'interfacing':None}},
       'pieces':[piece('A'),piece('B')],
       'seam_graph':[{'id':'join', 'edge_a':[{'piece':'A','edge':'right'}], 'edge_b':[{'piece':'B','edge':'left'}],
                      'seam_type':'flat','expected_ratio_min':1,'expected_ratio_max':1,'tolerance_mm':0.1}],
       'poms':[], 'grade_rules':{}}


class FoundationTest(unittest.TestCase):
    def test_graph_matches_and_keeps_draft(self):
        result=validate(sample())
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['draft_status'],DRAFT_STATUS)
        self.assertEqual(result['seams'][0]['length_a_mm'],200)

    def test_open_and_ratio_fail(self):
        doc=sample();doc['pieces'][0]['seamline'][0]['end']=[99,0]
        self.assertEqual(validate(doc)['status'],'FAIL')
        doc=sample();doc['seam_graph'][0]['expected_ratio_min']=1.2;doc['seam_graph'][0]['expected_ratio_max']=1.3
        self.assertEqual(validate(doc)['seams'][0]['status'],'FAIL')

    def test_cubic_and_schema_failure(self):
        curve={'kind':'cubic','start':[0,0],'controls':[[0,100],[100,100]],'end':[100,0]}
        self.assertAlmostEqual(edge_length(curve),200,places=4)
        doc=sample();doc['metadata']['unit']='cm'
        self.assertTrue(validate(doc)['schema_errors'])
        doc=sample();doc['pieces'][0]['seam_allowance_mm']=math.nan
        self.assertTrue(validate(doc)['schema_errors'])

    def test_no_fake_blocks(self):
        self.assertEqual(available(),())
        with self.assertRaises(NotImplementedError): get('top')

    def test_export_synthetic_geometry(self):
        from fitme.pattern_first.export import svg, dxf
        from xml.etree import ElementTree
        doc=sample(); doc['pieces'][0]['notches']=[{'edge':'right','fraction':0.5}]
        picture=svg(doc); drawing=dxf(doc)
        root=ElementTree.fromstring(picture)
        self.assertEqual(root.tag.rsplit('}',1)[-1], 'svg')
        self.assertIn(DRAFT_STATUS,picture)
        import ezdxf, io
        loaded=ezdxf.read(io.StringIO(drawing))
        self.assertEqual(loaded.units,4)
        self.assertFalse(loaded.audit().has_errors)
        for layer in ('CUT','SEAM','GRAINLINE','NOTCH','INTERNAL','TEXT'):
            self.assertTrue(loaded.layers.has_entry(layer))
        self.assertIn('PENDING PHYSICAL SAMPLE FIT',drawing)
        bad=sample(); bad['seam_graph'][0]['expected_ratio_min']=1.5;bad['seam_graph'][0]['expected_ratio_max']=1.6
        with self.assertRaises(ValueError): svg(bad)

    def test_unreferenced_and_reused_edge_fail(self):
        doc=sample();doc['seam_graph'][0]['edge_a'][0]['edge']='missing'
        self.assertEqual(validate(doc)['status'],'FAIL')
        doc=sample(); doc['seam_graph'].append(copy.deepcopy(doc['seam_graph'][0]));doc['seam_graph'][1]['id']='duplicate-use'
        self.assertEqual(validate(doc)['status'],'FAIL')


if __name__=='__main__': unittest.main()
