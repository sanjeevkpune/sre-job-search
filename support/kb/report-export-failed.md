# Monthly sales export failed

**Category:** report-export-failed  **Applies to:** merchant users  **Last reviewed:** 2026-12-09

Shift-left: this used to go to L2 every time (175 tickets in 6 months, 12% solved at L1).
The rerun is safe and idempotent, so L1 can do it.

## Check
1. Exports page in the admin portal: status `failed` with error `timeout` or `db busy` → transient, rerun.
2. Any other error (`permission denied`, `invalid date range`) → don't rerun, escalate.

## Fix
Admin portal → Exports → the failed job → **Rerun**. Wait 10 minutes. Rerun at most twice.

## Tell the customer
"The export didn't complete because of a temporary problem. We've restarted it; you'll get the email with the file within about 15 minutes."

## Escalate to L2 when
The second rerun fails, or more than three customers report failed exports on the same day (likely a platform problem: L2 checks the batch host and database).
