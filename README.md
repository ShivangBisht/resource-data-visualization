# Resource Data Visualization V29.11

Stable production baseline before Phase 30.

## Start
Double-click `Start Resource Data Visualization.bat`.

## Repair dependencies
Only when the Start launcher reports missing packages, run `Install or Repair Dependencies.bat`. Both launchers target the portable interpreter at `D:\WinPython\WPy64-3.13.12.0\python\python.exe`.

## Monthly workflow
1. Select reporting month and year.
2. Upload Allocation, Team Planner, Leave, and Master Mapping workbooks.
3. Process data.
4. Complete Zero Hours and Open Issues reviews.
5. Generate comparison, inspect every graph/drill-down, and download the final report.

## Fixed rules
- Eight hours per working day/full-day leave.
- Leave and Team Planner date columns are restricted to the selected period.
- Raw management Team Planner entries are removed; management hours are generated from allocation less management leave and included in comparison.
- Approximate name matches are suggestions only.

## Verification
Run `Run Regression Tests.bat` before promoting a new release.
