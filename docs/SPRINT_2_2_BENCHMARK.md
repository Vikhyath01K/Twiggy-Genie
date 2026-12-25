# Sprint 2.2 benchmark protocol

All commands run from the repository root with Python 3.12. Use a fresh output
directory for a new experiment. Repeating a command with the same directory
resumes the saved IDs. The checked-in report paths are under reports. The
baseline option reads three pinned Python modules and two data files with
git show into a temporary directory. It uses the same instrumented chat server
with the original SDK session validator. It does not switch branches.
The first baseline was collected directly before optimization.

~~~powershell
$py = '.\.venv312\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
& $py benchmark.py deterministic baseline --output reports/repeat
& $py benchmark.py deterministic optimized --output reports/repeat
& $py benchmark.py mock optimized --output reports/repeat
~~~

The following commands consume configured Gemini capacity. The first original
case doubles as the English preflight request. Four supplemental users exercise
Hinglish, ambiguity, dietary conflict and a contextual change from a spicy dish.
They have string IDs and are excluded from the 40-case denominator. Limit 1
runs the five baseline preflight scenarios. Reuse its output for the rest.

~~~powershell
& $py benchmark.py live baseline --limit 1 --output reports/repeat
& $py benchmark.py live baseline --output reports/repeat
& $py benchmark.py live optimized --output reports/repeat
~~~

Use the same configured model and deadline in both runs. Traffic is serial with
a seven-second inter-case pause by default and zero generation retries.
A rejected preflight, authentication/quota failure, connectivity issue or two
successive fallbacks halts further calls. Checkpoint writes use a temporary file
and atomic replace. A quota response requires an explicit later run after the
cooldown. Capacity and billing tier cannot be independently read from the local
SDK configuration. No billing settings are modified. Use a new directory when
changing configuration. A saved fallback is a completed case.

## Measurement definitions

* Each case gets a synthetic user against disposable SQLite on an ephemeral TCP
  port. Original cases use evaluate.run unchanged scoring branches. The mock
  returns a structured search or clarification and exercises the real policy.
* First visible time measures arrival of the first NDJSON event, usually the cart
  trace. Useful time measures the first answer delta. Neither measures browser
  paint. First reply includes stream completion. End-to-end covers account
  creation, scoring reads, approval turns and the final observation for original
  cases. Supplementary preflight times exclude account and fixture setup.
* Calls include all chat turns, excluding setup and direct scoring requests.
  Durations include client validation and protocol work. The planner time
  includes client startup, generation, parsing and retry delay. Fallback rate
  divides attempted fallbacks by attempted scenarios. A fallback can satisfy
  the commerce rubric without a valid model response.
* Reports store event timings and categories only. Expected fields come from
  the supplied rubric. Safe nonfulfillment requires an explicit no-add response,
  empty cart, no order and no observed violation. Only failed tasks with this
  outcome are counted as supplementary safe failures.
* benchmark_summary.py reads the default reports tree. Median uses middle
  values and tails use nearest rank with minimum n of 10 for p90 and 20 for p95.
  Missing usage is unknown. The reported sum includes only available counts.
  Paired live token analysis excludes fallbacks and local paths in either run.
  The independent feasibility pass counts eligible dishes only for the rubric's
  named biryani and dessert requirements. It cannot change any score.
