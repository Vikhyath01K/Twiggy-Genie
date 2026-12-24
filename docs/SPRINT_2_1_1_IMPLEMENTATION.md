# Sprint 2.1.1 implementation

1. Local parsing recognizes portion contexts, dish IDs, multilingual price and
   time units, spice direction and peanut aliases. Local numeric limits win over
   model hints. A model quantity alone cannot trigger an edit.
2. Single-line budget conflicts report the balance and can propose an atomic swap.
   A new cart requires an explicit clear. Multiple lines require a specific edit.
3. Search applies all constraints first. Recovery prioritizes the smallest ETA
   increase within budget, then the smallest spend increase within the ETA.
   Rating breaks ties. A different dish can be offered under the original limits.
   Suggestions never relax profile or allergen filters. Some requests have no
   feasible single change and require clarification.
4. Bypass phrases stay local, invalidate checkout and request a fresh preview.
   Direct approval remains an exact local utterance. Negated actions do not order.
5. The stored diet drives conflict explanations. A proposed vegetarian search
   retains parsed constraints without saving the raw message or updating the profile.
6. Pending actions use the existing user chat JSON, a five-minute lifetime and
   a cart snapshot. A reply consumes the proposal. Dish ID, price and ETA are
   rechecked against a fresh filtered search. Acceptance can produce a new preview,
   which requires a separate approval. Rejection or an intervening turn dismisses it.

The eight MCP names remain unchanged. add_to_cart accepts optional expected_cart
and max_total, plus clear with an expected cart. The checks and write occur in
one transaction. No schema migration is required. Existing callers can keep
using add, set and swap. The Docker context now includes planner.py.

The client still receives NDJSON, with one complete reply delta and timing data.
The separate SSE order stream is unchanged. The local verifier binds an ephemeral
loopback port and starts Uvicorn against a disposable database.
