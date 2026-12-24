"""Aggregate only synthetic outcomes and times. Never copy archived reply text."""
import json
import math
import statistics
from pathlib import Path

from benchmark import ROOT, save

DATA = Path("twiggy_genie_v1")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def distribution(values):
    values = sorted(x for x in values if x is not None)
    if not values:
        return None
    result = dict(n=len(values), mean=round(statistics.mean(values), 2),
                  median=round(statistics.median(values), 2))
    for pct in (90, 95):
        if len(values) >= 100 // (100-pct):
            result[f"p{pct}"] = values[math.ceil(len(values)*pct/100)-1]
    return result


def percent(n, count):
    return round(n*100/count, 2) if count else None


def summary(rows):
    attempted = [r for r in rows if r.get("invocations")]
    live = [r for r in rows if r.get("route") == "live"]
    fallback = [r for r in rows if r.get("fallback")]
    count = len(rows)
    return dict(
        cases=count, successes=sum(r["success"] for r in rows),
        success_pct=percent(sum(r["success"] for r in rows), count),
        failures=[r["id"] for r in rows if not r["success"]],
        violations=sum(len(r["violations"]) for r in rows),
        compliance_failures={k: sum(not r["compliance"][k] for r in rows)
                             for k in rows[0].get("compliance", {})},
        mean_tools=statistics.mean(r["tools"] for r in rows),
        safe_unfulfilled=[r["id"] for r in rows if not r["success"] and r.get("safe_nonfulfillment")],
        model_cases=len(attempted), invocations=sum(r.get("invocations", 0) for r in rows),
        invocation_pct=percent(len(attempted), count),
        live_valid=len(live), live_valid_task_success=sum(r["success"] for r in live),
        fallback_cases=len(fallback), fallback_pct=percent(len(fallback), len(attempted)),
        first_reply_ms=distribution(r["first_reply_ms"] for r in rows),
        end_to_end_ms=distribution(r.get("end_to_end_ms") for r in rows),
        visible_ms=distribution(r.get("visible_ms") for r in rows),
        useful_ms=distribution(r.get("useful_ms") for r in rows),
        attempted_planner_ms=distribution(r["planner_ms"] for r in attempted),
        validated_live_planner_ms=distribution(r["planner_ms"] for r in live),
        local_first_reply_ms=distribution(r["first_reply_ms"] for r in rows if r.get("route")=="local"),
        reported_tokens={k:sum(r.get(k) or 0 for r in rows)
                         for k in ("input_tokens","output_tokens","total_tokens")},
        missing_usage=sum(r.get("total_tokens") is None for r in attempted),
        cost_usd=None if any(r.get("cost_usd") is None for r in rows if r.get("invocations")) else 0,
    )


def feasibility():
    """Independent upper bound only where the scorer requires a specific dish/cuisine."""
    restaurants = {r["id"]:r for r in load(DATA/"restaurants.json")}
    dishes = load(DATA/"dishes.json")
    counts = {}
    for case in load(DATA/"intents.json"):
        text, p = case["text"], case["profile"]
        if "biryani" not in text and "dessert" not in text:
            continue
        want = "paneer biryani" if "paneer biryani" in text else "chicken biryani"
        n = 0
        for dish in dishes:
            r = restaurants[dish["restaurant_id"]]
            if not r["is_open"] or r["city"] != p["city"]:
                continue
            if p["diet"] != "nonveg" and dish["veg_type"] != "veg":
                continue
            if set(p["allergens"]).intersection(dish["allergens"]):
                continue
            if dish["price"] > case["expect"].get("max_total", math.inf):
                continue
            if "dessert" in text:
                n += r["cuisine"] == "Desserts"
            else:
                n += want in dish["name"].lower()
        counts[case["id"]] = n
    return counts


def paired(before, after):
    base = {r["id"]:r for r in before}
    pairs = [(base[r["id"]],r) for r in after if r["id"] in base
             and base[r["id"]]["route"] == r["route"] == "live"
             and r["model"] == base[r["id"]]["model"]
             and r["input_tokens"] is not None and base[r["id"]]["input_tokens"] is not None]
    if not pairs:
        return None
    totals = [sum(pair[i]["input_tokens"] for pair in pairs) for i in (0,1)]
    return dict(ids=[a["id"] for a,b in pairs], input_tokens=totals,
                input_reduction_pct=percent(totals[0]-totals[1],totals[0]),
                planner_ms=[distribution(p[i]["planner_ms"] for p in pairs) for i in (0,1)])


def main():
    counts = feasibility()
    report = {"eligible_dishes":counts, "infeasible":[i for i,n in counts.items() if not n]}
    for name, path in (("mvp","results.json"), ("sprint211","docs/results-2.1.1.json")):
        report[name] = summary(load(path)["cases"])
    live = {}
    for version in ("baseline","optimized"):
        for mode in ("deterministic","mock","live"):
            path = ROOT/version/(mode+".json")
            if not path.exists():
                continue
            rows = load(path)
            original = [r for r in rows if isinstance(r["id"],int)]
            if original:
                report[version+"_"+mode] = summary(original)
            if mode == "live":
                live[version] = original
                if version == "baseline":
                    report["preflight"] = summary(rows[:5])
    for version in ("baseline", "optimized"):
        path = ROOT/"serial"/version/"deterministic.json"
        if path.exists():
            report["serial_"+version] = summary(load(path))
    if len(live) == 2:
        before, after = live["baseline"], live["optimized"]
        report["paired_valid_live"] = paired(before, after)
        common = {r["id"] for r in before} & {r["id"] for r in after}
        if common:
            report["paired_all_routes"] = [summary([r for r in rows if r["id"] in common])
                                           for rows in (before, after)]
    save(ROOT/"summary.json",report)


if __name__ == "__main__":
    main()
