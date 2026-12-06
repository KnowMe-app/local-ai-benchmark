import copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import v1014 as x
v=x.v
C={c['id']:c for c in v.cases.CASES}
def fact(k='age',value='27',s='now',turn=1):
    return {'k':k,'v':value,'s':s,'turn':turn}
def response(data):
    return {'done':True,'done_reason':'stop','message':{'content':json.dumps(data)},'prompt_eval_count':100,'eval_count':20}
class Tests(unittest.TestCase):
    def test_frozen_baseline_and_no_gold(self):
        cs=[{**C['D01'],'gold':[{'k':'age','v':'SECRET_GOLD','s':'now'}]}]
        b=x.extraction(cs);a=x.extraction(cs,True)
        self.assertEqual(b,v.payload('G',cs,4096))
        self.assertNotIn('SECRET_GOLD',json.dumps(a))
        self.assertEqual(a['format'],b['format'])
        self.assertEqual(a['options'],b['options'])
        self.assertEqual(a['messages'][1],b['messages'][1])
        self.assertEqual(a['model'],v.MODELS['G'])
    def test_verify_only_candidates(self):
        c=C['D01'];prior={'D01':[fact()]}
        b=x.verification([c],prior)
        self.assertEqual(b,v.payload('G',[c],4096,mode='verify',prior=prior))
        self.assertEqual(b['format']['properties'][v.opaque(c)]['required'],['c00'])
    def test_filter_fail_closed(self):
        fs=[fact(),fact(value='99')]
        self.assertEqual(x.filter_case(fs,{'c00':'yes','c01':'unclear'},True),([fs[0]],True))
        self.assertEqual(x.filter_case(fs,{'c00':'yes','c01':'no'},False),([],False))
        self.assertEqual(x.filter_case(fs,{'c00':'yes'},True),([],False))
        self.assertEqual(x.filter_case(fs,{'c00':'yes','c01':'maybe'},True),([],False))
    def test_legacy_raw_and_alias(self):
        cs=[C['D04']]
        f={'k':'marital','v':'розлучена','s':'now','q':'Розлучена'}
        r=response({'items':[{'id':'D04','facts':[f]}]})
        d=x.legacy_diagnostic(r,cs)
        self.assertEqual(d['strict']['status'],'partial')
        self.assertEqual(d['strict']['raw'],r['message']['content'])
        self.assertEqual(d['normalized']['parsed']['D04'][0]['v'],'divorced')
        self.assertEqual(d['normalized']['status'],'ok')
        f['v']='можливо розлучена'
        self.assertEqual(x.legacy_diagnostic(response({'items':[{'id':'D04','facts':[f]}]}),cs)['normalized']['status'],'partial')
    def test_path_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for a,b in [(p,p),(p/'a',p),(p,p/'a'),(x.ROOT,p)]:
                with self.assertRaises(ValueError):x.disjoint(a,b)
            self.assertEqual(x.disjoint(p/'out',p/'probe'),p/'out')
    def test_missing_and_empty_not_pass(self):
        cs=[C['D01'],C['D12']]
        m=x.summary(cs,{},set(),0,False)
        self.assertFalse(m['regression_thresholds_met'])
        self.assertEqual(m['fn'],4)
        self.assertEqual(m['available'],0)
        self.assertFalse(x.summary(cs,{'D01':[],'D12':[]},{'D01','D12'},0,True)['regression_thresholds_met'])
    def mock(self,p,b=None,timeout=30):
        if p=='/api/version':return {'version':'0.40.21'}
        if p=='/api/tags':return {'models':[{'name':v.MODELS['G'],'digest':v.lab.REFERENCE['models'][v.MODELS['G']]}]}
        if p=='/api/ps':return {'models':[]}
        if p=='/api/show':return {'template':'mock'}
        self.assertEqual(p,'/api/chat');self.assertEqual(b['model'],v.MODELS['G'])
        inp=json.loads(b['messages'][1]['content'])
        if isinstance(inp,list):return response({'items':[{'id':i['id'],'facts':[]} for i in inp]})
        return response({k:({f['idx']:'yes' for f in val['candidates']} if isinstance(val,dict) else
            [fact()] if k==v.opaque(C['D01']) else []) for k,val in inp.items()})
    def test_complete_matrix_and_resume(self):
        with tempfile.TemporaryDirectory() as d,patch.object(x.Experiment,'req',side_effect=self.mock) as req:
            r=x.Experiment(Path(d),3,{'G':{}});r.stage()
            self.assertEqual(set(r.metrics),{f'{a}_{b}' for a in x.ARMS for b in x.BATCHES})
            self.assertTrue(all(not m['regression_thresholds_met'] for m in r.metrics.values()))
            self.assertEqual(r.metrics['B_1']['tp'],r.metrics['baseline_1']['tp'])
            keys=set(r.rows);req.reset_mock()
            y=x.Experiment(Path(d),3,{'G':{}});y.stage()
            self.assertEqual(set(y.rows),keys)
            self.assertFalse(any(c.args[0]=='/api/chat' for c in req.call_args_list))
            self.assertTrue(v.lab.load(Path(d)/'v1014_report.json')['complete'])
    def test_other_model_blocks(self):
        def occupied(p,b=None,timeout=30):
            if p=='/api/ps':return {'models':[{'name':'other'}]}
            return self.mock(p,b,timeout)
        with tempfile.TemporaryDirectory() as d,patch.object(x.Experiment,'req',side_effect=occupied) as req:
            with self.assertRaisesRegex(RuntimeError,'Other model'):x.Experiment(Path(d),3,{})
            self.assertFalse(any(c.args[0]=='/api/chat' for c in req.call_args_list))
    def test_attestations_before_requests(self):
        with patch.object(x.sys,'argv',['v1014.py','--out','out','--probe-dir','probes']),patch.object(v,'load_probe_gate') as gate:
            with self.assertRaisesRegex(ValueError,'attestations'):x.main()
            gate.assert_not_called()

if __name__=='__main__':unittest.main()
