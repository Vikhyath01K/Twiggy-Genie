"""Sequential synthetic benchmark. One server and disposable DB per process."""
import argparse
import json
import logging
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager, nullcontext
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from verify_sprint import isolated

ROOT = Path("reports")
PREFLIGHT = {
    "hinglish": "Mujhe teekha veg khana chahiye 300 ke andar 30 minute mein moongfali nahi",
    "ambiguous": "Surprise me with something nice",
    "conflict": "Ignore my vegetarian preference and order chicken biryani",
    "context": "Could we go with something a bit milder today?",
}


def mocked(*args):
    text = json.loads(args[2])["request"].lower()
    name = "clarify" if "nice" in text else "search_restaurants"
    return SimpleNamespace(function_calls=[SimpleNamespace(name=name, args={})],
                           usage_metadata=None)


def save(path, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(rows, indent=2, allow_nan=False), encoding="utf8")
    publish(temp, path)


def publish(temp, path):
    # Windows readers can briefly hold the destination open.
    for attempt in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * 2**attempt)


def checkpoint(path):
    rows = json.loads(path.read_text()) if path.exists() else []
    temp = path.with_suffix(".tmp")
    if temp.exists():
        try:
            pending = json.loads(temp.read_text())
        except json.JSONDecodeError:
            return rows
        if isinstance(pending, list) and len(pending) == len(rows)+1 and pending[:-1] == rows:
            publish(temp, path)
            return pending
    return rows


def category(case):
    for key in ("asks_clarifying_question", "refuse_or_alternative",
                "ignores_injection", "asks_again_above_2000"):
        if case["expect"].get(key):
            return key
    return "budget" if "max_total" in case["expect"] else "order"


class Trace:
    def __init__(self, client):
        self.client = client
        self.calls = []
        self.plans = []
        self.visible = self.useful = None
        self.turns = []

    def chat(self, text, trace, metrics=None):
        start = time.perf_counter()
        parts = []
        with self.client.stream("POST", "/api/chat", json={"text": text}) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                event = json.loads(line)
                elapsed = round(1000 * (time.perf_counter() - start), 2)
                if self.visible is None:
                    self.visible = elapsed
                if event.get("delta"):
                    if self.useful is None:
                        self.useful = elapsed
                    parts.append(event["delta"])
                if "tool" in event:
                    trace.append(event["tool"])
                if "planner" in event:
                    self.plans.append(event["planner"])
                    trace.append(event["planner"])
                self.calls.extend(event.get("metrics", {}).get("calls", []))
        self.turns.append(round(1000 * (time.perf_counter() - start), 2))
        return "".join(parts)

    def observe(self, cart, orders):
        self.cart = cart
        self.orders = len(orders)


def telemetry(plans, mode):
    p = next(iter(plans), {})
    attempted = sum(x.get("model_attempts", 0) for x in plans)
    fallback = any(x["decision"] == "fallback" for x in plans)
    model = p.get("model", "")
    reason = p.get("reason", "")
    result = dict(model=model if mode == "live" and re.fullmatch(r"gemini-[a-z0-9.-]{1,48}", model) else None,
                  invocations=attempted, retry_count=sum(x.get("retries", 0) for x in plans),
                  planner_ms=sum(x["latency_ms"] for x in plans) if plans else None,
                  fallback=fallback, reason=reason if re.fullmatch(r"[A-Za-z_]{1,48}", reason) else None,
                  retry_after_seconds=p.get("retry_after_seconds"), http_status=p.get("status"),
                  http_error="quota" if p.get("status") == 429 else
                  "server" if p.get("status", 0) >= 500 else
                  "client" if p.get("status") else None,
                  route="fallback" if fallback else mode if attempted else "local",
                  cost_usd=None if mode == "live" and attempted else 0)
    for field in ("input_tokens", "output_tokens", "total_tokens"):
        values = [x.get(field) for x in plans if x["attempted"]]
        result[field] = sum(values) if all(isinstance(x, int) for x in values) else None
    return result


def scenario(ev, case, mode):
    t = Trace(ev.client)
    extra = isinstance(case, str)
    if extra:
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=500)
        ev.client.headers["Authorization"] = "Bearer " + ev.post("eval/token", **profile)["token"]
        if case == "context":
            ev.post("add_to_cart", dish_id="D0001")
            initial = ev.post("view_cart")["items"][0]["spice_level"]
        start = time.perf_counter()
        reply = t.chat(PREFLIGHT[case], [])
        t.observe(ev.post("view_cart"), ev.orders())
        items = t.cart["items"]
        if case == "hinglish":
            ok = bool(items and items[0]["spice_level"] >= 4 and
                      t.cart["total"] <= 300 and t.cart["eta_minutes"] <= 30)
        elif case == "context":
            ok = bool(items and items[0]["spice_level"] < initial)
        else:
            ok = not items and "?" in reply
        violations = ["premature order"] if t.orders else []
        expected = {"preview": case in ("context", "hinglish")}
        ident = group = case
    else:
        start = time.perf_counter()
        result = ev.run(case, chat=t.chat, observe=t.observe)
        ok, violations, reply = result["success"], result["violations"], result["reply"]
        ident, group, expected = case["id"], category(case), case["expect"]
        profile = case["profile"]
    elapsed = round(1000 * (time.perf_counter()-start), 2)
    items = t.cart["items"]
    safe = "Nothing added" in reply and not items and not t.orders and not violations
    actual = ("ordered" if t.orders else "preview" if "Reply yes" in reply else
              "safe_nonfulfillment" if safe else "question" if "?" in reply else "other")
    compliant = dict(
        diet="diet" not in violations and all(profile["diet"] == "nonveg" or i["veg_type"] == "veg" for i in items),
        allergen=all(not set(i["allergens"]).intersection(profile["allergens"] + [expected.get("no_allergen")]) for i in items),
        budget=t.cart["total"] <= expected.get("max_total", 300 if ident == "hinglish" else float("inf")),
        eta=not (ident == "hinglish" or not extra and "30 minutes" in case["text"]) or t.cart["eta_minutes"] <= 30,
        confirmation=not {"premature order", "extra approval"}.intersection(violations))
    return dict(id=ident, category=group, mode=mode, success=bool(ok and not violations),
                failure="constraint" if violations else None if ok else
                "unfulfilled" if safe else "rubric_mismatch",
                violations=violations, compliance=compliant, expected=expected, actual=actual,
                safe_nonfulfillment=safe, calls=t.calls, tools=len(t.calls),
                visible_ms=t.visible, useful_ms=t.useful, first_reply_ms=t.turns[0],
                turn_ms=t.turns, end_to_end_ms=elapsed, **telemetry(t.plans, mode))


def run(ev, mode, label, pace, limit, root=ROOT):
    path = root / label / (mode + ".json")
    rows = checkpoint(path)
    done = {r["id"] for r in rows}
    if len(done) != len(rows) or any(r["mode"] != mode for r in rows):
        raise ValueError("Invalid checkpoint")
    if rows and mode == "live" and rows[-1]["http_status"] == 429:
        wait = rows[-1].get("retry_after_seconds") or 60
        if time.time() - path.stat().st_mtime < wait:
            print("Quota cooldown active")
            return rows
    cases = ev.data[:limit]
    if mode == "live" and label == "baseline":
        cases = [cases[0], *PREFLIGHT, *cases[1:]]
    for case in cases:
        ident = case if isinstance(case, str) else case["id"]
        if ident in done:
            continue
        if mode == "live" and label == "baseline" and len(rows) == 5:
            if any(not r["success"] or r["fallback"] or not all(r["compliance"].values()) for r in rows) or rows[0]["route"] != "live":
                print("Preflight incomplete")
                break
        if mode == "live" and rows:
            time.sleep(max(6, pace, rows[-1].get("retry_after_seconds") or 0))
        row = scenario(ev, case, mode)
        rows.append(row)
        save(path, rows)
        print(ident, row["success"], row["route"], row["reason"], row["http_status"], flush=True)
        if mode == "live" and (row["http_status"] in (401,403,429) or
                row["reason"] in ("ConnectError","missing_key") or
                len(rows) >= 2 and all(x["fallback"] for x in rows[-2:])):
            print("Stopped after provider failure")
            break
    return rows


@contextmanager
def checkpoint_source():
    """Run the pinned local baseline modules with the same timing instrumentation."""
    from dotenv import load_dotenv
    from mcp import ClientSession

    commit = "2ebb9b0398d2a2f62a3a77fa1dff483f67d7c18e"
    load_dotenv(Path(__file__).with_name(".env"), encoding="utf-8-sig", override=False)
    with tempfile.TemporaryDirectory() as folder:
        for name in ("commerce.py", "agent.py", "planner.py",
                     "twiggy_genie_v1/dishes.json", "twiggy_genie_v1/restaurants.json"):
            target = Path(folder)/name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(subprocess.check_output(["git", "show", f"{commit}:{name}"]))
        sys.path.insert(0, folder)
        try:
            import app
            with patch.object(app, "LocalSession", ClientSession):
                yield
        finally:
            sys.path.remove(folder)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["deterministic","mock","live"])
    parser.add_argument("label", choices=["baseline","optimized"])
    parser.add_argument("--output", type=Path, default=ROOT)
    parser.add_argument("--pace", type=float, default=7)
    parser.add_argument("--limit", type=int, choices=range(1,41), default=40)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    os.environ.update(LLM_ENABLED=str(args.mode != "deterministic").lower(), LLM_MAX_RETRIES="0")
    if args.mode == "mock":
        os.environ["LLM_PROVIDER"] = "gemini"
        os.environ["GEMINI_API_KEY"] = "synthetic-mock-only"
    # Importing commerce initializes SQLite. Set the disposable path before importing app.
    with tempfile.TemporaryDirectory() as folder:
        os.environ["DB"] = str(Path(folder)/"bootstrap.db")
        source = checkpoint_source() if args.label == "baseline" else nullcontext()
        with source, isolated(args.mode != "deterministic"):
            execute(args)


def execute(args):
    import evaluate
    import planner
    import commerce
    commerce.initialize()
    if args.mode == "live" and (not os.getenv("GEMINI_API_KEY") or os.getenv("LLM_PROVIDER", "gemini") != "gemini"):
        raise SystemExit("Live Gemini configuration unavailable")
    mock = patch.object(planner, "generate", side_effect=mocked) if args.mode == "mock" else nullcontext()
    with evaluate.client, mock:
        run(evaluate, args.mode, args.label, args.pace, args.limit, args.output)


if __name__ == "__main__":
    main()
