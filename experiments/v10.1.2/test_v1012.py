import unittest, tempfile, argparse, json
from pathlib import Path
from unittest.mock import patch
import v1012 as v, lab, cases
C={c['id']:c for c in cases.CASES}
def response(d,ctx=100):return {'done':True,'done_reason':'stop','message':{'content':json.dumps(d)},'prompt_eval_count':ctx,'eval_count':20}
def fact(k='age',val='28',s='now',turn=1):return {'k':k,'v':val,'s':s,'turn':turn}
class Tests(unittest.TestCase):
 def test_no_gold(self):
  c={**C['D01'],'gold':[{'k':'age','v':'SECRET_GOLD','s':'now'}]};self.assertNotIn('SECRET_GOLD',lab.dump(v.payload('G',[c],4096)))
 def test_fixed_keys(self):
  cs=[C['D12'],C['D19']];b=v.payload('Q',cs,4096);self.assertEqual(set(b['format']['required']),{v.opaque(c) for c in cs});self.assertFalse(b['format']['additionalProperties']);self.assertEqual(v.classify(response({v.opaque(c):[] for c in cs}),cs,4096)['status'],'ok')
  self.assertEqual(v.classify(response({v.opaque(cs[0]):[]}),cs,4096)['status'],'invalid');self.assertEqual(v.classify(response({'T':[]}),cs,4096)['status'],'invalid')
 def test_numeric_invalid(self):
  c=C['D01'];r=v.classify(response({v.opaque(c):[fact(val='}, {')]}),[c],4096);self.assertEqual(r['taxonomy']['value_format_invalid'],1);self.assertEqual(r['parsed'],{c['id']:[]});self.assertEqual(r['status'],'partial')
 def test_canonical(self):
  self.assertEqual(v.canon(fact('csection_present','no','past')),v.canon(fact('csections','0','past')));self.assertEqual(v.canon(fact('role','агентка'))[1],'agent');self.assertEqual(v.canon(fact('gestation','21 W+2 D'))[1],'21+2')
 def test_evidence(self):
  c=C['D20'];self.assertEqual(v.classify(response({v.opaque(c):[fact('donations','2','past',1)]}),[c],4096)['status'],'partial');self.assertEqual(v.classify(response({v.opaque(c):[fact('donations','2','past',2)]}),[c],4096)['status'],'ok');self.assertEqual(v.score(c,[{'k':'donations','v':'2','s':'past','q':'Д'}],True)['tp'],0)
 def test_cross(self):
  a,b=C['D01'],C['D02'];f={'k':'age','v':'27','s':'now','q':lab.t_texts(b['source'])[0]};r=v.classify(response({'items':[{'id':a['id'],'facts':[f]},{'id':b['id'],'facts':[]}]}),[a,b],4096,'legacy');self.assertEqual(r['cross_case_quotes'],1)
 def test_truncated(self):
  c=C['D12'];self.assertEqual(v.classify(response({v.opaque(c):[]},4060),[c],4096)['status'],'truncated_suspected')
 def test_save_retry(self):
  with patch.object(lab,'save',side_effect=[PermissionError(),PermissionError(),None]) as s,patch.object(v.time,'sleep'):v.save(Path('unused'),{});self.assertEqual(s.call_count,3)
 def test_no_duplicate_json(self):
  c=C['D12'];r=response({});r['message']['content']='{"'+v.opaque(c)+'":[],"'+v.opaque(c)+'":[]}';self.assertEqual(v.classify(r,[c],4096)['status'],'invalid')
 def test_verify(self):
  c=C['D01'];p={c['id']:[fact()]};b=v.payload('Q',[c],8192,mode='verify',prior=p);self.assertEqual(v.classify(response({v.opaque(c):{'c00':'yes'}}),[c],8192,mode='verify',prior=p)['status'],'ok')
 def mock(self,p,b=None,timeout=30):
  if p=='/api/version':return {'version':'0.40.21'}
  if p=='/api/tags':return {'models':[{'name':m,'digest':lab.REFERENCE['models'][m]} for m in v.MODELS.values()]}
  if p=='/api/ps':return {'models':[]}
  if p=='/api/show':return {'template':'mock'}
  if p=='/api/chat':return response({k:[] for k in b['format']['properties']})
  return {}
 def runner(self,t):return v.Runner(argparse.Namespace(out=Path(t),hours=8,smoke=True))
 def test_budget_no_attempt(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t);r.clock.left=lambda:13
   with self.assertRaises(lab.Budget):r.group('x','G',[C['D01']])
   self.assertFalse(r.rows);self.assertFalse((Path(t)/'selection.json').exists())
 def test_transport_no_attempt(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t)
   with patch.object(r,'req',side_effect=lambda p,*a,**k: (_ for _ in ()).throw(RuntimeError('connection refused')) if p=='/api/chat' else self.mock(p,*a,**k)):
    with self.assertRaises(RuntimeError):r.group('x','G',[C['D01']])
   self.assertFalse(r.rows)
 def test_invalid_final_resume(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t)
   with patch.object(r,'req',side_effect=lambda p,*a,**k:response({}) if p=='/api/chat' else self.mock(p,*a,**k)) as req:
    r.group('x','G',[C['D01']]);r.group('x','G',[C['D01']]);self.assertEqual(sum(x.args[0]=='/api/chat' for x in req.call_args_list),1)
   y=self.runner(t);y.group('x','G',[C['D01']]);self.assertEqual(len(y.rows),1)
 def test_report(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t);r.group('x','G',[C['D12']]);r.export();d=lab.load(Path(t)/'v1012_report.json');self.assertTrue({'manifest','selection','ensemble','results','metrics'}<=set(d));self.assertIn('case_scores',d['metrics']['x']);self.assertIn('taxonomy',d['metrics']['x'])
 def test_corrupt(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t);r.group('x','G',[C['D12']]);p=next((Path(t)/'jobs').glob('*.json'));p.write_text('{');y=self.runner(t);self.assertFalse(y.rows);self.assertEqual(len(list((Path(t)/'jobs_corrupt').glob('*.json'))),1);y.group('x','G',[C['D12']]);self.assertEqual(len(y.rows),1)
 def test_resume_partial_group(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(t);orig=r.execute
   def cut(*a,**k):
    if r.rows:raise lab.Budget()
    return orig(*a,**k)
   with patch.object(r,'execute',side_effect=cut):
    with self.assertRaises(lab.Budget):r.group('regression_G','G',[C['D12'],C['D19']])
   y=self.runner(t);m,_=y.group('regression_G','G',[C['D12'],C['D19']]);self.assertEqual(m['pending'],0);self.assertEqual(len(y.rows),2)
 def test_full_stage_resume(self):
  # Mock oracle only in tests, never in runner. Simulate interruption between regression jobs.
  subset=[C[i] for i in ('D01','D12','H01','H12')];lookup={v.opaque(c):c for c in subset}
  def oracle(p,b=None,timeout=30):
   if p!='/api/chat':return self.mock(p,b,timeout)
   inp=json.loads(b['messages'][1]['content'])
   if isinstance(inp,list):
    return response({'items':[{'id':x['id'],'facts':[{**f,'q':lab.t_texts(C[x['id']]['source'])[0]} for f in C[x['id']]['gold']]} for x in inp]})
   data={}
   for oid,x in inp.items():
    if isinstance(x,dict):data[oid]={v.verdict_key(j):'yes' for j in range(len(x['candidates']))}
    else:data[oid]=[{**f,'turn':next(t[0] for t in x if t[1]=='T')} for f in lookup[oid]['gold']] if oid in lookup else []
   return response(data)
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=oracle),patch.object(cases,'CASES',subset),patch.object(lab,'stress_cases',return_value=[]):
   a=argparse.Namespace(out=Path(t),hours=8,smoke=False);r=v.Runner(a);old=r.execute
   def cut(name,*args,**kwargs):
    if name=='regression_Q':raise lab.Budget()
    return old(name,*args,**kwargs)
   with patch.object(r,'execute',side_effect=cut):
    with self.assertRaises(lab.Budget):r.stage()
   self.assertTrue(r.selection);self.assertFalse(any(n.startswith('verify') for n in r.groups));keys=set(r.rows)
   y=v.Runner(a);y.stage();self.assertEqual(y.selection,r.selection);self.assertTrue(keys<=set(y.rows));self.assertEqual(y.ensemble['paired'],2)
   self.assertTrue(any(n.startswith('verify') for n in y.groups));n=len(y.rows)
   # Corrupt a syntactically valid dev checkpoint after selection was frozen.
   key=next(k for k,row in y.rows.items() if row['group'].startswith('dev_'))
   p=Path(t)/'jobs'/(key+'.json');bad=lab.load(p);bad['attempt']['seconds']+=1;lab.save(p,bad)
   with patch.object(v.Runner,'req',side_effect=oracle) as calls:
    z=v.Runner(a);z.stage()
    self.assertFalse(any(call.args[0]=='/api/chat' for call in calls.call_args_list))
   self.assertEqual(len(z.rows),n);self.assertEqual(z.selection,y.selection);self.assertEqual(z.rows[key],y.rows[key])
   self.assertTrue(any('restored_frozen_dev' in e for e in z.events))
 def test_dev_budget_no_selection(self):
  with tempfile.TemporaryDirectory() as t,patch.object(v.Runner,'req',side_effect=self.mock):
   r=v.Runner(argparse.Namespace(out=Path(t),hours=8,smoke=False));r.clock.left=lambda:13
   with self.assertRaises(lab.Budget):r.stage()
   self.assertFalse((Path(t)/'selection.json').exists())
 def test_bootstrap(self):
  a={'a':{'tp':1,'fp':0,'fn':0}};b={'a':{'tp':0,'fp':1,'fn':1}};self.assertEqual(v.ci_delta(a,b),[1,1])

 def test_pattern_and_wire_order(self):
  import re
  c=C['D01'];b=v.payload('Q',[c],4096);self.assertFalse(b['truncate']);self.assertFalse(b['shift'])
  self.assertNotRegex(lab.wire_dump(b['format']),r'\\[dswDSW]')
  arm=b['format']['properties'][v.opaque(c)]['items']['anyOf'][0]
  self.assertEqual(list(arm['properties']),['k','turn','v','s'])
  self.assertEqual(json.loads(lab.wire_dump(b))['format'],b['format'])
  self.assertEqual(list(json.loads(lab.wire_dump(b))['format']['properties'][v.opaque(c)]['items']['anyOf'][0]['properties']),['k','turn','v','s'])
  self.assertTrue(v.structured_value_ok(fact('birth','1999','past')))
  self.assertFalse(v.structured_value_ok(fact('birth','1999-02-30','past')))
  self.assertFalse(v.structured_value_ok(fact('birth','12.04.1997','past')))
  self.assertTrue(v.structured_value_ok(fact('gestation','21+2')))
  self.assertFalse(v.structured_value_ok(fact('city','?','now')))
  self.assertTrue(v.structured_value_ok(fact('city','?','unknown')))
  self.assertNotEqual(v.request_hash({'a':1,'b':2}),v.request_hash({'b':2,'a':1}))

 def test_fact_level_rejection(self):
  c=C['D01'];fs=[fact('age','27'),fact('name','Орися'),fact('birth','1999-02-30','past'),fact('city','?','now'),fact('surname','')]
  r=v.classify(response({v.opaque(c):fs}),[c],4096)
  self.assertTrue(r['schema_complete']);self.assertEqual(r['status'],'partial')
  self.assertEqual(r['facts_seen'],5);self.assertEqual(r['facts_valid'],2)
  self.assertEqual(r['taxonomy']['value_format_invalid'],3)
  self.assertEqual(v.score(c,r['parsed'][c['id']],True)['tp'],2)

 def test_no_target_local(self):
  c={'id':'X','source':'OTHER: Я з Києва.','gold':[],'split':'dev'}
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock) as req:
   r=self.runner(d);r.lookup['X']=c;m,p=r.group('no_target','G',[c])
   self.assertEqual(p,{'X':[]});self.assertEqual(m['available'],1)
   self.assertEqual(next(iter(r.rows.values()))['attempt']['status'],'no_target_turns')
   self.assertFalse(any(x.args[0]=='/api/chat' for x in req.call_args_list))

 def test_multiline_target(self):
  c={'id':'X','source':'T: Привіт.\nМені 28 років.','gold':[{'k':'age','v':'28','s':'now'}]}
  r=v.classify(response({v.opaque(c):[fact()]}),[c],4096)
  self.assertEqual(v.score(c,r['parsed']['X'],True)['tp'],1)

 def test_cross_case_lexical_warning(self):
  a,b=C['D01'],C['D04']
  r=v.classify(response({v.opaque(a):[],v.opaque(b):[fact('age','27','now',2)]}),[a,b],4096)
  self.assertEqual(r['cross_case_suspect'],1)
  self.assertIn('unsupported_numeric_value',r['review_flags']['D04'][0]['flags'])
  self.assertEqual(r['status'],'ok') # lexical warning is not semantic proof or rejection

 def test_long_prompt_timeout(self):
  c=lab.stress_cases()[-1]
  b=v.payload('Q',[c],v.WORK_CTX)
  self.assertGreater(v.request_timeout('Q',b),1000)
  self.assertGreater(v.request_timeout('Q',b),v.request_timeout('G',v.payload('G',[c],v.WORK_CTX)))
  self.assertEqual(v.WORK_CTX,16384)

 def test_verify_order(self):
  c=C['D01'];p={c['id']:[fact('age',str(20+i)) for i in range(12)]}
  b=v.payload('Q',[c],4096,mode='verify',prior=p)
  ids=list(b['format']['properties'][v.opaque(c)]['properties'])
  self.assertEqual(ids,['c%02d'%i for i in range(12)])
  self.assertEqual([f['idx'] for f in json.loads(b['messages'][1]['content'])[v.opaque(c)]['candidates']],ids)

 def test_payload_error_resume(self):
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock):
   for n in range(2):
    r=self.runner(d)
    def req(p,*args,**kw):
     if p=='/api/chat':raise lab.ApiError(500,'out of memory')
     return self.mock(p,*args,**kw)
    with patch.object(r,'req',side_effect=req),self.assertRaises(RuntimeError):r.group('oom','Q',[C['D01']])
    self.assertEqual(len(r.rows),n)
   z=self.runner(d)
   with patch.object(z,'req',side_effect=self.mock) as calls:z.group('oom','Q',[C['D01']])
   self.assertFalse(any(c.args[0]=='/api/chat' for c in calls.call_args_list))
   self.assertEqual(next(iter(z.rows.values()))['attempt']['status'],'api_error_deterministic')

 def test_context_overflow_terminal(self):
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock):
   r=self.runner(d)
   def req(p,*args,**kw):
    if p=='/api/chat':raise lab.ApiError(400,'the prompt is longer than the context length currently available to the model')
    return self.mock(p,*args,**kw)
   with patch.object(r,'req',side_effect=req):r.group('overflow','G',[C['D01']])
   self.assertEqual(next(iter(r.rows.values()))['attempt']['status'],'context_overflow')

 def test_temporary_http_no_attempt(self):
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock):
   for n in range(2):
    r=self.runner(d)
    def req(p,*args,**kw):
     if p=='/api/chat':raise lab.ApiError(503,'unavailable')
     return self.mock(p,*args,**kw)
    with patch.object(r,'req',side_effect=req),self.assertRaises(RuntimeError):r.group('temporary','G',[C['D01']])
    self.assertFalse(r.rows)

 def test_worker_deadline_and_http(self):
  # Real subprocess and local fake HTTP server. Never connect if the fake bind fails.
  import threading,time
  from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
  state={'mode':'sleep','called':threading.Event()}
  class Handler(BaseHTTPRequestHandler):
   def log_message(self,*args):pass
   def do_POST(self):
    n=int(self.headers.get('Content-Length','0'));self.rfile.read(n);state['called'].set()
    if state['mode']=='sleep':
     time.sleep(2);code=200;body=b'{}'
    else:code=400;body=b'{"error":"prompt too long"}'
    try:
     self.send_response(code);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    except (BrokenPipeError,ConnectionResetError):pass
  try:srv=ThreadingHTTPServer(('127.0.0.1',11434),Handler)
  except OSError:self.skipTest('fake Ollama port occupied; no real API call made')
  srv.daemon_threads=True
  th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
  try:
   with self.assertRaises(TimeoutError):lab.bounded('/api/chat',{},1,heartbeat=False)
   self.assertTrue(state['called'].is_set())
   state['mode']='400'
   with self.assertRaises(lab.ApiError) as e:lab.bounded('/api/chat',{},4)
   self.assertEqual(e.exception.status,400);self.assertTrue(v.context_overflow(e.exception))
   state['mode']='sleep'
   with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock):
    r=self.runner(d)
    def req(p,b=None,timeout=30):
     return lab.bounded(p,b,timeout) if p=='/api/chat' else self.mock(p,b,timeout)
    with patch.object(r,'req',side_effect=req),patch.object(v,'request_timeout',return_value=1):
     with self.assertRaisesRegex(RuntimeError,'Final checkpoint saved'):r.group('timeout','G',[C['D01']])
    self.assertEqual(next(iter(r.rows.values()))['attempt']['status'],'model_timeout')
    z=self.runner(d)
    with patch.object(z,'req',side_effect=self.mock) as calls:z.group('timeout','G',[C['D01']])
    self.assertFalse(any(c.args[0]=='/api/chat' for c in calls.call_args_list))
  finally:srv.shutdown();srv.server_close();th.join(timeout=2)

 def test_manifest_env_resume(self):
  import os
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=self.mock):
   with patch.dict(os.environ,{'OLLAMA_NUM_PARALLEL':'1'}):r=self.runner(d)
   with patch.dict(os.environ,{'OLLAMA_NUM_PARALLEL':'2'}):z=self.runner(d)
   self.assertEqual(r.manifest,z.manifest)
   self.assertTrue(any('client_env_changed' in e for e in z.events))

 def test_smoke_quality_rejects_empty_and_traps(self):
  m={'pending':0,'schema_complete':1,'planned':1,'available':12,'cases':12,'taxonomy':{},'f1':0,'critical_fp':0}
  p={i:[] for i in v.SMOKE_IDS};q=v.smoke_quality(m,p)
  self.assertFalse(q['f1_minimum']);self.assertFalse(q['reply'])
  p['D18']=[fact('age','22')];p['H45']=[fact('age','19')]
  m['f1']=.8;q=v.smoke_quality(m,p)
  self.assertFalse(q['forwarded_profile']);self.assertFalse(q['empty_traps'])

 def test_full_smoke_empty_model_fails(self):
  def empty(p,b=None,timeout=30):
   if p!='/api/chat':return self.mock(p,b,timeout)
   inp=json.loads(b['messages'][1]['content'])
   if b['options']['num_ctx']==4096 and len(b['messages'][1]['content'])>12000:
    raise lab.ApiError(400,'prompt too long')
   if isinstance(inp,list):return response({'items':[{'id':x['id'],'facts':[]} for x in inp]})
   return response({k:{f['idx']:'no' for f in x['candidates']} if isinstance(x,dict) else [] for k,x in inp.items()})
  with tempfile.TemporaryDirectory() as d,patch.object(v.Runner,'req',side_effect=empty):
   r=self.runner(d);r.stage();self.assertFalse(r.smoke_checks['automatic_pass'])
   self.assertFalse(r.smoke_checks['smoke_G_1']['f1_minimum'])


 def test_N14_patterns_json_safe(self):
  import probe_v1012 as p
  c=C['D01']
  for model in v.MODELS:
   for mode in ('typed','open','verify'):
    prior={c['id']:[fact()]} if mode=='verify' else None
    v.lint_patterns(v.payload(model,[c],4096,mode=mode,prior=prior)['format'])
   v.lint_patterns(p.grammar_body(model)['format'])
   for _,body,_ in p.grammar_subprobes(model):v.lint_patterns(body['format'])
  for bad in ('^[^? ].*$','.*','[^x]+',r'\d+'):
   with self.assertRaises(ValueError):v.lint_patterns({'items':{'pattern':bad}})
  free=[a['properties']['v'] for a in v.fact_schema(c,'typed')['anyOf'] if a['properties']['v'].get('maxLength')==65]
  self.assertEqual(len(free),7)
  self.assertTrue(all(x=={'type':'string','minLength':1,'maxLength':65} for x in free))
  for value in ('? unknown',' leading','x'*65,'', 'line\nbreak','x\ry','x\ty','x\x00y','x\x7fy'):
   self.assertFalse(v.structured_value_ok(fact('name',value)))
  self.assertTrue(v.structured_value_ok(fact('name','x'*64)))
  self.assertTrue(v.structured_value_ok(fact('name','Орися')))
  self.assertTrue(v.structured_value_ok(fact('name','?','unknown')))
 def test_R2_payload_lints(self):
  with patch.dict(v.PAT,{'age':'^[^? ].*$'}):
   with self.assertRaisesRegex(ValueError,'Unreviewed'):v.payload('G',[C['D01']],4096)
 def test_N15_subprobes(self):
  import probe_v1012 as p
  expected={'a':'1234','date':'1999','g':'21+2','r':'agent','t':2,'text':'ok',
            'u':{'v':'?','s':'unknown'},'x':{'y':{'z':'agent'}},'c':'агентка'}
  items=list(p.grammar_subprobes('G'));self.assertEqual(len(items),9)
  for name,body,check in items:
   key=next(iter(body['format']['properties']))
   self.assertTrue(check(response({key:expected[key]})),name)
   self.assertFalse(check(response({key:expected[key],'extra':1})),name)
   self.assertFalse(check({**response({key:expected[key]}),'done_reason':'length'}),name)
 def test_N15_reports_failures(self):
  import probe_v1012 as p
  full={'a':'1234','date':'1999','g':'21+2','r':'agent','t':2,'text':'ok','u':{'v':'?','s':'unknown'}}
  def fake(model,body):
   keys=body['format']['required']
   data=full if len(keys)>1 else {keys[0]:full.get(keys[0],{'y':{'z':'agent'}} if keys[0]=='x' else 'агентка')}
   if keys==['text']:data={'text':''}
   return {'response':response(data)}
  with patch.object(p,'run_chat',side_effect=fake):
   row=p.run_phase('G','grammar')
  self.assertTrue(row['combined_pass']);self.assertFalse(row['pass'])
  self.assertFalse(row['subprobes']['text']['pass'])
 def test_probe_grammar(self):
  import probe_v1012 as p
  data={'a':'1234','date':'1999-01','g':'21+2','r':'agent','t':2,'text':'valid','u':{'v':'?','s':'unknown'}}
  self.assertTrue(p.grammar_ok(response(data)))
  for bad in ({'a':'abcd'},{'r':'агентка'},{'t':True},{'text':''},{'u':{'v':'?','s':'now'}}):
   self.assertFalse(p.grammar_ok(response({**data,**bad})))
  self.assertFalse(p.grammar_body('G')['truncate'])
  self.assertFalse(p.grammar_body('Q')['shift'])

 def test_probe_overflow_phase(self):
  import probe_v1012 as p
  with patch.object(lab,'bounded',side_effect=lab.ApiError(400,'the prompt is too long')):
   self.assertTrue(p.run_phase('G','overflow')['pass'])
  with patch.object(lab,'bounded',return_value=response({'ok':'yes'})):
   self.assertFalse(p.run_phase('G','overflow')['pass'])

 def test_probe_gate_requires_exact_reports(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'Required live probe missing'):v.load_probe_gate(d)
   for m,name in v.MODELS.items():
    for suffix,phases in [('quick',['grammar','overflow']),('calibration',['calibration']),('verify',['verify']),('legacy',['legacy'])]:
     report={'version':v.VERSION,'schema_protocol':v.SCHEMA_PROTOCOL,'ollama':'0.40.21','model':name,
             'digest':lab.REFERENCE['models'][name],'source_hashes':v.source_hashes(),'pass':True,
             'phases':{x:{'pass':True} for x in phases}}
     if suffix=='quick':
      report['phases']['grammar'].update(combined_pass=True,subprobes={k:{'pass':True} for k in ('a','date','g','r','t','text','u','nested','utf8')})
     if suffix=='calibration':
      report['phases']['calibration'].update(response={'prompt_eval_count':7600},request_sha256=v.request_hash(v.payload(m,[lab.stress_cases()[-1]],v.WORK_CTX)))
     lab.save(Path(d)/(m+'-'+suffix+'.json'),report)
   gate=v.load_probe_gate(d);self.assertEqual(gate['G']['L08_prompt_count'],7600)
   self.assertTrue(v.calibration_match(7700,7600));self.assertFalse(v.calibration_match(4098,7600))
   self.assertFalse(v.calibration_match(None,7600))
   file=Path(d)/'Q-quick.json';report=lab.load(file)
   original=json.loads(json.dumps(report));del report['phases']['grammar']['subprobes']['text'];lab.save(file,report)
   with self.assertRaisesRegex(ValueError,'incompatible grammar'):v.load_probe_gate(d)
   report=original;report['digest']='wrong';lab.save(file,report)
   with self.assertRaisesRegex(ValueError,'incompatible'):v.load_probe_gate(d)

 def test_N3_r_native_context_error(self):
  message='request (7123 tokens) exceeds the available context size (4096 tokens)'
  for status in (400,422):
   self.assertTrue(v.context_overflow(lab.ApiError(status,message)))
  self.assertFalse(v.context_overflow(lab.ApiError(503,message)))
  self.assertFalse(v.context_overflow(lab.ApiError(400,'invalid model')))
  import probe_v1012 as p
  with patch.object(lab,'bounded',side_effect=lab.ApiError(400,message)):
   self.assertTrue(p.run_phase('G','overflow')['pass'])

 def test_P_1_matching_context(self):
  import probe_v1012 as p
  for model in v.MODELS:
   with patch.object(lab,'bounded',side_effect=lab.ApiError(400,'prompt too long')) as req:
    result=p.run_phase(model,'overflow')
   body=req.call_args.args[1]
   self.assertEqual(body['options']['num_ctx'],4096)
   self.assertEqual(body['options']['num_ctx'],p.grammar_body(model)['options']['num_ctx'])
   self.assertFalse(body['truncate']);self.assertFalse(body['shift'])
   self.assertTrue(result['pass'])

 def test_P_2_memory_snapshots(self):
  import probe_v1012 as p
  before={'available_GiB':20.0};after={'available_GiB':4.0}
  for outcome in (response({'ok':'yes'}),lab.ApiError(400,'prompt too long'),TimeoutError('deadline'),RuntimeError('worker failed')):
   order=[]
   def memory():
    order.append('memory')
    return before if len(order)==1 else after
   def request(*args,**kwargs):
    order.append('request')
    if isinstance(outcome,Exception):raise outcome
    return outcome
   with patch.object(p.baseline,'memory',side_effect=memory),patch.object(lab,'bounded',side_effect=request):
    result=p.run_chat('G',p.grammar_body('G'))
   self.assertEqual(order,['memory','request','memory'])
   self.assertEqual(result['memory_before'],before);self.assertEqual(result['memory_after'],after)
  with patch.object(p.baseline,'memory',return_value=None),patch.object(lab,'bounded',return_value=response({})):
   result=p.run_chat('G',p.grammar_body('G'))
   self.assertIsNone(result['memory_before']);self.assertIsNone(result['memory_after'])

if __name__=='__main__':unittest.main(verbosity=2)
