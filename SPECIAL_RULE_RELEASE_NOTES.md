# V30.1 RC1 - Resource Processing Rules

## Business behavior

Resource identity, department, and processing behavior are now independent.

- `common_resource_map` controls the cleaned resource identity.
- `common_department_map` controls the reporting department.
- `resource_processing_rules` controls exceptional calculation behavior.
- Resources absent from `resource_processing_rules` use standard Team Planner processing.

For an active `MANAGEMENT` rule, the application:

1. Excludes that resource's raw Team Planner rows.
2. Reads that resource's own Allocation rows.
3. Reads that resource's own Leave rows in the mapped department.
4. Calculates generated actual hours as Allocation hours less Leave hours.
5. Distributes the result proportionally over that resource's allocated projects.
6. Preserves the cleaned resource name and mapped department in all outputs.

## Output and audit changes

- `Management_Adjustment` is replaced by `Special_Rule_Adjustment`.
- `Resource_Processing_Rules` is included in the final Excel report.
- Generated rows use source `Special Rule: Allocation - Leave Adjusted`.
- Special-rule resources are excluded from Zero Hours review because their actuals are generated automatically.
- Each special-rule resource is calculated independently. Leave from one resource or department never reduces another resource's hours.

## Validation

- Active rules require a department mapping.
- Supported rules are `STANDARD` and `MANAGEMENT`.
- Duplicate conflicting rules block processing.
- Inactive rules default to standard processing.
