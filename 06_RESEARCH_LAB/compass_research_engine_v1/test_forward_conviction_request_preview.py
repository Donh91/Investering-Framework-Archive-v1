import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from forward_conviction_request_preview import prepare, accept_fixture
from test_forward_conviction_shadow_contract import source, output

# Detached tests can exercise exact extracted pure producer functions. Full checkout
# uses the real module; no paid transport is ever needed.
ROOT = Path(__file__).resolve().parents[2]
if (ROOT / 'scripts/learning/shadow_compass_v2.py').is_file():
    sys.path.insert(0, str(ROOT))
    from scripts.learning import shadow_compass_v2 as producer
else:
    producer = None

CFG = {"model":"gpt-6.1-sol", "reasoning_effort":"high", "max_output_tokens":4500}


def fixture():
    v = output()
    for row in v['horizons'].values():
        row.update(expected_path='fixture', supporting_evidence=['fixture'], contradicting_evidence=[],
                   missing_evidence=[], pullback_risk='NORMAL', transmission_state='WEAK',
                   confidence='LOW', falsification_conditions=['fixture'])
    return v


@unittest.skipIf(producer is None, 'full producer unavailable')
class RequestPreviewTest(unittest.TestCase):
    def setUp(self):
        self.d = source()
        self.p = prepare(producer, self.d, self.d['input_sha256'], CFG)

    def accept(self, p=None, o=None, bind=None):
        return accept_fixture(producer, self.d, self.d['input_sha256'], CFG, p or self.p, o or fixture(),
                              bind or self.p['preview_sha256'])

    def test_existing_request_and_offline_extension(self):
        legacy = producer.model_schema()
        original_schema = copy.deepcopy(legacy)
        self.assertEqual(self.p['draft']['schema']['properties']['horizons'], legacy['properties']['horizons'])
        self.assertEqual(self.p['draft']['input'], self.d)
        self.assertEqual(self.p['draft']['model'], CFG['model'])
        self.assertEqual(self.p['draft']['max_output_tokens'], CFG['max_output_tokens'])
        self.assertEqual(self.p['draft']['schema_name'], 'shadow_forward_conviction_preview_v1')
        self.assertEqual(producer.model_schema(), original_schema)
        self.assertNotIn('payload', self.p)
        with patch.object(producer, 'call_model', side_effect=AssertionError('transport')):
            result = self.accept()
        self.assertEqual(result['rows']['72h']['bull'],23)
        self.assertEqual(result['rows']['168h']['bull'],64)
        self.assertFalse(result['transport_allowed'])
        self.assertFalse(result['production_authority'])
        self.assertFalse(result['publication_allowed'])

    def test_wrong_binding_and_resealed_preview(self):
        for path in ('instructions','max_output_tokens'):
            p = copy.deepcopy(self.p); p['draft'][path] = 'changed'
            with self.assertRaises(ValueError): self.accept(p=p)
        p = copy.deepcopy(self.p); p['transport_allowed'] = 0
        with self.assertRaises(ValueError): self.accept(p=p)
        with self.assertRaises(ValueError): self.accept(bind='f'*64)
        with self.assertRaises(ValueError): prepare(producer,self.d,self.d['input_sha256'],{**CFG,'max_output_tokens':4501})

    def test_full_schema_not_just_new_rows(self):
        for key, value in [('confidence','CERTAIN'),('falsification_conditions',[]),('supporting_evidence',[1]),('unknown',False)]:
            v=fixture();v['horizons']['12h'][key]=value
            with self.assertRaises(ValueError): self.accept(o=v)
        v=fixture();v['forward_conviction']['72h']['bull']=True
        with self.assertRaises(ValueError): self.accept(o=v)
        v=fixture();v['horizons']['72h']['direction']='UP'
        with self.assertRaises(ValueError): self.accept(o=v)

if __name__ == '__main__':
    unittest.main()
