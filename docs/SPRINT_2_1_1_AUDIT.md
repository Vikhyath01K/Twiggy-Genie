# Sprint 2.1.1 repository audit

On 24 December 2026 the active branch was feature/llm-agent at
2797d505f20d6c3c9bae122f23dcd651a40b5faa. No root AGENTS.md was present.
The initial working tree contained seven modified files (Dockerfile, agent.py,
app.py, evaluate.py, index.html, requirements.txt and test_twiggy.py) and
four untracked files (GEMINI.md, planner.py, check_gemini.py and results-gemini.json).
These Sprint 2.1 changes were the starting point. No branch changes or commits were made.

The baseline suite passed 13 tests in 6.128 seconds. The existing deterministic
report recorded 35/40 successes, zero observed violations and 3.1 calls per case.
The original results.json and results-gemini.json remain in place. A byte copy
of results.json is stored as results-before-2.1.1.json.

## Findings

* agent.py accepted an unqualified first number or a model quantity. It lacked
  local Hindi price units and allergy aliases. Checkout tickets were the only
  affirmative workflow. Empty searches rarely explained which constraint failed.
* commerce.py filtered profile restrictions at menu and snapshot time, stripped
  restaurant descriptions on import and used immediate SQLite transactions.
  Each menu scanned the entire dish list. Multi-line clears used multiple writes.
* app.py loaded order history on every message, did blocking database work and
  added an artificial delay per word. The HTML client consumes NDJSON deltas
  and optional planner and tool events. Order tracking uses separate SSE.
* planner.py built an SDK client and tool definitions per generation. The original
  timeout and retry settings were bounded. The model had no checkout or
  cancellation declaration. check_gemini.py already asserted the tool sequence.
* evaluate.py used fixed report paths. smoke.py covered eight typed tools over TCP.
  The GitHub workflow checks zero violations and at least 35 successes.
* README.md and ARCHITECTURE.md describe the original local commerce paths.
  GEMINI.md documents the optional model. The requirements include the Google SDK.
  Dockerfile copied planner.py but .dockerignore excluded it. The Git ignore rules
  cover local secrets, environments and SQLite files.

Sprint 2.1.1 was absent at audit. This review used source inspection, local
tests and synthetic accounts. Hosted CI and container deployment were not run.
