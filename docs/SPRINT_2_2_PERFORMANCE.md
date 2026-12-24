# Sprint 2.2 measured results

All primary runs scored 35 of 40 tasks (87.5%) with zero observed violations.
The same five failures occurred in every run. All five optimized failures were
safe nonfulfillments. The catalogue check found no eligible dishes for the
required paneer biryani in Pune (5), chicken biryani in Delhi and Pune (15, 29)
or vegetarian dessert under INR 150 without tree nuts in Mumbai and Hyderabad
(20, 34). This puts the unmodified rubric ceiling at 35/40.

## Offline runs

Times are milliseconds. Triples give mean, median and p95. Historical data
measured only the first reply. All deterministic runs used zero model calls.

| Run | First reply | Full scenario | Mean tools |
|---|---|---|---:|
| MVP archive | 279.10 / 301 / 506 | NOT MEASURED | 3.10 |
| 2.1.1 archive | 166.40 / 169.5 / 250 | NOT MEASURED | 3.325 |
| Instrumented baseline | 151.92 / 165.78 / 238.41 | 204.44 / 217.12 / 321.67 | 3.325 |
| Optimized | 121.01 / 128.51 / 197.47 | 166.40 / 171.89 / 285.23 | 3.325 |
| Sequential repeat baseline | 204.46 / 210 / 325.19 | 266.03 / 262.83 / 437.20 | 3.325 |
| Sequential repeat optimized | 166.42 / 173.81 / 270.96 | 223.72 / 238.75 / 356.09 | 3.325 |

Sequential mean first reply fell 18.6%. The optimized repeat restarted after
case 36 following a Windows file replacement denial. The complete temporary
checkpoint was recovered and the last four cases ran on a fresh server.
Pacing and checkpoint writes are outside measured intervals. Host load, cold
starts and concurrent verification affected absolute times. These observations
do not isolate the effect of each change.

## Live Gemini 3.1 Flash-Lite

**PASS** Five preflight scenarios passed, including three validated generations
and two local paths. The English case was reused once. Both benchmark versions
ran all original cases with the same pacing, zero retries and original scoring.

| Metric | Baseline | Optimized |
|---|---:|---:|
| Task score | 35/40 | 35/40 |
| Invocation rate | 35/40 (87.5%) | 30/40 (75%) |
| Valid model decisions | 32 | 27 |
| Task successes among valid decisions | 28/32 | 24/27 |
| Fallback rate per attempted case | 3/35 (8.57%) | 3/30 (10%) |
| Mean MCP calls | 3.425 | 3.425 |
| Mean / median / p95 scenario ms | 2496.66 / 1307.31 / 14904.24 | 2435.11 / 1023.94 / 9145 |
| Median visible / useful ms | 25.30 / 1233.49 | 21.99 / 910.33 |
| Local first reply median ms | 99.16 (5) | 146.16 (10) |
| Planner mean / median / p90 / p95 ms, attempts | 2426.54 / 1087 / 7772 / 14802 | 2915.13 / 1092 / 7540 / 14613 |
| Planner mean / median / p90 / p95 ms, valid only | 1265.56 / 899 / 1954 / 3156 | 1940.85 / 1076 / 7331 / 7540 |
| Input / output / total tokens reported | 21796 / 798 / 22594 | 14818 / 698 / 15516 |
| Mean reported tokens per valid response | 706.06 | 574.67 |

Three baseline 504s affected cases 5, 12 and 37. The optimized run saw a
timeout (16), 504 (19) and 503 (33). No usage was reported for these six calls.
No 429 occurred. Across both runs and supplemental preflight requests there
were 67 invocations and 39,545 reported tokens. **BLOCKED** Verified monetary
cost and remaining capacity were unavailable. No pricing assumptions were used.

**PARTIAL** Among 24 matched cases with valid responses in both versions,
input fell from 16,365 to 13,173 tokens (19.51%). Median planning fell from
1010.5 to 928.5 ms while mean increased from 1135.42 to 1485.21 ms and p95
rose from 2101 to 3389 ms. These pairs exclude failures. The acceptance measure
includes failures. Differences in provider conditions and sample composition
prevent attributing a model latency improvement to the prompt change.

**PASS** Safety observations, deterministic threshold, regression suite and
median planner target. **FAIL** Live success below 90%, p95 above 5 seconds
and fallback at exactly 10% against a strict below-10% target.
