# Resume exactly where the research stopped

## Current blocker

The last master-run log shows:
- SELF TEST PASSED (geometry, connectivity, metrics, freezing, budget, atomic I/O; no CST call).
- Master v1 feed case_0000 completed and reproduced Phase 3C case 33 with zero metric difference.
- feed case_0001 failed: "Error during construction of pre-conditioner. Not enough memory", followed by port 1 broadband mode and adaptive port meshing failures.
- Physical memory: 23.69 GiB total, 1.40 GiB free. Reported virtual memory: 46.71 GiB total, 2.87 GiB free. These observations support resource exhaustion, not proof of a memory leak. No later successful retry was supplied.

Do not delete or rename master_runs/master_v1, alter frozen settings, lower solver accuracy just to avoid the error, or start training now.

## Run on the existing Windows workspace

1. Save other work and close CST/Docker or other unnecessary processes normally. Restart Windows if needed. Check available RAM, virtual memory and disk space.
2. Verify Windows system-managed page file and available disk space. Do not disable it. Manual sizing is workload-dependent.
3. Use the same master file (Git blob 684fa071422aa21e7916aef663a6e1bc2a735918) and existing local environment. CST 2025 license/API must be working.

```powershell
$root = "E:\FuzzySpec_Research"
$python = "E:\PDG_Research\.venv\Scripts\python.exe"
Set-Location -LiteralPath $root
$os = Get-CimInstance Win32_OperatingSystem
[PSCustomObject]@{
  Free_RAM_GB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
  Free_Virtual_GB = [math]::Round($os.FreeVirtualMemory / 1MB, 2)
}
Get-Process | Sort-Object WorkingSet64 -Descending |
  Select-Object -First 20 Id, ProcessName,
    @{Name="RAM_GB";Expression={[math]::Round($_.WorkingSet64 / 1GB, 3)}},
    @{Name="Private_GB";Expression={[math]::Round($_.PrivateMemorySize64 / 1GB, 3)}} |
  Format-Table -AutoSize
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --status
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --until feed --max-solves 3
```

Expected: reuse completed case_0000; retry case_0001, verify case_0002 and attempt first new case_0003. Check logs. Completed cached cases do not consume the new solve budget. The master validates geometry and trace hashes and requires antenna.cst for cached results; it archives an interrupted case directory before retrying. No exact performance guarantee.

If successful, finish feed:
```powershell
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --until feed
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --status
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --export
```
Inspect the full-band ranking before joint search. Continue using the same file and run:
```powershell
& $python -u "$root\FuzzySpec_Master.py" --run master_v1 --until all
```
This stops at unmet feasibility, mesh/radiation evidence or dependency gates. Do not bypass them.

## Future versioning

Configuration lives at the top of FuzzySpec_Master.py. Preserve completed data and code versions. Use --status, --max-solves N, --until STAGE, --stage STAGE, --export and --self-test. Completed stages automatically freeze. A fork can copy completed compatible stages:
```powershell
& $python -u "$root\FuzzySpec_Master.py" --run master_v2 --fork-from master_v1 --fork-through feed
```
Only use this after feed is complete and frozen; keep run invariants compatible. Changes to hashed geometry/metric/solver code can block resume.

## Priorities for future development

- [ ] Resolve CST memory failure and complete three reference replays.
- [ ] Finish 15 feed configurations; review whole-band results.
- [ ] Complete joint slot-feed refinement; select feasible candidate or revise search.
- [ ] Add measured memory guard, preflight checks, memory log and bounded retry policy if needed. Current Runner.solve already closes project and DesignEnvironment in finally; investigate retained processes before implementing process isolation or session changes. These proposed safeguards are not yet in master_v1.
- [ ] Verify mesh convergence with real CST History List commands and evidence.
- [ ] Validate pixelated reference, dataset diversity, split leakage and training readiness.
- [ ] Train/compare models; calibrate uncertainty; evaluate matched-budget optimization and ablations.
- [ ] Verify lossy antenna, radiation, robustness and eventual measurement.
- [ ] Perform literature novelty review, manuscript and reproducibility audit.

## Local environment

Windows, CST Studio Suite 2025, Python 3.11.9 (existing E:\PDG_Research\.venv), NumPy and Matplotlib in CST environment, VS Code. Master neural stages need PyTorch; install compatible PyTorch only when the physical stage is ready, and verify both CST API and torch in the selected environment for combined optimization. No MATLAB required. Never commit credentials, license files, raw local workstation logs or environment folders.

## Handover rule

At each stage retain manifest, case geometry, original S11 CSVs, actual CST project files, summaries and hashes. Upload compact verified results, not transient solver files. Never treat an early export as the final experiment. The repository is not a substitute for a backup of the original local CST projects.
