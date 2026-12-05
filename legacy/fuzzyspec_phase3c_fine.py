"""Phase 3C: fine offset-slot search, reusing verified Phase 3B CST functions.
--limit counts new designs (1..40), excluding three replay checks.
"""
import argparse, csv, json, logging, sys, zipfile
from pathlib import Path
import fuzzyspec_phase3b_refine as r
import fuzzyspec_phase1b as b
import fuzzyspec_phase2_pilot as p

PARENT = b.ROOT/'07_experiments'/'phase3b_refine_20261203_020837_445680'
REPLAYS = (9,13,17)
N = 40

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def candidates(d, old):
    x = -d['patch_w_mm']/4
    def a(depth,width,center):
        return dict(depth_mm=round(depth,9),width_mm=round(width,9),center_x_mm=round(center,9))
    first=a(22.5,1.75,x)
    new=[first]
    for depth in (20.5,21.5,22.5):
        for width in (1.25,1.75,2.5,3.25):
            for center in (x,x-1.25,x-2.5):
                q=a(depth,width,center)
                if q!=first: new.append(q)
    for depth in (18.5,19.5):
        for width in (3,3.75): new.append(a(depth,width,x-2.5))
    assert len(new)==N and len({tuple(q.values()) for q in new})==N
    if any(q in old for q in new): raise ValueError('Duplicate parent geometry')
    for q in new: r.bounds(d,q)
    return new

def rank_key(q):
    return (max(q['violation_B1_db'],q['violation_B2_db']),q['violation_B1_db']+q['violation_B2_db'],max(q['worst_B1_db'],q['worst_B2_db']))

def load_parent(parent):
    m=read(parent/'manifest.json')
    if m['version']!='3B-offset-v1' or m['bands']!=[list(x) for x in p.BANDS]: raise ValueError('Unexpected parent manifest')
    if m['script_sha']!=r.sha(Path(r.__file__)) or m['module_hashes']!={Path(t.__file__).name:r.sha(Path(t.__file__)) for t in (b,p)}: raise ValueError('Phase 3B or dependency script differs from original run')
    source=Path(m['source'])
    if m['hashes']!={n:r.sha(source/n) for n in ('history.vba.txt','design.json','s11.csv')}: raise ValueError('Baseline source mismatch')
    d=read(source/'design.json'); blocks=p.history_blocks(source/'history.vba.txt')
    summary=read(parent/'refinement_summary.json')
    if summary['completed']!=20 or summary['failed']!=0 or not read(parent/'replay_check.json')['passed']: raise ValueError('Phase 3B incomplete or replay failed')
    ref=summary['reference_case06']; prev=[]; hashes={}
    for i,a in enumerate(m['cases']):
        name=f'case_{i:02d}'; out=parent/name
        if read(out/'case_result.json')['status']!='OK': raise ValueError(f'{name} is not successful')
        design=read(out/'case_design.json')
        if design['design']!=d or design['slot']!=a: raise ValueError(f'{name} geometry mismatch')
        trace=out/'s11.csv'; hashes[name]=r.sha(trace)
        q=p.metrics(trace); q.update(r.nearby(trace)); q.update(case=name,**a,status='OK')
        r.assess(q,ref); prev.append(q)
    if len(prev)!=21: raise ValueError('Expected 21 parent traces')
    return m,d,blocks,ref,prev,hashes

def report(run,prev,ref,log):
    rows=[read(f) for f in sorted(run.glob('case_*/case_result.json'))]
    good=[q for q in rows if q['status']=='OK' and q['kind']=='new']
    old=prev[1:]; combined=old+good
    fields=list(dict.fromkeys(k for q in rows for k in q))
    tmp=run/'fine_results.csv.tmp'
    with tmp.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    tmp.replace(run/'fine_results.csv')
    def labeled(q): return dict(q,phase='3C' if q.get('kind')=='new' else '3B')
    def counts(g):
        return dict(completed=len(g),B1_preserved=sum(q['B1_preserved'] for q in g),B2_improved=sum(q['B2_improved'] for q in g),cross_band_damage=sum(q['tradeoff'] for q in g),joint_success=sum(q['joint_success'] for q in g))
    preserve=[q for q in combined if q['B1_preserved']]
    summary=dict(planned=N,**counts(good),failed=sum(q['status']!='OK' for q in rows),
        replay_passed=sum(q.get('replay_passed',False) for q in rows),parent_recomputed=counts(old),
        reference_case06=ref,band_windows_GHz=p.BANDS,
        best_combined=[labeled(q) for q in sorted(combined,key=rank_key)[:5]],
        best_preserving_B1=[labeled(q) for q in sorted(preserve,key=lambda q:q['worst_B2_db'])[:5]],
        note='Exploratory search; flags relative to Phase 3A Case 06. Whole-band metric uses sampled trace and interpolated endpoints. No mesh or radiation validation.')
    p.dump(run/'fine_summary.json',summary)
    log.info('FINE: %d/%d new | %d preserve B1 | %d B2 improvements | %d tradeoffs | %d joint successes',len(good),N,summary['B1_preserved'],summary['B2_improved'],summary['cross_band_damage'],summary['joint_success'])
    return summary

def plots(run,parent,prev,summary):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    new=[read(f) for f in sorted(run.glob('case_*/case_result.json'))]
    new=[q for q in new if q['status']=='OK' and q['kind']=='new']
    fig,ax=plt.subplots(figsize=(8,6))
    for group,label in ((prev[1:],'Phase 3B'),(new,'Phase 3C')):
        if group: ax.scatter([q['worst_B1_db'] for q in group],[q['worst_B2_db'] for q in group],label=label)
    ax.axvline(-10,ls='--'); ax.axhline(-10,ls='--'); ax.set(xlabel='Worst S11 in Band 1 (dB)',ylabel='Worst S11 in Band 2 (dB)'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'fine_tradeoffs.png',dpi=200); plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,5))
    for q in summary['best_combined'][:3]:
        folder=run if q['phase']=='3C' else parent
        f,db=p.load_trace(folder/q['case']/'s11.csv'); ax.plot(f,db,label=q['phase']+' '+q['case'])
    for lo,hi in p.BANDS: ax.axvspan(lo,hi,alpha=.15)
    ax.axhline(-10,ls='--'); ax.set(xlim=(2.5,4.3),xlabel='Frequency (GHz)',ylabel='S11 (dB)'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'fine_spectra.png',dpi=200); plt.close(fig)

def export(run,parent):
    path=b.ROOT/('Phase3C_FINAL_Results_'+r.stamp()+'.zip')
    allowed={'.csv','.json','.png','.txt','.log'}
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for f in run.iterdir():
            if f.is_file() and f.suffix in allowed: z.write(f,f.name)
        for folder in sorted(run.glob('case_*')):
            for f in folder.iterdir():
                if f.is_file() and f.suffix in allowed: z.write(f,f.relative_to(run).as_posix())
        for name in ('manifest.json','refinement_summary.json','refinement_results.csv','replay_check.json'):
            f=parent/name
            if f.is_file(): z.write(f,'phase3b_parent/'+name)
        for folder in sorted(parent.glob('case_*')):
            for name in ('s11.csv','case_design.json','case_result.json'):
                f=folder/name
                if f.is_file(): z.write(f,'phase3b_parent/'+folder.name+'/'+name)
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None: raise RuntimeError('ZIP integrity check failed')
    return path

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--limit',type=int,default=1); ap.add_argument('--resume',type=Path); ap.add_argument('--parent',type=Path,default=PARENT); ap.add_argument('--audit-only',action='store_true'); args=ap.parse_args()
    if not 1<=args.limit<=N: ap.error('--limit must be 1..40')
    parent=args.parent.resolve(); m,d,blocks,ref,prev,hashes=load_parent(parent)
    new=candidates(d,m['cases']); tasks=[dict(kind='replay',parent_case=i,slot=m['cases'][i]) for i in REPLAYS]+[dict(kind='new',parent_case=None,slot=a) for a in new]
    config=dict(version='3C-fine-v1',parent=str(parent),parent_manifest_sha=r.sha(parent/'manifest.json'),parent_trace_hashes=hashes,script_sha=r.sha(Path(__file__)),tasks=tasks,bands=m['bands'])
    if args.audit_only:
        print(json.dumps(dict(parent_verified=True,planned_new=N,replays=len(REPLAYS),tasks=tasks),indent=2)); return 0
    run=args.resume.resolve() if args.resume else b.ROOT/'07_experiments'/('phase3c_fine_'+r.stamp())
    if args.resume:
        if read(run/'manifest.json')!=config: raise ValueError('Resume manifest mismatch; do not mix versions')
    else:
        run.mkdir(parents=True,exist_ok=False); p.dump(run/'manifest.json',config)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(run/'fine.log',encoding='utf-8')]); log=logging.getLogger('FuzzySpec3C')
    log.info('RUN DIRECTORY: %s',run)
    for i,t in enumerate(tasks[:len(REPLAYS)+args.limit]):
        label=f'case_{i:02d}'; out=run/label; result=out/'case_result.json'; a=t['slot']
        if result.exists() and read(result)['status']=='OK':
            q=read(result); log.info('Skipping completed %s',label)
        else:
            if out.exists(): out.rename(run/f'failed_{label}_{r.stamp()}')
            log.info('Running %s | %s | %s',label,t['kind'],a)
            try:
                q=r.run_case(out,blocks,d,a,log); q.update(case=label,kind=t['kind'],parent_case=t['parent_case'],**a); r.assess(q,ref)
                if t['kind']=='replay':
                    old=prev[t['parent_case']]; diffs={k:abs(q[k]-old[k]) for k in r.KEYS}
                    f0,db0=p.load_trace(parent/old['case']/'s11.csv'); f1,db1=p.load_trace(out/'s11.csv')
                    import numpy as np
                    mask=(f0>=2.7)&(f0<=4.2); rms=float(np.sqrt(np.mean((db0[mask]-np.interp(f0[mask],f1,db1))**2)))
                    q.update(replay_passed=bool(max(diffs.values())<=0.5 and rms<=1.0),replay_max_metric_delta_db=max(diffs.values()),replay_spectral_rmse_db=rms)
                if t['kind']=='replay' and not q['replay_passed']: q['status']='REPLAY_FAILED'
                p.dump(result,q)
            except Exception as e:
                log.exception('Failed %s; resolve error and resume.',label); out.mkdir(exist_ok=True); p.dump(result,dict(case=label,kind=t['kind'],status='FAILED',error=str(e),**a)); report(run,prev,ref,log); return 1
        if t['kind']=='replay' and not q.get('replay_passed',False):
            log.error('Replay failed for parent case %s; no new cases should run. Inspect %s',t['parent_case'],result); report(run,prev,ref,log); return 2
        if t['kind']=='replay': log.info('REPLAY PASSED | Phase 3B case_%02d',t['parent_case'])
        summary=report(run,prev,ref,log)
    plots(run,parent,prev,summary)
    if summary['completed']==N and summary['failed']==0 and summary['replay_passed']==len(REPLAYS): log.info('FINAL ZIP: %s',export(run,parent))
    else: log.info('PARTIAL RUN: %d/%d new. Resume using --limit 40 --resume "%s"',summary['completed'],N,run)
    log.info('PHASE 3C RUN COMPLETE | %s',run); return 0

if __name__=='__main__': sys.exit(main())
