# "I can't log in" / password reset

**Category:** password-reset  **Applies to:** shop customers  **Last reviewed:** 2026-12-09

## Check
1. Is login failing for everyone? Look at the status page and `#incidents`. If yes: it's an incident, link the ticket to it, don't reset passwords.
2. Confirm the customer's identity with the registered email and the last order number.

## Fix
Send the reset link from the admin portal (Customers → Send password reset). Links expire after 30 minutes.

## Tell the customer
"We've sent a password reset link to your registered email. It's valid for 30 minutes. Check your spam folder if you don't see it."

## Escalate to L2 when
The reset email doesn't arrive within 15 minutes for two customers or more (email provider problem), or the account is locked for security reasons.
