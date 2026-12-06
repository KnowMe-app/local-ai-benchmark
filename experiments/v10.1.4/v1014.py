#!/usr/bin/env python3
"""Finite, synthetic-only semantic comparison. Not a smoke/night/CRM approval."""
import argparse, hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / 'v10.1.3'
PIN = '0fc61fdff6ba66d92a826b7d4138d3f1ed25f735'
VERSION = 'v10.1.4-semantic-1'
BATCHES = (1, 2, 4, 8)
ARMS = ('baseline', 'A', 'B', 'C')
RULES = """
Перевір кожне твердження окремо, включно з його запереченням та джерелом.
Ім'я і прізвище — окремі поля; не домислюй відсутню частину.
Кількість власних дітей, усіх пологів і кесаревих розтинів — різні поля.
Поточна кількість дітей має now, навіть якщо народження було в минулому.
Наявність операції не доводить її точну кількість. unknown стосується лише
того показника, про який автор прямо каже, що не знає або не пам'ятає.
Дата останньої події потребує підтвердження, що вона саме остання.
Не виводь афіліацію з назви організації, питання про неї чи запереченого зв'язку.
Цитати, пересланий текст і назви матеріалів не є самозвітом автора.
Коли доказів недостатньо, пропусти факт; перевір це для кожного id незалежно.
"""

def git_blob(path):
    data = path.read_bytes()
    return hashlib.sha1(('blob %d\0' % len(data)).encode() + data).hexdigest()

if git_blob(BASE / 'v1013.py') != PIN:
    raise ValueError('Frozen V10.1.3 runner differs')
sys.path.insert(0, str(BASE))
import v1013 as v
lab = v.lab
v.source_hashes()

def extraction(cs, improved=False):
    b = v.payload('G', cs, 4096)
    if improved:
        b['messages'][0]['content'] += '\n' + RULES
    return b

def verification(cs, prior):
    # Same verifier for B and C; isolate each source case at execution time.
    return v.payload('G', cs, 4096, mode='verify', prior=prior)

def filter_case(facts, verdict, complete):
    """No new facts, no corrections or promotion of unclear; fail closed."""
    if not complete or not isinstance(verdict, dict) or set(verdict) != {v.verdict_key(i) for i in range(len(facts))}:
        return [], False
    if any(x not in ('yes','no','unclear') for x in verdict.values()):
        return [], False
    return [f for i,f in enumerate(facts) if verdict[v.verdict_key(i)] == 'yes'], True

MARITAL = {'розлучена':'divorced','разведена':'divorced',
           'заміжня':'married','замужем':'married','одружена':'married',
           'незаміжня':'single','не замужем':'single','вдова':'widowed'}

def legacy_diagnostic(response, cs):
    # Preserve original response. Only exact, reviewed categorical aliases.
    strict = v.classify(response, cs, 4096, 'legacy')
    changes = []
    def unique(pairs):
        d = {}
        for k,val in pairs:
            if k in d: raise ValueError('duplicate key')
            d[k] = val
        return d
    def reject_constant(x):
        raise ValueError('non-JSON constant')
    try:
        d = json.loads(response['message']['content'], object_pairs_hook=unique, parse_constant=reject_constant)
        for item in d['items']:
            for f in item['facts']:
                if f.get('k') == 'marital' and f.get('s') != 'unknown' and isinstance(f.get('v'),str):
                    val = MARITAL.get(f['v'].strip().casefold())
                    if val:
                        changes.append({'id':item['id'],'from':f['v'],'to':val})
                        f['v'] = val
        replacement = {**response,'message':{**response['message'],'content':json.dumps(d,ensure_ascii=False)}}
        normalized = v.classify(replacement,cs,4096,'legacy')
    except (KeyError,TypeError,ValueError,AttributeError):
        normalized = strict
        changes = []
    return {'strict':strict,'normalized':normalized,'changes':changes}

def disjoint(out, probe):
    out, probe = out.resolve(), probe.resolve()
    repo = ROOT.parent.parent
    if out == repo or repo in out.parents or out == probe or out in probe.parents or probe in out.parents:
        raise ValueError('Output must be outside repository and disjoint from probes')
    return out

def summary(cs, pred, available, seconds, technical_ok):
    rows = {c['id']:v.score(c,pred.get(c['id'],[]),c['id'] in available) for c in cs}
    m = lab.aggregate(list(rows.values()))
    m.update(seconds=seconds,technical_ok=technical_ok,case_scores=rows,
             empty_false_positives=sum(s['fp'] for s in rows.values() if not s['expected']))
    m['regression_thresholds_met'] = bool(technical_ok and m['available']==len(cs) and
        (m['f1'] or 0)>=.60 and m['critical_fp']<=1 and m['empty_false_positives']==0)
    return m

class Experiment:
    def __init__(self, out, hours, gate):
        self.out=out
        self.clock=lab.Clock(hours)
        self.rows={}
        self.metrics={}
        self.cs=[{c['id']:c for c in v.cases.CASES}[i] for i in v.SMOKE_IDS]
        version=self.req('/api/version')['version']
        tags=self.req('/api/tags')['models']
        digest=next((t.get('digest') for t in tags if t.get('name',t.get('model'))==v.MODELS['G']),None)
        if version!='0.40.21' or digest!=lab.REFERENCE['models'][v.MODELS['G']]:
            raise ValueError('Ollama version or Gemma digest mismatch')
        self.check_active()
        show=self.req('/api/show',{'model':v.MODELS['G']})
        manifest={'version':VERSION,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'parent_blob':PIN,'probe_sources':v.source_hashes(),'probe_gate':gate,
                  'model':v.MODELS['G'],'digest':digest,'ollama':version,
                  'model_show_hash':lab.sha({k:show.get(k) for k in ('template','parameters','details')}),
                  'cases_hash':lab.sha(self.cs),'batches':list(BATCHES),'arms':list(ARMS),
                  'scope':'inspected synthetic regression only'}
        p=out/'manifest.json'
        if p.exists():
            if lab.load(p)!=manifest:raise ValueError('Manifest mismatch; use new output directory')
        else:
            if any(x.name!='run.lock' for x in out.iterdir()):raise ValueError('New output directory must be empty')
            v.save(p,manifest)
        self.manifest=manifest

    def req(self,path,body=None,timeout=30):
        if self.clock.left()<timeout+3:raise lab.Budget('insufficient request budget')
        return lab.bounded(path,body,timeout,heartbeat=path=='/api/chat')

    def check_active(self):
        if any(t.get('name',t.get('model'))!=v.MODELS['G'] for t in self.req('/api/ps')['models']):
            raise RuntimeError('Other model loaded; stop externally')

    def job(self, name, cs, body, mode='typed', prior=None, legacy=False):
        key=v.job_key(name,body)
        path=self.out/'jobs'/(key+'.json')
        ids=[c['id'] for c in cs]
        if path.exists():
            row=lab.load(path)
            if not v.valid_row(row,key) or row['request_sha256']!=v.request_hash(body) or row['ids']!=ids or row['group']!=name:
                raise ValueError('Checkpoint mismatch; preserve original and inspect')
            self.rows[key]=row
            return row['attempt']
        timeout=v.request_timeout('G',body)
        if self.clock.left()<timeout+120:raise lab.Budget('insufficient full job budget')
        if body['model']!=v.MODELS['G']:raise ValueError('Gemma only')
        self.check_active()
        lab.log(name+' '+','.join(ids))
        start=time.monotonic()
        # Transport/timeout failures are not silently scored or retried. Stop and inspect server.
        response=self.req('/api/chat',body,timeout)
        attempt=(legacy_diagnostic(response,cs) if legacy else v.classify(response,cs,4096,mode=mode,prior=prior))
        attempt.update(seconds=round(time.monotonic()-start,3),timeout=timeout,memory_after=v.baseline.memory())
        row=v.sealed({'key':key,'request_sha256':v.request_hash(body),'group':name,
                      'ids':ids,'final':True,'attempt':attempt})
        v.save(path,row)
        self.rows[key]=row
        lab.log('  '+(attempt['strict']['status'] if legacy else attempt['status']))
        return attempt

    def run_pair(self, batch, improved):
        arm='A' if improved else 'baseline'
        pred={};available=set();total=0.;ok=True
        for cs in lab.split_batches(self.cs,batch):
            x=self.job('%s_%d'%(arm,batch),cs,extraction(cs,improved))
            total+=x['seconds']
            ok=ok and x['status']=='ok' and x['schema_complete'] and x['generation_complete']
            if x['status']=='ok':
                pred.update(x['parsed']);available.update(x['parsed'])
        self.metrics['%s_%d'%(arm,batch)]=summary(self.cs,pred,available,total,ok)
        self.export()
        after={};verified=set();elapsed=total;verify_ok=ok;verdicts={}
        for c in self.cs:
            i=c['id']
            if i not in available:continue
            facts=pred[i]
            if not facts:
                after[i]=[];verified.add(i);continue
            prior={i:facts}
            x=self.job('%s_verify_%d'%(arm,batch),[c],verification([c],prior),'verify',prior)
            elapsed+=x['seconds']
            verdict=x['parsed'].get(i)
            fs,complete=filter_case(facts,verdict,x['status']=='ok' and x['schema_complete'] and x['generation_complete'])
            verdicts[i]=verdict
            verify_ok=verify_ok and complete
            if complete:after[i]=fs;verified.add(i)
        name='C' if improved else 'B'
        self.metrics['%s_%d'%(name,batch)]={**summary(self.cs,after,verified,elapsed,verify_ok),
             'verification_seconds':elapsed-total,'verdicts':verdicts,
             'before_arm':'%s_%d'%(arm,batch)}
        self.export()

    def stage(self):
        for batch in BATCHES:
            for improved in (False,True):
                self.run_pair(batch,improved)
        cs=self.cs[:2]
        self.legacy=self.job('legacy_alias_diagnostic',cs,v.payload('G',cs,4096,'legacy'),legacy=True)
        for key in ('strict','normalized'):
            a=self.legacy[key]
            self.legacy[key+'_metrics']=summary(cs,a['parsed'],set(a['parsed']),self.legacy['seconds'],a['status']=='ok')
        self.export()

    def export(self):
        v.save(self.out/'v1014_report.json',{'version':VERSION,'manifest':self.manifest,
            'metrics':self.metrics,'results':list(self.rows.values()),'legacy':getattr(self,'legacy',None),
            'complete':len(self.metrics)==16 and hasattr(self,'legacy'),
            'note':'Inspected regression only. No selection, independent accuracy claim, smoke/night/CRM approval. Verification cannot recover omissions.'})

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--probe-dir',type=Path,required=True)
    p.add_argument('--hours',type=float,default=3)
    for flag in ('audit-approved','storage-checked','server-checked'):
        p.add_argument('--'+flag,action='store_true')
    a=p.parse_args()
    if not (a.audit_approved and a.storage_checked and a.server_checked):
        raise ValueError('Independent audit and owner storage/server attestations required')
    if not .01<=a.hours<=24:raise ValueError('hours out of range')
    out=disjoint(a.out,a.probe_dir)
    gate=v.load_probe_gate(a.probe_dir)
    with lab.lock(out/'run.lock'),lab.awake():
        r=Experiment(out,a.hours,gate)
        try:r.stage()
        finally:r.export()
    print('Comparison complete; review v1014_report.json; no smoke/night/CRM approval',flush=True)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (lab.Budget,KeyboardInterrupt):
        print('Paused; ensure previous inference ended before repeating identical command',flush=True)
        raise SystemExit(3)
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,TimeoutError) as e:
        print('STOP: '+str(e),file=sys.stderr)
        raise SystemExit(2)
