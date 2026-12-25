# Sprint 2.2 audit

**PASS** Branch feature/llm-agent started clean at 2ebb9b0398d2a2f62a3a77fa1dff483f67d7c18e,
also the target of v1.1.0-gemini-stable. Its MVP parent is
2797d505f20d6c3c9bae122f23dcd651a40b5faa. No root AGENTS.md was present.
All 38 original tests passed in 15.266 s on the initial run.

The existing planner already reused a process-level SDK client, cached declarations,
bounded retries and withheld checkout authority. Local commands, pending suggestions,
restaurant indexing, per-turn search reuse and removal of word delays were already
in place. The five prior reports and original JSON files remain unchanged. The earlier
Gemini file recorded 35 attempts and seven fallbacks. Its older prompt and traffic
conditions make it unsuitable for a paired comparison.

## Evidence

The instrumented deterministic baseline made 133 calls. Its 42 searches averaged
66.36 ms and its 40 cart reads averaged 33.16 ms including protocol and validation.
MCP 1.29 lists schemas on the first successful result per session. Its jsonschema
helper rechecks the schema on every call. Twenty local validations of a synthetic
empty cart averaged 11.38 ms with schema checking each time and 0.068 ms with
a prechecked validator. This microbenchmark excludes MCP transport.

The catalogue built full menus and serialized candidate dishes back to dictionaries
before filtering. A 100-iteration Bengaluru vegetarian search excluding peanut
with INR 200 and 30-minute limits averaged 2.94 ms before and 0.22 ms after
filtering raw entries first. Both returned three restaurants. These isolated timings
do not predict the complete request time.

The 120-restaurant scan remains small relative to observed protocol work. No
user cache or additional city/cuisine index was introduced. SQLite immediate
transactions and one MCP session per turn remain. Database contention was
not independently timed. The UI previously showed tool events but lacked
explicit planning progress. The evaluator buffered full replies and had no
per-call timing or interrupted-run checkpoint.
