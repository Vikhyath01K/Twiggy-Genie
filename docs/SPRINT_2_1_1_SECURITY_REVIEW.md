# Sprint 2.1.1 security review

| Control | Evidence |
|---|---|
| Bearer authentication and ownership | PASS TCP smoke rejects missing credentials and cross-user checkout, tracking and cancellation |
| Dietary, allergen, closed restaurant checks | PASS profile and catalogue tests, fresh search and transactional snapshot |
| Confirmation lifetime, cart edits and replay | PASS expiry tests and TCP smoke with stale and reused tickets |
| Extra approval | PASS high-value and over-budget tests require a second distinct approval |
| Budget and atomic changes | PASS stale cart and excessive total rejected before write, swaps and clears transactional |
| Server totals and ETA | PASS commerce rebuilds catalogue price and travel time, probe and suite check resulting carts |
| Injection isolation | PASS descriptions stripped from the catalogue, no description in MCP menu |
| Model authority | PASS unexpected function, malformed argument, timeout, bypass and local approval tests |
| Pending offers | PASS expiration, rejection, changed catalogue, changed cart and separate checkout approval |

Gemini receives only the current screened request and cart line count in
addition to static instructions and declarations. The SDK authenticates
separately. No profile, history, database row, checkout ticket, bearer header
or catalogue text is supplied by the application. Sensitive patterns route
locally. Planner failures record exception type and optional status. Checkout
IDs are excluded from streamed arguments.

## Residual risks

Free-form screening cannot reliably identify every personal detail or unlabeled
short secret. Avoid putting sensitive data in chat. Supported allergens are
limited to catalogue metadata. Mixed or unfamiliar language can require
clarification. Profile budget is an approval threshold, while an explicit chat
cap constrains the proposed write. External callers can omit optional cart
preconditions. Chat locks are process-local and separate requests can race
between preview and state persistence. Multi-worker contention, abuse of
synthetic account creation and adversarial fuzzing were not tested.
