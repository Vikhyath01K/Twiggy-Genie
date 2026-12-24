# Design and walkthrough

## Request path

The browser submits text to FastAPI and receives newline-delimited JSON. Each tool event precedes execution. Confirmation secrets are removed from the trace. The response is streamed word by word after the decision. The cart panel fetches a new snapshot after each turn and the latest order is followed through server-sent events.

Genie uses the official Python ClientSession over Streamable HTTP with an in-process HTTPX ASGI transport. It forwards the caller’s bearer header through the same /mcp middleware as external clients. The internal testserver hostname is local to the transport. Order history is loaded directly for resolving “my usual” and recent order IDs. All cart mutations, placement, tracking and cancellation pass through MCP. FastMCP and REST share the same typed Python functions and SQLite transactions.

## Data and isolation

- Read-only JSON catalogues are indexed by original ID. Restaurant descriptions are dropped at ingestion. The agent never executes or interprets catalogue prose. The frontend displays returned strings with textContent.
- Users contain a profile, one active cart keyed by dish ID, confirmation state and conversation state. Sessions map hashes of random bearer tokens to users and expiration times. Passwords use scrypt with a per-user salt. The session middleware sets a request-scoped user ID. Tool inputs cannot select a different owner.
- Orders store a random ID, owner, timestamp, cancellation flag and immutable checkout snapshot. Reads and cancellations constrain both ID and owner. An order is PLACED at creation, ACCEPTED after 15 seconds, PREPARING after 30, OUT_FOR_DELIVERY after 45 and DELIVERED after 60. State derives from elapsed time so restarts preserve progress. Cancellation is terminal.
- A restaurant must match the profile city and dataset is_open flag. The hours string is informational. Travel is the ceiling of haversine distance at an assumed 24 km/h, in minutes. Dishes prepare in parallel. The cart ETA uses the slowest line. Prices are INR with no added fees.

## Why the confirmation ID lives in code

A prompt alone cannot reject a direct tool call or serialize competing requests. A preview mints a random 256-bit secret and stores its digest on the owner row for five minutes. New previews supersede old ones. Cart or profile writes invalidate the ticket. Genie retains the pending secret in its private server-side conversation state so it can reply on the next turn. Treat the database as sensitive.

Placement starts a SQLite immediate transaction, verifies the owner’s live ticket and recomputes the cart using trusted data. The seed is static for the running instance. Above ₹2,000 or the default budget the first approval consumes the old ID and produces a fresh one. Only the next valid approval can commit. Insertion, ticket consumption and clearing the cart commit together. This prevents replay and duplicate orders from concurrent redemptions. External clients are responsible for displaying the preview and obtaining user consent. Possession of a valid token and confirmation ID cannot establish that a human actually clicked yes.

## Ask versus act

Genie first handles explicit approval, refusal, tracking and edits. Ambiguous references and missing choices produce one question. Search only narrows profile permissions. Vegetarian excludes eggs, Jain additionally requires the Jain flag, eggetarian allows egg and vegetarian, and nonveg allows all categories. Any listed profile allergen blocks the dish. Add, swap, preview and placement share validation. A swap validates the complete replacement before saving. One cart supports one restaurant.

For recognised requests Genie applies diet, allergen, ETA, spice and price filters. It divides the remaining explicit cap by quantity, then ranks by budget fit, dish rating, delivery time and price. It previews before placement. “No” stops the chat checkout. “Yes” without a pending preview cannot place anything. The agent supports repeating a single-line recent non-cancelled order in an empty cart.

## Scope and trade-offs

The rule-based parser cannot understand every phrasing, compound request or unsupported allergy. Set hard dietary exclusions in the profile. Menu safety depends on dataset labels and does not cover cross-contact. An explicit chat cap is enforced by Genie. The profile budget is an extra-approval threshold for every client. Ingredient substitutions, delivery routing, real payments, group links and weather suggestions are outside this build.

This is a single-instance competition demo. Before allowing real users, add abuse controls on signup, login and eval provisioning, managed secret storage, session hardening, data retention, address validation and operational monitoring. For horizontal scale move writes and chat serialization to shared transactional storage. Protect the public eval route from resource exhaustion while preserving the challenge contract.
