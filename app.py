import asyncio
import hashlib
from functools import lru_cache
from jsonschema.validators import validator_for
import inspect
import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field, create_model

import commerce as c
from agent import respond, BYPASS
import planner

hosts = ["localhost:*", "127.0.0.1:*", "testserver"] + os.getenv(
    "PUBLIC_HOST", ""
).split(",")
server = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[h for h in hosts if h],
        allowed_origins=["http://localhost:*", "http://127.0.0.1:*"]
        + ["https://" + h for h in hosts[3:] if h],
    ),
)
for fn in c.tools:
    server.add_tool(fn, structured_output=True)
remote = server.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with server.session_manager.run():
        try:
            yield
        finally:
            await planner.close_client()


app = FastAPI(lifespan=lifespan)


class Authenticate:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in [
            "/",
            "/api/login",
            "/api/signup",
            "/api/eval/token",
            "/docs",
            "/openapi.json",
            "/health",
        ]:
            return await self.app(scope, receive, send)
        auth = Request(scope).headers.get("authorization", "")
        ident = await asyncio.to_thread(c.identify, auth[7:]) if auth.lower().startswith("bearer ") else None
        if not ident:
            return await JSONResponse(
                {"detail": "Bearer token required"},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
        handle = c.uid.set(ident)
        try:
            await self.app(scope, receive, send)
        finally:
            c.uid.reset(handle)


app.add_middleware(Authenticate)


@app.exception_handler(ValueError)
async def invalid(req, exc):
    return JSONResponse({"detail": str(exc)}, 400)


@app.get("/")
def index():
    return FileResponse(
        c.ROOT / "index.html",
        headers={"X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"},
    )


@app.get("/health")
def health():
    return {"ok": True}


class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=10, max_length=256)


class Signup(Login):
    profile: c.Profile


def hashpass(value, salt):
    return hashlib.scrypt(
        value.encode(), salt=salt.encode(), n=32768, r=8, p=3, maxmem=67108864
    ).hex()


def session(db, user):
    token = secrets.token_urlsafe(32)
    db.execute(
        "insert into sessions values(?,?,?)",
        (c.digest(token), user, time.time() + 86400),
    )
    return {"token": token}


def create(p, credentials=None):
    salt = secrets.token_hex(16)
    pw = salt + hashpass(credentials.password, salt) if credentials else None
    with c.transaction() as db:
        try:
            new = db.execute(
                "insert into users(email,password,profile) values(?,?,?)",
                (
                    credentials.email.lower() if credentials else None,
                    pw,
                    p.model_dump_json(),
                ),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Email unavailable")
        return session(db, new.lastrowid)


@app.post("/api/eval/token")
def evaluate(p: c.Profile):
    return create(p)


@app.post("/api/signup")
def signup(data: Signup):
    return create(data.profile, data)


@app.post("/api/login")
def login(data: Login):
    with c.transaction() as db:
        row = db.execute(
            "select * from users where email=?", (data.email.lower(),)
        ).fetchone()
    pw = row["password"] if row else "0" * 160
    if not secrets.compare_digest(hashpass(data.password, pw[:32]), pw[32:]) or not row:
        raise HTTPException(401, "Invalid login")
    with c.transaction() as db:
        return session(db, row["id"])


@app.post("/api/logout")
def logout(request: Request):
    with c.transaction() as db:
        db.execute(
            "delete from sessions where digest=?",
            (c.digest(request.headers["authorization"][7:]),),
        )
    return {"ok": True}


app.get("/api/profile")(c.profile)


@app.put("/api/profile")
def update(p: c.Profile):
    with c.transaction() as db:
        db.execute(
            "update users set profile=?,ticket=NULL,cart='{}',chat='{}' where id=?",
            (p.model_dump_json(), c.uid.get()),
        )
    return p


@app.get("/api/orders")
def orders():
    with c.transaction() as db:
        return [
            c.lookup(db, row[0])
            for row in db.execute(
                "select id from orders where user=? order by created desc limit 20",
                (c.uid.get(),),
            )
        ]


def route(fn):
    args = {
        k: (v.annotation, ... if v.default is inspect.Parameter.empty else v.default)
        for k, v in inspect.signature(fn).parameters.items()
    }
    Payload = create_model(
        fn.__name__ + "Input", __config__=ConfigDict(extra="forbid"), **args
    )

    @app.post(
        "/api/" + fn.__name__,
        name=fn.__name__,
        response_model=inspect.signature(fn).return_annotation,
    )
    def invoke(data: Payload):
        return fn(**data.model_dump())


for fn in c.tools:
    route(fn)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=600)


locks = [asyncio.Lock() for _ in range(128)]


def context(text):
    with c.transaction() as db:
        if BYPASS.search(text.lower()):
            db.execute("update users set ticket=NULL where id=?", (c.uid.get(),))
        row = c.user(db)
        return json.loads(row["chat"]), json.loads(row["profile"])["diet"]


def persist(state):
    with c.transaction() as db:
        db.execute("update users set chat=? where id=?", (json.dumps(state), c.uid.get()))


@lru_cache(maxsize=16)
def compiled_validator(schema_json):
    schema = json.loads(schema_json)
    cls = validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


class LocalSession(ClientSession):
    """Pinned MCP 1.29 hook. Cache only checked schemas, never response data."""

    async def _validate_tool_result(self, name, result):
        if name not in self._tool_output_schemas:
            await self.list_tools()
        schema = self._tool_output_schemas.get(name)
        if schema is None or result.structuredContent is None:
            raise RuntimeError("Missing MCP schema or structured result")
        compiled_validator(json.dumps(schema, sort_keys=True)).validate(result.structuredContent)


async def run(text, auth, q):
    started = time.perf_counter()
    mcp_ms = 0.0
    timings = []
    async with locks[c.uid.get() % 128]:
        try:
            async with (
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    headers={"authorization": auth},
                ) as client,
                streamable_http_client("http://testserver/mcp", http_client=client) as (
                    read,
                    write,
                    _,
                ),
                LocalSession(read, write) as session,
            ):
                await session.initialize()

                latest_preview = None
                latest_reconfirmation = None
                searched_dishes = {}

                async def call(name, **args):
                    nonlocal latest_preview, latest_reconfirmation
                    await q.put(
                        {
                            "tool": name,
                            "phase": {"search_restaurants": "Searching the menu",
                                      "add_to_cart": "Validating your cart",
                                      "preview_order": "Preparing your preview"}.get(name),
                            "args": {
                                k: v for k, v in args.items() if k != "confirmation_id"
                            },
                        }
                    )
                    nonlocal mcp_ms
                    before = time.perf_counter()
                    result = await session.call_tool(name, args)
                    duration = 1000 * (time.perf_counter() - before)
                    timings.append(dict(tool=name, ms=round(duration, 3)))
                    mcp_ms += duration
                    if result.isError:
                        raise ValueError(result.content[0].text)
                    obj = result.structuredContent
                    payload = obj.get("result", obj)

                    if name == "place_order":
                        latest_reconfirmation = (
                            payload
                            if payload.get("requires_reconfirmation")
                            else None
                        )

                    elif name in (
                        "add_to_cart",
                        "preview_order",
                        "cancel_order",
                    ):
                        latest_reconfirmation = None

                    if name == "search_restaurants":
                        for restaurant in payload.get(
                            "restaurants", []
                        ):
                            for dish in restaurant.get("dishes", []):
                                key = (
                                    dish["id"],
                                    dish["price"],
                                    dish["eta_minutes"],
                                )
                                searched_dishes[key] = dish

                    if name == "preview_order":
                        latest_preview = payload

                    elif name in (
                        "add_to_cart",
                        "place_order",
                        "cancel_order",
                    ):
                        latest_preview = None

                    return payload

                state, diet = await asyncio.to_thread(context, text)
                history = []
                if any(word in text.lower() for word in ("usual", "reorder", "cancel", "track", "status", "where is")):
                    history = [o.model_dump() for o in await asyncio.to_thread(orders)]
                try:
                    reply = await respond(
                        text,
                        call,
                        state,
                        history,
                        diet=diet,
                        report=q.put,
                    )
                except ValueError as e:
                    state.clear()
                    reply = "Could not complete that step. " + str(e).split(": ")[-1]
                await asyncio.to_thread(persist, state)

                # A successful tool call alone is not consent.
                # The agent must retain the validated preview ticket.
                if (
                    latest_preview is not None
                    and state.get("ticket")
                    and state["ticket"] ==
                        latest_preview.get("confirmation_id")
                ):
                    await q.put({
                        "presentation": public_preview(latest_preview)
                    })
                if (
                    latest_reconfirmation is not None
                    and state.get("ticket")
                    and state["ticket"] ==
                        latest_reconfirmation.get("confirmation_id")
                ):
                    await q.put({
                        "presentation": public_reconfirmation(
                            latest_reconfirmation
                        )
                    })

                alternative = public_alternative(
                    state.get("pending"),
                    searched_dishes,
                )

                if alternative is not None and not state.get("ticket"):
                    await q.put({
                        "presentation": alternative
                    })

                await q.put({"delta": reply + " ", "metrics": {
                    "mcp_ms": round(mcp_ms, 2), "calls": timings,
                    "elapsed_ms": round(1000 * (time.perf_counter()-started), 2)
                }})
        except Exception:
            import logging

            logging.error("Chat failure")
            await q.put(
                {"delta": "Service unavailable. Check your cart before retrying."}
            )
        finally:
            await q.put(None)




def public_reconfirmation(result):
    """Expose approval details without confirmation credentials."""

    return {
        "type": "order_reconfirmation",
        "total": result["total"],
        "message": result["message"],
        "requires_reconfirmation": True,
    }


def public_preview(preview):
    """Project validated preview data without internal credentials."""

    dish_fields = (
        "id",
        "name",
        "veg_type",
        "jain_friendly",
        "spice_level",
        "allergens",
        "price",
        "rating",
        "eta_minutes",
        "quantity",
    )

    cart_fields = (
        "restaurant",
        "address",
        "expires_at",
        "total",
        "budget",
        "eta_minutes",
        "over_budget",
        "high_value",
    )

    return {
        "type": "order_preview",
        **{
            key: preview[key]
            for key in cart_fields
        },
        "items": [
            {
                key: item[key]
                for key in dish_fields
            }
            for item in preview["items"]
        ],
    }



def public_alternative(pending, dishes):
    """Expose only the selected alternative's public metadata."""

    if not isinstance(pending, dict):
        return None

    change = pending.get("change")

    if change not in (
        "dish", "replace", "max_eta_minutes", "max_price"
    ):
        return None

    key = (
        pending.get("id"),
        pending.get("price"),
        pending.get("eta"),
    )

    dish = dishes.get(key)

    if dish is None:
        return None

    fields = (
        "id", "name", "veg_type", "jain_friendly",
        "spice_level", "allergens", "price",
        "rating", "eta_minutes",
    )

    item = {
        field: dish[field]
        for field in fields
    }

    item["quantity"] = pending["qty"]

    return {
        "type": "alternative_offer",
        "change": change,
        "item": item,
        "subtotal": item["price"] * item["quantity"],
        "proposed_limit": pending.get("cap"),
        "eta_minutes": item["eta_minutes"],
        "replaces_existing": bool(
            pending.get("action", {}).get("replace_id")
        ),
    }


@app.post("/api/chat")
async def chat(message: Message, request: Request):
    async def stream():
        q = asyncio.Queue()
        task = asyncio.create_task(
            run(message.text, request.headers["authorization"], q)
        )
        try:
            while (event := await q.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


@app.get("/api/events/{order_id}")
async def events(order_id: str):
    async def stream():
        last = None
        while True:
            order = c.track_order(order_id)
            if last != order.status:
                yield "data: " + order.model_dump_json() + "\n\n"
                last = order.status
            if last in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(1)

    c.track_order(order_id)
    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


app.mount("/", remote)
