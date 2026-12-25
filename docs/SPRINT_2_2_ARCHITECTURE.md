# Sprint 2.2 architecture

The ASGI chat handler authenticates each request and serializes turns by user.
Local policy handles consent, removal, preview, cancellation, tracking, quantities,
bypass attempts and complete known food phrases. Additional qualifiers continue
to the structured English/Hinglish planner. The smaller prompt retains the
untrusted-input boundary. Redundant schema titles are omitted. Pydantic still
validates all arguments. No catalogue, history or user profile is sent to Gemini.

Each event loop shares a single initialization task. Cancellation is shielded
during initialization and lifespan shutdown closes async and sync transports.
Runtime settings are considered fixed until restart. Generation alone retries
500/502/503/504 up to the configured cap of two, inside a single 1–20 s deadline.
Retry-After supports delay seconds and dates. SDK retries are disabled to avoid
multiplication. A 429 goes to local fallback and stops live benchmarking.
Benchmark processes force zero retries for both versions.

NDJSON retains tool events and the final answer. Phase events show interpretation,
search, cart validation and preview. Each call duration includes transport and
structured validation. The local client checks schemas once per canonical schema
in a bounded 16-entry cache. It validates every response and rejects absent data.
This uses a private hook in pinned MCP 1.29.0. Recheck it on dependency upgrades.
The direct jsonschema dependency is pinned to the installed 4.26.0.

The local session overrides `ClientSession._validate_tool_result` and reads
`_tool_output_schemas` after schema discovery. Both are private SDK interfaces.
Before upgrading MCP, verify that discovery still fills the mapping, that each
successful tool call invokes the hook, and that malformed structured output
still fails validation. The release audit compared all eight input and output
schemas with the previous checkpoint and found them identical.

Search filters restaurant-indexed raw rows before building output models.
Every user still gets a fresh profile and exclusions. Cart writes and checkout
recompute server-side prices, availability, diet, allergens and ETA. No order
placement or cart write is retried. Order tracking SSE is unchanged.
