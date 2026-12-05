"""Structured slot screening, using verified Phase 1B/2 modules. CST 2025 only.
Run --limit 1 first; --resume PATH --limit 24 continues that exact experiment.
"""
import argparse, csv, hashlib, json, logging, sys, time
from pathlib import Path
from datetime import datetime
import numpy as np
import fuzzyspec_phase2_pilot as p
import fuzzyspec_phase1b as b

PILOT = b.ROOT/'07_experiments'/'phase2_pilot_20261203_003212_555050'


def stamp(): return datetime.now().strftime('%Y%m%d_%H%M%S_%f')
def rect(r0,r1,c0,c1): return {(r,c) for r in range(r0,r1) for c in range(c0,c1)}

def candidates():
    out=[]
    def add(name, cells): out.append({'name':name,'cells':[list(x) for x in sorted(cells)]})
    # Far edge (row 9) and side notches, followed by internal slots.
    for n in (2,3,4):
        add(f'top_center_depth{n}',rect(10-n,10,4,6))
        add(f'top_offset_depth{n}',rect(10-n,10,2,3))
    for r in (4,6,8):
        for n in (2,3):
            add(f'left_notch_r{r}_depth{n}',rect(r,r+1,0,n))
    for r in (5,7,8):
        add(f'paired_side_r{r}',rect(r,r+1,0,2)|rect(r,r+1,8,10))
    for n in (3,4,5):
        add(f'internal_horizontal_{n}',rect(6,7,2,2+n))
    for n in (2,3,4):
        add(f'internal_vertical_{n}',rect(5,5+n,3,4))
    add('L_slot',rect(5,9,2,3)|rect(8,9,2,6))
    add('U_slot',rect(5,9,2,3)|rect(5,9,7,8)|rect(8,9,2,8))
    add('paired_top_notches',rect(7,10,2,3)|rect(7,10,7,8))
    assert len(out)==24 and len({tuple(map(tuple,c['cells'])) for c in out})==24
    return out


def check(d,case):
    cut=set(map(tuple,case['cells']))
    if not cut or not all(0<=r<10 and 0<=c<10 and p.eligible(d,r,c) for r,c in cut):
        raise ValueError('Protected/invalid cut: '+case['name'])
    # Conservative connectivity test: omit inset cells intersecting feed gap
    # below transition; use an intact row above the inset as anchor.
    y0=d['patch_y0_mm']; yi=y0+d['inset_mm']; gap=d['feed_w_mm']/2+d['inset_gap_mm']
    metal=set()
    for r in range(10):
        for c in range(10):
            x0,x1,a,z=p.cell(d,r,c)
            if a>=yi or x1<=-gap or x0>=gap: metal.add((r,c))
    metal-=cut
    anchor=(5,4)
    if anchor not in metal: raise ValueError('Anchor removed')
    seen={anchor}; stack=[anchor]
    while stack:
        r,c=stack.pop()
        for t in ((r+1,c),(r-1,c),(r,c+1),(r,c-1)):
            if t in metal and t not in seen: seen.add(t); stack.append(t)
    if seen!=metal: raise ValueError('Disconnected grid: '+case['name'])


def runs(cells):
    # Merge each horizontal consecutive run into one rectangle; cuts never overlap.
    for r in sorted({x[0] for x in cells}):
        cols=sorted(c for rr,c in cells if rr==r)
        a=z=cols[0]
        for c in cols[1:]:
            if c==z+1: z=c
            else: yield r,a,z; a=z=c
        yield r,a,z


def run_case(out,blocks,d,case,log):
    out.mkdir(exist_ok=False); start=time.perf_counter(); de=project=None
    path=out/'antenna.cst'; grid=np.ones((10,10),dtype=int)
    for r,c in case['cells']: grid[r,c]=0
    np.savetxt(out/'pixel_matrix.csv',grid,fmt='%d',delimiter=',')
    p.dump(out/'case_design.json',{'mask':case,'design':d,'matrix_note':'1 retains baseline metal, 0 removes cell; original inset/feed fixed'})
    try:
        de=p.ci.DesignEnvironment(); project=de.new_mws(); model=project.model3d
        def add(label,text):
            with (out/'history.vba.txt').open('a',encoding='utf-8') as f: f.write(f"\n\n' {label}\n{text}\n")
            model.add_to_history(label,text)
        for label,text in blocks:
            add(label,text)
            if label=='Join radiating metal':
                for j,(r,c0,c1) in enumerate(runs(case['cells'])):
                    x0,_,y0,y1=p.cell(d,r,c0); _,x1,_,_=p.cell(d,r,c1)
                    h,t=d['substrate_h_mm'],d['metal_t_mm']; name=f'Cut{j:02d}'
                    add('Create '+name,b.brick(name,'PixelTools','PEC',x0,x1,y0,y1,h,h+t))
                    add('Subtract '+name,f'Solid.Subtract "Radiator:PatchMain", "PixelTools:{name}"')
        project.save(str(path),allow_overwrite=False)
        if not path.is_file() or not path.stat().st_size: raise RuntimeError('CST save missing')
        runner=getattr(model,'run_solver',None)
        if runner is None: runner=project.modeler.run_solver
        if runner() is False: raise RuntimeError('Solver returned False')
        project.save(str(path),allow_overwrite=True); project.close(); project=None
        b.export_results(path,out,d,log)
        row=p.metrics(out/'s11.csv'); f,db=p.load_trace(out/'s11.csv'); ix=np.flatnonzero((f>=3.4)&(f<=4.0)); j=ix[np.argmin(db[ix])]
        row.update(status='OK',elapsed_s=round(time.perf_counter()-start,3),near_B2_min_GHz=float(f[j]),near_B2_min_db=float(db[j]))
        return row
    finally:
        if project is not None:
            try: project.close()
            except Exception: log.warning('Project close failed',exc_info=True)
        if de is not None:
            try: de.close()
            except Exception: log.warning('Environment close failed',exc_info=True)


def report(run,ref,log):
    rows=[json.loads(f.read_text()) for f in sorted(run.glob('case_*/case_result.json'))]
    good=[r for r in rows if r['status']=='OK']; fields=['case','name','status','removed_pixels','s11_2p8_db','s11_3p7_db','worst_B1_db','worst_B2_db','delta_B1_worst_db','delta_B2_worst_db','B1_preserved','B2_achieved','B2_improved','tradeoff','near_B2_min_GHz','near_B2_min_db','elapsed_s','error']
    with (run/'slot_results.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    summary=dict(baseline=ref,band_windows_GHz=p.BANDS,completed=len(good),failed=sum(r['status']!='OK' for r in rows),B1_preserved=sum(r['B1_preserved'] for r in good),B2_improved=sum(r['B2_improved'] for r in good),cross_band_damage=sum(r['tradeoff'] for r in good),joint_success=sum(r['B1_preserved'] and r['B2_achieved'] for r in good),best_B2=sorted(good,key=lambda r:r['worst_B2_db'])[:5],best_B2_preserving_B1=sorted([r for r in good if r['B1_preserved']],key=lambda r:r['worst_B2_db'])[:5],note='Exploratory masks, not optimized antennas; provisional 0.5 dB improvement threshold; no mesh/radiation validation.')
    p.dump(run/'slot_summary.json',summary)
    log.info('SLOTS: %d completed | %d B2 improvements | %d tradeoffs | %d joint successes',len(good),summary['B2_improved'],summary['cross_band_damage'],summary['joint_success'])
    if good:
        import matplotlib; matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(8,6)); ax.scatter(ref['worst_B1_db'],ref['worst_B2_db'],marker='*',s=170,label='Replayed baseline')
        ax.scatter([r['worst_B1_db'] for r in good],[r['worst_B2_db'] for r in good],label='Structured cuts')
        for r in good: ax.annotate(r['case'].split('_')[-1],(r['worst_B1_db'],r['worst_B2_db']),fontsize=7,xytext=(3,3),textcoords='offset points')
        ax.axvline(-10,ls='--'); ax.axhline(-10,ls='--'); ax.set(xlabel='Worst S11 across B1 (dB)',ylabel='Worst S11 across B2 (dB)',title='Structured multi-pixel slot screening'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'slot_tradeoffs.png',dpi=200); plt.close(fig)


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--limit',type=int,default=1); ap.add_argument('--resume',type=Path); ap.add_argument('--pilot',type=Path,default=PILOT); ap.add_argument('--source',type=Path,default=p.DEFAULT_SOURCE); args=ap.parse_args()
    cases=candidates()
    if not 1<=args.limit<=len(cases): ap.error('--limit must be 1..24')
    source=args.source.resolve(); pilot=args.pilot.resolve(); blocks=p.history_blocks(source/'history.vba.txt'); d=json.loads((source/'design.json').read_text(encoding='utf-8-sig'))
    for case in cases: check(d,case)
    manifest=json.loads((pilot/'manifest.json').read_text()); hashes={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in ('history.vba.txt','design.json','s11.csv')}
    if manifest['hashes']!=hashes or manifest['bands']!=[list(x) for x in p.BANDS]: raise RuntimeError('Pilot baseline identity mismatch')
    replay=pilot/'case_00'/'s11.csv'; ref=p.metrics(replay); old=p.metrics(source/'s11.csv')
    if max(abs(ref[k]-old[k]) for k in old)>0.5 or ref['worst_B1_db']>-10: raise RuntimeError('Baseline replay did not pass')
    config=dict(source=str(source),pilot=str(pilot),hashes=hashes,replay_sha=hashlib.sha256(replay.read_bytes()).hexdigest(),cases=cases,bands=[list(x) for x in p.BANDS])
    run=args.resume.resolve() if args.resume else b.ROOT/'07_experiments'/('phase3a_slots_'+stamp())
    if args.resume:
        if json.loads((run/'manifest.json').read_text())!=config: raise RuntimeError('Resume manifest mismatch')
    else: run.mkdir(parents=True,exist_ok=False); p.dump(run/'manifest.json',config)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(run/'slots.log',encoding='utf-8')]); log=logging.getLogger('FuzzySpecSlots'); log.info('RUN DIRECTORY: %s',run)
    for i,case in enumerate(cases[:args.limit],1):
        label=f'case_{i:02d}'; out=run/label; result=out/'case_result.json'
        if result.exists() and json.loads(result.read_text())['status']=='OK': log.info('Skipping completed %s',label); continue
        if out.exists(): out.rename(run/f'failed_{label}_{stamp()}')
        log.info('Running %s | %s | %d removed cells',label,case['name'],len(case['cells']))
        try:
            row=run_case(out,blocks,d,case,log); p.finish_row(row,ref); row.update(case=label,name=case['name'],removed_pixels=len(case['cells'])); p.dump(result,row)
        except Exception as e:
            log.exception('Failed %s; stopping. Resume after resolving the error.',label); out.mkdir(exist_ok=True); p.dump(result,dict(case=label,name=case['name'],status='FAILED',removed_pixels=len(case['cells']),error=str(e))); report(run,ref,log); return 1
        report(run,ref,log)
    report(run,ref,log); log.info('SLOT SCREEN COMPLETE | %s',run); return 0

if __name__=='__main__': sys.exit(main())
