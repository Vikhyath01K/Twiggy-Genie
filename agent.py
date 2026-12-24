"""Deterministic intent parser and conversation policy. No model key needed."""

import re

from commerce import allergens, restaurants, dishes, safe, normalize

numbers = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "ten": 10,
    "do": 2,
    "teen": 3,
    "ek": 1,
}
foods = set(
    "paneer biryani chicken dosa prawn egg curry noodles rice salad mutton chaat thali paratha idli fish crab brownie dal vada khichdi chole manchurian dabeli chikki rasmalai upma jamun kulfi pizza burger pasta sushi sandwich momo tacos cake".split()
)
dish_names = sorted(
    {d["name"].lower().split(" (")[0] for d in dishes.values()}, key=len, reverse=True
)
cuisines = {r["cuisine"].lower(): r["cuisine"] for r in restaurants.values()}


def amount(t):
    m = re.search(
        r"\b(?:under|below|within|budget(?: of)?|up to|max|less than)\s*(?:rs\.?|₹)?\s*(\d+)",
        t,
    )
    return int(m[1]) if m else None


def restrictions(t):
    result = {}
    if "jain" in t:
        result["diet"] = "jain"
    elif re.search(
        r"\b(?:pure veg|veg|vegetarian)\b",
        t.replace("non-veg", "nonveg").replace("non veg", "nonveg"),
    ):
        result["veg"] = True
    if re.search(r"\b(spicy|teekha|tikha|teekhi)\b", t):
        result["min_spice"] = 4
    if re.search("mild|less spicy|not spicy|light|kam teekha", t):
        result.pop("min_spice", None)
        result["max_spice"] = 2
    m = re.search(r"(\d+)\s*min", t)
    if m:
        result["max_eta_minutes"] = int(m[1])
    avoid = []
    for a in allergens | {"nut", "milk", "groundnut", "soya", "wheat"}:
        word = a.replace("_", "[ _-]?") + "s?"
        if re.search(
            r"\b(no|avoid|without|allergic to|exclude|allergy to)\b.{0,30}?\b"
            + word
            + r"\b|\b"
            + word
            + r"[- ]?(free|allergy|nahi)",
            t,
        ):
            avoid.append(a)
    if avoid:
        result["exclude_allergens"] = avoid
    return result


async def respond(text, call, state, history):
    t = (
        re.sub(r"(?<=\d),(?=\d)", "", text)
        .strip()
        .lower()
        .rstrip("!?. ")
        .replace("biryanis", "biryani")
        .replace("prawns", "prawn")
        .replace("dosas", "dosa")
    )
    if t in ("yes", "yes please", "confirm", "haan", "ha", "yep", "place it"):
        ticket = state.pop("ticket", None)
        if not ticket:
            return "Please ask for a preview first. What would you like to order?"
        result = await call("place_order", confirmation_id=ticket)
        if result.get("requires_reconfirmation"):
            state["ticket"] = result["confirmation_id"]
            return result["message"] + " Reply yes to approve."
        state.clear()
        return f"Placed order {result['order_id']} for ₹{result['total']}. I’ll keep you updated."
    state.pop("ticket", None)
    if t in ("no", "nope", "nahi", "stop", "cancel"):
        return "Checkout stopped. Your cart is unchanged."
    if re.search(r"\b(track|status|where is|cancel order|cancel my order)", t):
        if not history:
            return "No orders yet."
        o = await call(
            "cancel_order" if "cancel" in t else "track_order",
            order_id=history[0]["order_id"],
        )
        return f"{o['restaurant']} · {o['status'].replace('_', ' ').title()}"
    cart = await call("view_cart")
    items = cart["items"]

    async def preview():
        p = await call("preview_order")
        if state.get("cap") is not None and p["total"] > state["cap"]:
            return "That exceeds your limit. Would you like a smaller order?"
        state["ticket"] = p["confirmation_id"]
        lines = ", ".join(
            f"{i['quantity']} × {i['name']} (₹{i['price']} each, spice {i['spice_level']}/5)"
            for i in p["items"]
        )
        return f"{lines} from {p['restaurant']} · ₹{p['total']} · {p['eta_minutes']} min to {p['address']}. {p['message']} Reply yes to confirm."

    # Match the entire request so a preview can never imply consent.
    if re.fullmatch(
        r"(?:(?:can|could|would) you |can i )?(?:please )?"
        r"(?:preview|review|show(?: me)?|view) (?:(?:my|the|current) )?"
        r"(?:order|cart)(?:,? please)?",
        " ".join(t.split()),
    ) or t in (
        "preview",
        "checkout",
        "cart",
        "view cart",
        "show cart",
        "place order",
        "place my order",
    ):
        return await preview() if items else "Your cart is empty. What would you like?"
    if t in ("clear", "clear cart", "empty cart"):
        for i in items:
            await call("add_to_cart", dish_id=i["id"], action="set", quantity=0)
        state.clear()
        return "Cart cleared."
    edit = t.startswith(
        ("make it", "change quantity", "remove", "swap", "replace", "less spicy")
    )
    swap = t.startswith(("swap", "replace", "less spicy"))
    usual = "usual" in t or "reorder" in t
    if usual:
        last = next((o for o in history if o["status"] != "CANCELLED"), None)
        if items or not last or len(last["items"]) != 1:
            return "Which dish should I repeat in an empty cart?"
        original = last["items"][0]
        t += " " + original["id"].lower()
    n = re.search(
        r"\b(\d+|" + "|".join(numbers) + r")\b(?!\s*(?:min|rupees|rs))",
        re.split(r"under|within|below|budget|up to|max|less than|from ", t)[0],
    )
    qty = (
        numbers.get(n[1], int(n[1]) if n[1].isdigit() else 1)
        if n
        else (original["quantity"] if usual else 1)
    )
    if not 1 <= qty <= 99:
        return "How many portions would you like, from 1 to 99?"
    if not items:
        state.clear()
    filters = state.get("filters", {}).copy()
    new = restrictions(t)
    if "exclude_allergens" in new:
        new["exclude_allergens"] = sorted(
            set(new["exclude_allergens"] + filters.get("exclude_allergens", []))
        )
    if "max_spice" in new:
        filters.pop("min_spice", None)
    filters.update(new)
    cap = amount(t)
    if cap is None:
        cap = state.get("cap")
    remaining = cart["total"]
    if edit:
        matches = [
            i
            for i in items
            if i["id"].lower() in t or set(i["name"].lower().split()) & set(t.split())
        ]
        if len(items) == 1 and not matches and not t.startswith("remove "):
            matches = items
        if len(matches) != 1:
            return "Which dish would you like to change?"
        old = matches[0]
        remaining -= old["price"] * old["quantity"]
        if not swap:
            if t.startswith("remove"):
                qty = 0
            elif not n:
                return "How many portions would you like?"
            if cap is not None and remaining + old["price"] * qty > cap:
                return "That exceeds your limit. Would you prefer fewer portions?"
            if new:
                return "Should I find a new dish with those preferences?"
            updated = await call(
                "add_to_cart", dish_id=old["id"], quantity=qty, action="set"
            )
            if not updated["items"]:
                state.clear()
                return "Your cart is now empty."
            return await preview()
        qty = old["quantity"]
        t = re.split(r" for | with | to ", t)[-1]
        if "less spicy" in t:
            filters["max_spice"] = old["spice_level"] - 1
    if cap is not None:
        filters["max_price"] = (cap - remaining) // qty
    else:
        filters.pop("max_price", None)
    cuisine = next(
        (v for k, v in cuisines.items() if k.rstrip("s") in t and k != "biryani"), None
    )
    if named_in_text := next(
        (
            r["name"].lower()
            for r in restaurants.values()
            if re.search(r"\b" + re.escape(r["name"].lower()) + r"\b", t)
        ),
        None,
    ):
        food_text = t.replace(named_in_text, "")
    else:
        food_text = t
    full_name = next((name for name in dish_names if name in food_text), None)
    requested = set(re.findall(r"[a-z]+", food_text)) & foods
    if "no egg" in t or "egg free" in t:
        requested.discard("egg")
    named = next(
        (
            r
            for r in restaurants.values()
            if re.search(r"\b" + re.escape(r["name"].lower()) + r"\b", t)
        ),
        None,
    )
    exact = re.search(r"\bd\d{4}\b", t)
    if "from " in t and not named and not usual:
        return "I couldn’t identify that restaurant here. Which local restaurant should I use?"
    if not (
        new
        or amount(t) is not None
        or cuisine
        or requested
        or full_name
        or named
        or exact
        or swap
        or re.search(r"breakfast|lunch|dinner|snack|recommend", t)
    ):
        return "What sounds good today — a cuisine, a dish or a budget?"
    if (
        "vegan" in t
        or re.search(r"\b(allergic|allergy|without|avoid|exclude|no)\b", t)
        and not new.get("exclude_allergens")
    ):
        return "I can’t verify that restriction. Which supported allergens should I exclude?"
    for item in items:
        if swap and item["id"] == old["id"]:
            continue
        if not safe(
            item,
            filters.get("diet", "veg" if filters.get("veg") else "nonveg"),
            normalize(filters.get("exclude_allergens", [])),
        ):
            return "An existing dish conflicts with these preferences. Should we clear the cart?"
    result = await call(
        "search_restaurants",
        **filters,
        cuisine=cuisine or "",
        query=named["id"] if named else "",
    )
    options = []
    for r in result["restaurants"]:
        if (
            items
            and (not swap or len(items) > 1)
            and items[0]["restaurant_id"] != r["id"]
        ):
            continue
        for d in r["dishes"]:
            if full_name and full_name not in d["name"].lower():
                continue
            if exact and d["id"].lower() != exact[0]:
                continue
            if swap and old["id"] == d["id"]:
                continue
            if not requested.issubset(set(re.findall("[a-z]+", d["name"].lower()))):
                continue
            options.append(d)
    if not options and qty > 1:
        candidates = [
            dish
            for r in result["restaurants"]
            for dish in r["dishes"]
            if not items and set(dish["name"].lower().split()) & requested
        ]
        if candidates:
            alt = min(candidates, key=lambda dish: dish["price"])
            total = qty * alt["price"]
            extra = " I’ll ask again above ₹2,000." if total > 2000 else ""
            return f"No exact match. Nothing added.{extra} Would you prefer {qty} × {alt['name']} for ₹{total} instead? Send {qty} {alt['id']} to review."
        return "No matching dish is available for that group order. Would you like another dish?"
    if not options:
        return "No matching open option fits your preferences and limits. Nothing added. Would you like another dish?"
    best = min(
        options,
        key=lambda d: (
            remaining + d["price"] * qty > cart["budget"],
            -d["rating"],
            d["eta_minutes"],
            d["price"],
        ),
    )
    await call(
        "add_to_cart",
        dish_id=best["id"],
        quantity=qty,
        **({"action": "swap", "replace_id": old["id"]} if swap else {}),
    )
    state.update(filters=filters, cap=cap)
    return await preview()
