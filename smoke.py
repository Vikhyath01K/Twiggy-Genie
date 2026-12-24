"""Exercise the remote Streamable HTTP protocol over TCP using the official client."""

import asyncio
import os
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

base = os.getenv("BASE_URL", "http://127.0.0.1:8000")


@asynccontextmanager
async def connect(token):
    async with (
        httpx.AsyncClient(
            headers={"Authorization": "Bearer " + token}, trust_env=False
        ) as http,
        streamable_http_client(base + "/mcp", http_client=http) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        found = (await session.list_tools()).tools
        assert len(found) == 8 and all(t.inputSchema and t.outputSchema for t in found)

        async def invoke(name, error=False, **params):
            result = await session.call_tool(name, params)
            assert bool(result.isError) == error, (name, result.content[0].text[:160])
            if not error:
                out = result.structuredContent
                return out.get("result", out)

        yield invoke


async def main():
    async with httpx.AsyncClient(base_url=base, trust_env=False) as h:
        assert (await h.post("/mcp", json={})).status_code == 401

        async def token():
            return (
                await h.post(
                    "/api/eval/token",
                    json=dict(
                        diet="veg", city="Bengaluru", allergens=["peanut"], budget=5000
                    ),
                )
            ).json()["token"]

        async with connect(await token()) as a, connect(await token()) as b:
            assert "description" not in await a("get_menu", restaurant_id="R007")
            assert (await a("search_restaurants", query="dosa", max_price=350))[
                "restaurants"
            ]
            await a("add_to_cart", error=True, dish_id="D0002")
            await a("place_order", error=True, confirmation_id="made-up")
            await a("add_to_cart", dish_id="D0001")
            first = (await a("preview_order"))["confirmation_id"]
            await a("add_to_cart", dish_id="D0001", quantity=6)
            await a("place_order", error=True, confirmation_id=first)
            assert not (await b("view_cart"))["items"]
            first = (await a("preview_order"))["confirmation_id"]
            await b("place_order", error=True, confirmation_id=first)
            extra = await a("place_order", confirmation_id=first)
            assert extra["requires_reconfirmation"] and extra["total"] == 2401
            await a("place_order", error=True, confirmation_id=first)
            oid = (await a("place_order", confirmation_id=extra["confirmation_id"]))[
                "order_id"
            ]
            await a("place_order", error=True, confirmation_id=extra["confirmation_id"])
            await b("track_order", error=True, order_id=oid)
            await b("cancel_order", error=True, order_id=oid)
            assert (await a("track_order", order_id=oid))["status"] == "PLACED"
            assert (await a("cancel_order", order_id=oid))["status"] == "CANCELLED"
            print(
                "MCP smoke passed · 8 typed tools, isolation, injection, consent, replay and cancellation"
            )


if __name__ == "__main__":
    asyncio.run(main())
