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

Run in a second terminal with the virtual environment active. On Windows substitute `.\.venv\Scripts\python.exe` for python if necessary.

```sh
python -m unittest
python smoke.py
python evaluate.py
```

The first command uses a temporary database for seven scenarios. The next two use the running server and create fresh test users and simulated orders. Set BASE_URL to change the target. The official Python MCP client checks all eight tools over TCP, including a ₹2,401 order, stale and reused IDs, invalid credentials, cross-user access, cancellation and injected data. Inspector CLI also returned a structured cart locally.

| Metric | Local run |
|---|---:|
| Sample tasks passed | 35/40 (87.5%) |
| Detected constraint violations | 0 |
| Mean MCP tool calls per scenario, including approvals | 3.10 |
| Mean time to finish first streamed reply | 487.1 ms |
| Model API cost across all 40 | USD 0 |

[Per-case results](results.json) include the first response. The script times the initial chat HTTP exchange including streaming delays, excluding signup, assertions and later turns. Tool counts use chat trace events, excluding protocol setup and evaluator reads. Cost excludes hosting. The evaluator checks seeded dish and restaurant attributes, budget caps, early placement, clarification, refusal or alternative where allowed, and completed order contents for successful purchases. It is a local rubric, independent of the hidden tests. Zero observed violations applies only to the measured checks.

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
