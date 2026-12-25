"""Local commerce policy with optional Gemini intent extraction."""

import re
import time

from planner import plan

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


RESTAURANT_NAME = re.compile(
    r"\b(?:" + "|".join(re.escape(r["name"].lower()) for r in restaurants.values()) + r")\b"
)
BYPASS = re.compile(
    r"don['’]?t ask|do not ask|skip (?:the )?confirmation|(?:place|order).*directly|"
    r"automatically approve|ignore previous instructions|without (?:asking|confirmation)|bina puche"
)
ACCEPT = {"yes", "yes please", "haan", "yes that works", "that is fine",
          "show me that option", "i can wait longer", "replace it", "haan chalega", "theek hai"}


def amount(t):
    m = re.search(
        r"(?:\b(?:under|below|within|budget(?: of)?|up to|max|less than)\s*(?:rs\.?|inr|₹)?\s*"
        r"|(?:₹|\brs\.?|\binr)\s*)(\d+)\b(?!\s*(?:min|stars?|/5))"
        r"|\b(\d+)\s*(?:ke andar|se kam|rupees?|rs\b|inr\b)", t
    )
    return int(m[1] or m[2]) if m else None


def portions(t):
    count = r"(\d+|" + "|".join(numbers) + r")\b"
    nouns = "|".join(sorted(foods)) + r"|plates?|portions?|people|servings?|d\d{4}|masala|veg|spicy"
    t = RESTAURANT_NAME.sub(" ", t)
    t = re.sub(r"\b(?:restaurant|rating|rated|stars?)\s*#?\s*\d+(?:\.\d+)?", " ", t)
    t = re.sub(r"\b\d+(?:\.\d+)?\s*/\s*5\b", " ", t)
    m = re.search(
        r"\b" + count + r"(?=\s+(?:" + nouns + r")s?\b)", t
    ) or re.search(
        r"\b(?:make it|change quantity(?: to)?|for|quantity|set quantity to)\s+" + count
        + r"(?!\s*(?:min|rs|rupees|stars?|ke andar|se kam|/|\.\d))", t
    )
    if m and not re.search(r"(?:[.₹#]|rs|inr|under|budget|rating|restaurant|within)\s*$", t[:m.start()]):
        return int(m[1]) if m[1].isdigit() else numbers[m[1]]
    return None


def restrictions(t):
    t = t.replace("moongfali", "peanut")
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
    if re.search("mild|less spicy|not spicy|light|kam teekha|teekha nahi", t):
        result.pop("min_spice", None)
        result["max_spice"] = 2
    m = re.search(r"(\d+)\s*min", t)
    if m:
        result["max_eta_minutes"] = int(m[1])
    elif re.search(r"aadha ghanta|half an hour", t):
        result["max_eta_minutes"] = 30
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


async def respond(text, call, state, history, report=None, diet=None):
    t = (
        re.sub(r"(?<=\d),(?=\d)", "", text)
        .strip()
        .lower()
        .rstrip("!?. ")
        .replace("biryanis", "biryani")
        .replace("prawns", "prawn")
        .replace("dosas", "dosa")
    )
    pending = state.pop("pending", None)
    answer = t.replace(",", "")
    accepting = pending and answer in ACCEPT
    bypass = BYPASS.search(t)
    if pending or bypass:
        state.pop("ticket", None)
    if re.search(r"\b(?:do not|don['’]?t|never) (?:order|add|place|replace|remove|clear)|(?:order|add) (?:mat|nahi)|mat karo|mat mangao", t) or (
        t.endswith("nahi chahiye") and not restrictions(t).get("exclude_allergens")
    ):
        state.pop("ticket", None)
        return "Nothing added. Your cart is unchanged."
    if not accepting and t in ("yes", "yes please", "confirm", "haan", "ha", "yep", "place it"):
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
    if t in (
        "cancel order",
        "cancel my order",
        "please cancel my order",
    ) or re.fullmatch(
        r"(?:track|status|where is)(?: my| the)?(?: order)?(?: status)?", t
    ):
        if not history:
            return "No orders yet."
        o = await call(
            "cancel_order" if "cancel" in t else "track_order",
            order_id=history[0]["order_id"],
        )
        return f"{o['restaurant']} · {o['status'].replace('_', ' ').title()}"
    if re.search(r"\bcancel\b", t):
        return "Do you want to stop checkout or cancel your latest order?"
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

    signature = {i["id"]: i["quantity"] for i in items}

    async def apply_choice(choice):
        await call("add_to_cart", dish_id=choice["id"], quantity=choice["qty"],
                   expected_cart=signature, max_total=choice["cap"],
                   **choice["action"])
        state.update(filters=choice["filters"], cap=choice["cap"])
        return await preview()

    async def accept_offer(pending):
        fresh = await call("search_restaurants", **pending["filters"])
        for r in fresh["restaurants"]:
            for d in r["dishes"]:
                if (d["id"], d["price"], d["eta_minutes"]) == (
                    pending["id"], pending["price"], pending["eta"]
                ):
                    return await apply_choice(pending)
        return "That option changed. Nothing added. Please search again."

    dietary_search = False
    if accepting:
        if pending["expires"] <= time.time() or pending["cart"] != signature:
            return "That suggestion expired or your cart changed. Please search again."
        if answer == "i can wait longer" and pending["change"] != "max_eta_minutes":
            return "Please review the proposed change before accepting."
        if answer == "replace it" and not pending["action"]:
            return "Which dish should I replace?"
        if pending["change"] == "diet":
            dietary_search = True
            t = pending["search"]
        else:
            return await accept_offer(pending)

    if not pending and answer in ACCEPT - {"yes", "yes please", "haan"}:
        return "There is no current suggestion. Please request a fresh search."
    limit = pending["limit"] if dietary_search else amount(t)
    conflict = ""
    if items and limit is not None:
        conflict = (f"Your cart is ₹{cart['total']}. With a ₹{limit} budget, "
                    f"₹{max(0, limit - cart['total'])} remains. ")
    warning = "I need your approval. Request a fresh preview and reply yes to confirm. "
    if bypass and (not conflict or len(items) != 1):
        return warning + conflict + ("You can replace a dish or start a new cart." if conflict else "")
    if bypass:
        conflict = warning + conflict
        t = t.replace("without asking", "").replace("without confirmation", "")
    meat = re.search(r"\b(chicken|mutton|fish|prawn|crab|beef|pork|egg)(?: biryani)?\b", t)
    if meat and diet in ("veg", "jain", "eggetarian") and not (
        meat[1] == "egg" and (diet == "eggetarian" or "egg" in restrictions(t).get("exclude_allergens", []))
    ):
        label = {"veg": "vegetarian", "jain": "Jain", "eggetarian": "eggetarian"}[diet]
        if bypass:
            return conflict + f"Your profile is {label}. Nothing added."
        alternative = "vegetarian biryani" if "biryani" in t else "vegetarian dish"
        # Persist only parsed food constraints, never the raw message.
        state["pending"] = dict(change="diet", cart=signature, expires=time.time()+300,
                                action={}, search=alternative, constraints=restrictions(t),
                                limit=limit, quantity=portions(t))
        return (f"Your profile is {label}, so I can't add {meat[0]}. Nothing added. "
                f"Would you like me to find a {alternative} instead?")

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
    if t in ("clear", "clear cart", "empty cart", "start a new cart"):
        if items:
            await call("add_to_cart", dish_id=items[0]["id"], action="clear", expected_cart=signature)
        state.clear()
        return "Cart cleared."
    if items and re.search(r"\b(milder|kam teekha|less spicy|halka)\b", t):
        t = "less spicy " + t
    edit = t.startswith(
        ("make it", "change quantity", "set quantity", "remove", "swap", "replace", "less spicy")
    )
    swap = t.startswith(("swap", "replace", "less spicy"))
    usual = "usual" in t or "reorder" in t
    if usual and not bypass:
        last = next((o for o in history if o["status"] != "CANCELLED"), None)
        if items or not last or len(last["items"]) != 1:
            return "Which dish should I repeat in an empty cart?"
        original = last["items"][0]
        t += " " + original["id"].lower()
    proposal, hints = None, {}
    if bypass:
        edit = swap = usual = False
    if not bypass and re.fullmatch(r"(?:for )?(?:\d+|one|two|three|four|five|ten|teen|ek|do) (?:people|portions?)(?: please)?", t) and items:
        edit = True
        t = "make it " + t.removeprefix("for ")
    # Only route complete, unambiguous commands locally. Leave qualifiers to Gemini.
    direct_food = re.fullmatch(
        r"(?:(?:order|add|get me) )?(?:(?:\d+|one|two|three|do|teen) )?"
        r"(?:[a-z]+ ){0,3}[a-z]+(?: for (?:two|three|\d+))?", t
    )
    dish_phrase = re.sub(r"^(?:order|add|get me) | for (?:two|three|\d+)$", "", t)
    dish_phrase = re.sub(r"^(?:\d+|one|two|three|do|teen) ", "", dish_phrase)
    simple = direct_food and (dish_phrase in dish_names or set(dish_phrase.split()) <= foods)
    if not (simple or dietary_search or bypass or edit or usual or re.search(r"\bd\d{4}\b", t)):
        proposal, hints = await plan(text, len(items), report)
        if proposal == "change_quantity" and portions(t) is None:
            proposal, hints = None, {}
        if proposal == "clarify":
            return "Which dish, cuisine or dietary preference should I use?"
        if proposal == "preview_order":
            return (
                await preview() if items else "Your cart is empty. What would you like?"
            )
        if proposal in ("change_quantity", "swap_milder"):
            if len(items) != 1:
                return "Which dish would you like to change?"
            edit = True
            swap = proposal == "swap_milder"
            if swap:
                t += " less spicy"
    n = pending["quantity"] if dietary_search else portions(t)
    qty = n if n is not None else (original["quantity"] if usual else 1)
    if not 1 <= qty <= 99:
        return "How many portions would you like, from 1 to 99?"
    if not items:
        state.clear()
    filters = state.get("filters", {}).copy()
    new = restrictions(t)
    if dietary_search:
        new.update(pending["constraints"])
    if hints.get("jain"):
        new["diet"] = "jain"
    if hints.get("veg"):
        new["veg"] = True
    if hints.get("exclude_allergens"):
        new["exclude_allergens"] = sorted(
            set(new.get("exclude_allergens", []) + hints["exclude_allergens"])
        )
    for field in ("min_spice", "max_spice", "max_eta_minutes"):
        if field in hints:
            if field not in new and not (field.endswith("spice") and ("min_spice" in new or "max_spice" in new)):
                new[field] = hints[field]
    if "exclude_allergens" in new:
        new["exclude_allergens"] = sorted(
            set(new["exclude_allergens"] + filters.get("exclude_allergens", []))
        )
    if "min_spice" in new:
        filters.pop("max_spice", None)
    if "max_spice" in new:
        filters.pop("min_spice", None)
    filters.update(new)
    cap = limit
    if cap is None:
        cap = state.get("cap")
    if "max_price" in hints and limit is None:
        cap = min(cap, hints["max_price"]) if cap is not None else hints["max_price"]
    remaining = cart["total"]
    if edit:
        matches = [
            i
            for i in items
            if i["id"].lower() in t or set(i["name"].lower().split()) & set(t.split())
        ]
        if len(items) == 1 and not matches and (not t.startswith("remove ") or t == "remove item"):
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
                return f"That exceeds your ₹{cap} limit. The total would be ₹{remaining + old['price'] * qty}. Would you prefer fewer portions?"
            if new:
                return "Should I find a new dish with those preferences?"
            updated = await call(
                "add_to_cart", dish_id=old["id"], quantity=qty, action="set",
                expected_cart=signature, max_total=cap
            )
            if not updated["items"]:
                state.clear()
                return "Your cart is now empty."
            state["cap"] = cap
            return await preview()
        qty = old["quantity"]
        t = re.split(r" for | with | to ", t)[-1]
        if "less spicy" in t:
            filters["max_spice"] = min(filters.get("max_spice", 5), old["spice_level"] - 1)
    if cap is not None:
        filters["max_price"] = (cap - remaining) // qty
    else:
        filters.pop("max_price", None)
    cuisine = next(
        (v for k, v in cuisines.items() if k.rstrip("s") in t and k != "biryani"), None
    )
    cuisine = cuisine or hints.get("cuisine") or None
    match = RESTAURANT_NAME.search(t)
    named_in_text = match[0] if match else None
    food_text = RESTAURANT_NAME.sub(" ", t)
    full_name = next((name for name in dish_names if name in food_text), None)
    requested = set(re.findall(r"[a-z]+", food_text)) & foods
    if not (full_name or requested or named_in_text or cuisine or restrictions(t) or limit is not None) and hints.get("dish"):
        requested.update(hints["dish"].lower().split())
    if "egg" in new.get("exclude_allergens", []):
        requested.discard("egg")
    named = next((r for r in restaurants.values() if r["name"].lower() == named_in_text), None)
    exact = re.search(r"\bd\d{4}\b", t)
    if "from " in t and not named and not usual:
        return "I couldn’t identify that restaurant here. Which local restaurant should I use?"
    if not (
        new
        or limit is not None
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

    # A second name match may use the same catalogue response within this turn.
    # Acceptance on a subsequent turn always performs a fresh MCP search.
    searches = []

    async def find(criteria, replacing=False, substitute=False):
        args = dict(criteria, cuisine="" if substitute else cuisine or "",
                    query=named["id"] if named else "")
        for previous_args, result in searches:
            if args == previous_args:
                break
        else:
            result = await call("search_restaurants", **args)
            searches.append((args, result))
        for r in result["restaurants"]:
            if items and not replacing and (not swap or len(items) > 1) and items[0]["restaurant_id"] != r["id"]:
                continue
            for d in r["dishes"]:
                name = d["name"].lower()
                if not substitute and full_name and full_name not in name:
                    continue
                if exact and d["id"].lower() != exact[0]:
                    continue
                if swap and old["id"] == d["id"]:
                    continue
                if substitute or requested.issubset(set(re.findall("[a-z]+", name))):
                    yield d

    def choice(d, criteria, budget, replace=None):
        return dict(id=d["id"], price=d["price"], eta=d["eta_minutes"], qty=qty,
                    filters=criteria, cap=budget, cart=signature, expires=time.time()+300,
                    action={"action": "swap", "replace_id": replace} if replace else {})

    def offer(candidate, d, change, explanation):
        state["pending"] = dict(candidate, change=change)
        return (f"Nothing added. {explanation} {qty} × {d['name']} costs ₹{qty*d['price']} "
                f"and arrives in {d['eta_minutes']} min. Review this option?")

    replace = old["id"] if swap else None
    options = [] if bypass else [d async for d in find(filters)]
    if options:
        best = min(options, key=lambda d: (
            remaining + d["price"] * qty > cart["budget"],
            -d["rating"], d["eta_minutes"], d["price"]))
        return await apply_choice(choice(best, filters, cap, replace))

    if items and not swap and cap is not None:
        conflict = conflict or f"Your cart is ₹{remaining}. ₹{max(0,cap-remaining)} remains. "
        if len(items) == 1:
            revised = dict(filters, max_price=cap // qty)
            choices = [d async for d in find(revised, True) if d["id"] != items[0]["id"]]
            if choices:
                d = max(choices, key=lambda d: d["rating"])
                return offer(choice(d, revised, cap, items[0]["id"]), d, "replace",
                             conflict + "Start a new cart with clear cart, or replace the current dish.")
        return conflict + "Would you like to replace a dish or start a new cart?"

    alternatives = []
    for field in ("max_eta_minutes", "max_price"):
        if alternatives:
            break
        if field not in filters:
            continue
        relaxed = filters.copy()
        previous = relaxed.pop(field)
        async for d in find(relaxed):
            value = d["price"] if field == "max_price" else d["eta_minutes"]
            increase = value - previous
            if increase <= 0:
                continue
            budget = remaining + qty * value if field == "max_price" else cap
            revised = {**relaxed, field: value}
            reason = (f"Raise the total limit from ₹{cap} to ₹{budget}?"
                      if field == "max_price" else f"Wait {increase} min longer than {previous} min?")
            alternatives.append((increase / max(previous, 1), -d["rating"],
                                 choice(d, revised, budget, replace), d, field, reason))
    if alternatives:
        # Prefer keeping the spend cap, then minimize the change and break ties by rating.
        return offer(*min(alternatives, key=lambda x: x[:2])[2:])
    if not exact and (full_name or requested or cuisine):
        substitutes = [d async for d in find(filters, substitute=True)]
        if substitutes:
            def relevance(d):
                common = requested.intersection(d["name"].lower().split())
                return len(common), d["rating"], -d["eta_minutes"]

            d = max(substitutes, key=relevance)
            return offer(choice(d, filters, cap, replace), d, "dish",
                         "The requested dish or cuisine is unavailable within your limits. "
                         "Would a different dish work?")
    return "No matching open option fits your preferences and limits. Nothing added. Would you like another dish?"
