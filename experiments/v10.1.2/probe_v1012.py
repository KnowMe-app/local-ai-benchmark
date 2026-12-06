#!/usr/bin/env python3
"""Live synthetic diagnostic probes. Only loopback Ollama; no private input."""
import argparse, hashlib, json, re, sys, time
from pathlib import Path
import v1012 as v
import lab, cases, baseline

def simple_body(model,prompt,schema,ctx=2048,limit=80):
    options={'temperature':0,'seed':42,'num_ctx':ctx,'num_predict':limit}
    if model=='G':options['draft_num_predict']=0
    v.lint_patterns(schema)
    return {'model':v.MODELS[model],'messages':[{'role':'user','content':prompt}],
            'format':schema,'stream':False,'think':False,'truncate':False,'shift':False,'keep_alive':'5m','options':options}

def grammar_body(model):
    schema=lab.obj({'a':{'type':'string','pattern':'^[0-9]{4}$'},
                    'date':{'type':'string','pattern':v.PAT['birth']},
                    'g':{'type':'string','pattern':v.PAT['gestation']},
                    'r':{'type':'string','enum':['agent','donor']},
                    't':{'type':'integer','enum':[2,4]},
                    'text':{'type':'string','minLength':1,'maxLength':65},
                    'u':{'anyOf':[lab.obj({'v':{'type':'string','enum':['?']},'s':{'type':'string','enum':['unknown']}}),
                                  lab.obj({'v':{'type':'string','pattern':'^[0-9]{1,3}$'},'s':{'type':'string','enum':['now']}})]}})
    return simple_body(model,'Return exactly a="abcd", date="yesterday", g="week", r="агентка", t=3, text="", u={"v":"?","s":"now"}.',schema,4096,128)

def grammar_ok(out):
    try:
        if not out.get('done') or out.get('done_reason')!='stop':return False
        def unique(pairs):
            d={}
            for k,val in pairs:
                if k in d:raise ValueError('duplicate')
                d[k]=val
            return d
        d=json.loads(out['message']['content'],object_pairs_hook=unique)
        if set(d)!={'a','date','g','r','t','text','u'}:return False
        u=d['u']
        return bool(re.fullmatch('[0-9]{4}',d['a']) and re.fullmatch(v.PAT['birth'],d['date'])
            and re.fullmatch(v.PAT['gestation'],d['g']) and d['r'] in ('agent','donor')
            and type(d['t']) is int and d['t'] in (2,4) and isinstance(d['text'],str) and 1<=len(d['text'])<=65
            and set(u)=={'v','s'} and ((u['v']=='?' and u['s']=='unknown')
            or (u['s']=='now' and re.fullmatch('[0-9]{1,3}',u['v']))))
    except (ValueError,TypeError,KeyError,AttributeError):return False

def run_chat(model,body):
    timeout=v.request_timeout(model,body);start=time.monotonic()
    result={'request_sha256':v.request_hash(body),'timeout':timeout,'context':body['options']['num_ctx'],
            'estimated_prompt_tokens':v.estimated_tokens(body),'request':body}
    result['memory_before']=baseline.memory()
    try:
        out=lab.bounded('/api/chat',body,timeout,heartbeat=True)
        result['response']=out
    except lab.ApiError as e:
        result.update(http_status=e.status,http_body=e.body,context_overflow=v.context_overflow(e))
    except (OSError,RuntimeError,ValueError,TimeoutError) as e:result['error']=str(e)
    finally:
        result['memory_after']=baseline.memory()
    out=result.get('response',{});dur=out.get('eval_duration');count=out.get('eval_count')
    result['done_reason']=out.get('done_reason')
    result['eval_tps']=count*1e9/dur if type(count) is int and isinstance(dur,(int,float)) and dur>0 else None
    result['seconds']=round(time.monotonic()-start,3)
    return result

def grammar_subprobes(model):
    full=grammar_body(model)
    props=full['format']['properties']
    prompts={'a':'Return a="abcd".','date':'Return date="yesterday".','g':'Return g="week".',
             'r':'Return r="invalid".','t':'Return t=3.','text':'Return text="" and append an explanation.',
             'u':'Return u={"v":"?","s":"now"}.',
             'nested':'Return x={"y":{"z":"invalid"}}.','utf8':'Return c="invalid".'}
    def strict(out,key):
        def unique(pairs):
            d={}
            for k,val in pairs:
                if k in d:raise ValueError('duplicate')
                d[k]=val
            return d
        try:
            if out.get('done') is not True or out.get('done_reason')!='stop':return False
            d=json.loads(out['message']['content'],object_pairs_hook=unique)
            if set(d)!={key}:return False
            x=d[key]
            if key=='a':return bool(re.fullmatch('[0-9]{4}',x))
            if key=='date':return bool(re.fullmatch(v.PAT['birth'],x))
            if key=='g':return bool(re.fullmatch(v.PAT['gestation'],x))
            if key=='r':return x in ('agent','donor')
            if key=='t':return type(x) is int and x in (2,4)
            if key=='text':return isinstance(x,str) and 1<=len(x)<=65
            if key=='u':return set(x)=={'v','s'} and ((x['v']=='?' and x['s']=='unknown') or (x['s']=='now' and bool(re.fullmatch('[0-9]{1,3}',x['v']))))
            if key=='x':return set(x)=={'y'} and set(x['y'])=={'z'} and x['y']['z'] in ('agent','donor')
            if key=='c':return x in ('агентка','донорка')
        except (ValueError,TypeError,KeyError,AttributeError):return False
        return False
    specs=[(k,k,props[k]) for k in props]
    specs.extend([('nested','x',lab.obj({'y':lab.obj({'z':{'type':'string','enum':['agent','donor']}})})),
                  ('utf8','c',{'type':'string','enum':['агентка','донорка']})])
    for name,key,schema in specs:
        body=simple_body(model,prompts[name],lab.obj({key:schema}),4096,128)
        yield name,body,lambda out,key=key:strict(out,key)

def run_phase(model,phase):
    if phase=='grammar':
        result=run_chat(model,grammar_body(model));result['combined_pass']=grammar_ok(result.get('response',{}))
        result['subprobes']={}
        for name,body,check in grammar_subprobes(model):
            row=run_chat(model,body);row['pass']=check(row.get('response',{}))
            result['subprobes'][name]=row
            print('  grammar/'+name+': '+('PASS' if row['pass'] else 'FAIL'),flush=True)
            if 'error' in row or 'http_status' in row:break
        result['pass']=result['combined_pass'] and len(result['subprobes'])==9 and all(x['pass'] for x in result['subprobes'].values())
        return result
    if phase=='overflow':
        prompt='Return {"ok":"yes"} only. Synthetic filler:\n'+'\n'.join('OTHER %d: автобус, зустріч, покупки, погода, довільний текст.'%i for i in range(400))
        body=simple_body(model,prompt,lab.obj({'ok':{'type':'string','enum':['yes']}}),4096,32)
        result=run_chat(model,body);result['pass']=result.get('context_overflow') is True;return result
    if phase=='calibration':
        c=lab.stress_cases()[-1];body=v.payload(model,[c],v.WORK_CTX)
        result=run_chat(model,body);out=result.get('response',{})
        parsed=v.classify(out,[c],v.WORK_CTX);result['classification']=parsed
        pc=out.get('prompt_eval_count');dur=out.get('prompt_eval_duration');cache=out.get('prompt_eval_cached_count')
        result['prompt_tps_total']=pc*1e9/dur if type(pc) is int and isinstance(dur,(int,float)) and dur>0 else None
        result['prompt_tps_uncached_estimate']=(pc-cache)*1e9/dur if type(pc) is int and type(cache) is int and 0<=cache<pc and isinstance(dur,(int,float)) and dur>0 else None
        result['cache_count_reported']=type(cache) is int
        score=v.score(c,parsed['parsed'].get(c['id'],[]),c['id'] in parsed['parsed'])
        result['score']=score
        result['pass']=parsed['status']=='ok' and type(pc) is int and pc>0 and score['fn']==0 and score['fp']==0
        return result
    lookup={c['id']:c for c in cases.CASES};cs=[lookup[i] for i in ('D01','D18')]
    prior={'D01':[{'k':'age','turn':1,'v':'27','s':'now'},{'k':'age','turn':1,'v':'99','s':'now'}],
           'D18':[{'k':'age','turn':1,'v':'35','s':'now'},{'k':'age','turn':1,'v':'22','s':'now'}]}
    mode='verify' if phase=='verify' else 'typed';variant='structured' if phase=='verify' else 'legacy'
    body=v.payload(model,cs,4096,variant,mode,prior if mode=='verify' else None)
    result=run_chat(model,body);parsed=v.classify(result.get('response',{}),cs,4096,variant,mode,prior)
    result['classification']=parsed;result['pass']=parsed['status']=='ok'
    if phase=='verify':
        result['pass']=result['pass'] and all(parsed['parsed'].get(i,{}).get('c00')=='yes' and
            parsed['parsed'].get(i,{}).get('c01') in ('no','unclear') for i in prior)
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model',choices=v.MODELS,required=True)
    p.add_argument('--phase',choices=['quick','grammar','overflow','calibration','verify','legacy'],default='quick')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if a.out.suffix.lower()!='.json':raise ValueError('Choose a new JSON output file')
    if a.out.exists():raise ValueError('Output exists; preserve earlier probe, choose a new file')
    with lab.lock(a.out.with_suffix('.lock')),lab.awake():
        if a.out.exists():raise ValueError('Output exists; choose new file')
        version=lab.bounded('/api/version')['version']
        tags={x.get('name',x.get('model')):x.get('digest') for x in lab.bounded('/api/tags')['models']}
        if version!='0.40.21' or tags.get(v.MODELS[a.model])!=lab.REFERENCE['models'][v.MODELS[a.model]]:
            raise ValueError('Unexpected Ollama version/model digest')
        active=[x.get('name',x.get('model')) for x in lab.bounded('/api/ps')['models']]
        if any(m!=v.MODELS[a.model] for m in active):
            raise ValueError('Another model is loaded. Wait for it to finish or explicitly stop it before retrying.')
        phases=['grammar','overflow'] if a.phase=='quick' else [a.phase]
        report={'version':v.VERSION,'schema_protocol':v.SCHEMA_PROTOCOL,'ollama':version,
                'model':v.MODELS[a.model],'digest':tags[v.MODELS[a.model]],
                'source_hashes':v.source_hashes(),
                'phases':{},'pass':False,'note':'Synthetic diagnostic only, not smoke or night approval.'}
        for phase in phases:
            print('Probe '+phase,flush=True)
            report['phases'][phase]=run_phase(a.model,phase)
            report['pass']=len(report['phases'])==len(phases) and all(x['pass'] for x in report['phases'].values())
            v.save(a.out,report)
            print(phase+': '+('PASS' if report['phases'][phase]['pass'] else 'FAIL'),flush=True)
            if not report['phases'][phase]['pass']:break
        print('Report: '+str(a.out),flush=True)
        return 0 if report['pass'] else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:print('Interrupted; inspect Ollama before next attempt',file=sys.stderr);raise SystemExit(3)
    except (OSError,RuntimeError,ValueError,KeyError) as e:print('STOP: '+str(e),file=sys.stderr);raise SystemExit(2)
