"""FuzzySpec: replay verified Phase 1B and screen single-pixel removals.
Run with CST 2025's existing Python environment. No edits to Phase 1B.
"""
import argparse
import csv
import hashlib
import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import cst.interface as ci
import fuzzyspec_phase1b as base

ROOT = Path(r'E:\FuzzySpec_Research')
DEFAULT_SOURCE = ROOT / '01_baseline' / 'phase1b_20261203_002123_958601'
OUT = ROOT / '07_experiments'
BANDS = ((2.79, 2.81), (3.69, 3.71))  # provisional pilot windows, GHz
# row 0 is feed-facing, col 0 is negative X. Six mirrored pairs.
EDITS = [(0,0),(0,9),(2,2),(2,7),(4,1),(4,8),
         (5,3),(5,6),(8,2),(8,7),(9,0),(9,9)]
FIELDS = ['case','status','row','col','s11_2p8_db','s11_3p7_db',
          'worst_B1_db','worst_B2_db','delta_B1_worst_db','delta_B2_worst_db',
          'B1_preserved','B2_achieved','B2_improved','tradeoff','elapsed_s','error']


def dump(path, obj):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def cell(d,r,c):
    w,l,y0 = (d[k] for k in ('patch_w_mm','patch_l_mm','patch_y0_mm'))
    return (-w/2+c*w/10,-w/2+(c+1)*w/10,y0+r*l/10,y0+(r+1)*l/10)


def eligible(d,r,c):
    x0,x1,y0,y1 = cell(d,r,c)
    yi=d['patch_y0_mm']+d['inset_mm']; g=d['feed_w_mm']/2+d['inset_gap_mm']
    # Keep the entire central feed attachment region fixed, including inset transition.
    central=(x1 > -g-1e-6 and x0 < g+1e-6)
    return not (central and y0 < yi+d['patch_l_mm']/10)


def history_blocks(path):
    blocks=[]
    for chunk in re.split(r"\n\s*\n' ",path.read_text(encoding='utf-8-sig')):
        if not chunk.strip(): continue
        label, sep, text=chunk.partition('\n')
        if not sep or not text.strip(): raise ValueError('Invalid history block')
        blocks.append((label.strip(),text.strip()))
    labels=[x[0] for x in blocks]
    if labels != ['Units and solver','Substrate material','Substrate','Ground','Patch body','Patch left','Patch right','Feed line','Join radiating metal','Open radiation boundaries','Waveguide port 1']:
        raise ValueError(f'Unexpected Phase 1B history labels: {labels}')
    if 'Solid.Add "Radiator:PatchMain", "Radiator:Feed"' not in blocks[8][1]:
        raise ValueError('Radiator naming differs from expected baseline')
    return blocks


def load_trace(path):
    a=np.genfromtxt(path, delimiter=',', names=True, dtype=float, encoding='utf-8-sig')
    f=np.atleast_1d(a['frequency_GHz']); db=np.atleast_1d(a['S11_dB'])
    if len(f)<10 or not np.isfinite(f).all() or not np.isfinite(db).all() or np.any(np.diff(f)<=0) or f[0]>2.01 or f[-1]<5.99:
        raise ValueError(f'Invalid trace: {path}')
    return f,db


def band_worst(f,db,band):
    a,b=band
    if a<f[0] or b>f[-1]: raise ValueError('Band outside trace')
    vals=np.r_[np.interp([a,b],f,db),db[(f>a)&(f<b)]]
    return float(vals.max())


def metrics(path):
    f,db=load_trace(path)
    return dict(s11_2p8_db=float(np.interp(2.8,f,db)),s11_3p7_db=float(np.interp(3.7,f,db)),
                worst_B1_db=band_worst(f,db,BANDS[0]),worst_B2_db=band_worst(f,db,BANDS[1]))


def run_case(out,blocks,d,edit,log):
    out.mkdir(parents=True,exist_ok=False)
    path=out/'antenna.cst'; de=project=None
    start=time.perf_counter()
    grid=np.ones((10,10),dtype=int)
    if edit is not None: grid[edit]=0
    np.savetxt(out/'pixel_matrix.csv',grid,fmt='%d',delimiter=',')
    dump(out/'case_design.json',dict(edit=edit,design=d,band_windows_GHz=BANDS,
                                      matrix_note='1 retains reference metal, 0 removes one eligible cell; feed/inset remain fixed'))
    try:
        de=ci.DesignEnvironment(); project=de.new_mws(); model=project.model3d
        def add(label,text):
            with (out/'history.vba.txt').open('a',encoding='utf-8') as fh: fh.write(f"\n\n' {label}\n{text}\n")
            model.add_to_history(label,text)
        for label,text in blocks:
            add(label,text)
            if label=='Join radiating metal' and edit is not None:
                r,c=edit
                if not eligible(d,r,c): raise ValueError(f'Protected cell {edit}')
                x0,x1,y0,y1=cell(d,r,c); h=d['substrate_h_mm']; t=d['metal_t_mm']
                # Cutter spans exactly the reference conductor thickness, not the ground/substrate.
                add('Create pixel cutter',base.brick('PixelCut','PixelTools','PEC',x0,x1,y0,y1,h,h+t))
                add('Remove pixel', 'Solid.Subtract "Radiator:PatchMain", "PixelTools:PixelCut"')
        project.save(str(path),allow_overwrite=False)
        if not path.is_file() or not path.stat().st_size: raise RuntimeError('CST save missing')
        runner=getattr(model,'run_solver',None)
        if runner is None: runner=project.modeler.run_solver
        ret=runner()
        if ret is False: raise RuntimeError('CST run_solver returned False')
        project.save(str(path),allow_overwrite=True)
        project.close(); project=None
        base.export_results(path,out,d,log)
        row=metrics(out/'s11.csv'); row.update(status='OK',elapsed_s=round(time.perf_counter()-start,3))
        return row
    finally:
        if project is not None:
            try: project.close()
            except Exception: log.warning('Project close failed',exc_info=True)
        if de is not None:
            try: de.close()
            except Exception: log.warning('CST environment close failed',exc_info=True)


def finish_row(row, ref):
    d1=row['worst_B1_db']-ref['worst_B1_db']; d2=row['worst_B2_db']-ref['worst_B2_db']
    row.update(delta_B1_worst_db=d1,delta_B2_worst_db=d2,
               B1_preserved=bool(row['worst_B1_db']<=-10),B2_achieved=bool(row['worst_B2_db']<=-10),
               B2_improved=bool(d2<=-0.5),tradeoff=bool(d2<=-0.5 and row['worst_B1_db']>-10))
    return row


def report(run, ref, log):
    rows=[]
    for p in sorted(run.glob('case_*/case_result.json')):
        rows.append(json.loads(p.read_text(encoding='utf-8')))
    with (run/'pilot_results.csv').open('w',newline='',encoding='utf-8') as fh:
        w=csv.DictWriter(fh,fieldnames=FIELDS,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    edits=[r for r in rows if r.get('row') is not None and r['status']=='OK']
    promising=[r for r in edits if r['B1_preserved'] and r['B2_improved']]
    summary=dict(band_windows_GHz=BANDS,baseline=ref,completed_edits=len(edits),
                 failed_cases=sum(r['status']!='OK' for r in rows),
                 improved_B2=sum(r['B2_improved'] for r in edits),
                 cross_band_damage_among_improved=sum(r['tradeoff'] for r in edits),
                 lost_B1=sum(not r['B1_preserved'] for r in edits),
                 joint_success=sum(r['B1_preserved'] and r['B2_achieved'] for r in edits),
                 promising_edits=sorted(promising,key=lambda r:r['worst_B2_db']),
                 note='Pilot only. 0.5 dB improvement threshold is provisional; validate numerical repeatability and mesh before scientific claims.')
    dump(run/'pilot_summary.json',summary)
    log.info('PILOT: %d valid edits; %d B2 improvements; %d cross-band damage cases; %d joint successes',len(edits),summary['improved_B2'],summary['cross_band_damage_among_improved'],summary['joint_success'])
    if edits:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(7,5))
        for r in edits:
            ax.scatter(r['worst_B1_db'],r['worst_B2_db'],marker='o')
            ax.annotate(f"{r['row']},{r['col']}",(r['worst_B1_db'],r['worst_B2_db']),fontsize=7,xytext=(3,3),textcoords='offset points')
        ax.scatter(ref['worst_B1_db'],ref['worst_B2_db'],marker='*',s=150,label='Replayed baseline')
        ax.axvline(-10,ls='--'); ax.axhline(-10,ls='--'); ax.set(xlabel='Worst S11 across B1 (dB)',ylabel='Worst S11 across B2 (dB)',title='Single-pixel perturbation pilot'); ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(run/'pilot_tradeoffs.png',dpi=200); plt.close(fig)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=DEFAULT_SOURCE)
    parser.add_argument('--limit',type=int,default=1,help='Total number of planned edits to complete (1..12), not counting replay')
    parser.add_argument('--resume',type=Path,help='Resume exact existing pilot directory; failed attempts are preserved')
    args=parser.parse_args()
    if not 1<=args.limit<=len(EDITS): parser.error('--limit must be 1..12')
    source=args.source.resolve(); blocks=history_blocks(source/'history.vba.txt')
    d=json.loads((source/'design.json').read_text(encoding='utf-8-sig'))
    old=metrics(source/'s11.csv')
    if not all(eligible(d,*e) for e in EDITS): raise ValueError('Pilot includes protected cells')
    hashes={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in ('history.vba.txt','design.json','s11.csv')}
    config=dict(source=str(source),hashes=hashes,edits=[list(e) for e in EDITS],bands=[list(b) for b in BANDS])
    OUT.mkdir(parents=True,exist_ok=True)
    run=args.resume.resolve() if args.resume else OUT/('phase2_pilot_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    if args.resume:
        if not (run/'manifest.json').is_file() or json.loads((run/'manifest.json').read_text())!=config: raise RuntimeError('Resume manifest mismatch')
    else:
        run.mkdir(exist_ok=False); dump(run/'manifest.json',config)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(run/'pilot.log',encoding='utf-8')])
    log=logging.getLogger('FuzzySpecPilot'); log.info('RUN DIRECTORY: %s',run)
    for i,edit in enumerate([None]+EDITS[:args.limit]):
        case=f'case_{i:02d}'; out=run/case; result=out/'case_result.json'
        if result.exists() and json.loads(result.read_text())['status']=='OK':
            row=json.loads(result.read_text()); log.info('Skipping completed %s',case)
        else:
            if out.exists(): out.rename(run/f'failed_{case}_{datetime.now().strftime("%Y%m%d_%H%M%S_%f")}')
            log.info('Running %s | edit=%s',case,edit)
            try:
                row=run_case(out,blocks,d,edit,log)
                row.update(case=case,row=edit[0] if edit else None,col=edit[1] if edit else None)
                if i: finish_row(row,ref)
                dump(result,row)
            except Exception as exc:
                log.exception('Failed %s; stopping to avoid wasting solver runs',case)
                out.mkdir(exist_ok=True)
                dump(result,dict(case=case,status='FAILED',row=edit[0] if edit else None,col=edit[1] if edit else None,error=str(exc)))
                if i: report(run,ref,log)
                return 1
        if i==0:
            ref={k:row[k] for k in old}
            maxdiff=max(abs(ref[k]-old[k]) for k in old)
            dump(run/'baseline_replay_check.json',dict(original=old,replayed=ref,max_metric_difference_db=maxdiff,threshold_db=0.5,passed=maxdiff<=0.5 and ref['worst_B1_db']<=-10))
            if maxdiff>0.5 or ref['worst_B1_db']>-10:
                log.error('Baseline replay or B1 window check failed; no edits launched. Check baseline_replay_check.json')
                return 2
        report(run,ref,log)
    log.info('PILOT COMPLETE | %s',run)
    return 0


if __name__=='__main__':
    sys.exit(main())
