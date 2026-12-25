# Gemini planner for Twiggy Genie

From feature/llm-agent at 2797d50, extract the overlay into the project root. This overwrites the tracked files listed in the archive. Keep your .env, SQLite database and current evaluations local. Dependencies use Python 3.12. Use the existing Windows virtual environment.

1. Stop the previous Uvicorn process. Run the commands below.
2. Keep LLM_PROVIDER=gemini, LLM_ENABLED=true and GEMINI_MODEL=gemini-3.1-flash-lite in the private .env beside planner.py with the server-only GEMINI_API_KEY. Process environment takes precedence. Never put a key in the HTML, URL, logs, issue or commit.
3. Start the server and run the live probe in a second terminal.

```powershell
.\.venv312\Scripts\python.exe -m pip install -r requirements.txt
.\.venv312\Scripts\python.exe -m pip check
.\.venv312\Scripts\python.exe -m unittest
.\.venv312\Scripts\python.exe -m uvicorn app:app --port 8000
```

```powershell
.\.venv312\Scripts\python.exe check_gemini.py
```

The probe creates a fresh synthetic local user, checks a single model-assisted request through the running chat API, reads its cart and order list, and logs out. It never confirms a purchase. A planner proposal and the executed MCP calls are displayed separately. If the trace shows fallback, inspect the error class and numeric status. On a 429, pause and check available quota. Do not enable billing automatically.

## Boundaries

When enabled, eligible turns send the current message and number of distinct cart lines to Gemini. Use synthetic data. The message may itself include sensitive information. Some common credential and contact patterns bypass the model but this is not complete redaction. Do not expose this development build publicly with LLM enabled before adding quota, privacy and abuse controls. No stored address, previous messages, menu descriptions, session tokens or checkout tickets are added to the model input. Basic chat context and constraint merging stay local.

The SDK proposes a single search, preview, quantity edit, milder swap or clarification. Pydantic checks argument names, types and ranges. Existing code resolves dishes, filters and prices through authenticated MCP. Known commands, explicit approvals, checkout refusal, tracking and cancellation stay local. Only a fresh explicit approval in the local handler can invoke placement. The commerce server revalidates the profile and checkout state. An invalid response, missing key or timeout falls back before any model-proposed mutation. The response text comes from application templates. The model never writes final prices. This is a bounded planner, not a general conversational model. Free-form restrictions can still be misinterpreted. Set dietary requirements in the profile.

LLM_TIMEOUT_SECONDS bounds the planning turn (1–20 seconds). LLM_MAX_RETRIES caps SDK retries at two within that deadline. Set LLM_ENABLED=false and restart to run without Gemini. Tests disable live calls and mock planner behaviour. Run smoke.py against a running server to test the separate MCP transport.

## Evaluation

With the model enabled, evaluate.py can use quota for up to 40 scenarios plus retries. Use the single probe first. Runs with planner events write results-gemini.json. Local-only runs retain results.json. The summary reports model attempts (planner turns, excluding internal retries), fallbacks, and token counts returned by the SDK. Billing is unknown for live requests and recorded as null. Consult your AI Studio project for actual charges. A fallback can pass the existing task rubric. Inspect per-case planner events before attributing successes to Gemini. The original README metrics refer to the deterministic MVP.
