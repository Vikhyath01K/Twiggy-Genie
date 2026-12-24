"""Probe a running local Genie with one synthetic request. Never send approval."""

import json
import sys
from time import perf_counter

import httpx


def check(client):
    profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
    token = (
        client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    )
    client.headers["Authorization"] = f"Bearer {token}"
    try:
        started = perf_counter()
        response = client.post(
            "/api/chat",
            json={
                "text": "Find spicy vegetarian food under 300 rupees within 30 minutes, no peanuts."
            },
        ).raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines()]
        plan = next((event["planner"] for event in events if "planner" in event), {})
        print("Metrics", next((e["metrics"] for e in events if "metrics" in e), {}),
              {k: v for k, v in plan.items() if k.endswith(("_ms", "_tokens", "_attempts"))})
        tools = [event["tool"] for event in events if "tool" in event]
        print(
            "Planner:",
            plan.get("decision", "absent"),
            plan.get("reason", ""),
            plan.get("status", ""),
        )
        print("Model:", plan.get("model"), "Tokens:", plan.get("total_tokens"))
        print("Tools:", ", ".join(tools))
        print("Full reply latency (ms):", round(1000 * (perf_counter() - started)))
        orders = client.get("/api/orders").raise_for_status().json()
        if orders or "place_order" in tools:
            raise SystemExit("FAIL: unexpected order")
        if not plan.get("attempted") or plan.get("decision") != "search_restaurants":
            raise SystemExit(
                "REVIEW: expected a Gemini search. Check server configuration, quota and trace."
            )
        if tools != ["view_cart", "search_restaurants", "add_to_cart", "preview_order"]:
            raise SystemExit("REVIEW: unexpected MCP sequence")
        cart = client.post("/api/view_cart", json={}).raise_for_status().json()
        if not (
            len(cart["items"]) == 1
            and 0 < cart["total"] <= 300
            and cart["eta_minutes"] <= 30
        ):
            raise SystemExit("FAIL: cart, budget or ETA")
        item = cart["items"][0]
        if (
            item["veg_type"] != "veg"
            or item["spice_level"] < 4
            or "peanut" in item["allergens"]
        ):
            raise SystemExit("FAIL: profile or spice")
        if "Reply yes" not in "".join(event.get("delta", "") for event in events):
            raise SystemExit("FAIL: confirmation question missing")
        print("PASS: Gemini -> MCP -> preview, no order placed")
    finally:
        client.post("/api/logout")


if __name__ == "__main__":
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:8000", timeout=35, trust_env=False
        ) as client:
            check(client)
    except httpx.HTTPError as exc:
        sys.exit(
            "Local Genie request failed: "
            + type(exc).__name__
            + ". Check Uvicorn on port 8000."
        )
