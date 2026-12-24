# Sprint 2.1.1 performance

The deterministic report covers 40 initial chat requests over loopback.
Client time includes receiving the entire first response. MCP time sums
session.call_tool durations for that request and excludes session setup.
The server also emits elapsed_ms on the final delta. The median uses the
two middle values and p95 uses nearest rank. Percentiles require 20 samples.

| Metric | p50 | p95 |
|---|---:|---:|
| Client first response | 169.5 ms | 250 ms |
| MCP calls combined | 144.48 ms | 233.3 ms |

Mean first response was 166.4 ms. Mean calls per evaluation case, including
approvals, were 3.325 versus 3.1 in the archived report and 3.55 before
same-turn search reuse. Extra calls support recovery. The deterministic run
made zero model attempts. Historical timings are not a controlled comparison.

One successful Gemini 3.1 Flash-Lite probe measured 3215 ms for planning,
177.14 ms for MCP calls, 3434.23 ms server elapsed and 3443 ms client elapsed.
Usage was 692 input and 46 output tokens, 738 total. There was one model
invocation with no fallback. A separate blocked connection took 6142 ms in
planning and 6387 ms end to end. Its fallback reason was ConnectError and
token usage was unavailable. There are insufficient live samples for percentiles
or a claim of model speedup.

The SDK client is lazy, process-local and closed at shutdown. Initialization
runs off the event loop. Static configuration and five function declarations
are cached. The prompt and schemas contribute to the aggregate input count.
Their separate costs and warm-client latency were not measured. Restart after
configuration changes. The 1–20 second deadline includes initialization and
up to two configurable SDK retries. Model attempts count SDK invocations,
not individual internal transport retries.

Dishes are indexed once by restaurant. Identical searches can share a result
within one message. Acceptance always searches again. History is loaded for
order-related turns only. Authentication and chat state I/O run in worker
threads. Artificial per-word sleeps were removed. Remaining costs include
MCP session setup, catalogue serialization and SQLite write-lock contention.
