# V29.11 Production Hardening Report

All audit actions that were applicable to the confirmed business rules are closed.

## Closed controls
- Recognized Leave sheet/header is used for processing.
- Leave rows and Team Planner date columns are period-filtered.
- Eight hours is centralized as a fixed business constant.
- Fuzzy names are suggestions only.
- Duplicate mapping conflicts, empty Team Planner output, and cross-source department conflicts block processing.
- Management generation from allocation less leave is retained and documented.
- Presentation styling is isolated in `pmo_app/ui/presentation.py` and has no processing logic.
- Explicit import coverage is regression-tested.
- Dependency versions are exactly pinned.
- Mapping loading and schema recognition are cached by file content.
- Version-number widget keys are replaced with semantic keys.
- Unmapped project identities remain distinct in graphs.
- Excel report generation and chart creation are regression-tested.
- Silent report-formatting failures now produce log warnings.
- Production documentation is consolidated.
- Obsolete launchers, cache files, and historical packaging files are excluded.

## Accepted constraints
- Approved-only Leave input means no approval-status gate is needed.
- Management hours intentionally follow allocation availability less leave.
- Row-wise processing remains in complex correction pipelines because monthly input volume is small and changing it would add correctness risk without a measured performance need.
