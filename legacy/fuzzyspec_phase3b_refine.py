"""FuzzySpec Phase 3B: continuous offset-slot refinement of Phase 3A case_06.
Requires the unchanged, previously working phase1b and phase2_pilot modules.
--limit counts NEW candidates, excluding case_00 reproduction.
"""
import argparse, csv, hashlib, json, logging, sys, time
from pathlib import Path
from datetime import datetime
import numpy as np
import fuzzyspec_phase1b as b
import fuzzyspec_phase2_pilot as p

PARENT = b.ROOT/'07_experiments'/'phase3a_slots_20261203_012242_799307'
VERSION = '3B-offset-v1'
KEYS = ('s11_2p8_db','s11_3p7_db','worst_B1_db','worst_B2_db')

def stamp():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def candidates(d):
    w,l = d['patch_w_mm'],d['patch_l_mm']
    width,center = w/10,-w/4
    def item(depth,width,center):
        return dict(depth_mm=round(depth,9),width_mm=round(width,9),
                    center_x_mm=round(center,9))
    ref = item(l*0.4,width,center)
    # First new case isolates the effect of increased depth.
    out = [item(18,width,center)]
    for depth in (16,18,20,22):
        for sw in (2.5,width,5.5,7):
            a = item(depth,sw,center)
            if a not in out: out.append(a)
    for depth in (18,20):
        for shift in (-2.5,2.5):
            out.append(item(depth,width,center+shift))
    assert len(out)==20 and len({tuple(a.values()) for a in out})==20
    return [ref]+out

def bounds(d,a):
    x=a['center_x_mm']; w=a['width_mm']; dep=a['depth_mm']
    top=d['patch_y0_mm']+d['patch_l_mm']
    left,right=x-w/2,x+w/2
    bottom=top-dep
    # Conservative fixed inset/feeding and intact side metal constraints.
    if not (-d['patch_w_mm']/2+1 < left < right < d['patch_w_mm']/2-1
            and bottom > d['patch_y0_mm']+d['inset_mm']+1
            and dep>0 and w>0):
        raise ValueError('Slot violates geometry constraints: '+str(a))
    return left,right,bottom,top

def nearby(path):
    f,db=p.load_trace(path)
    ids=np.flatnonzero((db[1:-1]<db[:-2]) & (db[1:-1]<=db[2:]))+1
    ids=[i for i in ids if 3.4<=f[i]<=4.3 and db[i]<=-1]
    if not ids: return dict(local_min_GHz=None,local_min_db=None)
    i=min(ids,key=lambda j:db[j])
    return dict(local_min_GHz=float(f[i]),local_min_db=float(db[i]))

def run_case(out,blocks,d,a,log):
    out.mkdir(exist_ok=False); de=project=None; start=time.perf_counter()
    path=out/'antenna.cst'
    x0,x1,y0,y1=bounds(d,a)
    p.dump(out/'case_design.json',dict(slot=a,design=d,slot_bounds_mm=[x0,x1,y0,y1],
                                      note='Continuous slot; no binary pixel mask claimed'))
    try:
        de=p.ci.DesignEnvironment()
        project=de.new_mws()
        model=project.model3d
        def add(label,txt):
            with (out/'history.vba.txt').open('a',encoding='utf-8') as f:
                f.write(f"\n\n' {label}\n{txt}\n")
            model.add_to_history(label,txt)
        for label,txt in blocks:
            add(label,txt)
            if label=='Join radiating metal':
                h,t=d['substrate_h_mm'],d['metal_t_mm']
                add('Create offset slot cutter',b.brick('OffsetSlot','PixelTools','PEC',x0,x1,y0,y1,h,h+t))
                add('Subtract offset slot','Solid.Subtract "Radiator:PatchMain", "PixelTools:OffsetSlot"')
        project.save(str(path),allow_overwrite=False)
        if not path.is_file() or not path.stat().st_size: raise RuntimeError('CST save missing')
        runner=getattr(model,'run_solver',None)
        if runner is None: runner=project.modeler.run_solver
        if runner() is False: raise RuntimeError('Solver returned False')
        project.save(str(path),allow_overwrite=True)
        project.close(); project=None
        b.export_results(path,out,d,log)
        row=p.metrics(out/'s11.csv'); row.update(nearby(out/'s11.csv'))
        row.update(status='OK',elapsed_s=round(time.perf_counter()-start,3))
        return row
    finally:
        if project is not None:
            try: project.close()
            except Exception: log.warning('Project close failed',exc_info=True)
        if de is not None:
            try: de.close()
            except Exception: log.warning('Environment close failed',exc_info=True)

def assess(row,ref):
    p.finish_row(row,ref)
    row['violation_B1_db']=max(0.,row['worst_B1_db']+10)
    row['violation_B2_db']=max(0.,row['worst_B2_db']+10)
    row['joint_success']=bool(row['B1_preserved'] and row['B2_achieved'])
    return row

def report(run,ref,log):
    rows=[json.loads(f.read_text(encoding='utf-8')) for f in sorted(run.glob('case_*/case_result.json'))]
    good=[r for r in rows if r['status']=='OK' and r['case']!='case_00']
    fields=['case','status','depth_mm','width_mm','center_x_mm',*KEYS,
            'local_min_GHz','local_min_db','delta_B1_worst_db','delta_B2_worst_db',
            'B1_preserved','B2_achieved','B2_improved','tradeoff','joint_success',
            'violation_B1_db','violation_B2_db','elapsed_s','error']
    tmp=run/'refinement_results.csv.tmp'
    with tmp.open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        wr.writeheader(); wr.writerows(rows)
    tmp.replace(run/'refinement_results.csv')
    preserving=[r for r in good if r['B1_preserved']]
    rank=sorted(good,key=lambda r:(r['violation_B1_db']+r['violation_B2_db'],r['worst_B2_db']))
    summary=dict(completed=len(good),planned=20,
                 failed=sum(r['status']!='OK' for r in rows),
                 B1_preserved=len(preserving),
                 B2_improved=sum(r['B2_improved'] for r in good),
                 cross_band_damage=sum(r['tradeoff'] for r in good),
                 joint_success=sum(r['joint_success'] for r in good),
                 reference_case06=ref,
                 best_preserving_B1=sorted(preserving,key=lambda r:r['worst_B2_db'])[:5],
                 best_total_violation=rank[:5],
                 band_windows_GHz=p.BANDS,
                 note='Improvements relative to Phase 3A Case 06; 0.5 dB exploratory threshold; no mesh or radiation validation.')
    p.dump(run/'refinement_summary.json',summary)
    log.info('REFINEMENT: %d/20 new | %d preserve B1 | %d B2 improvements | %d joint successes',
             len(good),len(preserving),summary['B2_improved'],summary['joint_success'])
    if good:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(8,6))
        ax.scatter(ref['worst_B1_db'],ref['worst_B2_db'],marker='*',s=160,label='Phase 3A Case 06')
        ax.scatter([r['worst_B1_db'] for r in good],[r['worst_B2_db'] for r in good],label='Continuous slots')
        for r in good: ax.annotate(r['case'][-2:],(r['worst_B1_db'],r['worst_B2_db']),fontsize=7,xytext=(3,3),textcoords='offset points')
        ax.axvline(-10,ls='--'); ax.axhline(-10,ls='--')
        ax.set(xlabel='Worst S11 in B1 (dB)',ylabel='Worst S11 in B2 (dB)',title='Offset-slot refinement')
        ax.grid(alpha=.2); ax.legend(); fig.tight_layout()
        fig.savefig(run/'refinement_tradeoffs.png',dpi=200); plt.close(fig)
        selected=sorted(preserving,key=lambda r:r['worst_B2_db'])[:3] or rank[:3]
        fig,ax=plt.subplots(figsize=(9,5))
        f,db=p.load_trace(run/'case_00'/'s11.csv'); ax.plot(f,db,label='Case 06 replay')
        for r in selected:
            f,db=p.load_trace(run/r['case']/'s11.csv'); ax.plot(f,db,label=r['case'])
        ax.axhline(-10,ls='--')
        for lo,hi in p.BANDS: ax.axvspan(lo,hi,alpha=.15)
        ax.set(xlabel='Frequency (GHz)',ylabel='S11 (dB)',xlim=(2.5,4.4),title='Leading candidate spectra')
        ax.grid(alpha=.2); ax.legend(); fig.tight_layout()
        fig.savefig(run/'refinement_spectra.png',dpi=200); plt.close(fig)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--limit',type=int,default=1)
    ap.add_argument('--resume',type=Path)
    ap.add_argument('--parent',type=Path,default=PARENT)
    args=ap.parse_args()
    if not 1<=args.limit<=20: ap.error('--limit must be 1..20')
    parent=args.parent.resolve()
    prev=json.loads((parent/'manifest.json').read_text(encoding='utf-8-sig'))
    source=Path(prev['source'])
    hashes={n:sha(source/n) for n in ('history.vba.txt','design.json','s11.csv')}
    if hashes!=prev['hashes'] or prev['bands']!=[list(a) for a in p.BANDS]:
        raise RuntimeError('Original baseline identity mismatch')
    d=json.loads((source/'design.json').read_text(encoding='utf-8-sig'))
    blocks=p.history_blocks(source/'history.vba.txt')
    saved=parent/'case_06'
    old=json.loads((saved/'case_design.json').read_text(encoding='utf-8-sig'))
    if old['design']!=d or old['mask']['cells']!=[[6,2],[7,2],[8,2],[9,2]]:
        raise RuntimeError('Case 06 geometry identity mismatch')
    ref=p.metrics(saved/'s11.csv'); ref.update(nearby(saved/'s11.csv'))
    if ref['worst_B1_db']>-10 or ref['local_min_GHz'] is None:
        raise RuntimeError('Case 06 reference does not meet expected conditions')
    cases=candidates(d)
    for a in cases: bounds(d,a)
    config=dict(version=VERSION,parent=str(parent),source=str(source),hashes=hashes,
                case06_sha=sha(saved/'s11.csv'),cases=cases,bands=[list(a) for a in p.BANDS],
                script_sha=sha(Path(__file__)),module_hashes={Path(m.__file__).name:sha(Path(m.__file__)) for m in (b,p)})
    run=args.resume.resolve() if args.resume else b.ROOT/'07_experiments'/('phase3b_refine_'+stamp())
    if args.resume:
        if json.loads((run/'manifest.json').read_text(encoding='utf-8-sig'))!=config:
            raise RuntimeError('Resume manifest mismatch; do not mix experiment versions')
    else:
        run.mkdir(parents=True,exist_ok=False); p.dump(run/'manifest.json',config)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',
                        handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(run/'refinement.log',encoding='utf-8')])
    log=logging.getLogger('FuzzySpec3B'); log.info('RUN DIRECTORY: %s',run)
    for i,a in enumerate(cases[:args.limit+1]):
        label=f'case_{i:02d}'; out=run/label; result=out/'case_result.json'
        if result.exists() and json.loads(result.read_text())['status']=='OK':
            row=json.loads(result.read_text()); log.info('Skipping completed %s',label)
        else:
            if out.exists(): out.rename(run/f'failed_{label}_{stamp()}')
            log.info('Running %s | %s',label,a)
            try:
                row=run_case(out,blocks,d,a,log)
                row.update(case=label,**a); assess(row,ref)
                p.dump(result,row)
            except Exception as e:
                log.exception('Failed %s; stopping. Resume after resolving the error.',label)
                out.mkdir(exist_ok=True)
                p.dump(result,dict(case=label,status='FAILED',error=str(e),**a))
                report(run,ref,log); return 1
        if i==0:
            diffs={k:abs(row[k]-ref[k]) for k in KEYS}
            freq_diff=None if row['local_min_GHz'] is None else abs(row['local_min_GHz']-ref['local_min_GHz'])
            dip_diff=None if row['local_min_db'] is None else abs(row['local_min_db']-ref['local_min_db'])
            passed=(max(diffs.values())<=0.5 and freq_diff is not None and freq_diff<=0.02
                    and dip_diff is not None and dip_diff<=1.0 and row['B1_preserved'])
            p.dump(run/'replay_check.json',dict(passed=bool(passed),abs_db_differences=diffs,
                                               local_min_abs_freq_GHz=freq_diff,local_min_abs_db=dip_diff,
                                               tolerance_note='Exploratory replay check, not mesh convergence'))
            if not passed:
                log.error('Case 06 equivalent single-rectangle replay FAILED; no new cases run. Inspect replay_check.json.')
                report(run,ref,log); return 2
            log.info('CASE 06 REPLAY PASSED')
        report(run,ref,log)
    log.info('REFINEMENT COMPLETE | %s',run)
    return 0

if __name__=='__main__': sys.exit(main())
