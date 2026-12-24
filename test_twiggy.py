import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import commerce as c
from app import app


class Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.previous = os.environ.get("DB")
        os.environ["DB"] = cls.temp.name + "/test.db"

        c.initialize()
        cls.h = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)
        if cls.previous is not None:
            os.environ["DB"] = cls.previous
        else:
            os.environ.pop("DB")
        cls.temp.cleanup()

    def setUp(self):
        self.profile = dict(
            city="Bengaluru", diet="veg", allergens=["peanuts"], budget=500
        )
        self.auth(self.post("eval/token", **self.profile))

    def auth(self, result):
        self.h.headers["Authorization"] = "Bearer " + result["token"]

    def post(self, route, code=200, **args):
        res = self.h.post("/api/" + route, json=args)
        self.assertEqual(res.status_code, code, res.text[:250])
        return res.json()

    def chat(self, text):
        res = self.h.post("/api/chat", json=dict(text=text))
        return "".join(json.loads(x).get("delta", "") for x in res.text.splitlines())

    def test_login(self):
        creds = dict(email="a@example.org", password="synthetic-passphrase")
        self.auth(self.post("signup", profile=self.profile, **creds))
        self.post("add_to_cart", dish_id="D0001")
        self.post("logout")
        self.post("view_cart", 401)
        self.post("login", 401, email=creds["email"], password="wrong-password")
        self.auth(self.post("login", **creds))
        self.assertEqual(self.post("view_cart")["total"], 343)

    def test_diets(self):
        for diet, allowed in c.diet_types.items():
            self.auth(self.post("eval/token", city="Bengaluru", diet=diet))
            ds = self.post("get_menu", restaurant_id="R001")["dishes"]
            self.assertTrue(
                all(
                    d["veg_type"] in allowed and (diet != "jain" or d["jain_friendly"])
                    for d in ds
                )
            )
            for d in c.dishes.values():
                if d["restaurant_id"] == "R001" and d["veg_type"] not in allowed:
                    self.post("add_to_cart", 400, dish_id=d["id"])

    def test_allergens_and_closed(self):
        for allergen in c.allergens:
            d = next(
                d
                for d in c.dishes.values()
                if allergen in d["allergens"]
                and c.restaurants[d["restaurant_id"]]["is_open"]
            )
            self.auth(
                self.post(
                    "eval/token",
                    city=c.restaurants[d["restaurant_id"]]["city"],
                    diet="nonveg",
                    allergens=[allergen],
                )
            )
            self.post("add_to_cart", 400, dish_id=d["id"])
            self.assertFalse(self.post("view_cart")["items"])
        r = next(r for r in c.restaurants.values() if not r["is_open"])
        self.auth(self.post("eval/token", city=r["city"], diet="nonveg"))
        self.post(
            "add_to_cart",
            400,
            dish_id=next(
                d["id"] for d in c.dishes.values() if d["restaurant_id"] == r["id"]
            ),
        )

    def test_preview_expiry_and_profile(self):
        self.post("add_to_cart", dish_id="D0001")
        ticket = self.post("preview_order")["confirmation_id"]
        with c.transaction() as db:
            db.execute("update users set expiry=0")
        self.post("place_order", 400, confirmation_id=ticket)
        ticket = self.post("preview_order")["confirmation_id"]
        self.h.put("/api/profile", json=self.profile).raise_for_status()
        self.post("place_order", 400, confirmation_id=ticket)

    def test_lifecycle(self):
        self.post("add_to_cart", dish_id="D0001")
        o = self.post(
            "place_order", confirmation_id=self.post("preview_order")["confirmation_id"]
        )
        for n, status in enumerate(c.states):
            with patch.object(time, "time", return_value=o["created"] + 15 * n + 1):
                self.assertEqual(
                    self.post("track_order", order_id=o["order_id"])["status"], status
                )
                if n >= 2:
                    self.post("cancel_order", 400, order_id=o["order_id"])

    def test_edits(self):
        self.assertIn("Reply yes", self.chat("spicy paneer"))
        first = self.post("view_cart")["items"][0]
        self.assertIn("Reply yes", self.chat("make it two"))
        self.assertIn(
            "Reply yes", self.chat("swap the paneer for something less spicy")
        )
        new = self.post("view_cart")["items"][0]
        self.assertEqual(new["quantity"], 2)
        self.assertLess(new["spice_level"], first["spice_level"])
        self.chat("no")
        self.chat("yes")
        self.assertFalse(self.h.get("/api/orders").json())

    def test_preview_and_repeat(self):
        self.assertIn("empty", self.chat("Preview my order."))
        self.post("add_to_cart", dish_id="D1066")
        self.chat("No.")
        for phrase in ("Preview my order.", "Can I review my cart?", "preview"):
            reply = self.chat(phrase)
            self.assertIn("Chole Bhature (Combo)", reply)
            self.assertIn("₹286", reply)
            self.assertIn("Reply yes", reply)
            self.assertFalse(self.h.get("/api/orders").json())
        self.assertIn("Placed order", self.chat("Yes."))
        self.assertEqual(self.post("view_cart")["total"], 0)
        with patch.object(time, "time", return_value=time.time() + 61):
            self.assertEqual(self.h.get("/api/orders").json()[0]["status"], "DELIVERED")
            reply = self.chat("Order my usual.")
            self.assertIn("Reply yes", reply)
            self.assertIn("Grill Co 43", reply)
            self.assertEqual(self.post("view_cart")["items"][0]["id"], "D1066")
            self.assertEqual(len(self.h.get("/api/orders").json()), 1)

    def test_budget(self):
        self.assertIn("Reply yes", self.chat("D0001 under ₹350"))
        self.assertIn("exceeds", self.chat("make it two"))
        self.assertEqual(self.post("view_cart")["total"], 343)
        self.chat("clear")
        self.chat("two D0001")
        self.assertIn("Confirm again", self.chat("yes"))
        self.assertFalse(self.h.get("/api/orders").json())
        self.assertIn("Placed order", self.chat("yes"))
        self.assertIn("Reply yes", self.chat("my usual"))


if __name__ == "__main__":
    unittest.main()
