import argparse, ast, copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import v1013 as v
import v1012 as old

class ScopeTests(unittest.TestCase):
    def reports(self,d):
        for suffix,phases in [('quick',['grammar','overflow']),('calibration',['calibration']),('verify',['verify']),('legacy',['legacy'])]:
            report={'version':v.PROBE_VERSION,'schema_protocol':v.SCHEMA_PROTOCOL,'ollama':'0.40.21',
                    'model':v.MODELS['G'],'digest':v.lab.REFERENCE['models'][v.MODELS['G']],
                    'source_hashes':v.source_hashes(),'pass':True,'phases':{x:{'pass':True} for x in phases}}
            if suffix=='quick':
                report['phases']['grammar'].update(combined_pass=True,subprobes={k:{'pass':True} for k in ('a','date','g','r','t','text','u','nested','utf8')})
                report['phases']['overflow']['context_overflow']=True
            if suffix=='calibration':
                report['phases']['calibration'].update(response={'prompt_eval_count':7116},score={'tp':3,'fp':0,'fn':0},request_sha256=v.request_hash(v.payload('G',[v.lab.stress_cases()[-1]],v.WORK_CTX)))
            v.lab.save(Path(d)/('G-'+suffix+'.json'),report)
    def test_pin(self):
        self.assertEqual(v.source_hashes(),v.PROBE_HASHES)
        with patch.dict(v.PROBE_HASHES,{'v1012.py':'bad'}):
            with self.assertRaisesRegex(ValueError,'hash mismatch'):v.source_hashes()
    def test_unmodified_scoring_and_payload(self):
        def nodes(path):
            return {x.name:ast.dump(x,include_attributes=False) for x in ast.parse(path.read_text(encoding='utf8')).body if isinstance(x,ast.FunctionDef)}
        a,b=nodes(v.PARENT/'v1012.py'),nodes(Path(v.__file__))
        for name in ('request_hash','payload','classify','score','smoke_quality','request_timeout','fact_schema','structured_value_ok','lint_patterns','calibration_match'):
            self.assertEqual(a[name],b[name],name)
        for c in v.cases.CASES+v.cases.OPEN+v.lab.stress_cases():
            for ctx in (4096,16384):
                for variant in ('structured','legacy'):
                    self.assertEqual(v.request_hash(v.payload('G',[c],ctx,variant)),old.request_hash(old.payload('G',[c],ctx,variant)))
    def test_only_g_reports_required(self):
        with tempfile.TemporaryDirectory() as d:
            self.reports(d)
            g=v.load_probe_gate(d)
            self.assertEqual(set(g),{'G'})
            self.assertEqual(g['G']['L08_prompt_count'],7116)
            self.assertEqual(len(g['G']['reports']),4)
            (Path(d)/'G-legacy.json').unlink()
            with self.assertRaisesRegex(ValueError,'missing'):v.load_probe_gate(d)
    def test_bad_report_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            for suffix,mutate in [
                ('quick',lambda x:x['phases']['grammar']['subprobes'].pop('text')),
                ('quick',lambda x:x['phases']['overflow'].update(context_overflow=False)),
                ('verify',lambda x:x.update(pass_=False,**{'pass':False})),
                ('calibration',lambda x:x['phases']['calibration']['score'].update(fn=1)),
                ('calibration',lambda x:x['phases']['calibration'].update(request_sha256='bad')),
                ('legacy',lambda x:x.update(digest='bad')),
                ('legacy',lambda x:x.update(source_hashes={})),
                ('legacy',lambda x:x.update(version=v.VERSION)),
            ]:
                self.reports(d);p=Path(d)/('G-'+suffix+'.json')
                x=v.lab.load(p);mutate(x);v.lab.save(p,x)
                with self.assertRaises(ValueError,msg=suffix):v.load_probe_gate(d)
    def mock(self,p,b=None,timeout=30):
        if p=='/api/version':return {'version':'0.40.21'}
        if p=='/api/tags':return {'models':[{'name':v.MODELS['G'],'digest':v.lab.REFERENCE['models'][v.MODELS['G']]}]}
        if p=='/api/ps':return {'models':[]}
        if p=='/api/show':
            self.assertEqual(b['model'],v.MODELS['G']);return {'template':'mock'}
        if p=='/api/chat':
            self.assertEqual(b['model'],v.MODELS['G'])
            inp=json.loads(b['messages'][1]['content'])
            if b['options']['num_ctx']==4096 and len(b['messages'][1]['content'])>12000:raise v.lab.ApiError(400,'prompt too long')
            if isinstance(inp,list):data={'items':[{'id':x['id'],'facts':[]} for x in inp]}
            else:data={k:{f['idx']:'no' for f in x['candidates']} if isinstance(x,dict) else [] for k,x in inp.items()}
            return {'done':True,'done_reason':'stop','message':{'content':json.dumps(data)},'prompt_eval_count':100,'eval_count':20}
        self.fail('Unexpected endpoint '+p)
    def runner(self,d):
        return v.Runner(argparse.Namespace(out=Path(d),hours=8,smoke=True,probe_gate={'G':{'L08_prompt_count':7116}}))
    def test_g_only_complete_plan_and_resume(self):
        with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock) as req:
            r=self.runner(d);r.stage();r.export()
            self.assertEqual(set(r.groups),{'smoke_G_1','smoke_G_8','smoke_repeat_G','smoke_legacy_G','smoke_verify_G','smoke_open_G','smoke_stress_G_4096','smoke_stress_G_16384'})
            self.assertFalse(r.smoke_checks['automatic_pass'])
            self.assertEqual(r.manifest['scope'],'gemma-only')
            self.assertEqual(set(r.manifest['models']),{v.MODELS['G']})
            self.assertFalse(r.smoke_checks['smoke_G_1']['f1_minimum'])
            keys=set(r.rows);req.reset_mock()
            y=self.runner(d);y.stage();self.assertEqual(set(y.rows),keys)
            self.assertFalse(any(c.args[0]=='/api/chat' for c in req.call_args_list))
            self.assertTrue((Path(d)/'v1013_report.json').exists())
            self.assertFalse((Path(d)/'v1012_report.json').exists())
    def test_other_model_loaded_never_unloaded(self):
        def occupied(p,b=None,timeout=30):
            if p=='/api/ps':return {'models':[{'name':'unrelated'}]}
            return self.mock(p,b,timeout)
        with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=occupied) as req:
            with self.assertRaisesRegex(RuntimeError,'Other model'):self.runner(d)
            self.assertFalse(any(c.args[0] in ('/api/chat','/api/generate') for c in req.call_args_list))
    def test_q_and_night_rejected(self):
        with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock) as req:
            with self.assertRaisesRegex(ValueError,'night disabled'):v.Runner(argparse.Namespace(out=Path(d),hours=8,smoke=False))
            req.assert_not_called()
            r=self.runner(d);req.reset_mock()
            with self.assertRaisesRegex(ValueError,'Only Gemma'):r.execute('bad','Q',[v.cases.CASES[0]],4096,'structured','typed')
            with self.assertRaisesRegex(ValueError,'Only Gemma'):r.switch('other')
            req.assert_not_called()
    def test_cli_requires_attestations(self):
        with patch.object(v.sys,'argv',['v1013.py','--smoke','--out','unused','--probe-dir','unused']),patch.object(v,'load_probe_gate') as gate:
            with self.assertRaisesRegex(ValueError,'independent audit'):v.main()
            gate.assert_not_called()

if __name__=='__main__':unittest.main()
