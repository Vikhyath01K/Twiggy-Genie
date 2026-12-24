import hashlib
import json
import math
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).parent


def seed(name):
    return {
        x["id"]: x
        for x in json.loads((ROOT / "twiggy_genie_v1" / f"{name}.json").read_text())
    }


restaurants = seed("restaurants")
for r in restaurants.values():
    del r["description"]
dishes = seed("dishes")
by_restaurant = {key: [] for key in restaurants}
for dish in dishes.values():
    by_restaurant[dish["restaurant_id"]].append(dish)
centers = {
    "Bengaluru": (12.9716, 77.5946),
    "Delhi": (28.6139, 77.209),
    "Mumbai": (19.076, 72.8777),
    "Chennai": (13.0827, 80.2707),
    "Hyderabad": (17.385, 78.4867),
    "Pune": (18.5204, 73.8567),
}
diet_types = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"egg", "veg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
allergens = {"peanut", "tree_nut", "egg", "dairy", "shellfish", "gluten", "soy"}


def normalize(values):
    out = set()
    for x in values:
        x = x.strip().lower().replace(" ", "_").replace("-", "_").removesuffix("s")
        if x == "nut":
            out.update(["peanut", "tree_nut"])
        else:
            out.add(
                {
                    "milk": "dairy",
                    "groundnut": "peanut",
                    "soya": "soy",
                    "treenut": "tree_nut",
                    "wheat": "gluten",
                    "prawn": "shellfish",
                }.get(x, x)
            )
    if out - allergens:
        raise ValueError(
            "Unsupported allergen. Choose from " + ", ".join(sorted(allergens))
        )
    return sorted(out)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str
    diet: Diet
    allergens: list[str] = []
    address: str = Field("City centre", min_length=1, max_length=240)
    budget: int = Field(500, gt=0, le=100000)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def check(self):
        self.city = self.city.strip().title().replace("Bangalore", "Bengaluru")
        if self.city not in centers:
            raise ValueError("Unsupported city")
        self.allergens = normalize(self.allergens)
        if self.lat is None and self.lng is None:
            self.lat, self.lng = centers[self.city]
        if self.lat is None or self.lng is None:
            raise ValueError("Provide both coordinates")
        return self


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class Restaurant(BaseModel):
    id: str
    name: str
    cuisine: str
    city: str
    rating: float
    is_open: bool
    open_hours: str
    distance_km: float
    travel_minutes: int
    eta_minutes: int | None
    dishes: list[Dish]


class Search(BaseModel):
    restaurants: list[Restaurant]


class Line(Dish):
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    budget: int
    eta_minutes: int
    restaurant: str
    address: str
    over_budget: bool
    high_value: bool


class Preview(Cart):
    confirmation_id: str
    expires_at: int
    message: str


class Order(Cart):
    order_id: str
    status: str
    created: float


class Reconfirm(BaseModel):
    requires_reconfirmation: bool = True
    confirmation_id: str
    message: str
    total: int


uid = ContextVar("uid")


@contextmanager
def transaction():
    db = sqlite3.connect(os.getenv("DB", "twiggy.db"), timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("begin immediate")
            yield db
    finally:
        db.close()


def initialize():
    with transaction() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,profile TEXT NOT NULL,cart TEXT DEFAULT '{}',ticket TEXT,expiry INTEGER,stage INTEGER DEFAULT 0,chat TEXT DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,user INTEGER REFERENCES users(id),expires REAL);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user INTEGER REFERENCES users(id),snapshot TEXT,created REAL,cancelled INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS mine ON orders(user,created);
        """)


initialize()


def user(db):
    return db.execute("select * from users where id=?", (uid.get(),)).fetchone()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def identify(token):
    with transaction() as db:
        row = db.execute(
            "select user from sessions where digest=? and expires>?",
            (digest(token), time.time()),
        ).fetchone()
        return row[0] if row else None


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def safe(d, diet, avoid):
    return (
        d["veg_type"] in diet_types[diet]
        and (diet != "jain" or d["jain_friendly"])
        and not set(avoid).intersection(d["allergens"])
    )


def travel(p, r):
    lat, lng, a, b = map(math.radians, (p.lat, p.lng, r["lat"], r["lng"]))
    h = (
        math.sin((a - lat) / 2) ** 2
        + math.cos(lat) * math.cos(a) * math.sin((b - lng) / 2) ** 2
    )
    km = 12742 * math.asin(min(1, math.sqrt(h)))
    return round(km, 2), math.ceil(km * 2.5)


def profile():
    with transaction() as db:
        return Profile.model_validate_json(user(db)["profile"])


def menu(p, r):
    km, t = travel(p, r)
    ds = [
        Dish(**d, eta_minutes=d["prep_minutes"] + t)
        for d in by_restaurant[r["id"]]
        if safe(d, p.diet, p.allergens)
    ]
    return Restaurant(
        **r,
        distance_km=km,
        travel_minutes=t,
        eta_minutes=min((d.eta_minutes for d in ds), default=None),
        dishes=ds,
    )


def search_restaurants(
    query: str = "",
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta_minutes: int | None = None,
    diet: Diet | None = None,
    exclude_allergens: list[str] = [],
    min_spice: int = 1,
    max_spice: int = 5,
    city: str | None = None,
) -> Search:
    """Open restaurants in your delivery city. Matching dishes include INR prices and ETA. Extra restrictions only narrow your profile. min_rating applies to restaurants."""
    p = profile()
    avoid = normalize(exclude_allergens)
    result = []
    for r in restaurants.values():
        if (
            not r["is_open"]
            or r["city"] != p.city
            or (city and city.lower() != p.city.lower())
            or cuisine.lower() not in r["cuisine"].lower()
        ):
            continue
        if r["rating"] < min_rating:
            continue
        km, minutes = travel(p, r)
        matches = []
        for d in by_restaurant[r["id"]]:
            eta = d["prep_minutes"] + minutes
            if (
                (max_price is None or d["price"] <= max_price)
                and (max_eta_minutes is None or eta <= max_eta_minutes)
                and min_spice <= d["spice_level"] <= max_spice
                and (not veg or d["veg_type"] == "veg")
                and safe(d, p.diet, p.allergens)
                and safe(d, diet or p.diet, avoid)
                and query.lower() in f"{r['name']} {r['id']} {r['cuisine']} {d['name']}".lower()
            ):
                matches.append(Dish(**d, eta_minutes=eta))
        if matches:
            result.append(Restaurant(**r, distance_km=km, travel_minutes=minutes,
                                     eta_minutes=min(d.eta_minutes for d in matches), dishes=matches))
    return Search(restaurants=sorted(result, key=lambda x: -x.rating))


def get_menu(restaurant_id: str) -> Restaurant:
    """Profile-compatible menu. Check is_open before ordering."""
    p = profile()
    r = restaurants.get(restaurant_id)
    require(r and r["city"] == p.city, "Restaurant outside service area or unknown")
    return menu(p, r)


def snapshot(row, items=None):
    p = Profile.model_validate_json(row["profile"])
    items = json.loads(row["cart"]) if items is None else items
    lines = []
    rid = None
    for key, n in items.items():
        d = dishes.get(key)
        require(d and 0 < n <= 99, "Invalid dish or quantity")
        r = restaurants[d["restaurant_id"]]
        require(r["is_open"] and r["city"] == p.city, "Closed or outside service area")
        require(not rid or rid == r["id"], "Choose one restaurant per cart")
        require(safe(d, p.diet, p.allergens), "Blocked by diet or allergen profile")
        rid = r["id"]
        lines.append(
            Line(**d, quantity=n, eta_minutes=d["prep_minutes"] + travel(p, r)[1])
        )
    total = sum(d.price * d.quantity for d in lines)
    return Cart(
        items=lines,
        total=total,
        budget=p.budget,
        eta_minutes=max((d.eta_minutes for d in lines), default=0),
        restaurant=restaurants[rid]["name"] if rid else "",
        address=f"{p.address}, {p.city}",
        over_budget=total > p.budget,
        high_value=total > 2000,
    )


def view_cart() -> Cart:
    """Read your current cart and default budget."""
    with transaction() as db:
        return snapshot(user(db))


def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    action: Literal["add", "set", "swap", "clear"] = "add",
    replace_id: str | None = None,
    expected_cart: dict[str, int] | None = None,
    max_total: int | None = None,
) -> Cart:
    """Add units, set quantity (zero removes), swap replace_id or clear with expected_cart. Optional max_total bounds the atomic write."""
    with transaction() as db:
        row = user(db)
        items = json.loads(row["cart"])
        require(expected_cart is None or items == expected_cart, "Cart changed. Please review it.")
        require(dish_id in dishes and 0 <= quantity <= 99, "Invalid item or quantity")
        if action == "swap":
            require(replace_id in items and quantity, "Missing item to swap")
            del items[replace_id]
        if action == "clear":
            require(expected_cart is not None, "Review cart before clearing")
            items.clear()
        elif action == "set" and not quantity:
            items.pop(dish_id, None)
        else:
            require(quantity > 0, "Use set to remove")
            items[dish_id] = quantity + (
                0 if action == "set" else items.get(dish_id, 0)
            )
        cart = snapshot(row, items)
        require(max_total is None or cart.total <= max_total, "Total exceeds limit")
        db.execute(
            "update users set cart=?,ticket=NULL,chat=? where id=?",
            (json.dumps(items), "{}", uid.get()),
        )
        return cart


def issue(db, stage):
    token = secrets.token_urlsafe(32)
    expiry = int(time.time()) + 300
    db.execute(
        "update users set ticket=?,expiry=?,stage=? where id=?",
        (digest(token), expiry, stage, uid.get()),
    )
    return token, expiry


def preview_order() -> Preview:
    """Show the full preview and wait for an explicit yes. IDs expire in five minutes."""
    with transaction() as db:
        cart = snapshot(user(db))
        require(cart.items, "Cart is empty")
        token, expiry = issue(db, 0)
        msg = (
            ("Above your default budget. " if cart.over_budget else "")
            + ("Above ₹2,000. " if cart.high_value else "")
            + "Place this order?"
        )
        return Preview(
            **cart.model_dump(), confirmation_id=token, expires_at=expiry, message=msg
        )


def place_order(confirmation_id: str) -> Order | Reconfirm:
    """Only after explicit user consent. If requires_reconfirmation, ask again and use the NEW id only after another yes."""
    with transaction() as db:
        row = user(db)
        require(
            row["ticket"]
            and secrets.compare_digest(row["ticket"], digest(confirmation_id))
            and row["expiry"] > time.time(),
            "Invalid, used or expired preview",
        )
        cart = snapshot(row)
        require(cart.items, "Empty cart")
        if (cart.high_value or cart.over_budget) and not row["stage"]:
            token, _ = issue(db, 1)
            return Reconfirm(
                confirmation_id=token,
                total=cart.total,
                message=f"Extra approval required for ₹{cart.total}. Confirm again?",
            )
        oid = secrets.token_hex(10)
        now = time.time()
        db.execute(
            "insert into orders values(?,?,?,?,0)",
            (oid, uid.get(), cart.model_dump_json(), now),
        )
        db.execute(
            "update users set cart='{}',ticket=NULL,chat='{}' where id=?", (uid.get(),)
        )
        return Order(**cart.model_dump(), order_id=oid, status="PLACED", created=now)


states = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def lookup(db, oid):
    row = db.execute(
        "select * from orders where user=? and id=?", (uid.get(), oid)
    ).fetchone()
    require(row, "Order not found")
    status = (
        "CANCELLED"
        if row["cancelled"]
        else states[max(0, min(4, int((time.time() - row["created"]) / 15)))]
    )
    return Order(
        **json.loads(row["snapshot"]),
        order_id=oid,
        status=status,
        created=row["created"],
    )


def track_order(order_id: str) -> Order:
    """Check one of your orders."""
    with transaction() as db:
        return lookup(db, order_id)


def cancel_order(order_id: str) -> Order:
    """Cancel your order before preparation starts."""
    with transaction() as db:
        require(
            lookup(db, order_id).status in states[:2], "Too late or already cancelled"
        )
        db.execute(
            "update orders set cancelled=1 where id=? and user=?", (order_id, uid.get())
        )
        return lookup(db, order_id)


tools = [
    search_restaurants,
    get_menu,
    add_to_cart,
    view_cart,
    preview_order,
    place_order,
    track_order,
    cancel_order,
]
