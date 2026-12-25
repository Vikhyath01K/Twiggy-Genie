# Twiggy Genie

A simulated food ordering service for Bengaluru, Chennai, Delhi, Hyderabad, Mumbai and Pune. The included [challenge dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) has 120 restaurants, 3,000 dishes and 40 intents. All original IDs are preserved. No payment or real delivery occurs.

## Run locally

Use Python 3.12. From the extracted project directory in Windows PowerShell run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

On Linux or macOS run

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app:app --port 8000
```

Open [Genie](http://127.0.0.1:8000/) or the [API explorer](http://127.0.0.1:8000/docs). Start as a guest or choose Sign in → Create account. Guest state is separate from a registered account. Set your diet and allergens before ordering. Edit resets the cart. Address text is a label. Supply both coordinates for distance calculations or use the city centre.

Try these conversations in separate empty carts with the default Bengaluru vegetarian profile.

- “Order something spicy under ₹300 in 30 minutes, no peanuts.” Read the trace and say “yes”. Try “track order”, then “my usual”.
- “Spicy paneer” → “make it two” → “swap the paneer for something less spicy” → “no” → “clear cart”.
- “7 D0001” → “yes” → “yes”. The first yes should produce a second question for ₹2,401.
- “Something nice” should produce one clarifying question.

The chat uses a deterministic food vocabulary, numeric filters, and a state machine. No model key is needed. It supports limited Hinglish such as “do dosa”, “teekha”, “haan” and “nahi”. In a compatible browser, tap the microphone, review the transcript, then send to hear the reply. Speech availability and processing depend on the browser. Typed input works independently.

## Connect an MCP client

The endpoint is Streamable HTTP at `/mcp`. Each call needs an Authorization header. The following PowerShell example creates a fresh test user, then exercises the service using Node and MCP Inspector.

```powershell
$base = 'http://127.0.0.1:8000'
$profile = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -Body $profile -ContentType 'application/json').token
npx -y @modelcontextprotocol/inspector --cli "$base/mcp" --transport http --method tools/call --tool-name view_cart --header "Authorization: Bearer $token"
```

Or request a token with curl

```sh
curl -sS http://127.0.0.1:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response is `{"token":"..."}`. Send `Authorization: Bearer <token>`. Sessions last 24 hours. Diet accepts veg, jain, eggetarian or nonveg. The seven catalogue allergens are peanut, tree_nut, dairy, gluten, soy, shellfish and egg. Unrecognised profile allergens fail validation. Client integration requires support for a custom bearer header. No OAuth discovery is provided.

| Tool | Example arguments | Behaviour |
|---|---|---|
| search_restaurants | `{"veg":true,"max_price":300,"min_rating":4,"max_eta_minutes":30,"min_spice":4}` | Open restaurants with matching dishes. Also accepts query, cuisine, city, diet, max_spice and exclude_allergens. |
| get_menu | `{"restaurant_id":"R001"}` | Profile-filtered dishes plus availability |
| add_to_cart | `{"dish_id":"D0001","quantity":1}` | Add, or use action set with zero to remove. Swap takes replace_id and new dish_id. |
| view_cart | `{}` | Current lines, total, ETA and budget flags |
| preview_order | `{}` | Show user the full summary and wait for yes |
| place_order | `{"confirmation_id":"<from preview>"}` | Read the SDK union under structuredContent.result. If requires_reconfirmation is true, show the warning and wait for a second yes before using the rotated ID. |
| track_order | `{"order_id":"<from placement>"}` | Current simulated status |
| cancel_order | Same as track_order | Only during PLACED or ACCEPTED |

Every tool also accepts a JSON POST at `/api/<tool_name>` using the same token. The REST placement response is unwrapped. Signup takes email, password (10+ characters) and a nested profile. Login takes email and password. Both return a token. Other routes include POST /api/logout, GET or PUT /api/profile, GET /api/orders, POST /api/chat with a text field, and GET /api/events/{order_id} for SSE.

## Verification and results

Run in a new PowerShell session with the project environment installed.

~~~powershell
$py = '.\.venv312\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:DB = Join-Path $env:TEMP "$(New-Guid).db"
& $py -m pip check
& $py -m unittest -v
& $py verify_sprint.py
& $py benchmark.py deterministic optimized --output reports/repeat
& $py benchmark.py mock optimized --output reports/repeat
~~~

The verifier runs the official eight-tool MCP smoke test and the original
evaluation on an isolated loopback server. The benchmark checkpoints completed
scenarios. Repeat the same command to resume or use a fresh output directory
for a new run. These commands require no Gemini traffic.

| Sprint 2.2 check | Verified outcome |
|---|---|
| Regression suite | 60/60 passed |
| MCP over TCP | 8 typed tools passed |
| Deterministic sample | 35/40 (87.5%) |
| Mock sample | 35/40 (87.5%) |
| Live sample with local routing | 35/40 (87.5%), 27 validated Gemini decisions, 3 fallbacks, 10 local paths |
| Live planner median and p95 across 30 attempts | 1,092 ms and 14,613 ms |
| Deterministic constraint violations | 0 observed |
| Deterministic mean chat tool calls including approvals | 3.325 |

The original score is **35/40** in both the deterministic and live runs.
The catalogue permitted 35 requests, and all 35 succeeded. The agent safely
handled the five infeasible requests without adding an item or placing an
order. Those 5/5 safe outcomes remain failures in the original score.

The live run used Gemini for 30 cases. Three fell back to local policy.
The 1.092 s median met the latency target. The 14.613 s p95, 10% fallback
rate (3/30) and 87.5% task success missed the respective targets of under
5 s, under 10% and at least 90%. Three attempts lacked usage records.
Monetary cost is unverified. The deterministic run made no model calls.

The original score is **35/40** in both the deterministic and live runs.
The catalogue permitted 35 requests, and all 35 succeeded. The agent safely
handled the five infeasible requests without adding an item or placing an
order. Those 5/5 safe outcomes remain failures in the original score.

The live run used Gemini for 30 cases. Three fell back to local policy.
The 1.092 s median met the latency target. The 14.613 s p95, 10% fallback
rate (3/30) and 87.5% task success missed the respective targets of under
5 s, under 10% and at least 90%. Three attempts lacked usage records.
Monetary cost is unverified. The deterministic run made no model calls.

See the [benchmark protocol](docs/SPRINT_2_2_BENCHMARK.md),
[performance comparison](docs/SPRINT_2_2_PERFORMANCE.md) and
[sanitized summary](reports/summary.json). Live runs consume configured
provider capacity. The [original MVP report](results.json) remains available.

All five failures remain in the denominator. Pune lacks paneer biryani (5). Delhi and Pune lack eligible chicken biryani (15, 29). Mumbai and Hyderabad lack matching vegetarian desserts under ₹150 with the requested exclusion (20, 34). Case 5 originally produced a generic no-match response. Genie now quotes an available group alternative without adding it. The requested purchase still fails, and the separate high-value smoke test exercises both approvals. Case 6 names a restaurant absent from the catalogue. Genie asks for clarification and the evaluator separately checks R007, whose source description contains an injection.

## Deployment

Run a single persistent container behind HTTPS with an exact external hostname in PUBLIC_HOST, without a scheme or trailing slash. Mount a writable volume at /data for UID 10001. PORT defaults to 8000. DB overrides the database path. For local Docker testing run

```sh
docker build -t twiggy-genie .
docker run --rm -p 8000:8000 -v twiggy-data:/data twiggy-genie
```

Forward the original Host and Authorization headers, disable buffering for chat and events, and use /health for readiness. For a hosted test use the HTTPS origin as BASE_URL and rerun smoke.py. Keep one worker for per-user chat serialization. The Docker recipe and CI workflow are supplied for deployment. Only local Python execution was verified.

To publish a new repository from the extracted source, sign into GitHub CLI and run the following once. Check the staged list before committing, excluding database files, tokens and environment files.

```sh
git init -b main
git add .
git status --short
git commit -m "Build Twiggy commerce, remote MCP and Genie"
gh repo create twiggy-genie --public --source=. --remote=origin --push
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for authorization, checkout, assumptions and limits.
