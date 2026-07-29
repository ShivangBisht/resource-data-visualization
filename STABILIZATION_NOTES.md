# V29.10 Stabilization Notes

## Confirmed business rules

- Only approved Leave records are supplied; no additional approval-status gate is applied.
- Standard working hours and full-day Leave are fixed at 8 hours.
- Raw management Team Planner rows are excluded.
- Management comparison hours are generated from management Allocation hours for the available working days, reduced by management Leave hours, and distributed proportionally across management projects.
- Dependency repair must use `D:\WinPython\WPy64-3.13.12.0\python\python.exe`.

## Correctness improvements

- Leave uses schema-recognized sheet/header/columns.
- Leave and Team Planner are restricted to reporting month and year.
- Fuzzy Leave-name matches are review suggestions only.
- Conflicting duplicate mappings are blocked.
- Empty/zero Team Planner output is blocked.
- Cross-source department conflicts are blocked.

## Production cleanup

- Eight-hour arithmetic is centralized in `HOURS_PER_DAY`.
- Person-specific corrections were removed from Python; aliases belong in the master mapping.
- Wildcard imports were replaced with explicit imports.
- Obsolete launchers and Python cache files are excluded.
- Normal startup no longer installs packages.
- `Install or Repair Dependencies.bat` installs only into portable Python.
- Six regression tests are included.

- V29.10.1 restores the explicit `_ensure_undo_columns` import required by the editable Open Issues section.
