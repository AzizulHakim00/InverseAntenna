"""Phase 3D: controlled feed-inset screening. 3 replays + 15 new designs.
Uses verified Phase 1B/2/3B/3C modules. No existing projects are modified.
--limit counts new cases, --resume continues the exact run.
"""
import argparse, csv, json, logging, sys, time, zipfile
from pathlib import Path
import numpy as np
import fuzzyspec_phase1b as b
import fuzzyspec_phase2_pilot as p
import fuzzyspec_phase3b_refine as r
import fuzzyspec_phase3c_fine as c

PARENT=b.ROOT/'07_experiments'/'phase3c_fine_20261203_042129_314768'
SEEDS=(33,7,1) # 3C case_01 is exact replay of 3B case_13
INSETS=(8.,10.,12.,14.,16.)
N=15
EXPECTED_MANIFEST='af4e0003b3e79293abd2b07b2a39f2061858fb129bc1f87ec0ce19197c584a6b'
TRACE_SHA={33:'f8b709e21910d32618a72d818a76af495d64938c83322638d233ffcb6a6e4161',7:'e3e53311be625a70c4a075f1d35c52e83fad0644a48bc1cb2f26fd7532f5b785',1:'9609c0e8d8c135cc116235067ba157800f8800a010c0dfd1c5fc5bd5a73b7ca2'}
read=c.read

def geometry(d, slot, inset, blocks):
    """Rebuild four radiating bricks, preserve the rest of the history exactly."""
    d=dict(d,inset_mm=float(inset)); w,l,fw=(d[k] for k in ('patch_w_mm','patch_l_mm','feed_w_mm'))
    h,t=d['substrate_h_mm'],d['metal_t_mm']; y0=d['patch_y0_mm']; yi=y0+inset; top=y0+l
    g=fw/2+d['inset_gap_mm']; x=slot['center_x_mm']; sw=slot['width_mm']; dep=slot['depth_mm']; left,right=x-sw/2,x+sw/2; bottom=top-dep
    # Slot may extend below the inset junction longitudinally provided it is
    # laterally separated from the inset/feed and remains attached to metal.
    if not (0<inset<l-1 and 0<g<w/2-1 and 0<dep<l-1 and sw>0 and -w/2+1<left<right<w/2-1 and (right < -g-1 or left > g+1 or bottom > yi+1)):
        raise ValueError(f'Unsafe slot/inset combination: {slot}, {inset}')
    def metal(name,x0,x1,a,z): return b.brick(name,'Radiator','PEC',x0,x1,a,z,h,h+t)
    replacements={'Patch body':metal('PatchMain',-w/2,w/2,yi,top),'Patch left':metal('PatchLeft',-w/2,-g,y0,yi),'Patch right':metal('PatchRight',g,w/2,y0,yi),'Feed line':metal('Feed',-fw/2,fw/2,0,yi+0.05)}
    result=[]
    for label,txt in blocks:
        result.append((label,replacements.get(label,txt)))
        if label=='Join radiating metal':
            result.extend([('Create offset slot cutter',b.brick('OffsetSlot','PixelTools','PEC',left,right,bottom,top,h,h+t)),('Subtract offset slot','Solid.Subtract "Radiator:PatchMain", "PixelTools:OffsetSlot"')])
    return d,result,[left,right,bottom,top]

def load(parent):
    if r.sha(parent/'manifest.json')!=EXPECTED_MANIFEST: raise ValueError('Phase 3C manifest differs from uploaded archive')
    m=read(parent/'manifest.json'); s=read(parent/'fine_summary.json')
    if s['completed']!=40 or s['failed']!=0 or s['replay_passed']!=3: raise ValueError('Phase 3C incomplete')
    if m['script_sha']!=r.sha(Path(c.__file__)): raise ValueError('Phase 3C script changed')
    old=Path(m['parent']); pm,d,blocks,ref,prev,hashes=c.load_parent(old)
    if m['parent_manifest_sha']!=r.sha(old/'manifest.json') or m['parent_trace_hashes']!=hashes: raise ValueError('Phase 3B provenance mismatch')
    seeds={}
    for i in SEEDS:
        folder=parent/f'case_{i:02d}'; trace=folder/'s11.csv'; q=read(folder/'case_design.json'); result=read(folder/'case_result.json')
        if r.sha(trace)!=TRACE_SHA[i] or result['status']!='OK' or q['design']!=d or q['slot']!=m['tasks'][i]['slot']: raise ValueError(f'Seed {i} does not match archive')
        metrics=p.metrics(trace); metrics.update(r.nearby(trace)); seeds[i]=dict(slot=q['slot'],metrics=metrics)
    tasks=[dict(kind='replay',seed=i,inset_mm=d['inset_mm'],slot=seeds[i]['slot']) for i in SEEDS]
    # Interleave all three seed geometries at each inset. Start near baseline.
    for inset in (12.,10.,14.,8.,16.):
        for i in SEEDS: tasks.append(dict(kind='new',seed=i,inset_mm=inset,slot=seeds[i]['slot']))
    for t in tasks: geometry(d,t['slot'],t['inset_mm'],blocks)
    return d,blocks,ref,seeds,tasks

def simulate(out,d,blocks,t,log):
    out.mkdir(exist_ok=False); de=project=None; start=time.perf_counter(); path=out/'antenna.cst'
    adjusted,history,bounds=geometry(d,t['slot'],t['inset_mm'],blocks)
    p.dump(out/'case_design.json',dict(design=adjusted,slot=t['slot'],slot_bounds_mm=bounds,seed=t['seed'],note='Continuous slot; not a binary pixel mask'))
    try:
        de=p.ci.DesignEnvironment(); project=de.new_mws(); model=project.model3d
        for label,txt in history:
            with (out/'history.vba.txt').open('a',encoding='utf-8') as f: f.write(f"\n\n' {label}\n{txt}\n")
            model.add_to_history(label,txt)
        project.save(str(path),allow_overwrite=False)
        if not path.is_file() or path.stat().st_size==0: raise RuntimeError('CST save missing')
        runner=getattr(model,'run_solver',None)
        if runner is None: runner=project.modeler.run_solver
        if runner() is False: raise RuntimeError('Solver returned False')
        project.save(str(path),allow_overwrite=True); project.close(); project=None
        b.export_results(path,out,adjusted,log)
        row=p.metrics(out/'s11.csv'); row.update(r.nearby(out/'s11.csv')); row.update(status='OK',elapsed_s=round(time.perf_counter()-start,3)); return row
    finally:
        if project is not None:
            try: project.close()
            except Exception: log.warning('Project close failed',exc_info=True)
        if de is not None:
            try: de.close()
            except Exception: log.warning('Environment close failed',exc_info=True)

def rank(q): return (q['violation_B1_db']+q['violation_B2_db'],max(q['violation_B1_db'],q['violation_B2_db']),max(q['worst_B1_db'],q['worst_B2_db']))

def report(run,seeds,log):
    rows=[read(f) for f in sorted(run.glob('case_*/case_result.json'))]; good=[q for q in rows if q['status']=='OK' and q['kind']=='new']; preserve=[q for q in good if q['B1_preserved']]
    fields=list(dict.fromkeys(k for q in rows for k in q)); tmp=run/'feed_results.csv.tmp'
    with tmp.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    tmp.replace(run/'feed_results.csv')
    s=dict(planned=N,completed=len(good),failed=sum(q['status']!='OK' for q in rows),replay_passed=sum(q.get('replay_passed',False) for q in rows),B1_preserved=len(preserve),B2_improved=sum(q['B2_improved'] for q in good),cross_band_damage=sum(q['tradeoff'] for q in good),joint_success=sum(q['joint_success'] for q in good),best_total_violation=sorted(good,key=rank)[:5],best_preserving_B1=sorted(preserve,key=lambda q:q['worst_B2_db'])[:5],seed_metrics=seeds,band_windows_GHz=p.BANDS,note='Common-reference flags relative to 3A Case 06; seed deltas reported separately. No mesh or radiation validation.')
    p.dump(run/'feed_summary.json',s); log.info('FEED: %d/%d new | %d preserve B1 | %d joint successes',len(good),N,len(preserve),s['joint_success']); return s

def plots(run):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rows=[read(f) for f in sorted(run.glob('case_*/case_result.json'))]; rows=[q for q in rows if q['status']=='OK']
    fig,ax=plt.subplots(figsize=(8,6))
    for seed in SEEDS:
        group=[q for q in rows if q['seed']==seed]; ax.scatter([q['worst_B1_db'] for q in group],[q['worst_B2_db'] for q in group],label=f'3C seed {seed:02d}')
        for q in group: ax.annotate(str(round(q['inset_mm'],2)),(q['worst_B1_db'],q['worst_B2_db']),fontsize=7,xytext=(3,3),textcoords='offset points')
    ax.axvline(-10,ls='--'); ax.axhline(-10,ls='--'); ax.set(xlabel='Worst S11 in B1 (dB)',ylabel='Worst S11 in B2 (dB)'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'feed_tradeoffs.png',dpi=200); plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,5))
    for q in sorted(rows,key=rank)[:4]:
        f,db=p.load_trace(run/q['case']/'s11.csv'); ax.plot(f,db,label=f"{q['case']} inset {q['inset_mm']:.2f} mm")
    for lo,hi in p.BANDS: ax.axvspan(lo,hi,alpha=.15)
    ax.axhline(-10,ls='--'); ax.set(xlim=(2.5,4.3),xlabel='Frequency (GHz)',ylabel='S11 (dB)'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'feed_spectra.png',dpi=200); plt.close(fig)

def export(run):
    dest=b.ROOT/('Phase3D_FINAL_Results_'+r.stamp()+'.zip'); allowed={'.csv','.json','.png','.txt','.log'}
    with zipfile.ZipFile(dest,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for f in run.iterdir():
            if f.is_file() and f.suffix in allowed: z.write(f,f.name)
        for folder in sorted(run.glob('case_*')):
            for f in folder.iterdir():
                if f.is_file() and f.suffix in allowed: z.write(f,f.relative_to(run).as_posix())
    with zipfile.ZipFile(dest) as z:
        if z.testzip() is not None: raise RuntimeError('ZIP integrity failure')
    return dest

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--limit',type=int,default=1); ap.add_argument('--resume',type=Path); ap.add_argument('--parent',type=Path,default=PARENT); ap.add_argument('--audit-only',action='store_true'); args=ap.parse_args()
    if not 1<=args.limit<=N: ap.error('--limit must be 1..15')
    parent=args.parent.resolve(); d,blocks,ref,seeds,tasks=load(parent)
    config=dict(version='3D-feed-v1',parent=str(parent),parent_manifest_sha=r.sha(parent/'manifest.json'),seed_trace_hashes=TRACE_SHA,script_sha=r.sha(Path(__file__)),tasks=tasks,bands=p.BANDS,design=d)
    # JSON normalization makes int-key maps and tuples comparable on resume.
    config=json.loads(json.dumps(config))
    if args.audit_only: print(json.dumps(config,indent=2)); return 0
    run=args.resume.resolve() if args.resume else b.ROOT/'07_experiments'/('phase3d_feed_'+r.stamp())
    if args.resume:
        if read(run/'manifest.json')!=config: raise ValueError('Resume manifest mismatch')
    else: run.mkdir(parents=True,exist_ok=False); p.dump(run/'manifest.json',config)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(run/'feed.log',encoding='utf-8')]); log=logging.getLogger('FuzzySpec3D'); log.info('RUN DIRECTORY: %s',run)
    for i,t in enumerate(tasks[:3+args.limit]):
        name=f'case_{i:02d}'; out=run/name; result=out/'case_result.json'; seed=seeds[t['seed']]['metrics']
        if result.exists() and read(result)['status']=='OK':
            q=read(result); log.info('Skipping completed %s',name)
            if q['kind']!=t['kind'] or q['seed']!=t['seed'] or q['inset_mm']!=t['inset_mm'] or any(q[k]!=v for k,v in t['slot'].items()): raise ValueError('Checkpoint geometry mismatch')
            actual=p.metrics(out/'s11.csv')
            if any(abs(q[k]-actual[k])>1e-9 for k in r.KEYS): raise ValueError('Checkpoint spectrum mismatch')
        else:
            if out.exists(): out.rename(run/f'failed_{name}_{r.stamp()}')
            log.info('Running %s | %s',name,t)
            try:
                q=simulate(out,d,blocks,t,log); q.update(case=name,kind=t['kind'],seed=t['seed'],inset_mm=t['inset_mm'],**t['slot']); r.assess(q,ref)
                q.update(seed_delta_B1_db=q['worst_B1_db']-seed['worst_B1_db'],seed_delta_B2_db=q['worst_B2_db']-seed['worst_B2_db'])
                if t['kind']=='replay':
                    f0,db0=p.load_trace(parent/f"case_{t['seed']:02d}"/'s11.csv'); f1,db1=p.load_trace(out/'s11.csv'); mask=(f0>=2.7)&(f0<=4.2); rms=float(np.sqrt(np.mean((db0[mask]-np.interp(f0[mask],f1,db1))**2))); delta=max(abs(q[k]-seed[k]) for k in r.KEYS)
                    q.update(replay_passed=bool(delta<=.5 and rms<=1.),replay_max_metric_delta_db=delta,replay_spectral_rmse_db=rms)
                    if not q['replay_passed']: q['status']='REPLAY_FAILED'
                p.dump(result,q)
            except Exception as e:
                log.exception('Case failed; resolve error and resume'); out.mkdir(exist_ok=True); p.dump(result,dict(case=name,kind=t['kind'],status='FAILED',error=str(e),seed=t['seed'],inset_mm=t['inset_mm'],**t['slot'])); report(run,seeds,log); return 1
        if t['kind']=='replay':
            if not q.get('replay_passed',False): log.error('Reference replay failed; stopping'); report(run,seeds,log); return 2
            log.info('REPLAY PASSED | seed %02d',t['seed'])
        s=report(run,seeds,log)
    plots(run)
    if s['completed']==N and s['failed']==0 and s['replay_passed']==3: log.info('FINAL ZIP: %s',export(run))
    else: log.info('PARTIAL RUN: resume using --limit 15 --resume "%s"',run)
    return 0

if __name__=='__main__': sys.exit(main())
