# Sprint 2.1.1 test report

Run from D:\twiggy-genie in PowerShell. Use a new shell so the temporary
database setting stays scoped to verification.

~~~powershell
$env:PYTHONUTF8 = '1'
$env:DB = Join-Path $env:TEMP "$(New-Guid).db"
.\.venv312\Scripts\python.exe -m pip check
.\.venv312\Scripts\python.exe -m unittest -v
.\.venv312\Scripts\python.exe verify_sprint.py
git diff --check
~~~

The verifier runs smoke.py and evaluate.py against the same isolated server
with LLM_ENABLED=false. It writes docs/results-2.1.1.json. Unit tests use
temporary accounts and mocked model calls. The optional command below uses
one configured synthetic Gemini request and can consume quota.

~~~powershell
.\.venv312\Scripts\python.exe verify_sprint.py --live
~~~

| Check | Result |
|---|---|
| Dependency consistency | PASS |
| Baseline tests | PASS 13/13 |
| Final tests | PASS 38/38 in 15.318 s |
| Remote Streamable HTTP smoke | PASS 8 typed tools and two independent users |
| Original deterministic evaluation | PASS baseline threshold, 35/40, zero observed violations |
| Live application assertions | PASS Gemini search, view cart, search, add, preview and zero orders |
| Git whitespace check | PASS with Windows line-ending warnings |
| Full live evaluation, Docker build, browser and hosted CI | NOT TESTED |

Five cases failed the original rubric. Case 5 requested ten paneer biryanis
in Pune. Cases 15 and 29 requested chicken biryani for two in Delhi and Pune.
Cases 20 and 34 requested dessert under INR 150 in Mumbai and Hyderabad.
Exact matches were unavailable under the supplied filters. Alternatives and
clarifications do not satisfy these cases. The failed IDs match the baseline.

The initial sandbox probe returned ConnectError and fell back locally. The
network-enabled probe printed PASS after checking the cart and absence of orders.
The wrapper reported exit 1 with stderr redirected. A diagnostic Python process
with native exit 0 reproduced this wrapper result. A mocked SDK probe exited
cleanly. The native exit code of the live run was not separately captured.
The probe preceded final recovery and search reuse edits. No extra live request
was made to repeat it.
