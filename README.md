# InverseAntenna | FuzzySpec

**Working research title:** Uncertainty-Aware Neuro-Fuzzy Inverse Design for Band-Preserving Optimization of Pixelated Sub-6 GHz Antennas.

**Status (last supplied experiment: 2026-12-03):** Exploratory electromagnetic design; dual-band feasibility not yet achieved. Master runner started, feed reference replay 1 passed; replay 2 stopped at CST memory allocation failure. No research-grade AI training or final radiation validation yet.

## Start here

- [Research history and methodology](docs/RESEARCH_HANDOVER.md)
- [Resume instructions and next milestones](docs/RESUME.md)
- [Experiment summary](results/phase_summary.csv)
- [Candidate rankings](results/leading_candidates.csv)
- [Master program](FuzzySpec_Master.py) — primary single-file entry point.

## Core objective

Optimize a 2.8/3.7 GHz inset-fed patch, preserving already-matched frequency windows while improving the other band. The intended contribution is an edit-conditioned surrogate, uncertainty-aware fixed-rule fuzzy controller and CST-verified inverse search, compared under matched evaluation budgets. Novelty and superiority are hypotheses, not established results.

## Observed pilot results

96 modified geometries across the single-pixel, structured-slot, coarse parametric and fine parametric experiments (12 + 24 + 20 + 40; reference replays excluded). Best center-frequency S11 at 3.7 GHz: -7.457 dB (Phase 3C case 33). Best band-preserving Phase 3C candidate: case 07, worst B1 -10.095 dB, worst B2 -4.642 dB. No joint success.

Of 37 significant B2 improvements across phases 3B and 3C, 32 lost B1 (86.49%), relative to the common Phase 3A case 06 and provisional 0.5 dB improvement threshold. These selected local searches are not a representative population of all antennas.

## Quick start (Windows PowerShell)

Requires licensed CST Studio Suite 2025, Python 3.11 and the working local CST Python API. Keep simulation output under the existing research root; do not overwrite previous run folders.

```powershell
$root = "E:\FuzzySpec_Research"
$python = "E:\PDG_Research\.venv\Scripts\python.exe"
Set-Location -LiteralPath $root
& $python -u "$root\FuzzySpec_Master.py" --self-test
& $python -u "$root\FuzzySpec_Master.py" --status
# Once memory is available, retry the remaining initial checks:
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --until feed --max-solves 3
```

Do not start a new run merely because CST stopped. Preserve existing checkpoints. See the resume guide before running `--until all`.

## Repository policy

Source, curated research results and reproducibility instructions only. Keep CST binary projects, local checkpoints, credentials, license details, environment directories and large transient outputs outside Git. No fabricated results. No final 5G compliance, gain, efficiency or fabricated antenna claims are made. The frequency windows are exploratory targets, not a statement of standards compliance.
