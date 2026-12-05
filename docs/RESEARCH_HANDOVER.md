# Research handover — FuzzySpec

Snapshot of the supplied December 3, 2026 experiments and subsequent master-program discussion. The repository name is InverseAntenna; FuzzySpec is the working method name. This project is separate from PDG836 and the THz RI sensor research.

## Research question and planned contribution

Can edit-level spectral prediction, uncertainty estimates and a fuzzy band-preservation controller reduce loss of an already-achieved operating band while improving another, under equal full-wave solver budgets?

The intended method predicts the change in worst-band S11 and the spectrum for a parent/child geometry pair. Candidate edits are scored by predicted improvement, preservation of matched bands and prediction uncertainty. CST supplies actual verification, and an edit is accepted or rejected according to its measured performance. The proposed comparison includes BPSO, VBPSO, surrogate-only, fixed fuzzy rules without uncertainty, hard constraints with uncertainty and the full FuzzySpec method. Novelty requires a separate literature review and defensible comparative evaluation; no algorithmic superiority is established.

## Physical configuration (from master source)

| Parameter | Value |
|---|---|
| Material model | FS_Duroid5880, relative permittivity 2.2, loss tangent 0.0009 |
| Substrate | 60 x 65 x 1.575 mm |
| Patch | 42.322634 x 35.293796 mm |
| Conductor | PEC, 0.035 mm thickness |
| Ground | Full ground plane |
| Feed | Inset microstrip, width 4.893302 mm, inset 11.646953 mm, gap 0.8 mm |
| Excitation | Waveguide port 1, CST default port reference |
| Solver | CST HF Time Domain |
| Sweep | 2–6 GHz, saved traces 1001 samples in the completed slot experiments |
| B1 | 2.79–2.81 GHz |
| B2 | 3.69–3.71 GHz |
| Feasibility | Worst S11 <= -10 dB across BOTH pilot windows |
| Exploratory improvement | B2 worst-band improvement >= 0.5 dB |

See BASE_DESIGN and BASE_HISTORY in the master script for exact coordinates and history commands. Do not conflate these parameters with the separate RO4003C PDG study. These are exploratory frequency targets, not proof of a standardized 5G allocation or compliance.

## Metric definitions

For each frequency window, worst S11 is the maximum dB value over the saved sampled trace with interpolated endpoints. Define V_i = max(0, worst_S11_i + 10), and J = V_1 + V_2. A joint success has J = 0. A significant B2 improvement is a decrease of at least 0.5 dB in worst B2 relative to the specified reference. Band damage is counted when this improvement coincides with losing a previously achieved B1. These are sampled numerical metrics, not continuous-frequency proof; the final antenna requires convergence and sufficiently dense frequency sampling.

## Experiment chronology

1. Phase 1B: establish conventional inset-fed rectangular patch and automated CST history, solver, S11 CSV export and baseline replay. S11 at 2.8/3.7 GHz = -13.683/-0.272 dB; worst B1/B2 = -11.495/-0.269 dB. First -10 dB interval 2.76531–2.81684 GHz (~51.53 MHz). Secondary target not matched.
2. Phase 2: 12 single-pixel removals from a 10 x 10 grid. All completed after a transient licensing interruption; no significant B2 improvement or joint success. Best B2 center value ~-0.277 dB. Full final phase 2 CSV/trace archive was not supplied; use the local experiment directory for primary evidence. The earlier uploaded pilot CSV was only a partial run.
3. Phase 3A: 24 structured masks (notches, horizontal/vertical, L and U slots). Three preserved B1, zero significant B2 improvements, zero joint successes. Case 06 top_offset_depth4 improved B1 and gave a local minimum 3.888 GHz / -7.608 dB. Slot width 4.2322634 mm, depth 14.1175184 mm, center x -10.5806585 mm. Case 22 L slot gave -28.773 dB at 4.008 GHz but lost B1. Continuous slot refinement was chosen.
4. Phase 3B: 20 new depth/width/position combinations and one Case 06 replay. Depth 16/18/20/22 mm, width 2.5/4.2322634/5.5/7 mm and four offset cases. Eight preserved B1; nine improved B2; seven tradeoffs. Case 13 (22 x 2.5 mm) reached -7.241 dB at 3.7 GHz but lost full B1. Case 09 and 17 preserved B1. No joint success.
5. Phase 3C: 40 new finer slot geometries and three Phase 3B replays. Main factorial: depth 20.5/21.5/22.5 mm, width 1.25/1.75/2.5/3.25 mm, center x -10.5806585/-11.8306585/-13.0806585 mm plus four extra cases around 3B case 17. All replays passed, six new cases preserved B1, 28 significantly improved B2, 25 tradeoffs. Best combined case 33 J = 4.14303 dB, best B1-preserving case 07 J = 5.35813 dB. No joint success.
6. Phase 3D script prepared for feed inset screening, then superseded by the standalone FuzzySpec_Master.py. Do not independently rerun 3D unless deliberately comparing the legacy workflow.
7. Master v1: self-test passed (no CST solver executed during self-test). First reference case_0000 (3C case 33) reproduced exactly; max metric discrepancy 0.0000 dB. Second case_0001 (3C case 07) stopped at preconditioner memory allocation, broadband port mode and adaptive port mesh errors. Checkpoint preserved per log. No new feed design finished.

## Evidence and limitations

Total 96 modified geometries before master, excluding baseline and reference replays. Across the 60 new 3B/3C designs: 14 preserved B1, 37 improved B2, 32 tradeoffs, 0 joint successes. 32/37 = 86.49% of significant B2 improvements lost B1, conditional on these deliberately targeted searches and a common Phase 3A case 06 reference. This is exploratory evidence of a competing-band problem, not a general prevalence estimate or proof that fuzzy control is needed or better.

Case 33 improves center B2 by only 0.216 dB over 3B case 13. This motivated introducing the feed inset as another physical variable. Whole-band results are more important than center values. The original archives are the high-precision evidence; repository CSVs are curated summaries rounded to 3 decimals. Never use rounded values to classify threshold-near designs; retain original flags.

## Source and artifact provenance

- Phase 1B: 01_baseline/phase1b_20261203_002123_958601
- Phase 2: 07_experiments/phase2_pilot_20261203_003212_555050
- Phase 3A: 07_experiments/phase3a_slots_20261203_012242_799307; Phase3A_Complete_Results_20261203_020357.zip (197 entries; ZIP integrity passed)
- Phase 3B: 07_experiments/phase3b_refine_20261203_020837_445680; the early Phase3B_Complete_Results_20261203_023510.zip is INCOMPLETE (one new case); final 21 traces are in the Phase 3C archive under phase3b_parent.
- Phase 3C: 07_experiments/phase3c_fine_20261203_042129_314768; Phase3C_FINAL_Results_20261203_045037_788866.zip (374 entries; ZIP integrity passed; contains 43 Phase 3C and 21 Phase 3B spectra).
- Master: master_runs/master_v1/feed/case_0000 successful; case_0001 interrupted. Full master run/checkpoint folders remain on the user's Windows computer, not uploaded here.

Historical Python files were recovered byte-for-byte from supplied source files (Git blob hashes match local originals). They are retained under legacy/ as evidence, not the current execution path. The single master file is the preferred entry point.

## Planned AI workflow (implemented prototype, not completed research)

Master stage order: feed -> joint -> reference -> mesh -> pixel -> dataset -> train -> uncertainty -> inverse -> compare -> ablation -> robustness -> radiation -> report.

- Feed: 3 replays + 15 new designs, insets 12, 10, 14, 8, 16 mm for each of 3 references.
- Joint: 30 planned unique candidates using seeded slot-depth/width/position and feed-inset offsets around best three feed-stage designs.
- Reference: require a complete dual-band feasible design, otherwise stop. No AI training until the physical gate passes.
- Mesh: two independently recorded progressively finer mesh history blocks, evidence of actual cell counts and solver convergence; compare interpolated in-band spectra (default tolerance 0.5 dB) and require feasibility at all resolutions.
- Pixel: 10 x 10 binary edit representation with feed protection and connectivity checks. Keep physical parent geometry defined explicitly.
- Dataset: initial 60 grouped parent families with 3 edits each (240 solved geometries, 180 pairs); train/validation/calibration/test 36/6/9/9 groups. This is a small pilot, not publication-scale evidence.
- Models: CNN, ResNet and Transformer, three ensemble members, 100 epochs, batch 32, LR 0.001. Predict two worst-band changes and 201 spectral changes from parent/child/edit representation. Group-level separation is necessary but near-duplicate leakage must also be audited.
- UQ: ensemble estimates and independent group calibration; verify held-out coverage and error, particularly close to the -10 dB threshold.
- Inverse and comparisons: CST-verified optimization; pilot 3 starting geometries x 16 solver calls per method, pool 64. Compare BPSO/VBPSO and ablation variants under matched budgets, disclose pretraining cost. Fixed fuzzy membership rules are not a learned ANFIS model. No online surrogate retraining yet.
- Robustness: initial 12 perturbations, geometric tolerance 0.10 mm, dielectric tolerance 0.05; final statistical budget and perturbation protocol need refinement.
- Radiation: actual lossy conductor, far-field and surface-current evidence at both bands; gain/efficiency from verified CST output. Fabrication and measurement are independent pending tasks.
- Report: data-backed manuscript scaffold, not submission-ready paper.

## Publication gates

Demonstrate actual dual-band matching; confirm mesh convergence, material loss and radiation; show calibrated predictive accuracy and fair optimizer comparisons on untouched geometries; establish novelty from peer-reviewed literature; report failures and all test results. No invented gain, efficiency, bandwidth, AI scores or fabricated measurement. Do not claim physical validation from software self-tests.
