"""FuzzySpec Phase 1B: one fresh CST baseline, no old project edits.
Run using the already working CST 2025 Python environment.
"""
import argparse
import csv
import json
import logging
import math
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import cst.interface as ci
import cst.results as cr

ROOT = Path(r'E:\FuzzySpec_Research')


def design():
    c = 299792458.0
    f = 2.8e9
    er, h, t = 2.2, 1.575, 0.035
    w = c / (2*f) * math.sqrt(2/(er+1)) * 1000
    ee = (er+1)/2 + (er-1)/2 / math.sqrt(1+12*h/w)
    dl = 0.412*h*((ee+0.3)*(w/h+0.264))/((ee-0.258)*(w/h+0.8))
    length = c/(2*f*math.sqrt(ee))*1000 - 2*dl
    # Solve the approximate quasi-static microstrip impedance for 50 ohms.
    def impedance(u):
        e = (er+1)/2 + (er-1)/2 / math.sqrt(1+12/u)
        return 120*math.pi/(math.sqrt(e)*(u+1.393+0.667*math.log(u+1.444)))
    lo, hi = 1.0, 10.0
    for _ in range(60):
        mid = (lo+hi)/2
        if impedance(mid) > 50:
            lo = mid
        else:
            hi = mid
    fw = (lo+hi)/2*h
    return dict(target_GHz=2.8, secondary_target_GHz=3.7, er=er, tan_delta=0.0009,
                substrate_h_mm=h, metal_t_mm=t, board_w_mm=60.0, board_l_mm=65.0,
                patch_w_mm=round(w, 6), patch_l_mm=round(length, 6),
                feed_w_mm=round(fw, 6), patch_y0_mm=20.0,
                inset_mm=round(0.33*length, 6), inset_gap_mm=0.8,
                port_x_half_mm=14.0, port_zmax_mm=10.0,
                fmin_GHz=2.0, fmax_GHz=6.0, conductor='PEC',
                solver='HF Time Domain', normalization='CST default port reference')


def brick(name, comp, mat, x0, x1, y0, y1, z0, z1):
    return f'''With Brick
    .Reset
    .Name "{name}"
    .Component "{comp}"
    .Material "{mat}"
    .Xrange "{x0:.6f}", "{x1:.6f}"
    .Yrange "{y0:.6f}", "{y1:.6f}"
    .Zrange "{z0:.6f}", "{z1:.6f}"
    .Create
End With'''


def export_results(path, out, d, log):
    pf = cr.ProjectFile(str(path))
    mod = pf.get_3d()
    tree = list(mod.get_tree_items())
    (out/'result_tree.txt').write_text('\n'.join(map(str,tree)), encoding='utf-8')
    key = r'1D Results\S-Parameters\S1,1'
    if key not in tree:
        raise RuntimeError(f'S11 tree item not found. See {out / "result_tree.txt"}')
    item = mod.get_result_item(key)
    f = np.asarray(item.get_xdata(), dtype=float)
    s = np.asarray(item.get_ydata(), dtype=complex)
    if f.ndim != 1 or s.ndim != 1 or len(f) != len(s) or len(f) < 10:
        raise RuntimeError('Invalid S11 result dimensions')
    if not (np.isfinite(f).all() and np.isfinite(s).all()):
        raise RuntimeError('Non-finite S11 values')
    ix = np.argsort(f)
    f, s = f[ix], s[ix]
    if f[0] > 2.01 or f[-1] < 5.99 or np.any(np.diff(f) <= 0):
        raise RuntimeError(f'Unexpected frequency grid (expected GHz, 2–6): {f[0]} to {f[-1]}')
    db = 20*np.log10(np.maximum(np.abs(s), 1e-15))
    with (out/'s11.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['frequency_GHz','S11_real','S11_imag','S11_dB'])
        w.writerows(zip(f,s.real,s.imag,db))
    # Local minima are descriptive, not independent evidence of useful bands.
    minima = np.where((db[1:-1]<db[:-2]) & (db[1:-1]<=db[2:]))[0]+1
    resonances = [{'frequency_GHz':float(f[i]),'S11_dB':float(db[i])} for i in minima]
    j = int(np.argmin(db))
    # Interpolate threshold crossings and retain the actual measured frequency grid.
    below = db <= -10
    bands = []
    for start in np.flatnonzero(below & np.r_[True, ~below[:-1]]):
        end = start
        while end+1<len(f) and below[end+1]:
            end += 1
        a, b = float(f[start]), float(f[end])
        if start>0 and db[start]!=db[start-1]:
            a = float(f[start-1]+(-10-db[start-1])*(f[start]-f[start-1])/(db[start]-db[start-1]))
        if end+1<len(f) and db[end+1]!=db[end]:
            b = float(f[end]+(-10-db[end])*(f[end+1]-f[end])/(db[end+1]-db[end]))
        bands.append({'low_GHz':a,'high_GHz':b,'bandwidth_MHz':(b-a)*1000,
                      'sweep_edge_clipped':bool(start==0 or end==len(f)-1)})
    summary = {'status':'RESULT_EXTRACTED','samples':len(f),'deepest_minimum_GHz':float(f[j]),
               'deepest_S11_dB':float(db[j]), 'S11_at_2p8_GHz_dB':float(np.interp(2.8,f,db)),
               'S11_at_3p7_GHz_dB':float(np.interp(3.7,f,db)),
               'local_minima':resonances,'minus10dB_bands':bands,
               'reference_impedance_note':d['normalization']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8,4.5))
    ax.plot(f,db,label='CST S11')
    ax.axhline(-10,linestyle='--',label='-10 dB')
    for target in (2.8,3.7):
        ax.axvline(target,linestyle=':',label=f'{target} GHz target')
    ax.set(xlabel='Frequency (GHz)',ylabel='S11 (dB)',title='FuzzySpec conventional baseline',xlim=(2,6))
    ax.grid(alpha=.25); ax.legend(); fig.tight_layout()
    fig.savefig(out/'s11.png',dpi=300); plt.close(fig)
    log.info('Deepest S11: %.3f dB at %.6f GHz', db[j],f[j])
    log.info('S11 at 2.8 GHz: %.3f dB', summary['S11_at_2p8_GHz_dB'])
    log.info('S11 at 3.7 GHz: %.3f dB', summary['S11_at_3p7_GHz_dB'])
    log.info('Measured -10 dB bands: %s', bands)
    log.info('S11 export complete. This is not a mesh-convergence or radiation validation.')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--build-only',action='store_true',help='Build and save without solver execution')
    args = p.parse_args()
    out = ROOT/'01_baseline'/('phase1b_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.mkdir(parents=True,exist_ok=False)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s | %(message)s',
                        handlers=[logging.StreamHandler(sys.stdout),logging.FileHandler(out/'run.log',encoding='utf-8')])
    log = logging.getLogger('FuzzySpec')
    d = design()
    (out/'design.json').write_text(json.dumps(d,indent=2),encoding='utf-8')
    log.info('RUN DIRECTORY: %s',out)
    log.info('Patch %.3f x %.3f mm; feed %.3f mm; inset %.3f mm',d['patch_w_mm'],d['patch_l_mm'],d['feed_w_mm'],d['inset_mm'])
    path = out/'FuzzySpec_Baseline.cst'
    de=project=None
    start=time.perf_counter()
    try:
        log.info('[1/7] Creating fresh CST project')
        de=ci.DesignEnvironment()
        project=de.new_mws()
        model=project.model3d
        def add(label, text):
            (out/'history.vba.txt').open('a',encoding='utf-8').write(f'\n\n\' {label}\n{text}\n')
            model.add_to_history(label,text)
        log.info('[2/7] Setting units, solver and material')
        add('Units and solver','''With Units
    .Geometry "mm"
    .Frequency "GHz"
    .Time "ns"
End With
ChangeSolverType "HF Time Domain"
Solver.FrequencyRange "2", "6"''')
        add('Substrate material','''With Material
    .Reset
    .Name "FS_Duroid5880"
    .Type "Normal"
    .Epsilon "2.2"
    .TanD "0.0009"
    .TanDGiven "True"
    .TanDModel "ConstTanD"
    .Create
End With''')
        log.info('[3/7] Building substrate, finite ground, inset-fed patch')
        h,t=d['substrate_h_mm'],d['metal_t_mm']
        w,l,fw=d['patch_w_mm'],d['patch_l_mm'],d['feed_w_mm']
        y0=d['patch_y0_mm']; yi=y0+d['inset_mm']; y1=y0+l
        g=fw/2+d['inset_gap_mm']
        add('Substrate',brick('Substrate','Dielectric','FS_Duroid5880',-30,30,0,65,0,h))
        add('Ground',brick('Ground','Ground','PEC',-30,30,0,65,-t,0))
        add('Patch body',brick('PatchMain','Radiator','PEC',-w/2,w/2,yi,y1,h,h+t))
        add('Patch left',brick('PatchLeft','Radiator','PEC',-w/2,-g,y0,yi,h,h+t))
        add('Patch right',brick('PatchRight','Radiator','PEC',g,w/2,y0,yi,h,h+t))
        add('Feed line',brick('Feed','Radiator','PEC',-fw/2,fw/2,0,yi+0.05,h,h+t))
        add('Join radiating metal','''Solid.Add "Radiator:PatchMain", "Radiator:PatchLeft"
Solid.Add "Radiator:PatchMain", "Radiator:PatchRight"
Solid.Add "Radiator:PatchMain", "Radiator:Feed"''')
        log.info('[4/7] Setting boundaries and waveguide port')
        add('Open radiation boundaries','''With Boundary
    .Xmin "expanded open"
    .Xmax "expanded open"
    .Ymin "open"
    .Ymax "expanded open"
    .Zmin "expanded open"
    .Zmax "expanded open"
End With''')
        add('Waveguide port 1',f'''With Port
    .Reset
    .PortNumber "1"
    .NumberOfModes "1"
    .Coordinates "Free"
    .Orientation "ymin"
    .PortOnBound "False"
    .Xrange "-{d['port_x_half_mm']}", "{d['port_x_half_mm']}"
    .Yrange "0", "0"
    .Zrange "{-t}", "{d['port_zmax_mm']}"
    .XrangeAdd "0", "0"
    .YrangeAdd "0", "0"
    .ZrangeAdd "0", "0"
    .ReferencePlaneDistance "0"
    .Create
End With''')
        log.info('[5/7] Saving baseline model: %s',path)
        project.save(str(path),allow_overwrite=False)
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError('CST project not saved')
        if args.build_only:
            log.info('BUILD ONLY COMPLETE; solver was not run')
            return 0
        log.info('[6/7] Running one full-wave CST simulation')
        runner=getattr(model,'run_solver',None)
        if runner is None:
            runner=project.modeler.run_solver
        ret=runner()
        if ret is False:
            raise RuntimeError('CST run_solver returned False')
        project.save(str(path),allow_overwrite=True)
        project.close(); project=None
        log.info('[7/7] Reading actual S11 from saved CST results')
        export_results(path,out,d,log)
        log.info('PHASE 1B SOLVER AND EXPORT COMPLETE | %.2f s',time.perf_counter()-start)
        return 0
    except Exception:
        log.exception('PHASE 1B FAILED; see last completed stage and history file')
        return 1
    finally:
        if project is not None:
            try: project.close()
            except Exception: log.warning('Project close failed',exc_info=True)
        if de is not None:
            try: de.close()
            except Exception: log.warning('Environment close failed',exc_info=True)


if __name__=='__main__':
    sys.exit(main())
