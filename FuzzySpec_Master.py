"""FuzzySpec Master | unified CST + ML experiment runner.
Source geometry and replay metrics: supplied Phase3C final archive (2026-12-03).
No old source files are overwritten. Real solver only; no synthetic research results.
Run --help, --status, --self-test. Read CONFIG before changing scientific settings.
"""
from __future__ import annotations
import argparse, csv, hashlib, inspect, itertools, json, logging, math, os, pickle, random, shutil, sys, time, zipfile
from pathlib import Path
from datetime import datetime
import numpy as np

# ==================== USER CONFIGURATION (EDIT HERE) ====================
ROOT = Path(r"E:\FuzzySpec_Research")
RUN_NAME = "master_v1"
# CLI --until overrides this. Later stages stop if scientific gates fail.
STOP_AFTER = "feed"
BANDS = ((2.79,2.81),(3.69,3.71))
MATCH_DB = -10.0
IMPROVE_DB = 0.5
RNG_SEED = 20261203
FEED_INSETS = (12.,10.,14.,8.,16.)
JOINT_BUDGET = 30
# CST-specific mesh history commands: paste TWO independently recorded,
# progressively finer mesh settings from your licensed CST 2025 History List.
# Do not guess syntax. Empty = safe stop at mesh stage with instructions.
MESH_COMMANDS = ("", "")
MESH_TOL_DB = 0.5
# Data: independent random-mask families; each has one anchor + three edits.
DATA_GROUPS = 60  # 36 train, 6 validation, 9 calibration, 9 test groups
EDITS_PER_GROUP = 3
MAX_REMOVED = 8
ENSEMBLE = 3
EPOCHS = 100
BATCH_SIZE = 32
LEARNING_RATE = 0.001
# Small pilot matched-budget comparisons; enlarge for final paper.
OPT_SEEDS = 3
OPT_BUDGET = 16  # actual CST calls per method per starting geometry
POOL_SIZE = 64
ROBUSTNESS_N = 12
TOL_MM = 0.10
TOL_ER = 0.05
# Optional CST-recorded history for lossy copper + 2.8/3.7 GHz monitors.
# When provided, the selected geometry is solved and S11 exported automatically.
# Verified gain, efficiency and field evidence must still be supplied.
RADIATION_COMMANDS = ""
# No automatic radiation claim: CST monitor/real copper evidence needed.
# =======================================================================
BASE_DESIGN = {'target_GHz': 2.8,
 'secondary_target_GHz': 3.7,
 'er': 2.2,
 'tan_delta': 0.0009,
 'substrate_h_mm': 1.575,
 'metal_t_mm': 0.035,
 'board_w_mm': 60.0,
 'board_l_mm': 65.0,
 'patch_w_mm': 42.322634,
 'patch_l_mm': 35.293796,
 'feed_w_mm': 4.893302,
 'patch_y0_mm': 20.0,
 'inset_mm': 11.646953,
 'inset_gap_mm': 0.8,
 'port_x_half_mm': 14.0,
 'port_zmax_mm': 10.0,
 'fmin_GHz': 2.0,
 'fmax_GHz': 6.0,
 'conductor': 'PEC',
 'solver': 'HF Time Domain',
 'normalization': 'CST default port reference'}

BASE_HISTORY = [('Units and solver',
  'With Units\r\n'
  '    .Geometry "mm"\r\n'
  '    .Frequency "GHz"\r\n'
  '    .Time "ns"\r\n'
  'End With\r\n'
  'ChangeSolverType "HF Time Domain"\r\n'
  'Solver.FrequencyRange "2", "6"'),
 ('Substrate material',
  'With Material\r\n'
  '    .Reset\r\n'
  '    .Name "FS_Duroid5880"\r\n'
  '    .Type "Normal"\r\n'
  '    .Epsilon "2.2"\r\n'
  '    .TanD "0.0009"\r\n'
  '    .TanDGiven "True"\r\n'
  '    .TanDModel "ConstTanD"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Substrate',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "Substrate"\r\n'
  '    .Component "Dielectric"\r\n'
  '    .Material "FS_Duroid5880"\r\n'
  '    .Xrange "-30.000000", "30.000000"\r\n'
  '    .Yrange "0.000000", "65.000000"\r\n'
  '    .Zrange "0.000000", "1.575000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Ground',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "Ground"\r\n'
  '    .Component "Ground"\r\n'
  '    .Material "PEC"\r\n'
  '    .Xrange "-30.000000", "30.000000"\r\n'
  '    .Yrange "0.000000", "65.000000"\r\n'
  '    .Zrange "-0.035000", "0.000000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Patch body',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "PatchMain"\r\n'
  '    .Component "Radiator"\r\n'
  '    .Material "PEC"\r\n'
  '    .Xrange "-21.161317", "21.161317"\r\n'
  '    .Yrange "31.646953", "55.293796"\r\n'
  '    .Zrange "1.575000", "1.610000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Patch left',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "PatchLeft"\r\n'
  '    .Component "Radiator"\r\n'
  '    .Material "PEC"\r\n'
  '    .Xrange "-21.161317", "-3.246651"\r\n'
  '    .Yrange "20.000000", "31.646953"\r\n'
  '    .Zrange "1.575000", "1.610000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Patch right',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "PatchRight"\r\n'
  '    .Component "Radiator"\r\n'
  '    .Material "PEC"\r\n'
  '    .Xrange "3.246651", "21.161317"\r\n'
  '    .Yrange "20.000000", "31.646953"\r\n'
  '    .Zrange "1.575000", "1.610000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Feed line',
  'With Brick\r\n'
  '    .Reset\r\n'
  '    .Name "Feed"\r\n'
  '    .Component "Radiator"\r\n'
  '    .Material "PEC"\r\n'
  '    .Xrange "-2.446651", "2.446651"\r\n'
  '    .Yrange "0.000000", "31.696953"\r\n'
  '    .Zrange "1.575000", "1.610000"\r\n'
  '    .Create\r\n'
  'End With'),
 ('Join radiating metal',
  'Solid.Add "Radiator:PatchMain", "Radiator:PatchLeft"\r\n'
  'Solid.Add "Radiator:PatchMain", "Radiator:PatchRight"\r\n'
  'Solid.Add "Radiator:PatchMain", "Radiator:Feed"'),
 ('Open radiation boundaries',
  'With Boundary\r\n'
  '    .Xmin "expanded open"\r\n'
  '    .Xmax "expanded open"\r\n'
  '    .Ymin "open"\r\n'
  '    .Ymax "expanded open"\r\n'
  '    .Zmin "expanded open"\r\n'
  '    .Zmax "expanded open"\r\n'
  'End With'),
 ('Waveguide port 1',
  'With Port\r\n'
  '    .Reset\r\n'
  '    .PortNumber "1"\r\n'
  '    .NumberOfModes "1"\r\n'
  '    .Coordinates "Free"\r\n'
  '    .Orientation "ymin"\r\n'
  '    .PortOnBound "False"\r\n'
  '    .Xrange "-14.0", "14.0"\r\n'
  '    .Yrange "0", "0"\r\n'
  '    .Zrange "-0.035", "10.0"\r\n'
  '    .XrangeAdd "0", "0"\r\n'
  '    .YrangeAdd "0", "0"\r\n'
  '    .ZrangeAdd "0", "0"\r\n'
  '    .ReferencePlaneDistance "0"\r\n'
  '    .Create\r\n'
  'End With')]

REFERENCES = [{'seed': '3C-33',
  'slot': {'depth_mm': 22.5, 'width_mm': 2.5, 'center_x_mm': -10.5806585},
  'inset_mm': 11.646953,
  'pixels': [],
  'expected': {'s11_2p8_db': -10.46417192741747,
               's11_3p7_db': -7.456686845655291,
               'worst_B1_db': -9.09183259966165,
               'worst_B2_db': -6.765137107821796}},
 {'seed': '3C-07',
  'slot': {'depth_mm': 20.5, 'width_mm': 1.75, 'center_x_mm': -10.5806585},
  'inset_mm': 11.646953,
  'pixels': [],
  'expected': {'s11_2p8_db': -11.027942629298597,
               's11_3p7_db': -5.782500532646619,
               'worst_B1_db': -10.094656272502775,
               'worst_B2_db': -4.641871573182111}},
 {'seed': '3C-01',
  'slot': {'depth_mm': 22, 'width_mm': 2.5, 'center_x_mm': -10.5806585},
  'inset_mm': 11.646953,
  'pixels': [],
  'expected': {'s11_2p8_db': -10.55858983698876,
               's11_3p7_db': -7.24101429846956,
               'worst_B1_db': -9.2037393224835,
               'worst_B2_db': -6.5564932001480045}}]

def brick(name, comp, mat, x0, x1, y0, y1, z0, z1):
    return f'With Brick\n    .Reset\n    .Name "{name}"\n    .Component "{comp}"\n    .Material "{mat}"\n    .Xrange "{x0:.6f}", "{x1:.6f}"\n    .Yrange "{y0:.6f}", "{y1:.6f}"\n    .Zrange "{z0:.6f}", "{z1:.6f}"\n    .Create\nEnd With'

def cell(d, r, c):
    w, l, y0 = (d[k] for k in ('patch_w_mm', 'patch_l_mm', 'patch_y0_mm'))
    return (-w / 2 + c * w / 10, -w / 2 + (c + 1) * w / 10, y0 + r * l / 10, y0 + (r + 1) * l / 10)

def eligible(d, r, c):
    x0, x1, y0, y1 = cell(d, r, c)
    yi = d['patch_y0_mm'] + d['inset_mm']
    g = d['feed_w_mm'] / 2 + d['inset_gap_mm']
    central = x1 > -g - 1e-06 and x0 < g + 1e-06
    return not (central and y0 < yi + d['patch_l_mm'] / 10)

def load_trace(path):
    a = np.genfromtxt(path, delimiter=',', names=True, dtype=float, encoding='utf-8-sig')
    f = np.atleast_1d(a['frequency_GHz'])
    db = np.atleast_1d(a['S11_dB'])
    if len(f) < 10 or not np.isfinite(f).all() or (not np.isfinite(db).all()) or np.any(np.diff(f) <= 0) or (f[0] > 2.01) or (f[-1] < 5.99):
        raise ValueError(f'Invalid trace: {path}')
    return (f, db)

def band_worst(f, db, band):
    a, b = band
    if a < f[0] or b > f[-1]:
        raise ValueError('Band outside trace')
    vals = np.r_[np.interp([a, b], f, db), db[(f > a) & (f < b)]]
    return float(vals.max())

def metrics(path):
    f, db = load_trace(path)
    return dict(s11_2p8_db=float(np.interp(2.8, f, db)), s11_3p7_db=float(np.interp(3.7, f, db)), worst_B1_db=band_worst(f, db, BANDS[0]), worst_B2_db=band_worst(f, db, BANDS[1]))

def geometry(d, slot, inset, blocks):
    """Rebuild four radiating bricks, preserve the rest of the history exactly."""
    d = dict(d, inset_mm=float(inset))
    w, l, fw = (d[k] for k in ('patch_w_mm', 'patch_l_mm', 'feed_w_mm'))
    h, t = (d['substrate_h_mm'], d['metal_t_mm'])
    y0 = d['patch_y0_mm']
    yi = y0 + inset
    top = y0 + l
    g = fw / 2 + d['inset_gap_mm']
    x = slot['center_x_mm']
    sw = slot['width_mm']
    dep = slot['depth_mm']
    left, right = (x - sw / 2, x + sw / 2)
    bottom = top - dep
    if not (0 < inset < l - 1 and 0 < g < w / 2 - 1 and (0 < dep < l - 1) and (sw > 0) and (-w / 2 + 1 < left < right < w / 2 - 1) and (right < -g - 1 or left > g + 1 or bottom > yi + 1)):
        raise ValueError(f'Unsafe slot/inset combination: {slot}, {inset}')

    def metal(name, x0, x1, a, z):
        return brick(name, 'Radiator', 'PEC', x0, x1, a, z, h, h + t)
    replacements = {'Patch body': metal('PatchMain', -w / 2, w / 2, yi, top), 'Patch left': metal('PatchLeft', -w / 2, -g, y0, yi), 'Patch right': metal('PatchRight', g, w / 2, y0, yi), 'Feed line': metal('Feed', -fw / 2, fw / 2, 0, yi + 0.05)}
    result = []
    for label, txt in blocks:
        result.append((label, replacements.get(label, txt)))
        if label == 'Join radiating metal':
            result.extend([('Create offset slot cutter', brick('OffsetSlot', 'PixelTools', 'PEC', left, right, bottom, top, h, h + t)), ('Subtract offset slot', 'Solid.Subtract "Radiator:PatchMain", "PixelTools:OffsetSlot"')])
    return (d, result, [left, right, bottom, top])

def export_results(path, out, d, log):
    import cst.results as cr
    pf = cr.ProjectFile(str(path))
    mod = pf.get_3d()
    tree = list(mod.get_tree_items())
    (out / 'result_tree.txt').write_text('\n'.join(map(str, tree)), encoding='utf-8')
    key = '1D Results\\S-Parameters\\S1,1'
    if key not in tree:
        raise RuntimeError(f"S11 tree item not found. See {out / 'result_tree.txt'}")
    item = mod.get_result_item(key)
    f = np.asarray(item.get_xdata(), dtype=float)
    s = np.asarray(item.get_ydata(), dtype=complex)
    if f.ndim != 1 or s.ndim != 1 or len(f) != len(s) or (len(f) < 10):
        raise RuntimeError('Invalid S11 result dimensions')
    if not (np.isfinite(f).all() and np.isfinite(s).all()):
        raise RuntimeError('Non-finite S11 values')
    ix = np.argsort(f)
    f, s = (f[ix], s[ix])
    if f[0] > 2.01 or f[-1] < 5.99 or np.any(np.diff(f) <= 0):
        raise RuntimeError(f'Unexpected frequency grid (expected GHz, 2–6): {f[0]} to {f[-1]}')
    db = 20 * np.log10(np.maximum(np.abs(s), 1e-15))
    with (out / 's11.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['frequency_GHz', 'S11_real', 'S11_imag', 'S11_dB'])
        w.writerows(zip(f, s.real, s.imag, db))
    minima = np.where((db[1:-1] < db[:-2]) & (db[1:-1] <= db[2:]))[0] + 1
    resonances = [{'frequency_GHz': float(f[i]), 'S11_dB': float(db[i])} for i in minima]
    j = int(np.argmin(db))
    below = db <= -10
    bands = []
    for start in np.flatnonzero(below & np.r_[True, ~below[:-1]]):
        end = start
        while end + 1 < len(f) and below[end + 1]:
            end += 1
        a, b = (float(f[start]), float(f[end]))
        if start > 0 and db[start] != db[start - 1]:
            a = float(f[start - 1] + (-10 - db[start - 1]) * (f[start] - f[start - 1]) / (db[start] - db[start - 1]))
        if end + 1 < len(f) and db[end + 1] != db[end]:
            b = float(f[end] + (-10 - db[end]) * (f[end + 1] - f[end]) / (db[end + 1] - db[end]))
        bands.append({'low_GHz': a, 'high_GHz': b, 'bandwidth_MHz': (b - a) * 1000, 'sweep_edge_clipped': bool(start == 0 or end == len(f) - 1)})
    summary = {'status': 'RESULT_EXTRACTED', 'samples': len(f), 'deepest_minimum_GHz': float(f[j]), 'deepest_S11_dB': float(db[j]), 'S11_at_2p8_GHz_dB': float(np.interp(2.8, f, db)), 'S11_at_3p7_GHz_dB': float(np.interp(3.7, f, db)), 'local_minima': resonances, 'minus10dB_bands': bands, 'reference_impedance_note': d['normalization']}
    (out / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(f, db, label='CST S11')
    ax.axhline(-10, linestyle='--', label='-10 dB')
    for target in (2.8, 3.7):
        ax.axvline(target, linestyle=':', label=f'{target} GHz target')
    ax.set(xlabel='Frequency (GHz)', ylabel='S11 (dB)', title='FuzzySpec full-wave simulation', xlim=(2, 6))
    ax.grid(alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / 's11.png', dpi=300)
    plt.close(fig)
    log.info('Deepest S11: %.3f dB at %.6f GHz', db[j], f[j])
    log.info('S11 at 2.8 GHz: %.3f dB', summary['S11_at_2p8_GHz_dB'])
    log.info('S11 at 3.7 GHz: %.3f dB', summary['S11_at_3p7_GHz_dB'])
    log.info('Measured -10 dB bands: %s', bands)
    log.info('S11 export complete. This is not a mesh-convergence or radiation validation.')

# ==================== PERSISTENCE AND CST ENGINE ====================
LOG = logging.getLogger('FuzzySpec')
STAGES = ('feed', 'joint', 'reference', 'mesh', 'pixel', 'dataset', 'train', 'uncertainty', 'inverse', 'compare', 'ablation', 'robustness', 'radiation', 'report')

class Gate(Exception):
    """A scientifically necessary stop, not an execution failure."""

class BudgetStop(Exception):
    pass

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def normalized(x):
    return json.loads(json.dumps(x, sort_keys=True, allow_nan=False))

def digest(x):
    return hashlib.sha256(json.dumps(normalized(x), sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def sha(path):
    with Path(path).open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(normalized(obj), indent=2, allow_nan=False), encoding='utf8')
    os.replace(tmp, path)

def csv_write(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys((k for row in rows for k in row)))
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='', encoding='utf8') as f:
        if fields:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: json.dumps(v, sort_keys=True) if isinstance(v, (list, dict)) else v for k, v in row.items()})
    os.replace(tmp, path)

def timestamp():
    return datetime.now().strftime('%Y%m%d_%H%M%S_%f')

def design_only(q):
    return dict(slot=q['slot'], inset_mm=float(q['inset_mm']), pixels=sorted([int(i) for i in q.get('pixels', [])]), **{'er': float(q['er'])} if 'er' in q else {})

def rectangle_overlap(a, b):
    return min(a[1], b[1]) - max(a[0], b[0]) > 1e-07 and min(a[3], b[3]) - max(a[2], b[2]) > 1e-07

def pixel_sets(q):
    d = dict(BASE_DESIGN, inset_mm=q['inset_mm'])
    w = d['patch_w_mm']
    l = d['patch_l_mm']
    y0 = d['patch_y0_mm']
    slot = q['slot']
    top = y0 + l
    x = slot['center_x_mm']
    sw = slot['width_mm']
    dep = slot['depth_mm']
    cut = (x - sw / 2, x + sw / 2, top - dep, top)
    g = d['feed_w_mm'] / 2 + d['inset_gap_mm']
    yi = y0 + d['inset_mm']
    gap = (-g, g, y0, yi)
    full = set()
    editable = set()
    for i in range(100):
        r, c = divmod(i, 10)
        rect = cell(d, r, c)
        if not rectangle_overlap(rect, cut) and (not rectangle_overlap(rect, gap)):
            full.add(i)
            if eligible(d, r, c):
                editable.add(i)
    roots = {i for i in full if i % 10 in (4, 5) and cell(d, *divmod(i, 10))[2] >= yi - 1e-07}
    if not roots:
        raise ValueError('No protected connected feed-adjacent cell')
    editable -= roots
    return (full, editable, roots)

def connected(q):
    full, editable, roots = pixel_sets(q)
    removed = set(q.get('pixels', []))
    if not removed <= editable or len(removed) > MAX_REMOVED:
        return False
    left = full - removed
    start = min(roots)
    seen = {start}
    stack = [start]
    while stack:
        a = stack.pop()
        r, c = divmod(a, 10)
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            b = rr * 10 + cc
            if 0 <= rr < 10 and 0 <= cc < 10 and (b in left) and (b not in seen):
                seen.add(b)
                stack.append(b)
    return seen == left

def history_for(q, mesh=''):
    q = design_only(q)
    d = dict(BASE_DESIGN)
    if 'er' in q:
        d['er'] = q['er']
    blocks = list(BASE_HISTORY)
    if 'er' in q:
        blocks = [(a, t.replace('.Epsilon "2.2"', f'''.Epsilon "{q['er']:.8f}"''') if a == 'Substrate material' else t) for a, t in blocks]
    d, history, _ = geometry(d, q['slot'], q['inset_mm'], blocks)
    if q['pixels']:
        if not connected(q):
            raise ValueError('Invalid/disconnected pixel mask')
        pos = next((i for i, (a, _) in enumerate(history) if a == 'Subtract offset slot')) + 1
        h, t = (d['substrate_h_mm'], d['metal_t_mm'])
        extra = []
        for i in q['pixels']:
            name = f'PixelCut{i:02d}'
            coords = cell(d, *divmod(i, 10))
            extra.extend([(f'Create pixel cutter {i}', brick(name, 'PixelTools', 'PEC', *coords, h, h + t)), (f'Remove pixel {i}', f'Solid.Subtract "Radiator:PatchMain", "PixelTools:{name}"')])
        history[pos:pos] = extra
    if mesh.strip():
        history.append(('User-recorded mesh settings', mesh.strip()))
    return (d, history)

def loss(m):
    return sum((max(0.0, m[k] - MATCH_DB) for k in ('worst_B1_db', 'worst_B2_db')))

def feasible(m):
    return all((m[k] <= MATCH_DB for k in ('worst_B1_db', 'worst_B2_db')))

def ordered(rows):
    return sorted(rows, key=lambda m: (loss(m), max(m['worst_B1_db'], m['worst_B2_db']), m['worst_B1_db'] + m['worst_B2_db']))

def trade(m, ref):
    b1 = m['worst_B1_db'] <= MATCH_DB
    b2 = ref['worst_B2_db'] - m['worst_B2_db'] >= IMPROVE_DB
    return dict(B1_preserved=b1, B2_improved=b2, tradeoff=bool(ref['worst_B1_db'] <= MATCH_DB and b2 and (not b1)), joint_success=feasible(m), violation_db=loss(m))

class Runner:

    def __init__(self, root, run, budget):
        self.root = Path(root)
        self.run = self.root / 'master_runs' / run
        self.run.mkdir(parents=True, exist_ok=True)
        self.budget = budget
        self.calls = 0

    def folder(self, stage):
        return self.run / stage

    def invariants(self):
        core = normalized(dict(bands=BANDS, threshold=MATCH_DB, improvement=IMPROVE_DB, base=BASE_DESIGN, history=BASE_HISTORY, geometry_engine=digest([inspect.getsource(history_for), inspect.getsource(geometry), inspect.getsource(brick), inspect.getsource(metrics), inspect.getsource(export_results)])))
        path = self.run / 'run_invariants.json'
        if path.exists() and read(path) != core:
            raise Gate('Run-wide physical settings or solver engine changed. Use a new run; do not mix incompatible experiments.')
        if not path.exists():
            dump(path, core)
        return core

    def begin(self, stage, config):
        folder = self.folder(stage)
        folder.mkdir(exist_ok=True)
        manifest = folder / 'manifest.json'
        frozen = normalized(dict(stage=stage, config=config, bands=BANDS, threshold=MATCH_DB, improvement=IMPROVE_DB, base=BASE_DESIGN, geometry_engine=digest([BASE_HISTORY, inspect.getsource(history_for), inspect.getsource(geometry), inspect.getsource(pixel_sets), inspect.getsource(connected), inspect.getsource(brick), inspect.getsource(cell), inspect.getsource(eligible), inspect.getsource(export_results), inspect.getsource(metrics), inspect.getsource(band_worst), MAX_REMOVED])))
        if manifest.exists():
            if read(manifest) != frozen:
                raise Gate(f'{stage}: frozen configuration differs. Restore original settings or choose a new --run name. Existing results untouched.')
        else:
            dump(manifest, frozen)
        return folder

    def complete(self, stage, result):
        path = self.folder(stage) / 'complete.json'
        result = normalized(result)
        if path.exists() and read(path) != result:
            raise Gate(f'{stage}: frozen completion differs. Use a new run.')
        dump(path, result)
        (path.parent / 'complete.sha256').write_text(sha(path), encoding='ascii')
        LOG.info('STAGE COMPLETE & FROZEN: %s', stage)
        return result

    def require(self, stage):
        path = self.folder(stage) / 'complete.json'
        if not path.is_file():
            raise Gate(f'Complete {stage} first.')
        seal = path.parent / 'complete.sha256'
        if not seal.is_file() or seal.read_text(encoding='ascii').strip() != sha(path):
            raise Gate(f'{stage}: frozen completion hash mismatch.')
        return read(path)

    def solve(self, folder, name, q, mesh=''):
        q = design_only(q)
        d, hist = history_for(q, mesh)
        out = folder / name
        key = digest([q, hist, BANDS, MATCH_DB])
        done = out / 'case_result.json'
        if done.exists():
            old = read(done)
            if old['geometry_sha'] != key or old['trace_sha'] != sha(out / 's11.csv') or (not (out / 'antenna.cst').is_file()):
                raise Gate(f'Invalid cached simulation: {out}. Do not silently replace evidence.')
            return old
        if self.budget is not None and self.calls >= self.budget:
            raise BudgetStop()
        if out.exists():
            out.rename(out.with_name(out.name + '_interrupted_' + timestamp()))
        out.mkdir()
        dump(out / 'case_design.json', dict(design=q, parameters=d, geometry_sha=key))
        mask = np.ones(100, dtype=int)
        mask[q['pixels']] = 0
        np.savetxt(out / 'pixel_matrix.csv', mask.reshape(10, 10), fmt='%d', delimiter=',')
        (out / 'history.vba.txt').write_text('\n\n'.join((f"' {a}\n{t}" for a, t in hist)), encoding='utf8')
        self.calls += 1
        LOG.info('CST [%d] %s / %s | %s', self.calls, folder.name, name, q)
        import cst.interface as ci
        de = project = None
        start = time.perf_counter()
        project_path = out / 'antenna.cst'
        try:
            de = ci.DesignEnvironment()
            project = de.new_mws()
            model = project.model3d
            for a, t in hist:
                model.add_to_history(a, t)
            project.save(str(project_path), allow_overwrite=False)
            if not project_path.is_file() or project_path.stat().st_size == 0:
                raise RuntimeError('CST save failed')
            solver = getattr(model, 'run_solver', None)
            if solver is None:
                solver = project.modeler.run_solver
            if solver() is False:
                raise RuntimeError('Solver returned False')
            project.save(str(project_path), allow_overwrite=True)
            project.close()
            project = None
            export_results(project_path, out, d, LOG)
            row = dict(metrics(out / 's11.csv'), design=q, geometry_sha=key, trace_sha=sha(out / 's11.csv'), path=str(out.relative_to(self.run)), elapsed_s=round(time.perf_counter() - start, 3))
            row.update(joint_success=feasible(row), violation_db=loss(row))
            dump(done, row)
            return row
        except Exception as e:
            dump(out / 'error.json', dict(error=repr(e)))
            raise
        finally:
            if project is not None:
                try:
                    project.close()
                except Exception:
                    LOG.warning('Project close failed', exc_info=True)
            if de is not None:
                try:
                    de.close()
                except Exception:
                    LOG.warning('Environment close failed', exc_info=True)

    def sweep(self, stage, tasks, config, reference=None, mesh='', replays=()):
        folder = self.begin(stage, dict(config=config, tasks=tasks, replays=list(replays), mesh=mesh))
        rows = []
        for i, q in enumerate(tasks):
            result = self.solve(folder, f'case_{i:04d}', q, mesh)
            if i < len(replays):
                err = max((abs(result[k] - replays[i][k]) for k in replays[i]))
                LOG.info('Replay %d max metric error %.4f dB', i, err)
                if err > 0.25:
                    raise Gate(f'{stage}: replay error {err:.3f} dB exceeds 0.25 dB.')
            if reference is not None:
                result = dict(result, **trade(result, reference))
            rows.append(result)
            csv_write(folder / 'results.csv', rows)
        sweep_plots(folder, rows)
        self.complete(stage, dict(count=len(rows), new_count=len(rows) - len(replays), best=ordered(rows)[0], feasible_count=sum((feasible(q) for q in rows)), rows=rows))
        return rows

def sweep_plots(folder, rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.scatter([r['worst_B1_db'] for r in rows], [r['worst_B2_db'] for r in rows])
    ax.axvline(MATCH_DB, ls='--')
    ax.axhline(MATCH_DB, ls='--')
    ax.set(xlabel='Worst S11 in B1 (dB)', ylabel='Worst S11 in B2 (dB)')
    ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(folder / 'tradeoffs.png', dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 5))
    for row in ordered(rows)[:5]:
        f, db = load_trace(folder.parent / row['path'] / 's11.csv')
        ax.plot(f, db, label=Path(row['path']).name)
    for lo, hi in BANDS:
        ax.axvspan(lo, hi, alpha=0.15)
    ax.axhline(MATCH_DB, ls='--')
    ax.set(xlabel='Frequency (GHz)', ylabel='S11 (dB)', xlim=(2.5, 4.3))
    ax.legend()
    ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(folder / 'leading_spectra.png', dpi=200)
    plt.close(fig)


# ==================== DESIGN AND PHYSICAL VALIDATION ====================
def feed_stage(r):
    tasks = [design_only(q) for q in REFERENCES]
    tasks += [dict(design_only(q), inset_mm=i) for i in FEED_INSETS for q in REFERENCES]
    r.sweep('feed', tasks, dict(insets=FEED_INSETS), replays=[q['expected'] for q in REFERENCES], reference=REFERENCES[1]['expected'])

def joint_stage(r):
    parent = r.require('feed')
    seeds = ordered(parent['rows'])[:3]
    tasks = []
    seen = {digest(q['design']) for q in parent['rows']}
    rng = random.Random(RNG_SEED)
    offsets = list(itertools.product((-0.75, 0, 0.75), (-0.5, 0, 0.5), (-0.75, 0, 0.75), (-1.0, 0, 1.0)))
    rng.shuffle(offsets)
    for dl, dw, dx, di in offsets:
        for row in seeds:
            q = design_only(row['design'])
            s = q['slot']
            q['slot'] = dict(depth_mm=round(s['depth_mm'] + dl, 6), width_mm=round(s['width_mm'] + dw, 6), center_x_mm=round(s['center_x_mm'] + dx, 6))
            q['inset_mm'] = round(q['inset_mm'] + di, 6)
            if not (1 <= q['slot']['width_mm'] <= 5 and 7 <= q['inset_mm'] <= 17):
                continue
            try:
                history_for(q)
            except ValueError:
                continue
            h = digest(q)
            if h in seen:
                continue
            seen.add(h)
            tasks.append(q)
            if len(tasks) == JOINT_BUDGET:
                break
        if len(tasks) == JOINT_BUDGET:
            break
    if len(tasks) != JOINT_BUDGET:
        raise Gate('Not enough valid joint candidates; review budget and geometry limits.')
    r.sweep('joint', tasks, dict(parent=digest(parent), budget=JOINT_BUDGET), reference=REFERENCES[1]['expected'])

def reference_stage(r):
    rows = r.require('feed')['rows'] + r.require('joint')['rows']
    ranked = ordered(rows)
    folder = r.begin('reference', dict(candidates=digest(rows)))
    csv_write(folder / 'ranking.csv', ranked)
    if not feasible(ranked[0]):
        raise Gate(f'No complete dual-band design. Best violation {loss(ranked[0]):.3f} dB. Inspect reference/ranking.csv; use a new run for revised search. AI stages intentionally blocked.')
    r.complete('reference', dict(best=ranked[0], feasible_count=sum((feasible(x) for x in rows))))

def mesh_stage(r):
    ref = r.require('reference')['best']
    q = ref['design']
    if len(MESH_COMMANDS) != 2 or not all((s.strip() for s in MESH_COMMANDS)) or MESH_COMMANDS[0].strip() == MESH_COMMANDS[1].strip():
        raise Gate('Mesh: paste TWO distinct, progressively finer CST 2025 mesh history blocks into MESH_COMMANDS. Check actual mesh cell counts and solver convergence. No invented CST commands are used.')
    folder = r.begin('mesh', dict(reference=ref, commands=MESH_COMMANDS, tolerance=MESH_TOL_DB))
    rows = [r.solve(folder, f'mesh_{i}', q, cmd) for i, cmd in enumerate(MESH_COMMANDS)]
    f0, s0 = load_trace(r.run / ref['path'] / 's11.csv')
    f1, s1 = load_trace(folder / 'mesh_0' / 's11.csv')
    f2, s2 = load_trace(folder / 'mesh_1' / 's11.csv')
    grid = np.linspace(BANDS[0][0], BANDS[0][1], 41).tolist() + np.linspace(BANDS[1][0], BANDS[1][1], 41).tolist()
    errors = [float(np.max(abs(np.interp(grid, fa, sa) - np.interp(grid, fb, sb)))) for fa, sa, fb, sb in ((f0, s0, f1, s1), (f1, s1, f2, s2))]
    dump(folder / 'mesh_comparison.json', dict(errors_db=errors, rows=rows))
    evidence = folder / 'mesh_evidence.json'
    if not evidence.exists():
        dump(folder / 'mesh_evidence_template.json', dict(mesh_cells=[0, 0, 0], solver_converged=[False, False, False], notes='', evidence_files=[]))
        raise Gate(f"Inspect the three CST projects and fill {folder / 'mesh_evidence_template.json'}; save as mesh_evidence.json with actual mesh cell counts, convergence and evidence file paths.")
    ev = read(evidence)
    counts = ev.get('mesh_cells', [])
    files = [Path(p) for p in ev.get('evidence_files', [])]
    if len(counts) != 3 or not 0 < counts[0] < counts[1] < counts[2] or ev.get('solver_converged') != [True, True, True] or (not files) or (not all((p.is_file() for p in files))):
        raise Gate('Mesh evidence incomplete or not progressively refined.')
    if not all((feasible(x) for x in [ref] + rows)) or errors[-1] > MESH_TOL_DB:
        raise Gate('Mesh convergence/feasibility test failed; inspect mesh_comparison.json.')
    r.complete('mesh', dict(best=rows[-1], commands=MESH_COMMANDS[-1], errors_db=errors, evidence=ev, evidence_hashes={str(p): sha(p) for p in files}))

def pixel_stage(r):
    parent = r.require('mesh')
    base = parent['best']['design']
    full, allowed, roots = pixel_sets(base)
    if not connected(base) or len(allowed) < 10:
        raise Gate('Conservative 10x10 mask connectivity check failed.')
    folder = r.begin('pixel', dict(base=base, mesh=parent['commands'], allowed=sorted(allowed), max_removed=MAX_REMOVED))
    replay = r.solve(folder, 'base', base, parent['commands'])
    test = None
    for i in sorted(allowed):
        q = dict(base, pixels=[i])
        if connected(q):
            test = r.solve(folder, 'single_pixel', q, parent['commands'])
            break
    if test is None:
        raise Gate('No valid single-pixel edit.')
    if max((abs(replay[k] - parent['best'][k]) for k in ('worst_B1_db', 'worst_B2_db'))) > MESH_TOL_DB:
        raise Gate('Pixel base replay differs.')
    np.savetxt(folder / 'editable_mask.csv', np.array([int(i in allowed) for i in range(100)]).reshape(10, 10), fmt='%d', delimiter=',')
    r.complete('pixel', dict(base=base, allowed=sorted(allowed), mesh=parent['commands'], baseline=replay, test=test))


# ==================== GROUPED PAIRED DATASET ====================
def random_mask(base, allowed, rng, n):
    for _ in range(500):
        q = dict(base, pixels=sorted(rng.sample(allowed, n)))
        if connected(q):
            return q['pixels']
    raise Gate('Unable to sample connected mask; reduce MAX_REMOVED.')

def neighbors(base, mask, allowed):
    mask = set(mask)
    out = []
    for i in allowed:
        cand = sorted(mask ^ {i})
        if connected(dict(base, pixels=cand)):
            out.append(cand)
    return out

def dataset_stage(r):
    p = r.require('pixel')
    base = p['base']
    allowed = p['allowed']
    rng = random.Random(RNG_SEED + 20)
    groups = []
    used = set()
    for group in range(DATA_GROUPS):
        for _ in range(1000):
            anchor = random_mask(base, allowed, rng, rng.randint(2, min(MAX_REMOVED - 1, 6)))
            if tuple(anchor) in used:
                continue
            candidates = [x for x in neighbors(base, anchor, allowed) if tuple(x) not in used]
            if len(candidates) >= EDITS_PER_GROUP:
                children = rng.sample(candidates, EDITS_PER_GROUP)
                used.update(map(tuple, [anchor] + children))
                groups.append([anchor] + children)
                break
        else:
            raise Gate('Dataset unique-mask sampler exhausted; adjust settings.')
    order = list(range(DATA_GROUPS))
    rng.shuffle(order)
    ntrain = int(0.6 * DATA_GROUPS)
    nval = int(0.1 * DATA_GROUPS)
    ncal = int(0.15 * DATA_GROUPS)
    split = {g: 'train' if j < ntrain else 'val' if j < ntrain + nval else 'cal' if j < ntrain + nval + ncal else 'test' for j, g in enumerate(order)}
    folder = r.begin('dataset', dict(pixel=digest(p), groups=groups, splits=split, seed=RNG_SEED))
    rows = []
    pairs = []
    grid = np.linspace(2, 6, 201)
    for g, masks in enumerate(groups):
        result = [r.solve(folder, f'g{g:04d}_m{j}', dict(base, pixels=m), p['mesh']) for j, m in enumerate(masks)]
        rows.extend((dict(v, group=g, split=split[g]) for v in result))
        for j in range(1, len(result)):
            a, b = (result[0], result[j])
            pairs.append(dict(group=g, split=split[g], parent=a, child=b))
        csv_write(folder / 'geometry_results.csv', rows)
        dump(folder / 'pairs.json', pairs)
    X = []
    Y = []
    parent_y = []
    splits = []
    ids = []
    for pair in pairs:
        a, b = (pair['parent'], pair['child'])
        X.append(mask_input(a['design']['pixels'], b['design']['pixels']))
        av = np.array([a['worst_B1_db'], a['worst_B2_db']])
        bv = np.array([b['worst_B1_db'], b['worst_B2_db']])
        fa, sa = load_trace(r.run / a['path'] / 's11.csv')
        fb, sb = load_trace(r.run / b['path'] / 's11.csv')
        Y.append(np.r_[bv - av, np.interp(grid, fb, sb) - np.interp(grid, fa, sa)])
        parent_y.append(av)
        splits.append(pair['split'])
        ids.append(pair['group'])
    np.savez_compressed(folder / 'dataset.npz', X=np.asarray(X, dtype=np.float32), Y=np.asarray(Y, dtype=np.float32), parent_y=np.asarray(parent_y), split=np.asarray(splits), groups=np.asarray(ids), frequency_GHz=grid)
    r.complete('dataset', dict(geometries=len(rows), pairs=len(pairs), groups=DATA_GROUPS, split_counts={s: splits.count(s) for s in ('train', 'val', 'cal', 'test')}, dataset_sha=sha(folder / 'dataset.npz'), pairs_sha=sha(folder / 'pairs.json')))

def mask_input(parent, child):
    a = np.ones(100, dtype=np.float32)
    b = a.copy()
    a[list(parent)] = 0
    b[list(child)] = 0
    return np.stack([a.reshape(10, 10), b.reshape(10, 10), (b - a).reshape(10, 10)])

# ==================== NEURAL SURROGATES ====================
ARCHS = ('cnn', 'resnet', 'transformer')

def torch_lib():
    try:
        import torch
    except ImportError as exc:
        raise Gate('PyTorch missing in this interpreter. Install PyTorch in a separate ML environment, then run this same file --stage train and --stage uncertainty there. Use the CST interpreter for solver stages.') from exc
    return torch

def network(arch, output):
    torch = torch_lib()
    nn = torch.nn

    class Residual(nn.Module):

        def __init__(self, c):
            super().__init__()
            self.layers = nn.Sequential(nn.Conv2d(c, c, 3, padding=1), nn.ReLU(), nn.Conv2d(c, c, 3, padding=1))

        def forward(self, x):
            return torch.relu(x + self.layers(x))

    class Transformer(nn.Module):

        def __init__(self):
            super().__init__()
            self.embed = nn.Linear(3, 32)
            self.pos = nn.Parameter(torch.zeros(1, 100, 32))
            self.encoder = nn.TransformerEncoder(nn.TransformerEncoderLayer(32, 4, 64, dropout=0.1, batch_first=True), 2)
            self.head = nn.Sequential(nn.Flatten(), nn.Linear(3200, 64), nn.ReLU(), nn.Linear(64, output))

        def forward(self, x):
            return self.head(self.encoder(self.embed(x.flatten(2).transpose(1, 2)) + self.pos))
    if arch == 'transformer':
        return Transformer()
    stem = [nn.Conv2d(3, 32, 3, padding=1), nn.ReLU()]
    stem += [Residual(32), Residual(32)] if arch == 'resnet' else [nn.Conv2d(32, 32, 3, padding=1), nn.ReLU(), nn.Conv2d(32, 32, 3, padding=1), nn.ReLU()]
    return nn.Sequential(*stem, nn.Flatten(), nn.Linear(3200, 64), nn.ReLU(), nn.Dropout(0.1), nn.Linear(64, output))

def save_torch(torch, path, obj):
    tmp = path.with_suffix(path.suffix + '.tmp')
    torch.save(obj, tmp)
    os.replace(tmp, path)

def load_torch(torch, path):
    return torch.load(path, map_location='cpu', weights_only=True)

def train_stage(r):
    torch = torch_lib()
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    p = r.require('dataset')
    file = r.folder('dataset') / 'dataset.npz'
    if sha(file) != p['dataset_sha']:
        raise Gate('Dataset hash mismatch.')
    data = np.load(file, allow_pickle=False)
    X = data['X']
    Y = data['Y']
    split = data['split']
    train = np.where(split == 'train')[0]
    val = np.where(split == 'val')[0]
    test = np.where(split == 'test')[0]
    if min(map(len, (train, val, test))) < 3:
        raise Gate('Insufficient independent split data.')
    folder = r.begin('train', dict(dataset=p['dataset_sha'], archs=ARCHS, ensemble=ENSEMBLE, epochs=EPOCHS, batch=BATCH_SIZE, lr=LEARNING_RATE, seed=RNG_SEED, torch=str(torch.__version__), network=digest(inspect.getsource(network)), training=digest(inspect.getsource(train_stage))))
    mean = Y[train].mean(0)
    std = np.maximum(Y[train].std(0), 0.1)
    yn = (Y - mean) / std
    xt = torch.from_numpy(X)
    yt = torch.from_numpy(yn.astype(np.float32))
    outputs = Y.shape[1]

    def criterion(pred, target):
        return ((pred[:, :2] - target[:, :2]) ** 2).mean() + 0.5 * ((pred[:, 2:] - target[:, 2:]) ** 2).mean()

    def predict(model, idx):
        model.eval()
        with torch.no_grad():
            return model(xt[idx]).numpy() * std + mean
    records = []
    all_predictions = {}
    for ai, arch in enumerate(ARCHS):
        models = []
        for member in range(ENSEMBLE):
            seed = RNG_SEED + 1000 * ai + member
            torch.manual_seed(seed)
            model = network(arch, outputs)
            opt = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE)
            path = folder / f'{arch}_{member}.pt'
            last = folder / f'{arch}_{member}_checkpoint.pt'
            start = 0
            best = float('inf')
            best_epoch = 0
            if last.exists():
                ck = load_torch(torch, last)
                model.load_state_dict(ck['model'])
                opt.load_state_dict(ck['optimizer'])
                start = ck['epoch']
                best = ck['best']
                best_epoch = ck['best_epoch']
            for epoch in range(start, EPOCHS):
                torch.manual_seed(seed + epoch + 1)
                model.train()
                order = np.random.default_rng(seed + epoch).permutation(train)
                for j in range(0, len(order), BATCH_SIZE):
                    idx = order[j:j + BATCH_SIZE]
                    opt.zero_grad()
                    l = criterion(model(xt[idx]), yt[idx])
                    l.backward()
                    opt.step()
                model.eval()
                with torch.no_grad():
                    vl = float(criterion(model(xt[val]), yt[val]))
                if vl < best:
                    best = vl
                    best_epoch = epoch + 1
                    save_torch(torch, path, dict(model=model.state_dict(), mean=torch.from_numpy(mean), std=torch.from_numpy(std), arch=arch, outputs=outputs))
                save_torch(torch, last, dict(model=model.state_dict(), optimizer=opt.state_dict(), epoch=epoch + 1, best=best, best_epoch=best_epoch))
                if (epoch + 1) % 20 == 0:
                    LOG.info('%s member %d epoch %d/%d | val loss %.4f', arch, member, epoch + 1, EPOCHS, vl)
            if not path.exists():
                raise Gate(f'Missing best model {path}')
            ck = load_torch(torch, path)
            model.load_state_dict(ck['model'])
            models.append(predict(model, np.arange(len(X))))
            records.append(dict(architecture=arch, member=member, best_epoch=best_epoch, val_loss=best, checkpoint=path.name, sha256=sha(path)))
        all_predictions[arch] = np.stack(models)
    scores = []
    for arch, arr in all_predictions.items():
        pred = arr.mean(0)
        for name, idx in (('val', val), ('test', test)):
            err = pred[idx] - Y[idx]
            scores.append(dict(architecture=arch, split=name, band_MAE_db=float(abs(err[:, :2]).mean()), band_RMSE_db=float(np.sqrt((err[:, :2] ** 2).mean())), spectrum_MAE_db=float(abs(err[:, 2:]).mean())))
    chosen = min((x for x in scores if x['split'] == 'val'), key=lambda x: x['band_MAE_db'])['architecture']
    np.savez_compressed(folder / 'predictions.npz', **all_predictions)
    csv_write(folder / 'metrics.csv', scores)
    csv_write(folder / 'members.csv', records)
    with (folder / 'model_metadata.pkl').open('wb') as f:
        pickle.dump(dict(architecture=chosen, mean=mean, std=std, metrics=scores), f)
    r.complete('train', dict(selected_architecture=chosen, metrics=scores, members=records, predictions_sha=sha(folder / 'predictions.npz'), note='Architecture selected on validation only; test metrics descriptive. Small pilot, not publication-ready.'))


# ==================== INDEPENDENT GROUP CALIBRATION ====================
def uncertainty_stage(r):
    model = r.require('train')
    dataset = r.require('dataset')
    f = r.folder('train') / 'predictions.npz'
    data_path = r.folder('dataset') / 'dataset.npz'
    if sha(f) != model['predictions_sha'] or sha(data_path) != dataset['dataset_sha']:
        raise Gate('Prediction or dataset hash mismatch.')
    arr = np.load(f, allow_pickle=False)[model['selected_architecture']][:, :, :2]
    d = np.load(data_path, allow_pickle=False)
    y = d['Y'][:, :2]
    mu = arr.mean(0)
    sigma = np.maximum(arr.std(0), 0.25)
    folder = r.begin('uncertainty', dict(train=digest(model), coverage=0.9, scale_floor_db=0.25))
    val = d['split'] == 'cal'
    test = d['split'] == 'test'
    groups = d['groups']
    score = abs(y - mu) / sigma
    gscore = np.array([score[val & (groups == g)].max() for g in np.unique(groups[val])])
    k = math.ceil((len(gscore) + 1) * 0.9)
    if k > len(gscore):
        raise Gate('Too few independent calibration groups for finite 90% conformal quantile; increase DATA_GROUPS.')
    factor = float(np.sort(gscore)[k - 1])
    good = (score <= factor).all(1)
    group_good = [bool(good[test & (groups == g)].all()) for g in np.unique(groups[test])]
    rows = [dict(group=int(groups[i]), split=str(d['split'][i]), true_B1=float(y[i, 0]), true_B2=float(y[i, 1]), pred_B1=float(mu[i, 0]), pred_B2=float(mu[i, 1]), halfwidth_B1=float(factor * sigma[i, 0]), halfwidth_B2=float(factor * sigma[i, 1]), covered=bool(good[i])) for i in range(len(y))]
    csv_write(folder / 'calibration.csv', rows)
    r.complete('uncertainty', dict(factor=factor, scale_floor_db=0.25, target_group_coverage=0.9, test_group_coverage=float(np.mean(group_good)), test_pair_coverage=float(good[test].mean()), calibration_groups=len(gscore), test_groups=len(group_good), mean_interval_width_db=float(2 * (factor * sigma[test]).mean()), note='Coverage depends on exchangeability; not guaranteed for adaptive optimizer queries.'))

class Predictor:

    def __init__(self, r):
        self.torch = torch_lib()
        tr = r.require('train')
        self.cal = r.require('uncertainty')
        self.models = []
        self.arch = tr['selected_architecture']
        for row in tr['members']:
            if row['architecture'] != self.arch:
                continue
            path = r.folder('train') / row['checkpoint']
            if sha(path) != row['sha256']:
                raise Gate('Model hash mismatch.')
            ck = load_torch(self.torch, path)
            model = network(self.arch, ck['outputs'])
            model.load_state_dict(ck['model'])
            model.eval()
            self.models.append((model, ck['mean'].numpy(), ck['std'].numpy()))

    def predict(self, parent, children):
        x = self.torch.from_numpy(np.stack([mask_input(parent['design']['pixels'], c) for c in children]))
        out = []
        with self.torch.no_grad():
            for model, m, s in self.models:
                out.append((model(x).numpy() * s + m)[:, :2])
        out = np.stack(out)
        mu = out.mean(0) + np.array([parent['worst_B1_db'], parent['worst_B2_db']])
        radius = self.cal['factor'] * np.maximum(out.std(0), self.cal['scale_floor_db'])
        return (mu, radius)


# ==================== MATCHED-BUDGET INVERSE DESIGN ====================
def fitness(q):
    a, b = (q['worst_B1_db'], q['worst_B2_db'])
    return max(0, a - MATCH_DB) + max(0, b - MATCH_DB) + 0.002 * (a + b)

def fuzzy_score(parent, mu, radius, method):
    """Fixed fuzzy membership rules, not learned ANFIS memberships."""
    a, b = (mu[:, 0], mu[:, 1])
    da = radius[:, 0]
    db = radius[:, 1]
    if method == 'no_uncertainty':
        da = da * 0
        db = db * 0
    if method == 'surrogate':
        return -(np.maximum(0, a - MATCH_DB) + np.maximum(0, b - MATCH_DB)) - 0.002 * (a + b)
    if method == 'hard_guard':
        return -np.maximum(0, b + db - MATCH_DB) - 1000 * (a + da > MATCH_DB) - 0.002 * b
    safe = np.clip((MATCH_DB - (a + da) + 1.0) / 2.0, 0, 1)
    gain = np.clip((parent['worst_B2_db'] - (b + db)) / 4.0, 0, 1)
    uncertain = np.clip((da + db) / 8.0, 0, 1)
    violation = np.maximum(0, a + da - MATCH_DB) + np.maximum(0, b + db - MATCH_DB)
    return 4 * safe * gain + 2 * safe - 2 * (1 - safe) - 0.15 * violation + 0.15 * safe * uncertain

def optimizer_seeds(r):
    d = r.require('dataset')
    path = r.folder('dataset') / 'pairs.json'
    if sha(path) != d['pairs_sha']:
        raise Gate('Pair manifest hash mismatch.')
    pairs = read(path)
    bygroup = {}
    for pair in pairs:
        a = pair['parent']
        if pair['split'] == 'test' and a['worst_B1_db'] <= MATCH_DB and (a['worst_B2_db'] > MATCH_DB):
            bygroup.setdefault(pair['group'], a)
    seeds = [bygroup[k] for k in sorted(bygroup)[:OPT_SEEDS]]
    if len(seeds) < OPT_SEEDS:
        raise Gate(f'Only {len(seeds)} held-out B1-feasible/B2-failed anchors; need {OPT_SEEDS}. Expand dataset or pre-register a distinct optimization starting set. Do not select seeds after optimizer results.')
    return (seeds, {tuple(x[k]['design']['pixels']) for x in pairs for k in ('parent', 'child')})

def candidate_pso(base, allowed, swarm, velocity, pbest, gbest, step, rng, method, visited):
    i = step % len(swarm)
    x = swarm[i]
    pb = pbest[i]
    gb = gbest
    v = velocity[i]
    v = np.clip(0.7 * v + 1.5 * rng.random(len(x)) * (pb - x) + 1.5 * rng.random(len(x)) * (gb - x), -6, 6)
    velocity[i] = v
    for _ in range(80):
        if method == 'bpso':
            cand = (rng.random(len(x)) < 1 / (1 + np.exp(-v))).astype(int)
        else:
            cand = np.where(rng.random(len(x)) < np.abs(np.tanh(v)), 1 - x, x)
        idx = np.flatnonzero(cand)
        if len(idx) > MAX_REMOVED:
            keep = rng.choice(idx, MAX_REMOVED, replace=False)
            cand[:] = 0
            cand[keep] = 1
        mask = sorted((allowed[j] for j in np.flatnonzero(cand)))
        if tuple(mask) not in visited and connected(dict(base, pixels=mask)):
            return (i, cand, mask)
    return None

def optimization_stage(r, stage, methods):
    p = r.require('pixel')
    tr = r.require('train')
    uq = r.require('uncertainty')
    seeds, known = optimizer_seeds(r)
    base = p['base']
    allowed = p['allowed']
    predictor = Predictor(r) if any((m not in ('bpso', 'vbpso') for m in methods)) else None
    folder = r.begin(stage, dict(methods=methods, seeds=seeds, budget=OPT_BUDGET, pool=POOL_SIZE, pixel=digest(p), train=digest(tr), uncertainty=digest(uq), seed=RNG_SEED, policy=digest([inspect.getsource(fuzzy_score), inspect.getsource(candidate_pso), inspect.getsource(fitness), inspect.getsource(optimization_stage)])))
    results = []
    trajectories = []
    for si, start in enumerate(seeds):
        for method in methods:
            rng = np.random.default_rng(RNG_SEED + si)
            visited = set(known)
            parent = start
            best = start
            records = []
            dim = len(allowed)
            origin = np.array([int(i in start['design']['pixels']) for i in allowed])
            swarm = [origin.copy() for _ in range(4)]
            velocity = [rng.uniform(-1.0, 1.0, dim) for _ in swarm]
            pbest = [origin.copy() for _ in swarm]
            pbscore = [fitness(start)] * len(swarm)
            gbest = origin.copy()
            gbscore = fitness(start)
            for step in range(OPT_BUDGET):
                index = None
                state = None
                meta = {}
                if method in ('bpso', 'vbpso'):
                    proposal = candidate_pso(base, allowed, swarm, velocity, pbest, gbest, step, rng, method, visited)
                    if proposal is not None:
                        index, state, mask = proposal
                    else:
                        pool = [m for m in neighbors(base, parent['design']['pixels'], allowed) if tuple(m) not in visited]
                        if not pool:
                            raise Gate(f'{method} exhausted distinct candidates.')
                        mask = pool[int(rng.integers(len(pool)))]
                        meta['fallback'] = 'one-bit neighbor'
                        index = step % len(swarm)
                        state = np.array([int(i in mask) for i in allowed])
                else:
                    pool = [m for m in neighbors(base, parent['design']['pixels'], allowed) if tuple(m) not in visited]
                    if not pool:
                        raise Gate(f'{method} exhausted distinct neighbors. Increase dataset diversity or revise budget.')
                    if len(pool) > POOL_SIZE:
                        pool = [pool[j] for j in rng.choice(len(pool), POOL_SIZE, replace=False)]
                    mu, rad = predictor.predict(parent, pool)
                    scores = fuzzy_score(parent, mu, rad, method)
                    j = int(np.argmax(scores))
                    mask = pool[j]
                    meta = dict(predicted_worst=mu[j].tolist(), uncertainty_radius=rad[j].tolist(), acquisition=float(scores[j]))
                visited.add(tuple(mask))
                name = f's{si:02d}_{method}_{step:04d}'
                result = r.solve(folder, name, dict(base, pixels=mask), p['mesh'])
                q = dict(result, **trade(result, start), method=method, start=si, step=step + 1, **meta)
                records.append(q)
                trajectories.append(q)
                csv_write(folder / 'trajectory.csv', trajectories)
                if method in ('bpso', 'vbpso'):
                    swarm[index] = state.copy()
                    score = fitness(result)
                    if score < pbscore[index]:
                        pbest[index] = state.copy()
                        pbscore[index] = score
                    if score < gbscore:
                        gbscore = score
                        gbest = state.copy()
                if fitness(result) < fitness(best):
                    best = result
                if method in ('fuzzy', 'no_uncertainty', 'hard_guard'):
                    parent = min([start] + [v for v in records if v['worst_B1_db'] <= MATCH_DB], key=fitness)
                else:
                    parent = best
            preserved = [v for v in [start] + records if v['worst_B1_db'] <= MATCH_DB]
            selected = min(preserved, key=lambda v: v['worst_B2_db'])
            results.append(dict(method=method, start=si, calls=len(records), start_B1=start['worst_B1_db'], start_B2=start['worst_B2_db'], best_B1=selected['worst_B1_db'], best_B2=selected['worst_B2_db'], B2_gain_db=start['worst_B2_db'] - selected['worst_B2_db'], band_damage=sum((v['tradeoff'] for v in records)), dual_successes=sum((feasible(v) for v in records)), best_preserving=selected, best_objective=best))
            csv_write(folder / 'comparisons.csv', results)
    r.complete(stage, dict(methods=methods, results=results, actual_calls=len(trajectories), note='Matched solver-call budget; fixed trained surrogate and fuzzy rules; no online model retraining. Pilot optimizer comparison, not statistical proof.'))

def inverse_stage(r):
    optimization_stage(r, 'inverse', ('fuzzy',))

def compare_stage(r):
    optimization_stage(r, 'compare', ('bpso', 'vbpso'))

def ablation_stage(r):
    optimization_stage(r, 'ablation', ('surrogate', 'no_uncertainty', 'hard_guard'))


# ==================== ROBUSTNESS AND FINAL VALIDATION ====================
def robustness_stage(r):
    p = r.require('pixel')
    stages = [r.require(s) for s in ('inverse', 'compare', 'ablation')]
    base = p['baseline']
    candidates = [base] + [q['best_preserving'] for s in stages for q in s['results']]
    best = ordered([q for q in candidates if feasible(q)])[0]
    q = best['design']
    rng = random.Random(RNG_SEED + 300)
    tasks = [dict(design_only(q), er=BASE_DESIGN['er'])]
    for _ in range(ROBUSTNESS_N):
        item = design_only(q)
        item['slot'] = {k: float(v + rng.uniform(-TOL_MM, TOL_MM)) for k, v in item['slot'].items()}
        item['inset_mm'] += rng.uniform(-TOL_MM, TOL_MM)
        item['er'] = BASE_DESIGN['er'] + rng.uniform(-TOL_ER, TOL_ER)
        tasks.append(item)
    folder = r.begin('robustness', dict(best=best, tasks=tasks, tol_mm=TOL_MM, tol_er=TOL_ER, mesh=p['mesh']))
    rows = []
    for i, item in enumerate(tasks):
        try:
            history_for(item, p['mesh'])
        except ValueError as exc:
            rows.append(dict(index=i, status='invalid_geometry', error=str(exc), joint_success=False))
            continue
        row = r.solve(folder, f'case_{i:03d}', item, p['mesh'])
        rows.append(dict(row, index=i, status='OK'))
        csv_write(folder / 'results.csv', rows)
    r.complete('robustness', dict(best=best, nominal=rows[0], tolerance_trials=ROBUSTNESS_N, passed=sum((v['joint_success'] for v in rows[1:])), rows=rows, note='Uniform illustrative tolerances, not a manufacturing distribution. PEC still used.'))

def radiation_stage(r):
    rob = r.require('robustness')
    p = r.require('pixel')
    folder = r.folder('radiation')
    folder.mkdir(exist_ok=True)
    evidence = folder / 'radiation_evidence.json'
    verified_run = None
    if RADIATION_COMMANDS.strip():
        r.begin('radiation', dict(selected=rob['best'], nominal=rob['nominal'], commands=RADIATION_COMMANDS))
        verified_run = r.solve(folder, 'lossy_monitors', rob['best']['design'], p['mesh'] + '\n' + RADIATION_COMMANDS)
    elif (folder / 'manifest.json').exists():
        r.begin('radiation', dict(selected=rob['best'], nominal=rob['nominal'], commands=RADIATION_COMMANDS))
    if not evidence.exists():
        dump(folder / 'radiation_evidence_template.json', dict(selected_geometry_sha=rob['best']['geometry_sha'], final_CST_project=str(folder / 'lossy_monitors' / 'antenna.cst') if verified_run else '', lossy_copper_model='', mesh_evidence='', S11_csv=str(folder / 'lossy_monitors' / 's11.csv') if verified_run else '', frequencies_GHz=[2.8, 3.7], realized_gain_dBi=[None, None], radiation_efficiency_fraction=[None, None], total_efficiency_fraction=[None, None], pattern_files=[], surface_current_files=[], evidence_files=[], notes='Enter values only from actual final CST simulations. Fabrication measurements separate.'))
        raise Gate(f"Final radiation validation requires actual CST lossy-copper material, far-field and surface-current monitors. Inspect selected project {r.run / rob['best']['path'] / 'antenna.cst'}; save verified CST output paths/metrics as {evidence}. No fake monitors or gain values.")
    ev = read(evidence)
    if ev.get('selected_geometry_sha') != rob['best']['geometry_sha']:
        raise Gate('Radiation evidence geometry mismatch.')
    paths = [ev.get(k, '') for k in ('final_CST_project', 'mesh_evidence', 'S11_csv')] + ev.get('pattern_files', []) + ev.get('surface_current_files', []) + ev.get('evidence_files', [])
    if not ev.get('lossy_copper_model') or len(ev.get('pattern_files', [])) < 2 or len(ev.get('surface_current_files', [])) < 2 or (not ev.get('evidence_files')) or (not all((v and Path(v).is_file() for v in paths))):
        raise Gate('Radiation evidence incomplete.')
    if ev.get('frequencies_GHz') != [2.8, 3.7]:
        raise Gate('Wrong radiation monitor frequencies.')
    for key in ('realized_gain_dBi', 'radiation_efficiency_fraction', 'total_efficiency_fraction'):
        vals = ev.get(key, [])
        if len(vals) != 2 or not all((isinstance(v, (int, float)) and math.isfinite(v) for v in vals)):
            raise Gate(f'Invalid radiation values: {key}')
        if key.endswith('fraction') and (not all((0 <= v <= 1 for v in vals))):
            raise Gate(f'Efficiency must be a fraction: {key}')
    if verified_run and sha(ev['S11_csv']) != verified_run['trace_sha']:
        raise Gate('Lossy S11 does not match automated monitor run.')
    r.begin('radiation', dict(selected=rob['best'], nominal=rob['nominal'], commands=RADIATION_COMMANDS))
    m = metrics(Path(ev['S11_csv']))
    r.complete('radiation', dict(evidence=ev, hashes={v: sha(v) for v in paths}, lossy_matching=m, lossy_joint_success=feasible(m), note='User-supplied CST evidence and file integrity checked; independent physical measurement and verification of monitor semantics remain necessary.'))


# ==================== MANUSCRIPT SCAFFOLD AND EXPORT ====================
def report_stage(r):
    folder = r.begin('report', dict(completed={s: digest(r.require(s)) for s in STAGES if s != 'report'}))
    parts = ['# FuzzySpec — research results and manuscript scaffold', '', '## Scope', 'Dual-band 2.79–2.81 and 3.69–3.71 GHz pilot design. CST simulations, not measured hardware.', '', '## Method', 'Controlled parametric and pixel perturbations, grouped train/validation/calibration/test splits, neural ensemble delta prediction, independent calibration-group uncertainty estimation, fixed fuzzy membership controller, and matched solver-call comparisons.', '', '## Results']
    for stage in STAGES[:-1]:
        info = r.require(stage)
        parts += ['', f'### {stage.title()}']
        simple = {k: v for k, v in info.items() if isinstance(v, (str, int, float, bool))}
        parts += [f'- {k}: {v}' for k, v in simple.items()]
        if stage in ('inverse', 'compare', 'ablation'):
            parts += ['', '| Method | Starting geometry | CST calls | Best preserved B2 (dB) | Band damage cases |', '|---|---:|---:|---:|---:|']
            parts += [f"| {x['method']} | {x['start']} | {x['calls']} | {x['best_B2']:.3f} | {x['band_damage']} |" for x in info['results']]
    parts += ['', '## Limitations', 'Pilot search and sample sizes; narrow provisional bands; surrogate extrapolation and calibration limits; fixed fuzzy rules; no automatic claim of novelty, measured antenna performance, or statistically significant superiority.', '', '## Discussion and literature', 'TODO: verified citations, prior-art comparison, physical mode analysis, fabrication results if available, independent statistical analysis and supervisor review.']
    (folder / 'manuscript_scaffold.md').write_text('\n'.join(parts), encoding='utf8')
    r.complete('report', dict(manuscript='manuscript_scaffold.md', status='data-backed scaffold, not submission-ready'))
FUNCS = dict(zip(STAGES, (feed_stage, joint_stage, reference_stage, mesh_stage, pixel_stage, dataset_stage, train_stage, uncertainty_stage, inverse_stage, compare_stage, ablation_stage, robustness_stage, radiation_stage, report_stage)))

def export(r):
    path = r.root / f'FuzzySpec_{r.run.name}_{timestamp()}.zip'
    extensions = {'.csv', '.json', '.png', '.txt', '.log', '.md', '.npz', '.pt', '.pkl', '.sha256'}
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        z.write(Path(__file__), 'FuzzySpec_Master.py')
        for f in r.run.rglob('*'):
            if f.is_file() and f.suffix in extensions and (not any(('_interrupted_' in p for p in f.relative_to(r.run).parts))):
                z.write(f, f.relative_to(r.run).as_posix())
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise RuntimeError('Export ZIP corrupt')
    LOG.info('EXPORT: %s (numerical data/models only; CST projects kept locally)', path)
    return path

def status(r):
    for s in STAGES:
        f = r.folder(s)
        complete = (f / 'complete.json').is_file()
        started = (f / 'manifest.json').is_file()
        n = len(list(f.glob('*/case_result.json'))) if started else 0
        print(f"{s:14s} {('FROZEN / COMPLETE' if complete else 'IN PROGRESS' if started else 'PENDING'):18s} {n} saved CST results")

def self_test():
    import tempfile
    for q in REFERENCES:
        d, h = history_for(q)
        assert len(h) == 13 and d['inset_mm'] == q['inset_mm']
        assert h[-1][0] == 'Waveguide port 1'
    for x in FEED_INSETS:
        for q in REFERENCES:
            history_for(dict(q, inset_mm=x))
    base = design_only(REFERENCES[1])
    full, allowed, roots = pixel_sets(base)
    assert connected(base)
    assert len(allowed) > 10
    m = next((v for v in sorted(allowed) if connected(dict(base, pixels=[v]))))
    assert len(history_for(dict(base, pixels=[m]))[1]) == 15
    assert mask_input([], [m]).shape == (3, 10, 10)
    assert feasible(dict(worst_B1_db=-11, worst_B2_db=-12))
    assert loss(dict(worst_B1_db=-8, worst_B2_db=-9)) == 3
    with tempfile.TemporaryDirectory() as tmp:
        r = Runner(tmp, 'test', 0)
        f = r.begin('feed', {'test': 1})
        assert r.begin('feed', {'test': 1}) == f
        try:
            r.begin('feed', {'test': 2})
            raise AssertionError('freeze failed')
        except Gate:
            pass
        try:
            r.solve(f, 'test', base)
            raise AssertionError('budget failed')
        except BudgetStop:
            pass
        r.complete('feed', {'test': True})
        assert r.require('feed')['test']
        csv_write(f / 'test.csv', [{'a': 1}])
        assert (f / 'test.csv').exists()
    print('SELF TEST PASSED: geometry, mask connectivity, metrics, freezing, budget and atomic I/O. No CST solver executed.')


# ==================== COMMAND-LINE CONTROLLER ====================
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--run', default=RUN_NAME)
    ap.add_argument('--until', choices=STAGES + ('all',), default=STOP_AFTER)
    ap.add_argument('--stage', choices=STAGES)
    ap.add_argument('--max-solves', type=int)
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--export', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--fork-from', help='Copy completed stages from an older run into a new --run name')
    ap.add_argument('--fork-through', choices=STAGES)
    ap.add_argument('--freeze', choices=STAGES, help='Confirm a completed stage is frozen; unfinished stages cannot be frozen.')
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return 0
    if not args.run or any((c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in args.run)):
        ap.error('Use a simple run name.')
    if args.max_solves is not None and args.max_solves < 0:
        ap.error('--max-solves must be nonnegative')
    if bool(args.fork_from) != bool(args.fork_through):
        ap.error('Use --fork-from and --fork-through together')
    if args.fork_from and (args.fork_from == args.run or any((c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in args.fork_from))):
        ap.error('Fork requires a distinct simple run name')
    r = Runner(args.root, args.run, args.max_solves)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(message)s', handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(r.run / 'master.log', encoding='utf8')])
    LOG.info('RUN: %s', r.run)
    if args.status:
        status(r)
        return 0
    if args.export:
        export(r)
        return 0
    if args.freeze:
        r.require(args.freeze)
        print(f'{args.freeze} already frozen on successful completion.')
        return 0
    lock = r.run / 'RUNNING.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f'Run already locked: {lock}. If a previous process was forcibly killed, check no Python/CST automation is running before manually deleting only the lock.')
    with os.fdopen(fd, 'w') as f:
        f.write(str(os.getpid()))
    try:
        core = r.invariants()
        if args.fork_from:
            old = Runner(args.root, args.fork_from, None)
            if (old.run / 'RUNNING.lock').exists():
                raise Gate('Source run is active; do not fork it.')
            if not (old.run / 'run_invariants.json').is_file() or read(old.run / 'run_invariants.json') != core:
                raise Gate('Cannot fork incompatible physical/solver settings.')
            copy_stages = STAGES[:STAGES.index(args.fork_through) + 1]
            for st in copy_stages:
                old.require(st)
            if any((r.folder(st).exists() for st in STAGES)):
                raise Gate('Fork destination must be a new empty run. Choose another name.')
            for st in copy_stages:
                shutil.copytree(old.folder(st), r.folder(st))
                LOG.info('COPIED FROZEN STAGE: %s', st)
            dump(r.run / 'fork.json', dict(source=args.fork_from, through=args.fork_through))
            status(r)
            return 0
        stages = [args.stage] if args.stage else STAGES[:len(STAGES) if args.until == 'all' else STAGES.index(args.until) + 1]
        for stage in stages:
            if (r.folder(stage) / 'complete.json').exists():
                r.require(stage)
                LOG.info('SKIP FROZEN: %s', stage)
                continue
            LOG.info('START: %s', stage)
            FUNCS[stage](r)
        LOG.info('REQUESTED STAGES COMPLETE | %d new CST calls', r.calls)
        export(r)
        return 0
    except BudgetStop:
        LOG.info('SOLVER BUDGET REACHED | %d calls | rerun same command to resume', r.calls)
        return 0
    except Gate as e:
        LOG.warning('SCIENTIFIC GATE: %s', e)
        export(r)
        return 2
    except KeyboardInterrupt:
        LOG.warning('Interrupted. Completed cases retained; rerun same command.')
        return 130
    except Exception:
        LOG.exception('FAILED: checkpoint preserved. Fix the issue and rerun the same command.')
        return 1
    finally:
        lock.unlink(missing_ok=True)
if __name__ == '__main__':
    raise SystemExit(main())
