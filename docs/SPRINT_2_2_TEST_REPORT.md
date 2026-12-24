# Sprint 2.2 test report

**PASS** The unchanged baseline ran 38 tests in 15.266 s. The retained 38
and 22 additional tests all passed in 19.335 s. pip check reported no broken
requirements. The new tests include shared client initialization and deterministic
shutdown, simultaneous users, provider deadlines, 429 cooldown, transient retries,
retry delay, malformed responses, direct dish routing, duplicate mutation prevention,
structured validation, sensitive fields, stream timing, usage aggregation, partial
checkpoints, interrupted atomic file replacement and paired comparison. The provider doubles exercise no external API.

**PASS** The official MCP smoke client discovered eight typed tools over TCP.
Two users exercised access control, injected catalogue data, cart edits, extra
approval, stale and replayed tickets, tracking and cancellation. The verifier's
independent deterministic scoring pass returned 35/40, zero violations and 3.325
calls per scenario. Its mean first response of 249.25 ms was measured while the
live baseline ran. It is excluded from the primary comparison.

~~~powershell
$py = '.\.venv312\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:DB = Join-Path $env:TEMP "$(New-Guid).db"
& $py -m pip check
& $py -m unittest -v
& $py verify_sprint.py
git diff --check
~~~

Use a dedicated shell. The DB override isolates the import-time schema setup.
The verification server and test fixtures allocate their own temporary databases.
Windows emitted an incomplete lifespan forward-reference warning from the installed
Pydantic settings stack. No tested request failed as a result. The new local
validator relies on the MCP version in requirements.txt.

**PASS** The mock run completed 40 cases with 35 successes, zero observed
violations and no external traffic. It verifies routing and policy plumbing.
It does not estimate live model quality. See the benchmark protocol and
performance report for provider measurements.

**NOT TESTED** Hosted CI, Docker image build, browser rendering and sustained
multi-worker traffic. The HTTP 429 interruption was covered with mocks.
