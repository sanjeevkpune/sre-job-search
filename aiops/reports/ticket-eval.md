# Ticket classification eval

48 labelled tickets in `aiops/evals/tickets.jsonl`, 4 per category, written the way customers and monitoring tools write (not the canned summaries in the week 8 dataset).

### Keyword baseline: accuracy 88%

| Category | Correct |
|---|---:|
| access-request | 4/4 |
| api-rate-limited | 3/4 |
| certificate-expiring | 4/4 |
| checkout-failed | 4/4 |
| disk-full-batch-host | 4/4 |
| how-to-question | 1/4 |
| order-status-query | 4/4 |
| password-reset | 4/4 |
| product-page-slow | 4/4 |
| refund-request | 3/4 |
| report-export-failed | 4/4 |
| stock-mismatch | 3/4 |

Misses:

- E09 "Cancelled my order last week, no money back yet": expected **refund-request**, got order-status-query
- E28 "Item shows available but at checkout it says sold out": expected **stock-mismatch**, got checkout-failed
- E40 "API returns 'slow down' errors when we push the product feed": expected **api-rate-limited**, got product-page-slow
- E45 "How do I change my delivery address after ordering?": expected **how-to-question**, got order-status-query
- E47 "Is it possible to gift wrap an order?": expected **how-to-question**, got order-status-query
- E48 "How do I download my invoice for last month's order": expected **how-to-question**, got product-page-slow

Caution: the keyword rules were written while looking at these same tickets, so this number is optimistic (the rules are fitted to the test set). On new tickets keyword rules usually do worse, and they break whenever customers find new words. Keep a second, unseen set for any approach you tune, including prompts.

### LLM prompt

Not run in CI (needs credentials, costs money). Run `make ai-eval LIVE=1` and paste the result here. Adopt the prompt only if it beats the baseline on every category that matters for routing, and re-run after every prompt change.
